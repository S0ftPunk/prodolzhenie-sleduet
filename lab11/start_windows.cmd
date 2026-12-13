@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
for %%V in (313 312) do (
    if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
        "%LocalAppData%\Programs\Python\Python%%V\python.exe" -B -m lab11.server --open
        goto done
    )
)
python -B -m lab11.server --open
:done
if errorlevel 1 pause
endlocal
