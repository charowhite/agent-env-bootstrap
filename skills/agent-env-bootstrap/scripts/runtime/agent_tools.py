"""Small Windows 11 agent runtime; no third-party Python packages required."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import subprocess
import sys


def installation_root() -> Path:
    return Path(__file__).resolve().parent


def read_config() -> dict:
    return json.loads((installation_root() / "environment.json").read_text(encoding="utf-8"))


def selected_python(config: dict, cwd: Path | None = None) -> str:
    current = (cwd or Path.cwd()).resolve()
    for directory in (current, *current.parents):
        candidate = directory / ".venv" / "Scripts" / "python.exe"
        if candidate.is_file():
            return str(candidate)
        if (directory / ".git").exists():
            break
    active = os.environ.get("VIRTUAL_ENV")
    if active:
        candidate = Path(active) / "Scripts" / "python.exe"
        if candidate.is_file():
            return str(candidate)
    return config["python"]


def child_environment(config: dict) -> dict[str, str]:
    env = dict(os.environ)
    updates = {
        "PYTHONUTF8": "1",
        "PYTHONIOENCODING": "utf-8",
        "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        "AGENT_TOOLS_HOME": str(installation_root()),
        "AGENT_PYTHON": config["python"],
        "AGENT_PWSH": config["pwsh"],
    }
    if config.get("wsl_distro"):
        updates["AGENT_WSL_DISTRO"] = config["wsl_distro"]
    env.update(updates)
    env["PATH"] = str(installation_root() / "bin") + os.pathsep + env.get("PATH", "")
    return env


def capture(
    argv: list[str],
    *,
    env: dict,
    timeout: float = 8,
    stdin: str | None = None,
    cwd: str | None = None,
) -> dict:
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    try:
        run_kwargs: dict = {
            "cwd": cwd,
            "env": env,
            "capture_output": True,
            "timeout": timeout,
            "creationflags": flags,
        }
        if stdin is not None:
            run_kwargs["input"] = stdin.encode("utf-8")
        else:
            run_kwargs["stdin"] = subprocess.DEVNULL
        result = subprocess.run(argv, **run_kwargs)
        decoded = {}
        encoding_errors = []
        for stream in ("stdout", "stderr"):
            data = getattr(result, stream)
            # wsl.exe uses UTF-16LE when its output is redirected.
            codec = "utf-16-le" if Path(argv[0]).name.lower() == "wsl.exe" else "utf-8"
            try:
                decoded[stream] = data.decode(codec)
            except UnicodeDecodeError:
                decoded[stream] = data.decode(codec, errors="replace")
                encoding_errors.append(stream)
        return {
            "exit_code": 126 if encoding_errors and result.returncode == 0 else result.returncode,
            "process_exit_code": result.returncode,
            **decoded,
            "encoding_errors": encoding_errors,
            "timed_out": False,
        }
    except subprocess.TimeoutExpired:
        return {"exit_code": 124, "stdout": "", "stderr": "Process timed out.", "timed_out": True}
    except OSError as error:
        return {"exit_code": 127, "stdout": "", "stderr": str(error), "timed_out": False}


def doctor(config: dict, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="agent-doctor")
    parser.add_argument("--require-docker", action="store_true")
    parser.add_argument("--require-wsl", action="store_true")
    options = parser.parse_args(arguments)
    env = child_environment(config)
    python = selected_python(config)
    checks = []

    def check(name: str, passed: bool, details, *, optional: bool = False) -> None:
        checks.append({
            "name": name,
            "status": "pass" if passed else ("warn" if optional else "fail"),
            "details": details,
        })

    version = capture(
        [
            python,
            "-B",
            "-X",
            "utf8",
            "-c",
            'import sys,json;print(json.dumps({"executable":sys.executable,"version":sys.version.split()[0],'
            '"stdin":sys.stdin.encoding,"stdout":sys.stdout.encoding,"utf8_mode":sys.flags.utf8_mode}))',
        ],
        env=env,
    )
    check("python", version["exit_code"] == 0, version)

    pip = capture([python, "-B", "-X", "utf8", "-m", "pip", "--version"], env=env)
    check("matching_pip", pip["exit_code"] == 0, pip)

    unicode_probe = capture(
        [
            python,
            "-B",
            "-X",
            "utf8",
            "-c",
            'import sys; value=sys.stdin.buffer.read(); assert value=="中文🙂\\n".encode("utf-8"); sys.stdout.buffer.write(value)',
        ],
        env=env,
        stdin="中文🙂\n",
    )
    check("utf8_round_trip", unicode_probe["exit_code"] == 0 and unicode_probe["stdout"] == "中文🙂\n", unicode_probe)

    values = ['{"key":"value with space"}', "C:\\中文路径\\file.txt", "", 'quote"inside', "C:\\trailing\\", "$literal&value"]
    argument_probe = capture(
        [python, "-B", "-X", "utf8", "-c", "import sys,json;print(json.dumps(sys.argv[1:],ensure_ascii=False))", *values],
        env=env,
    )
    try:
        arguments_ok = json.loads(argument_probe["stdout"]) == values
    except (ValueError, TypeError):
        arguments_ok = False
    check("argument_round_trip", arguments_ok, argument_probe)

    shell = capture(
        [config["pwsh"], "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", "$PSVersionTable.PSVersion.ToString()"],
        env=env,
    )
    check("powershell_7", shell["exit_code"] == 0 and shell["stdout"].startswith("7."), shell)

    search = capture([str(installation_root() / "bin" / "rg.exe"), "--version"], env=env)
    check("stable_ripgrep", search["exit_code"] == 0, search)

    if config.get("wsl") and config.get("wsl_distro"):
        wsl = capture([config["wsl"], "--list", "--verbose"], env=env)
        check(
            "wsl_distribution_registered",
            wsl["exit_code"] == 0 and config["wsl_distro"] in wsl["stdout"],
            wsl,
            optional=not options.require_wsl,
        )
        default_wsl = capture([config["wsl"], "--status"], env=env)
        check(
            "wsl_default",
            default_wsl["exit_code"] == 0 and config["wsl_distro"] in default_wsl["stdout"],
            default_wsl,
            optional=not options.require_wsl,
        )
    else:
        check(
            "wsl_distribution_registered",
            False,
            {"note": "WSL Linux distribution not installed on this machine"},
            optional=not options.require_wsl,
        )

    if config.get("docker") and Path(config["docker"]).is_file():
        # Query the local Desktop named pipe; never contact an inherited remote Docker host.
        docker = capture(
            [
                config["docker"],
                "--host",
                "npipe:////./pipe/dockerDesktopLinuxEngine",
                "version",
                "--format",
                "{{if .Server}}{{.Server.Version}}{{else}}unavailable{{end}}",
            ],
            env=env,
            timeout=4,
        )
        check("docker_engine", docker["exit_code"] == 0, docker, optional=not options.require_docker)
    else:
        check(
            "docker_engine",
            False,
            {"note": "Docker Desktop executable not installed on this machine"},
            optional=not options.require_docker,
        )

    report = {
        "ok": all(item["status"] != "fail" for item in checks),
        "tools_home": str(installation_root()),
        "selected_python": python,
        "checks": checks,
        "note": "Read-only probes; does not start WSL or Docker.",
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["ok"] else 1


def structured_execute(config: dict, arguments: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="agent-exec")
    parser.add_argument("request", type=Path)
    options = parser.parse_args(arguments)
    request = json.loads(options.request.read_text(encoding="utf-8-sig"))
    executable = request["executable"]
    argv = request.get("args", [])
    if not isinstance(executable, str) or not isinstance(argv, list) or not all(isinstance(x, str) for x in argv):
        raise ValueError("executable must be a string and args must be an array of strings")
    if Path(executable).suffix.lower() in {".cmd", ".bat"}:
        raise ValueError("Batch files require cmd parsing; use the underlying executable for structured arguments.")
    cwd = request.get("cwd")
    if executable == "@python":
        executable = selected_python(config, Path(cwd) if cwd else None)
        argv = ["-B", "-X", "utf8", *argv]
    elif executable == "@pwsh":
        executable = config["pwsh"]
        argv = ["-NoLogo", "-NoProfile", "-NonInteractive", *argv]
    elif executable == "@rg":
        executable = str(installation_root() / "bin" / "rg.exe")
    timeout = float(request.get("timeout_seconds", 30))
    if not 0 < timeout <= 3600:
        raise ValueError("timeout_seconds must be between 0 and 3600")
    stdin = request.get("stdin")
    if stdin is not None and not isinstance(stdin, str):
        raise ValueError("stdin must be a string")
    result = capture([executable, *argv], env=child_environment(config), timeout=timeout, stdin=stdin, cwd=cwd)
    limit = min(max(int(request.get("output_limit", 20000)), 100), 200000)
    for key in ("stdout", "stderr"):
        result[key + "_truncated"] = len(result[key]) > limit
        result[key] = result[key][:limit]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return result["exit_code"]


def main() -> int:
    if len(sys.argv) < 2:
        raise ValueError("Expected python, pip, pwsh, bash, wsl, doctor, exec, or launch")
    config = read_config()
    command, arguments = sys.argv[1], sys.argv[2:]
    if command == "doctor":
        return doctor(config, arguments)
    if command == "exec":
        return structured_execute(config, arguments)
    if command == "python":
        argv = [selected_python(config), "-X", "utf8", *arguments]
    elif command == "pip":
        argv = [selected_python(config), "-X", "utf8", "-m", "pip", *arguments]
    elif command == "pwsh":
        argv = [config["pwsh"], "-NoLogo", "-NoProfile", "-NonInteractive", *arguments]
    elif command == "bash":
        if not config.get("git_bash") or not Path(config["git_bash"]).is_file():
            raise ValueError("Git Bash is not installed; install Git.Git via winget and re-run install_env.py")
        argv = [config["git_bash"], "--noprofile", "--norc", *arguments]
    elif command == "wsl":
        if not config.get("wsl") or not config.get("wsl_distro"):
            raise ValueError("WSL Linux distribution is not configured; install WSL distro and re-run install_env.py")
        argv = [config["wsl"], "--distribution", config["wsl_distro"], *arguments]
    elif command == "launch" and arguments:
        argv = arguments
        if Path(argv[0]).suffix.lower() in {".cmd", ".bat"}:
            raise ValueError("Launch the underlying executable instead of a batch file.")
    else:
        raise ValueError("Unknown command or missing executable")
    return subprocess.call(argv, env=child_environment(config))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (ValueError, OSError, KeyError) as error:
        print(f"agent-tools: {error}", file=sys.stderr)
        raise SystemExit(2)
