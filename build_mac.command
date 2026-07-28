#!/bin/bash
# ============================================================
#  Mac 一键打包脚本（含 ffmpeg 内置）
#
#  适用：在有 Mac 的机器上运行一次，生成自包含 .app
#  生成的 视频黑边检测工具.app 已内置：
#      Python 解释器 + opencv + numpy + ffmpeg（含动态库）
#  分发给其他 Mac 用户后，对方双击即用，无需安装任何东西
#
#  运行方式（终端，进入本文件夹后）：
#      chmod +x build_mac.command
#      ./build_mac.command
#  或直接双击本文件（首次若被拦截，右键→打开）
# ============================================================

echo "============================================"
echo "   视频黑边检测工具 - Mac 打包（含 ffmpeg）"
echo "============================================"
echo

# ── 1. 检查 Python ──
echo "[1/5] 检查 Python..."
if ! command -v python3 &>/dev/null; then
    echo "✗ 未找到 python3，请先安装: brew install python"
    echo "  或访问 https://www.python.org/downloads/"
    exit 1
fi
python3 --version

# ── 2. 检查 Homebrew ──
echo
echo "[2/5] 检查 Homebrew..."
if ! command -v brew &>/dev/null; then
    echo "✗ 未找到 Homebrew，请先安装: https://brew.sh"
    exit 1
fi

# ── 3. 安装构建依赖 ──
echo
echo "[3/5] 安装构建依赖 (pyinstaller / opencv / numpy / ffmpeg / dylibbundler)..."
pip3 install --upgrade pip 2>/tmp/pip_err.log || pip3 install --upgrade pip --break-system-packages
if pip3 install pyinstaller opencv-python numpy 2>/tmp/pip_err.log; then
    :
elif grep -q "externally-managed-environment" /tmp/pip_err.log; then
    echo "  检测到系统 Python 环境限制，使用 --break-system-packages 重试..."
    pip3 install --break-system-packages pyinstaller opencv-python numpy
else
    cat /tmp/pip_err.log
    exit 1
fi
brew install ffmpeg dylibbundler

FFMPEG_BIN="$(which ffmpeg)"
if [ -z "$FFMPEG_BIN" ]; then
    echo "✗ 未能定位 ffmpeg，打包中止"
    exit 1
fi
echo "  ffmpeg 路径: $FFMPEG_BIN"

# ── 4. 收集 ffmpeg 及其动态库 ──
echo
echo "[4/5] 收集 ffmpeg 动态库（使其可随 .app 独立运行）..."
rm -rf _ffmpeg_bundle
mkdir -p _ffmpeg_bundle
dylibbundler -od -b -x "$FFMPEG_BIN" -d _ffmpeg_bundle -p @loader_path/

# 拼装 --add-binary 参数：把 ffmpeg 二进制和所有 .dylib 一起打进 .app
ADD_BIN="--add-binary $_ffmpeg_bundle/ffmpeg:ffmpeg"
shopt -s nullglob
for lib in "$_ffmpeg_bundle"/*.dylib; do
    ADD_BIN="$ADD_BIN --add-binary $lib:ffmpeg"
done
shopt -u nullglob

# ── 5. 打包 ──
echo
echo "[5/5] 开始打包（首次较慢，请耐心等待）..."
pyinstaller --onefile --windowed --noconfirm --clean \
    --name "视频黑边检测工具" \
    $ADD_BIN \
    check_black_bars_gui.py

# 清理临时文件
rm -rf _ffmpeg_bundle build

echo
echo "============================================"
echo "  完成！"
echo "  生成的文件: dist/视频黑边检测工具.app"
echo "  该 .app 已内置 ffmpeg，可直接分发给其他 Mac 用户"
echo "  对方双击即用，无需安装 Python / ffmpeg"
echo "============================================"
