#!/bin/bash
# 打包发布文件，结果在 dist/。在 Linux 上运行，需要 curl、tar 和 Python 3（带 pip）。
# 用法：bash packaging/build.sh
set -euo pipefail
cd "$(dirname "$0")/.."

PYTHON_URL=https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz
WORK=$(mktemp -d)
trap 'rm -rf "$WORK"' EXIT
APP="$WORK/Translator"
mkdir -p "$APP/app" dist

# 客户端：Windows 版 Python + 依赖 + 程序
curl -fL --retry 3 -o "$WORK/python.tar.gz" "$PYTHON_URL"
tar xzf "$WORK/python.tar.gz" -C "$APP"
rm -rf "$APP"/python/{include,Lib/ensurepip,Lib/idlelib} "$APP"/python/Lib/site-packages/pip*
python3 -m pip install --no-compile --no-deps --only-binary=:all: --platform win_amd64 --python-version 3.12 \
  --target "$WORK/packages" -r client/requirements.txt
rm -rf "$WORK"/packages/{bin,Scripts}
# 只留 64 位 Windows 的录音库，也不带 ASIO 版（ASIO SDK 另有许可条件）
find "$WORK/packages/_sounddevice_data" -name 'libportaudio*' ! -name libportaudio64bit.dll -delete
cp -r "$WORK"/packages/. "$APP/python/Lib/site-packages/"
cp client/*.py client/icon.ico client/silero_vad.onnx "$APP/app/"
cp packaging/start.bat packaging/README.txt LICENSE THIRD_PARTY_NOTICES.md "$APP/"
find "$APP" -name __pycache__ -prune -exec rm -rf {} +
python3 - "$WORK" <<'EOF'
import shutil, sys
shutil.make_archive("dist/translator-client-windows-x64", "zip", sys.argv[1], "Translator")
EOF

# 服务端
mkdir "$WORK/translator-server"
cp server/* LICENSE "$WORK/translator-server/"
tar czf dist/translator-server.tar.gz --owner=0 --group=0 -C "$WORK" translator-server

(cd dist && sha256sum translator-client-windows-x64.zip translator-server.tar.gz | tee SHA256SUMS.txt)
