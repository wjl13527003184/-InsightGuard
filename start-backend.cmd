@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0backend"

echo [1/2] 检查依赖...
python -c "import fastapi, sqlalchemy, pymysql, jieba, openpyxl, reportlab, PIL" 2>nul
if errorlevel 1 (
  echo     缺少依赖，正在安装 requirements.txt ...
  python -m pip install -r requirements.txt
)

echo [2/2] 启动后端服务 http://127.0.0.1:8000 （接口文档 /docs）
python -m uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload

endlocal
