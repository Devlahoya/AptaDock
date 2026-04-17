@echo off
chcp 65001 >nul
title AptaDock

:: Verificar que conda este instalado
where conda >nul 2>&1
if %errorlevel% neq 0 (
    echo [ERROR] Conda no encontrado. Ejecuta primero instalar.bat
    pause
    exit /b 1
)

call conda run -n aptadock python "%~dp0main.py"
