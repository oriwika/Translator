#!/bin/bash
# 安装或更新翻译聊天室服务器。用法：
#   sudo bash install.sh            安装；已经装过时是更新，密钥、证书和服务器码都不变
#   sudo bash install.sh password   忘记面板密码时，换一个新的
set -euo pipefail
cd "$(dirname "$0")"

APP=/opt/fanyiqi
CONF=/etc/fanyiqi
STATE=/var/lib/fanyiqi
PORT=8765
PANEL_PORT=8766

new_password() {
  systemctl stop fanyiqi 2>/dev/null || true  # 运行中的服务会把密码改回去
  password=$(python3 "$APP/settings.py" password)
}

[ "$(id -u)" = 0 ] || { echo "请用 sudo bash install.sh 运行"; exit 1; }
command -v systemctl >/dev/null || { echo "这台服务器没有 systemd，暂不支持自动安装"; exit 1; }
for cmd in python3 openssl; do
  command -v $cmd >/dev/null || { echo "缺少 $cmd，请先安装，例如：apt install -y $cmd"; exit 1; }
done
python3 -c 'import sys; sys.exit(sys.version_info < (3, 8))' || { echo "需要 Python 3.8 或更新版本"; exit 1; }

if [ "${1:-}" = password ]; then
  new_password
  systemctl start fanyiqi
  echo "新的面板密码：$password"
  exit
fi

id fanyiqi >/dev/null 2>&1 || useradd --system --no-create-home --shell /usr/sbin/nologin fanyiqi
install -d "$APP"
install -d -m 750 -g fanyiqi "$CONF"
install -d -m 700 -o fanyiqi -g fanyiqi "$STATE"
install -m 644 server.py translate.py settings.py panel.py panel.html "$APP/"

if [ ! -f "$CONF/cert.pem" ]; then
  openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=fanyiqi \
    -keyout "$CONF/key.pem" -out "$CONF/cert.pem" 2>/dev/null
fi
chgrp fanyiqi "$CONF"/*.pem
chmod 640 "$CONF"/*.pem

if [ ! -f "$CONF/env" ]; then
  echo "想用 DeepSeek 或其他模型的话，这里直接按回车，装好后在管理面板里填。"
  read -rsp "粘贴微软翻译的密钥（不会显示出来）: " key; echo
  region=
  [ -z "$key" ] || read -rp "微软翻译的区域（如 japaneast）: " region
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
TRANSLATE_SERVICE=azure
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
password=
python3 "$APP/settings.py" has-password || new_password
systemctl enable fanyiqi >/dev/null 2>&1
systemctl restart fanyiqi

if command -v ufw >/dev/null && ufw status | grep -q "Status: active"; then
  ufw allow $PORT/tcp >/dev/null
  ufw allow $PANEL_PORT/tcp >/dev/null
fi

sleep 2
systemctl is-active --quiet fanyiqi || { echo "启动失败，日志如下："; journalctl -u fanyiqi -n 20 --no-pager; exit 1; }

echo
echo "安装好了。把下面这行“服务器码”填进客户端，也发给你朋友（不要公开）："
echo
python3 "$APP/settings.py" code
echo
echo "管理面板：https://$(sed -n 's/^ROOM_HOST=//p' "$CONF/env"):$PANEL_PORT"
if [ -n "$password" ]; then
  echo "面板密码：$password"
  echo "密码只显示这一次，请记下来。忘了可以运行 sudo bash install.sh password 换一个。"
fi
echo
echo "第一次打开面板时，浏览器会提示证书不受信任，因为证书是这台服务器自己生成的。"
echo "可以在浏览器的证书详情里核对 SHA-256 指纹，和下面一样就可以继续访问："
openssl x509 -in "$CONF/cert.pem" -noout -fingerprint -sha256 | cut -d= -f2
echo
echo "请在云服务商的控制台（安全组/防火墙）放行 TCP 端口 $PORT（聊天）和 $PANEL_PORT（面板）。"
