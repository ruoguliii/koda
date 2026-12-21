@echo off
setlocal
cd /d "%~dp0"
if exist "%USERPROFILE%\anaconda3\condabin\conda.bat" (
  call "%USERPROFILE%\anaconda3\condabin\conda.bat" activate koda
) else (
  call conda.bat activate koda
)
if errorlevel 1 goto :failed
if /i not "%CONDA_DEFAULT_ENV%"=="koda" goto :failed
"%CONDA_PREFIX%\python.exe" -s -B "%~dp0play.py" %*
if not errorlevel 1 exit /b 0
:failed
echo Cannot launch KODA PPO tracking. Check the koda environment and README.md.
if "%~1"=="" pause
exit /b 1
