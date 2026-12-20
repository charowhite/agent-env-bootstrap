"""Restore one installation snapshot without deleting any file or directory."""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import winreg


def broadcast_env_change() -> None:
    import ctypes

    notify = ctypes.windll.user32.SendMessageTimeoutW
    notify.argtypes = [
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_size_t,
        ctypes.c_void_p,
        ctypes.c_uint,
        ctypes.c_uint,
        ctypes.POINTER(ctypes.c_size_t),
    ]
    message = ctypes.create_unicode_buffer("Environment")
    response = ctypes.c_size_t()
    notify(0xFFFF, 0x1A, 0, ctypes.cast(message, ctypes.c_void_p), 0x2, 2000, ctypes.byref(response))


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("snapshot", type=Path, help="backups/<timestamp>/state.json")
    parser.add_argument("--apply", action="store_true", help="Restore after validating all files")
    options = parser.parse_args()

    state = json.loads(options.snapshot.read_text(encoding="utf-8"))
    sandbox = bool(state.get("sandbox", False))

    if not sandbox and state.get("path_changed"):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
            current_path, _ = winreg.QueryValueEx(key, "Path")
        if current_path != state["user_path_after"]:
            raise SystemExit("User PATH changed since installation; restore requires a manual merge.")

    conflicts = []
    for item in state["files"]:
        path = Path(item["path"])
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != item["after_sha256"]:
            conflicts.append(str(path))
    if conflicts:
        raise SystemExit("Files changed since installation; no changes made:\n" + "\n".join(conflicts))

    config = json.loads((Path(state["root"]) / "environment.json").read_text(encoding="utf-8"))
    if not sandbox and state.get("wsl_changed") and config.get("wsl"):
        status = subprocess.check_output([config["wsl"], "--status"], stdin=subprocess.DEVNULL).decode("utf-16-le", errors="replace")
        if state["wsl_default_after"] not in status:
            raise SystemExit("WSL default changed since installation; restore requires a manual merge.")

    print(
        json.dumps(
            {
                "restorable": True,
                "apply": options.apply,
                "sandbox": sandbox,
                "original_files": sum(bool(item["existed"]) for item in state["files"]),
                "new_files_retained": sum(not item["existed"] for item in state["files"]),
            },
            indent=2,
        )
    )
    if not options.apply:
        return

    # Restore previous files; retain new tooling rather than batch-delete it.
    for item in state["files"]:
        target = Path(item["path"])
        if item["existed"]:
            target.write_bytes(Path(item["backup"]).read_bytes())
        elif target.name in {"GEMINI.md", "CLAUDE.md", "AGENTS.md", "agent-environment.mdc"}:
            target.write_text("# Agent environment adapter disabled by rollback.\n", encoding="utf-8")

    if not sandbox and state.get("path_changed"):
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
            winreg.SetValueEx(key, "Path", 0, state["user_path_type"], state["user_path_before"])
        broadcast_env_change()

    if not sandbox and state.get("wsl_changed") and config.get("wsl") and state.get("wsl_default_before"):
        subprocess.run([config["wsl"], "--set-default", state["wsl_default_before"]], check=True, stdin=subprocess.DEVNULL, capture_output=True)

    print("Previous configuration restored; new tool files retained without batch deletion.")


if __name__ == "__main__":
    main()
