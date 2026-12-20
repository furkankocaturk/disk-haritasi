@echo off
cd /d "%~dp0"
if errorlevel 1 exit /b 1
setlocal
set "app_python=.venv\Scripts\python.exe"
if not exist "%app_python%" goto setup
"%app_python%" -c "import customtkinter" >nul 2>&1
if errorlevel 1 goto setup

"%app_python%" main.py
if not errorlevel 1 exit /b 0
echo Disk Haritasi baslatilamadi. Yukaridaki hata ayrintilarini kontrol edin.
pause
exit /b 1

:setup
echo Disk Haritasi icin yerel Python ortami eksik veya bozuk.
echo Bu klasorde Komut Istemi'ni acip asagidaki komutlari calistirin:
echo   py -3 -m venv .venv
echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
pause
exit /b 1
