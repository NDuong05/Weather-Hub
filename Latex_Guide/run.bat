@echo off
setlocal EnableDelayedExpansion

REM Chuyen working directory ve thu muc chua file run.bat (Latex_Guide)
cd /d "%~dp0"

echo ============================================================================
echo   BIEN DICH TAI LIEU HUONG DAN USER VA DEVELOPER WEATHER HUB (XeLaTeX)
echo ============================================================================
echo Thu muc lam viec: %CD%
echo.

where xelatex >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay xelatex trong PATH. Vui long cai dat MiKTeX hoac TeX Live.
    exit /b 1
)

if not exist "logs" mkdir "logs"

echo [1/2] Chay XeLaTeX lan 1...
xelatex -interaction=nonstopmode -file-line-error main.tex
if errorlevel 1 (
    echo [LOI] XeLaTeX lan 1 that bai. Xem chi tiet trong main.log.
    exit /b 1
)

echo [2/2] Chay XeLaTeX lan 2 (hoan thien muc luc va cross-reference)...
xelatex -interaction=nonstopmode -file-line-error main.tex
if errorlevel 1 (
    echo [LOI] XeLaTeX lan 2 that bai. Xem chi tiet trong main.log.
    exit /b 1
)

if not exist "main.pdf" (
    echo [LOI] Khong tim thay main.pdf sau khi bien dich.
    exit /b 1
)

if exist "main.log" move /y "main.log" "logs\main.log" >nul
for %%E in (aux lof lot out toc synctex.gz fls fdb_latexmk) do (
    if exist "main.%%E" del /q "main.%%E"
)

echo.
echo [THANH CONG] Da tao file: %CD%\main.pdf
echo Log bien dich duoc luu tai: %CD%\logs\main.log
exit /b 0
