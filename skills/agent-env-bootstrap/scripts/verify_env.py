"""End-to-end verification suite for an installed .agent-tools environment."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import tempfile
import winreg


def main() -> int:
    parser = argparse.ArgumentParser(description="Verify installed .agent-tools runtime and global rules.")
    parser.add_argument("--home", type=Path, default=Path.home(), help="Target home directory containing .agent-tools")
    options = parser.parse_args()

    home = options.home.resolve()
    root = home / ".agent-tools"
    config = json.loads((root / "environment.json").read_text(encoding="utf-8"))
    state = json.loads((root / "installation-state.json").read_text(encoding="utf-8"))

    clean_env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING", "VIRTUAL_ENV")}
    results: list[dict] = []

    def run_entry(name: str, args: list[str], *, cwd: Path | None = None, expected_exit: int = 0):
        proc = subprocess.run(
            [
                config["pwsh"],
                "-NoLogo",
                "-NoProfile",
                "-NonInteractive",
                "-File",
                str(root / "bin" / f"agent-{name}.ps1"),
                *args,
            ],
            cwd=cwd,
            env=clean_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=30,
        )
        assert proc.returncode == expected_exit, (name, proc.returncode, proc.stderr, proc.stdout)
        return proc

    def passed(name: str) -> None:
        results.append({"name": name, "status": "pass"})

    with tempfile.TemporaryDirectory(prefix="agent-env-verify-") as tmp_str:
        validation = Path(tmp_str)

        # 1. Complex argv round-trip via pwsh wrapper
        values = ["中文🙂", "", 'quote"inside', "C:\\路径 空格\\", "$literal&value", "line1\nline2"]
        res = run_entry("python", ["-c", "import json,sys; print(json.dumps(sys.argv[1:],ensure_ascii=False))", *values])
        assert json.loads(res.stdout) == values
        passed("powershell_entrypoint_argument_round_trip")

        # 2. Real PowerShell pipeline UTF-8 round-trip
        cmd = (
            "'中文🙂' | & '"
            + str(root / "bin/agent-python.ps1")
            + "' -c 'import sys,json; print(json.dumps(sys.stdin.read(),ensure_ascii=False))'"
        )
        res = subprocess.run(
            [config["pwsh"], "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", cmd],
            env=clean_env,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
        )
        assert res.returncode == 0 and json.loads(res.stdout).rstrip("\r\n") == "中文🙂", (res.stdout, res.stderr)
        passed("actual_powershell_pipeline_round_trip")

        # 3. Structured agent-exec preserves whitespace & CJK
        req_file = validation / "参数 空格.json"
        payload = {
            "executable": "@python",
            "args": ["-c", "import sys; sys.stdout.buffer.write(sys.stdin.buffer.read())"],
            "stdin": "  中文🙂\n\n",
            "cwd": str(validation),
        }
        req_file.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        out = json.loads(run_entry("exec", [str(req_file)]).stdout)
        assert out["stdout"] == payload["stdin"] and not out["encoding_errors"]
        passed("structured_stdin_preserves_whitespace")

        # 4. Non-zero exit code preserved
        payload = {"executable": "@python", "args": ["-c", "import sys; print('expected failure',file=sys.stderr);sys.exit(7)"]}
        req_file.write_text(json.dumps(payload), encoding="utf-8")
        out = json.loads(run_entry("exec", [str(req_file)], expected_exit=7).stdout)
        assert out["exit_code"] == 7 and "expected failure" in out["stderr"]
        passed("nonzero_exit_code_preserved")

        # 5. Explicit timeout -> 124
        payload = {"executable": "@python", "args": ["-c", "import time; time.sleep(3)"], "timeout_seconds": 0.2}
        req_file.write_text(json.dumps(payload), encoding="utf-8")
        out = json.loads(run_entry("exec", [str(req_file)], expected_exit=124).stdout)
        assert out["timed_out"] is True
        passed("timeout_is_explicit")

        # 6. Legacy GBK bytes on exit 0 -> 126 encoding_errors (never silently corrupts)
        payload = {"executable": "@python", "args": ["-c", "import sys;sys.stdout.buffer.write('中文'.encode('gbk'))"]}
        req_file.write_text(json.dumps(payload), encoding="utf-8")
        out = json.loads(run_entry("exec", [str(req_file)], expected_exit=126).stdout)
        assert out["encoding_errors"] == ["stdout"] and out["process_exit_code"] == 0
        passed("legacy_encoding_never_silently_succeeds")

        # 7. Nested project .venv discovery stops at .git and matches pip
        project = validation / "项目 空格"
        (project / ".git").mkdir(parents=True, exist_ok=True)
        venv_py = project / ".venv/Scripts/python.exe"
        subprocess.run([config["python"], "-m", "venv", str(project / ".venv")], check=True, env=clean_env, stdin=subprocess.DEVNULL, timeout=60)
        nested = project / "nested"
        nested.mkdir(exist_ok=True)
        res = run_entry("python", ["-c", "import sys,json;print(json.dumps(sys.executable))"], cwd=nested)
        assert Path(json.loads(res.stdout)).resolve() == venv_py.resolve()
        pip_res = run_entry("pip", ["--version"], cwd=nested)
        assert str(project / ".venv").casefold() in pip_res.stdout.casefold()
        passed("nested_project_venv_and_pip_match")

        # 8. Generic launcher applies scoped UTF-8
        res = run_entry(
            "launch",
            [config["python"], "-c", "import sys,json;print(json.dumps({'utf8':sys.flags.utf8_mode,'stdout':sys.stdout.encoding}))"],
        )
        assert json.loads(res.stdout) == {"utf8": 1, "stdout": "utf-8"}
        passed("generic_launcher_applies_scoped_utf8")

        # 9. Doctor read-only health & --require-docker flag
        doc = json.loads(run_entry("doctor", []).stdout)
        assert doc["ok"] is True
        docker_ok = next(item for item in doc["checks"] if item["name"] == "docker_engine")["status"] == "pass"
        req_doc = json.loads(run_entry("doctor", ["--require-docker"], expected_exit=0 if docker_ok else 1).stdout)
        assert req_doc["ok"] == docker_ok
        passed("doctor_and_docker_requirement_flag")

        # 10. System/user registry not polluted by global PYTHONUTF8
        for hive, reg_path in (
            (winreg.HKEY_CURRENT_USER, "Environment"),
            (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
        ):
            with winreg.OpenKey(hive, reg_path) as key:
                for var_name in ("PYTHONUTF8", "PYTHONIOENCODING"):
                    try:
                        winreg.QueryValueEx(key, var_name)
                    except FileNotFoundError:
                        continue
                    raise AssertionError(f"Unexpected system-wide env setting: {var_name}")
        passed("utf8_settings_are_agent_scoped")

        # 11. START_HERE.md, ENVIRONMENT.md, and global rules point to exact target ROOT
        start_md = (root / "START_HERE.md").read_text(encoding="utf-8")
        env_md = (root / "ENVIRONMENT.md").read_text(encoding="utf-8")
        assert str(root) in start_here_or_env(start_md) and str(root) in start_here_or_env(env_md)
        rule_checked = 0
        for rel_rule in (".gemini/GEMINI.md", ".codex/AGENTS.md", ".claude/CLAUDE.md"):
            rp = home / rel_rule
            if rp.exists():
                rtxt = rp.read_text(encoding="utf-8")
                assert "<!-- agent-tools:begin -->" in rtxt and str(root / "START_HERE.md") in rtxt
                rule_checked += 1
        assert rule_checked >= 1
        passed("docs_and_global_rules_anchored")

        # 12. Read-only rollback precheck passes against latest snapshot
        backups_root = root / "backups"
        snapshots = sorted(backups_root.glob("*/state.json"))
        assert snapshots, "No backup state.json found"
        rb = subprocess.run(
            [config["python"], "-B", "-X", "utf8", str(root / "restore.py"), str(snapshots[-1])],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            encoding="utf-8",
            timeout=15,
            check=True,
        )
        assert json.loads(rb.stdout)["restorable"] is True
        passed("readonly_rollback_precheck_passes")

    print(json.dumps({"ok": True, "home": str(home), "sandbox": state.get("sandbox", False), "tests": results}, ensure_ascii=False, indent=2))
    return 0


def start_here_or_env(text: str) -> str:
    return text


if __name__ == "__main__":
    raise SystemExit(main())
