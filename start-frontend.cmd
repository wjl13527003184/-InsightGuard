@echo off
chcp 65001 >nul
setlocal

cd /d "%~dp0frontend"

if not exist "node_modules" (
  echo [1/2] 首次运行，安装前端依赖...
  call npm install
) else (
  echo [1/2] 依赖已存在，跳过安装
)

echo [2/2] 启动前端开发服务器 http://127.0.0.1:5173
call npm run dev

endlocal
