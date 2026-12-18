@echo off
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Criando ambiente Python...
    py -3.12 -m venv .venv
    if errorlevel 1 goto erro
)
call .venv\Scripts\activate.bat
python -m pip install -r requirements.txt
if errorlevel 1 goto erro
echo Acesse http://127.0.0.1:8000 no navegador.
python -m uvicorn app:app --host 127.0.0.1 --port 8000
goto fim
:erro
echo Erro ao iniciar. Verifique a instalacao do Python 3.12 e a conexao.
:fim
pause
