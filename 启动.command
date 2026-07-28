#!/bin/bash
# ============================================================
#  视频黑边检测工具 - Mac 启动脚本（全自动自检）
#
#  双击本文件即可运行。首次若被拦截，右键→打开。
#  本脚本会自动检查并安装缺失的：
#    - Python 3（通过 Homebrew）
#    - ffmpeg（通过 Homebrew，可选但推荐）
#    - opencv-python / numpy（通过 pip）
# ============================================================

cd "$(dirname "$0")"

echo "============================================"
echo "   视频黑边检测工具"
echo "============================================"
echo
echo "  正在检查运行环境，请稍候..."
echo

# ═══════════════════════════════════════════
# 0. 检查 Homebrew（包管理器，装 Python / ffmpeg 需要）
# ═══════════════════════════════════════════
if ! command -v brew &>/dev/null; then
    echo "──────────────────────────────────────────"
    echo "  ⚠️  未找到 Homebrew（macOS 包管理器）"
    echo "──────────────────────────────────────────"
    echo
    echo "  需要先安装 Homebrew 才能自动配置环境。"
    echo "  请在终端里粘贴执行下面这一条命令（约 2 分钟）："
    echo
    echo "    /bin/bash -c \"\$(curl -fsSL https://raw.githubusercontent.com/Homebrew/install/HEAD/install.sh)\""
    echo
    echo "  安装完成后，重新双击本文件即可。"
    echo
    read -p "按回车键退出..." _
    exit 1
fi
echo "✅ Homebrew: 已就绪"

# ═══════════════════════════════════════════
# 1. 检查并安装 Python 3
# ═══════════════════════════════════════════
echo
if command -v python3 &>/dev/null; then
    echo "✅ Python: $(python3 --version)"
else
    echo "──────────────────────────────────────────"
    echo "  ⚠️  未找到 Python 3，正在自动安装..."
    echo "  （首次安装约 2-5 分钟，请耐心等待）"
    echo "──────────────────────────────────────────"
    brew install python
    if [ $? -ne 0 ]; then
        echo
        echo "  ✗ Python 安装失败，请手动安装："
        echo "    终端执行: brew install python"
        echo "    或访问: https://www.python.org/downloads/"
        read -p "按回车键退出..." _
        exit 1
    fi
    echo "✅ Python: $(python3 --version)"
fi

# ═══════════════════════════════════════════
# 2. 安装 Python 依赖（opencv / numpy）
# ═══════════════════════════════════════════
echo
echo "[检查] opencv + numpy..."
python3 -c "import cv2; import numpy" 2>/dev/null
if [ $? -ne 0 ]; then
    echo "  未安装，正在自动安装（首次约 1-2 分钟）..."
    if python3 -m pip install --quiet opencv-python numpy 2>/tmp/pip_err.log; then
        :
    elif grep -q "externally-managed-environment" /tmp/pip_err.log && \
         python3 -m pip install --quiet --break-system-packages opencv-python numpy; then
        echo "  （检测到系统 Python 环境限制，已使用 --break-system-packages 重试成功）"
    else
        cat /tmp/pip_err.log
        echo "  ✗ 安装失败，请手动执行: python3 -m pip install opencv-python numpy"
        read -p "按回车键退出..." _
        exit 1
    fi
fi
echo "✅ opencv + numpy: 已就绪"

# ═══════════════════════════════════════════
# 3. 检查并安装 ffmpeg（可选，提升检测精度）
# ═══════════════════════════════════════════
echo
FFMPEG_OK=0

# 先检查项目自带版本
if [ -d "ffmpeg" ] && [ -f "ffmpeg/ffmpeg" ]; then
    FFMPEG_OK=1
    echo "✅ ffmpeg: 已内置（项目自带）"

# 再检查系统版本
elif command -v ffmpeg &>/dev/null; then
    FFMPEG_OK=1
    echo "✅ ffmpeg: 系统已安装"

# 都没有 → 自动安装
else
    echo "──────────────────────────────────────────"
    echo "  ⚠️  未找到 ffmpeg，正在自动安装..."
    echo "  （提升检测精度用，不装也能用，1-2 分钟）"
    echo "──────────────────────────────────────────"
    brew install ffmpeg
    if [ $? -eq 0 ]; then
        FFMPEG_OK=1
        echo "✅ ffmpeg: 安装完成"
    else
        echo "  ⚠️  ffmpeg 安装失败（不影响基本功能，检测精度稍降）"
    fi
fi

# ═══════════════════════════════════════════
# 4. 启动程序
# ═══════════════════════════════════════════
echo
echo "============================================"
echo "  启动视频黑边检测工具..."
echo "  提示: 关闭本终端窗口即可退出程序"
echo "============================================"
echo

python3 check_black_bars_gui.py
