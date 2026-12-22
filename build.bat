@echo off
setlocal
cd /d "%~dp0"
set PY=D:\PROGRAMACOES\ICOMPANY\API_ICOMPANY_LEITURA\.venv\Scripts\python.exe

%PY% -m PyInstaller --noconfirm --clean --onefile --windowed ^
  --name GeradorNFe_Sebrae ^
  --icon "assets\app_icon.ico" ^
  --distpath dist --workpath build --specpath . ^
  --collect-all customtkinter ^
  --collect-data certifi ^
  --hidden-import certifi ^
  --add-data "assets;assets" ^
  --add-data "..\modelo_ficticio\certificados;certificados" ^
  GeradorNFe_Sebrae.py

if errorlevel 1 goto erro

if not exist dist\config.ini copy /Y config_modelo.ini dist\config.ini
copy /Y LEIA-ME.txt dist\LEIA-ME.txt
echo.
echo BUILD OK: dist\GeradorNFe_Sebrae.exe
if "%~1" neq "nopause" pause
exit /b 0

:erro
echo.
echo ERRO no build (PyInstaller). Veja as mensagens acima.
if "%~1" neq "nopause" pause
exit /b 1
