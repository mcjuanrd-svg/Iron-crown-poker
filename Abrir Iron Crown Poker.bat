@echo off
rem Doble clic: arranca la sala Iron Crown Poker y la abre en el navegador. Cierra esta ventana para apagarla.
title Iron Crown Poker
cd /d "%~dp0"
start "" cmd /c "timeout /t 3 >nul & start http://127.0.0.1:8080/sala/"
.venv\Scripts\python -m poker_ai.online
pause
