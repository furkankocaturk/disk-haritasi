@echo off
cd /d "%~dp0"
".venv\Scripts\python.exe" -c "from disk_map.shortcut import create_desktop_shortcut; p=create_desktop_shortcut(); print('OK', p)"
if errorlevel 1 (
  echo Kisayol olusturulamadi.
  pause
) else (
  echo Masaustu kisayolu olusturuldu.
  timeout /t 2 >nul
)
