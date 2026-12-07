from __future__ import annotations

import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
RUN_BAT = PROJECT_ROOT / "run.bat"
PYTHON_EXE = PROJECT_ROOT / ".venv" / "Scripts" / "python.exe"
MAIN_PY = PROJECT_ROOT / "main.py"


def desktop_dir() -> Path:
    return Path.home() / "Desktop"


def shortcut_path() -> Path:
    return desktop_dir() / "Disk Haritası.lnk"


def create_desktop_shortcut() -> Path:
    """Masaüstüne Disk Haritası.lnk oluşturur."""
    desktop = desktop_dir()
    desktop.mkdir(parents=True, exist_ok=True)
    link = shortcut_path()

    if PYTHON_EXE.exists() and MAIN_PY.exists():
        target = str(PYTHON_EXE)
        args = f'"{MAIN_PY}"'
        workdir = str(PROJECT_ROOT)
    elif RUN_BAT.exists():
        target = str(RUN_BAT)
        args = ""
        workdir = str(PROJECT_ROOT)
    else:
        target = sys.executable
        args = f'"{MAIN_PY}"'
        workdir = str(PROJECT_ROOT)

    # Windows disk ikonu
    icon = r"%SystemRoot%\System32\imageres.dll,30"

    ps = f"""
$ErrorActionPreference = 'Stop'
$w = New-Object -ComObject WScript.Shell
$s = $w.CreateShortcut('{str(link).replace("'", "''")}')
$s.TargetPath = '{target.replace("'", "''")}'
$s.Arguments = '{args.replace("'", "''")}'
$s.WorkingDirectory = '{workdir.replace("'", "''")}'
$s.WindowStyle = 1
$s.Description = 'Disk Haritası — klasör boyutlarını görsel harita olarak gösterir'
$s.IconLocation = '{icon}'
$s.Save()
"""
    subprocess.run(
        ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps],
        check=True,
        capture_output=True,
        text=True,
    )
    return link
