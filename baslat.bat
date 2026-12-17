@echo off
chcp 65001 >nul
cd /d "%~dp0"
echo Site Yönetim Sistemi başlatılıyor...
start "" "http://127.0.0.1:5000"
"C:\Users\LENOVO\AppData\Local\Programs\Python\Python314\python.exe" run.py
pause

