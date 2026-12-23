#!/bin/bash
# 安装或更新 Translator 服务端。用法：sudo bash install.sh
set -euo pipefail
cd "$(dirname "$0")"

APP=/opt/fanyiqi
CONF=/etc/fanyiqi
PORT=8765

[ "$(id -u)" = 0 ] || { echo "请用 sudo bash install.sh 运行"; exit 1; }
command -v systemctl >/dev/null || { echo "这台服务器没有 systemd，暂不支持自动安装"; exit 1; }
for cmd in python3 openssl; do
  command -v $cmd >/dev/null || { echo "缺少 $cmd，请先安装，例如：apt install -y $cmd"; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "需要 Python 3.8 或更新版本"; exit 1; }

id fanyiqi >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin fanyiqi
install -d "$APP"
install -d -m 750 -g fanyiqi "$CONF"
install -m 644 server.py translate.py "$APP/"

if [ ! -f "$CONF/cert.pem" ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=fanyiqi \
    -keyout "$CONF/key.pem" -out "$CONF/cert.pem" 2>/dev/null
fi
chgrp fanyiqi "$CONF"/*.pem
chmod 640 "$CONF"/*.pem

if [ ! -f "$CONF/env" ]; then
  echo "翻译服务：1) 微软翻译  2) DeepSeek"
  read -rp "选择 [1]: " choice
  service=azure region=
  [ "$choice" = 2 ] && service=deepseek
  read -rsp "粘贴翻译密钥（不会显示出来）: " key; echo
  [ -n "$key" ] || { echo "没有填密钥，已停止"; exit 1; }
  [ $service = azure ] && read -rp "微软翻译的区域（如 japaneast）: " region
  guess=$(ip -4 route get 1.1.1.1 2>/dev/null | sed -n 's/.* src \([0-9.]*\).*/\1/p' || true)
  read -rp "这台服务器的公网 IP 或域名 [${guess}]: " host
  host=${host:-$guess}
  [ -n "$host" ] || { echo "没有填公网 IP，已停止"; exit 1; }
  (umask 077; cat > "$CONF/env" <<EOF
ROOM_HOST=$host
ROOM_PORT=$PORT
ROOM_TOKEN=$(openssl rand -hex 16)
ROOM_CERT=$CONF/cert.pem
ROOM_CERT_KEY=$CONF/key.pem
TRANSLATE_SERVICE=$service
TRANSLATE_KEY=$key
TRANSLATE_REGION=$region
EOF
  )
fi

cat > /etc/systemd/system/fanyiqi.service <<EOF
[Unit]
Description=Translator chat room
After=network-online.target
Wants=network-online.target

[Service]
User=fanyiqi
EnvironmentFile=$CONF/env
StateDirectory=fanyiqi
StateDirectoryMode=0700
ExecStart=$(command -v python3) $APP/server.py
Restart=always
RestartSec=3
NoNewPrivileges=true
ProtectSystem=strict
ProtectHome=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable fanyiqi >/dev/null 2>&1
systemctl restart fanyiqi

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow $PORT/tcp >/dev/null
fi

sleep 2
systemctl is-active --quiet fanyiqi || { echo "启动失败，日志如下："; journalctl -u fanyiqi -n 20 --no-pager; exit 1; }

echo
echo "安装好了。把下面这行“服务器码”填进客户端，也发给你朋友（不要公开）："
echo
python3 - "$CONF" <<'EOF'
import base64, hashlib, json, ssl, sys
conf = sys.argv[1]
env = dict(line.rstrip("\n").split("=", 1) for line in open(conf + "/env") if "=" in line)
finger = hashlib.sha256(ssl.PEM_cert_to_DER_cert(open(conf + "/cert.pem").read())).hexdigest()
data = json.dumps([env["ROOM_HOST"], int(env["ROOM_PORT"]), finger, env["ROOM_TOKEN"]], separators=(",", ":"))
print("FY1-" + base64.urlsafe_b64encode(data.encode()).decode().rstrip("="))
EOF
echo
echo "如果客户端连不上，请在云服务商的控制台（安全组/防火墙）放行 TCP 端口 $PORT。"
