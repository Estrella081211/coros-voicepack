@echo off
chcp 65001 >nul
setlocal
cd /d "%~dp0"

set BASE=https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits/resolve/master
set OUT=model

if not exist "%OUT%" mkdir "%OUT%"

echo ============================================
echo   下载大肥鱼语音模型
echo ============================================
echo.

echo [1/4] GPT 权重 da_fei_yu-e12.ckpt (148 MB)
curl.exe -L --fail --progress-bar -o "%OUT%\da_fei_yu-e12.ckpt" "%BASE%/weights/da_fei_yu-e12.ckpt"
if errorlevel 1 goto fail

echo.
echo [2/4] SoVITS 权重 da_fei_yu_e15_s300.pth (81 MB)
curl.exe -L --fail --progress-bar -o "%OUT%\da_fei_yu_e15_s300.pth" "%BASE%/weights/da_fei_yu_e15_s300.pth"
if errorlevel 1 goto fail

echo.
echo [3/4] 参考音频 dafeiyu_ref.wav
curl.exe -L --fail --progress-bar -o "%OUT%\dafeiyu_ref.wav" "%BASE%/ref/dafeiyu_ref.wav"
if errorlevel 1 goto fail

echo.
echo [4/4] 参考文本 prompt.txt
curl.exe -L --fail --progress-bar -o "%OUT%\prompt.txt" "%BASE%/ref/prompt.txt"
if errorlevel 1 goto fail

echo.
echo ============================================
echo   完成，文件已放到 model\ 目录
echo ============================================
dir /b "%OUT%"
echo.
echo 下一步：把整个文件夹交给 AI，让它读 README.md 和 SKILL.md
echo 提示词示例：
echo   我下载了 coros-voicepack 文件夹，路径在 ^<这里填路径^>。
echo   请先读 README.md 和 SKILL.md，检查环境缺什么就装，
echo   然后帮我把手表语音包换成大肥鱼音色。
echo.
pause
exit /b 0

:fail
echo.
echo [失败] 下载中断。常见原因：
echo   1. 网络不稳定 —— 重新运行本脚本会自动覆盖
echo   2. ModelScope 需要登录 —— 用浏览器打开数据集页面手动下载
echo       https://www.modelscope.cn/datasets/sirmn6/da-fei-yu-gpt-sovits
echo.
pause
exit /b 1
