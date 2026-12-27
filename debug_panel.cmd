@echo off
pushd "%~dp0"
python -B -m modules.risk.dashboard
if errorlevel 1 pause
popd
