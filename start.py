#!/usr/bin/env python3
"""Start AllSpeak from a starter pack without typing the setup commands.

Run this in a project folder, or double-click `start.command` (macOS/Linux) or
`start.bat` (Windows). The first run creates a project-local `.allspeak-venv`,
installs the current `allspeak-ai` runtime into it, and starts Viz. The optional
PySide6 GUI toolkit is deliberately not installed: Viz and the browser runtime
do not need it, and it is a large download.

If Viz is already running on the port, this opens the page and exits — the
terminal to leave open is the one that started the server. Otherwise it starts
the server in this window: leave it open, and press Ctrl+C to stop it.
"""
from __future__ import annotations

import os
import subprocess
import sys
import urllib.request
import venv
import webbrowser
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / ".allspeak-venv"

# The runtime's own imports. `pip install allspeak-ai` would also fetch PySide6,
# which only desktop GUI scripts need; the server and Viz do not.
SERVER_DEPS = ["requests", "paramiko", "psutil", "paho-mqtt", "bottle", "pytz"]


def server_running(port: str) -> bool:
    """Is an AllSpeak dev server already answering on this port?

    The same handshake the CLI uses: `/version` answers `OK`, `updated` or
    `error`, and anything else on the port is not ours.
    """
    try:
        with urllib.request.urlopen(f"http://localhost:{port}/version", timeout=1.5) as response:
            body = response.read().decode("utf-8", "replace").strip()
    except Exception:
        return False
    return body in ("OK", "updated", "error")


def venv_python() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "python.exe"
    return VENV / "bin" / "python"


def venv_allspeak() -> Path:
    if os.name == "nt":
        return VENV / "Scripts" / "allspeak.exe"
    return VENV / "bin" / "allspeak"


def run(command: list[str], **kwargs) -> int:
    return subprocess.run(command, check=False, **kwargs).returncode


def install(python: str) -> bool:
    print("Installing the AllSpeak runtime (this takes a minute)...", flush=True)
    if run([python, "-m", "pip", "install", "--upgrade", "pip"]) != 0:
        return False
    # The runtime's own imports first, so the resolver does not see the
    # `allspeak-ai` metadata's PySide6 requirement when it installs them.
    if run([python, "-m", "pip", "install", "--upgrade", *SERVER_DEPS]) != 0:
        return False
    # `--no-deps` keeps PySide6 out of the first run; the server and Viz do not
    # need the desktop GUI toolkit, and it is a large download.
    return run([python, "-m", "pip", "install", "--upgrade", "--no-deps", "allspeak-ai"]) == 0


def main() -> int:
    args = sys.argv[1:]
    port = args[0] if args and args[0].isdigit() else "8080"

    if server_running(port):
        url = f"http://localhost:{port}/viz.html"
        print(f"Viz is already running at {url}.")
        print(
            "This window can be closed; to stop the server, go to the terminal that "
            "started it and press Ctrl+C there."
        )
        webbrowser.open(url)
        return 0

    python = venv_python()
    allspeak = venv_allspeak()

    if not python.exists():
        print("AllSpeak first run: creating a project-local environment...", flush=True)
        try:
            venv.EnvBuilder(with_pip=True).create(VENV)
        except Exception as error:  # noqa: BLE001 - the message is the point
            print(f"Could not create the environment: {error}", file=sys.stderr)
            print(
                "Python 3 with the venv module is required. Install Python 3 from "
                "https://www.python.org/downloads/ and run this again.",
                file=sys.stderr,
            )
            return 1
        if not install(str(python)):
            print("The AllSpeak install did not finish. Check the connection and run this again.", file=sys.stderr)
            return 1

    if not allspeak.exists():
        print(
            "The environment exists but the `allspeak` command is missing. "
            "Delete the .allspeak-venv folder and run this again.",
            file=sys.stderr,
        )
        return 1

    print("Starting Viz. Leave this window open; press Ctrl+C to stop.", flush=True)
    if os.name == "nt":
        return run([str(allspeak), "viz", port], cwd=str(HERE))
    # **Hand the terminal over to the server.** `subprocess.run` leaves a parent
    # between the shell and the server; if that parent goes away the server can
    # outlive the window and there is no process left to Ctrl+C. `execv` replaces
    # this process with the server itself, so the shell waits on the server and
    # Ctrl+C — or closing the window — stops it.
    os.chdir(str(HERE))
    try:
        os.execv(str(python), [str(python), str(allspeak), "viz", port])
    except OSError as error:
        print(f"Could not start Viz: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
