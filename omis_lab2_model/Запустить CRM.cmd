@echo off
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -m crm
) else if exist "..\omis_lab2\.venv\Scripts\python.exe" (
  "..\omis_lab2\.venv\Scripts\python.exe" -m crm
) else (
  py -m crm
)
if errorlevel 1 pause
