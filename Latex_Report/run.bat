@echo off
setlocal EnableDelayedExpansion

REM Chuyen working directory ve thu muc chua file run.bat (Latex_Report)
cd /d "%~dp0"

echo ============================================================================
echo   BIEN DICH BAO CAO CHUYEN DE SEMINAR WEATHER HUB (XeLaTeX + BibTeX)
echo ============================================================================
echo Thu muc lam viec: %CD%
echo.

where xelatex >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay xelatex trong PATH. Vui long cai dat MiKTeX hoac TeX Live.
    exit /b 1
)

where bibtex >nul 2>&1
if errorlevel 1 (
    echo [LOI] Khong tim thay bibtex trong PATH.
    exit /b 1
)

if not exist "logs" mkdir "logs"

echo [1/4] Chay XeLaTeX lan 1...
xelatex -interaction=nonstopmode -file-line-error main.tex
if errorlevel 1 (
    echo [LOI] XeLaTeX lan 1 that bai. Xem chi tiet trong main.log.
    exit /b 1
)

echo [2/4] Chay BibTeX cap nhat tai lieu tham khao IEEE...
bibtex main
if errorlevel 1 (
    echo [CANH BAO] BibTeX tra ve ma loi. Kiem tra main.blg.
)

echo [3/4] Chay XeLaTeX lan 2...
xelatex -interaction=nonstopmode -file-line-error main.tex
if errorlevel 1 (
    echo [LOI] XeLaTeX lan 2 that bai. Xem chi tiet trong main.log.
    exit /b 1
)

echo [4/4] Chay XeLaTeX lan 3 (hoan thien muc luc va cross-reference)...
xelatex -interaction=nonstopmode -file-line-error main.tex
if errorlevel 1 (
    echo [LOI] XeLaTeX lan 3 that bai. Xem chi tiet trong main.log.
    exit /b 1
)

if not exist "main.pdf" (
    echo [LOI] Khong tim thay main.pdf sau khi bien dich.
    exit /b 1
)

REM Luu log vao thu muc logs/ de ho tro debug va don dep cac file trung gian LaTeX
if exist "main.log" move /y "main.log" "logs\main.log" >nul
if exist "main.blg" move /y "main.blg" "logs\main.blg" >nul
for %%E in (aux bbl lof lot out toc synctex.gz fls fdb_latexmk) do (
    if exist "main.%%E" del /q "main.%%E"
)

echo.
echo [THANH CONG] Da tao file: %CD%\main.pdf
echo Log bien dich duoc luu tai: %CD%\logs\main.log
exit /b 0
