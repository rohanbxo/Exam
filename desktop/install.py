"""Installs or updates the desktop app on Windows. Run install.cmd, which starts this."""

import os
import shutil
import subprocess
import sys
from pathlib import Path

from desktop import ROOT
from desktop.server import fetch, is_inkling

SERVER_PORT = 7860
# Used by "npm run dev", for working on the code. Other projects use it too.
PAGE_PORT = 5173

# Folders are asked for by name, because OneDrive can move the desktop.
MAKE_SHORTCUTS = """
$ErrorActionPreference = 'Stop'
$shell = New-Object -ComObject WScript.Shell
foreach ($place in 'Desktop', 'Programs') {
    $path = Join-Path ([Environment]::GetFolderPath($place)) 'Inkling.lnk'
    $shortcut = $shell.CreateShortcut($path)
    $shortcut.TargetPath = $env:INKLING_PYTHON
    $shortcut.Arguments = '-m desktop'
    $shortcut.WorkingDirectory = $env:INKLING_ROOT
    $shortcut.IconLocation = $env:INKLING_ICON
    $shortcut.Description = 'Study from your own notes'
    $shortcut.Save()
}
"""


def what_is_running() -> str | None:
    """The part of Inkling that is still open, whose files can't be replaced."""
    if is_inkling(SERVER_PORT):
        return "Inkling is still open"
    # By name, because this server may only answer on the newer kind of address, ::1.
    if b"<title>Inkling</title>" in fetch(f"http://localhost:{PAGE_PORT}/"):
        return f"Inkling's page is still running from a terminal (npm run dev, port {PAGE_PORT})"
    return None


def step(text: str) -> None:
    print(f"\n{text}", flush=True)


def back_up() -> None:
    """Copy the search index, which also holds the chats, notes and flashcards."""
    store, copy = ROOT / "chroma_store", ROOT / "chroma_store-backup"
    if store.exists() and not copy.exists():
        step(f"Copying your notes, chats, flashcards and search index to {copy.name}")
        shutil.copytree(store, copy)


def build_page() -> None:
    npm = shutil.which("npm")
    if npm is None:
        sys.exit("Install Node.js from https://nodejs.org, then run install.cmd again.")
    frontend = ROOT / "frontend"
    subprocess.run([npm, "ci", "--no-fund", "--no-audit"], cwd=frontend, check=True)
    subprocess.run([npm, "run", "build"], cwd=frontend, check=True)
    static = ROOT / "static"
    shutil.rmtree(static, ignore_errors=True)
    shutil.copytree(frontend / "dist", static, dirs_exist_ok=True)


def make_shortcuts() -> None:
    subprocess.run(
        ["powershell", "-NoProfile", "-Command", MAKE_SHORTCUTS],
        env={
            **os.environ,
            "INKLING_PYTHON": str(Path(sys.executable).with_name("pythonw.exe")),
            "INKLING_ROOT": str(ROOT),
            "INKLING_ICON": str(ROOT / "desktop" / "inkling.ico"),
        },
        check=True,
    )


def main() -> None:
    running = what_is_running()
    if running:
        sys.exit(f"{running}. Close it, then run install.cmd again.")
    if "--back-up" in sys.argv:
        back_up()
    step("1 of 3: Installing what Inkling needs")
    requirements = str(ROOT / "desktop" / "requirements.txt")
    subprocess.run(
        [sys.executable, "-m", "pip", "install", "--disable-pip-version-check", "-r", requirements],
        check=True,
    )
    step("2 of 3: Building the page")
    build_page()
    step("3 of 3: Adding Inkling to the desktop and the Start menu")
    make_shortcuts()

    if (ROOT / ".env").exists():
        step("Done. Open Inkling from your desktop or the Start menu.")
    else:
        shutil.copy(ROOT / ".env.example", ROOT / ".env")
        step(
            "Almost done. Open the file called .env in this folder with Notepad, put your Groq\n"
            "key after GROQ_API_KEY=, and save it. Then open Inkling from your desktop."
        )


if __name__ == "__main__":
    try:
        main()
    except subprocess.CalledProcessError:
        sys.exit("\nThis step didn't work. The reason is in the lines above.")
