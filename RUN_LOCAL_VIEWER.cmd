@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"
echo [DALAT 3D v2.0] Dang khoi dong may chu offline tai http://127.0.0.1:8088/ ...
where python >nul 2>nul
if %errorlevel%==0 (
    python -X utf8 "%~dp0scripts\serve_local_viewer.py" %*
    goto :end
)
where py >nul 2>nul
if %errorlevel%==0 (
    py -3 -X utf8 "%~dp0scripts\serve_local_viewer.py" %*
    goto :end
)
echo [LOI] Khong tim thay Python trong PATH. Vui long cai Python 3.10+ de chay offline.
pause
:end
endlocal
