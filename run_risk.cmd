@echo off
pushd "%~dp0"
python -B modules\risk\main.py
set "result=%errorlevel%"
if "%result%"=="0" echo Results: modules\risk\outputs
popd
if /I not "%~1"=="--no-pause" pause
exit /b %result%
