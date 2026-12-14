@echo off
setlocal
cd /d "%~dp0.." || exit /b 1
set "PYTHONUTF8=1"
for %%V in (313 312) do (
    if exist "%LocalAppData%\Programs\Python\Python%%V\python.exe" (
        "%LocalAppData%\Programs\Python\Python%%V\python.exe" -B -m lab15.session
        goto done
    )
)
python -B -m lab15.session
:done
if errorlevel 1 pause
endlocal
