@echo off
chcp 65001 >nul
title AptaDock - Instalacion

echo.
echo  ╔══════════════════════════════════════╗
echo  ║   AptaDock - Instalacion inicial     ║
echo  ║   Docking Tripartito de ARN          ║
echo  ╚══════════════════════════════════════╝
echo.

:: Aceptar terminos de uso de conda automaticamente
call conda config --set auto_accept_tos yes >nul 2>&1
call conda tos accept >nul 2>&1

:: Verificar que conda este instalado
where conda >nul 2>&1
if %errorlevel% neq 0 (
    echo  [ERROR] Conda no encontrado.
    echo.
    echo  Instala Miniconda desde:
    echo  https://docs.conda.io/en/latest/miniconda.html
    echo.
    pause
    exit /b 1
)

echo  [1/5] Creando entorno conda "aptadock" con Python 3.11...
call conda create -n aptadock python=3.11 -y
if %errorlevel% neq 0 (
    echo  [INFO] El entorno ya existe, continuando...
)

echo.
echo  [2/5] Instalando ViennaRNA...
call conda run -n aptadock conda install -c bioconda viennarna -y

echo.
echo  [3/5] Instalando PyTorch (CPU)...
call conda run -n aptadock pip install torch --index-url https://download.pytorch.org/whl/cpu

echo.
echo  [4/5] Instalando demas dependencias...
call conda run -n aptadock pip install pandas selenium webdriver-manager biopython tqdm beautifulsoup4 Pillow scipy

echo.
echo  [5/5] Instalacion completa. Iniciando AptaDock...
echo.
call conda run -n aptadock python "%~dp0main.py"

pause
