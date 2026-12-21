@echo off
setlocal
cd /d "%~dp0"
if exist "%USERPROFILE%\anaconda3\condabin\conda.bat" (
  call "%USERPROFILE%\anaconda3\condabin\conda.bat" activate koda
) else (
  call conda.bat activate koda
)
if errorlevel 1 goto :error
if /i not "%CONDA_DEFAULT_ENV%"=="koda" goto :error
set "PYTHONNOUSERSITE=1"
"%CONDA_PREFIX%\python.exe" -s -B -c "import mujoco, numpy, scipy, mujoco.viewer"
if errorlevel 1 goto :error
start "Koda native" "%CONDA_PREFIX%\pythonw.exe" -s -B "%~dp0tools\native_koda.py"
if errorlevel 1 goto :error
exit /b 0
:error
echo Unable to open Koda. Check the koda conda environment and requirements-inspector.txt.
pause
exit /b 1
