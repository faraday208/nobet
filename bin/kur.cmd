@echo off
REM Nobet'i bu kullaniciya kurar: Baslat menusu, Windows acilisi, Yuklu uygulamalar.
REM Yeniden calistirmak kurulu surumu gunceller.

pushd "%~dp0.."
python -m src setup
popd
pause
