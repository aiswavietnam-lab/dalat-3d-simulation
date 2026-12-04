@echo off
chcp 65001 >nul
setlocal enabledelayedexpansion
cd /d "%~dp0"

echo ============================================================
echo   DALAT 3D SIMULATION v2.0 - DONG BO & DAY LEN GITHUB PAGES
echo ============================================================
echo.

git fetch origin main
if errorlevel 1 (
    echo [CANH BAO] Khong ket noi duoc origin/main. Kiem tra mang hoac xac thuc Git.
    pause
    exit /b 1
)

for /f %%i in ('git rev-list --count origin/main..HEAD 2^>nul') do set AHEAD_CNT=%%i
if not defined AHEAD_CNT set AHEAD_CNT=0
echo [1/3] So commit cuc bo cho day len GitHub: !AHEAD_CNT!
git log --oneline -n 5

echo.
echo [2/3] Dang dong bo rebase tu origin/main ...
git pull --rebase --autostash origin main
if errorlevel 1 (
    echo [LOI] Xung dot khi rebase. Vui long xu ly thu cong truoc khi push.
    pause
    exit /b 1
)

echo.
echo [3/3] Dang day len origin/main (neu hoi dang nhap, hoan tat qua GitHub browser/GCM) ...
git push origin main
if errorlevel 1 (
    echo.
    echo [LOI] Chua day duoc len GitHub. Kiem tra quyen truy cap hoac dang nhap lai GitHub.
    pause
    exit /b 1
)

echo.
echo ============================================================
echo   HOAN TAT! Trang web live se cap nhat tai:
echo   https://aiswavietnam-lab.github.io/dalat-3d-simulation/
echo ============================================================
pause
endlocal
