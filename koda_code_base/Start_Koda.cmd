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
"%CONDA_PREFIX%\python.exe" -s -B -c "import mujoco, numpy, PySide6.QtOpenGL"
if errorlevel 1 goto :error
set "KODA_VIEW="
if /i "%~1"=="--eyes" set "KODA_VIEW=--eyes"
start "Koda" "%CONDA_PREFIX%\pythonw.exe" -s -B "%~dp0tools\inspect_koda.py" %KODA_VIEW%
if errorlevel 1 goto :error
exit /b 0
:error
echo Unable to open Koda. Check the koda conda environment and requirements-inspector.txt.
pause
exit /b 1
