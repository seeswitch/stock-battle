@echo off
cd /d %~dp0
python -m pip install -q -r requirements.txt
REM Usage: verify_logger.bat [interval_seconds] [extra codes...]
python verify_logger.py %*
pause
