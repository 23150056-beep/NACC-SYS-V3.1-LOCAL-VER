@echo off
REM ---------------------------------------------------------------------------
REM  NACC SYS V3 - make one encrypted backup of the local copy.
REM
REM  Run daily by the Windows scheduled task that setup-local.bat registers
REM  ("NACC SYS backup"). Needs BACKUP_PASSPHRASE in backend\.env; see
REM  docs/LOCAL-SETUP.md "Backups". The result is appended to backups-log.txt.
REM ---------------------------------------------------------------------------
setlocal
cd /d "%~dp0backend"

if not exist .venv\Scripts\python.exe (
    echo  The Python environment is missing. Run setup-local.bat first.>> "%~dp0backups-log.txt"
    exit /b 1
)

echo %date% %time% >> "%~dp0backups-log.txt"
.venv\Scripts\python.exe manage.py backup_local --trigger schedule >> "%~dp0backups-log.txt" 2>&1
set RESULT=%errorlevel%
exit /b %RESULT%
