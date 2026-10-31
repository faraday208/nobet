@echo off
REM Nobet panosunu yerel sunucuyla acar: http://127.0.0.1:8787
REM Sunucu yerel + eklenen uzak makineleri 10 saniyede bir tarar; sayfa da o
REM aralikla yenilenir. "PC ekle" butonu yalnizca bu modda calisir.
REM Sunucu acilinca tarayiciyi kendisi acar, boylece bos sayfa gorunmez.

pushd "%~dp0.."
python -m src serve --open
popd
