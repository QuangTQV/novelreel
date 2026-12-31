@echo off
rem Bam dup de mo NovelReel. Lan dau se tu cai dat.
cd /d "%~dp0"
if not exist .venv\Scripts\pythonw.exe powershell -NoProfile -ExecutionPolicy Bypass -File setup.ps1
if not exist .venv\Scripts\pythonw.exe pause & exit /b 1
start "" .venv\Scripts\pythonw.exe -m novelreel web --open
