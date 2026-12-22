@echo off
REM Her zaman ustte duran kucuk Nobet penceresini konsolsuz acar.
REM Sunucu gerekmez; pencere oturumlari kendisi tarar.

pushd "%~dp0.."
start "" pythonw -m src overlay
popd
