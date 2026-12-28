@echo off
chcp 65001 >nul
title FIFA 14 Studio
cd /d "%~dp0"

echo ========================================
echo       Iniciando FIFA 14 Studio...
echo ========================================
echo.

echo [1/3] Garantindo dependencias do servidor...
py -m pip install -q -r backend\requirements.txt

echo [2/3] Abrindo servidor local (porta 8000)...
start "FIFA 14 Studio - Servidor" cmd /k "cd /d ""%~dp0"" && py -m uvicorn backend.app.main:app --port 8000"

echo [3/3] Abrindo interface visual (porta 3000)...
start "FIFA 14 Studio - Interface" cmd /k "cd /d ""%~dp0"" && npm run dev"

timeout /t 4 /nobreak >nul
start "" http://localhost:3000/

echo.
echo Pronto! Seu navegador vai abrir em http://localhost:3000/
echo Para fechar o programa depois, feche as duas janelas abertas.
pause
