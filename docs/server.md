# 服务端使用文档

[日本語](server.ja.md) · [返回首页](../README.md)

服务端负责三件事：在房间成员之间转发文字、调用翻译服务、保存最近的聊天记录。它只用 Python 标准库，不需要安装额外的包，也不需要域名。

## 需要准备什么

- 一台有公网 IP 的 Linux 服务器，带 systemd，例如 Ubuntu 或 Debian
- Python 3.8 或更新版本，以及 `openssl`
- 能用 `sudo` 的账号
- 放行 **TCP 8765** 端口
- 一个翻译服务的密钥，见下一节

## 1. 获取翻译密钥

### 微软翻译（推荐）

1. 登录 [Azure 门户，创建 Translator 资源](https://portal.azure.com/#create/Microsoft.CognitiveServicesTextTranslation)。
2. 选一个区域，例如 `Japan East`。定价层选 **Free F0**，每月有 200 万字符的免费额度，以 [官方价格页](https://azure.microsoft.com/pricing/details/translator/) 为准。
3. 创建完成后打开资源，在“密钥和终结点”里找到**密钥**和**位置/区域**（例如 `japaneast`）。安装时要填这两项。

### DeepSeek（可选）

安装时也可以选 DeepSeek，在 [DeepSeek 开放平台](https://platform.deepseek.com/) 创建 API key 即可，按用量收费。这个选项还没有用真实密钥测试过。

密钥只保存在你的服务器上，不会发给客户端。

## 2. 安装

从 [Releases](https://github.com/oriwika/Translator/releases/latest) 下载 `translator-server.tar.gz`，在自己电脑上进入它所在的文件夹，运行下面两行。把 `用户名@服务器IP` 换成你自己的：

```bash
scp translator-server.tar.gz 用户名@服务器IP:~
ssh -t 用户名@服务器IP "tar xzf translator-server.tar.gz && sudo bash translator-server/install.sh"
```

按提示依次填写：

| 提示 | 填什么 |
| --- | --- |
| 翻译服务 | 直接回车是微软翻译，输入 `2` 是 DeepSeek |
| 翻译密钥 | 粘贴密钥后回车，屏幕上不会显示 |
| 微软翻译的区域 | 例如 `japaneast` |
| 公网 IP 或域名 | 检查方括号里的值对不对。有些云服务器会显示内网地址，这时要手动填公网 IP |

安装脚本会创建专用的系统用户 `fanyiqi`、生成自签名证书、注册开机自启的服务，最后显示一行以 `FY1-` 开头的**服务器码**。

如果服务器启用了 `ufw`，脚本会自动放行端口。云服务商控制台里的安全组或防火墙需要你自己放行 TCP 8765。

## 3. 分享服务器码

把服务器码填进自己的客户端，并私下发给朋友，两边再填相同的房间号就能聊天。

> **服务器码等于钥匙，不要公开。** 拿到它的人可以进入这台服务器上任何一个知道名字的房间，也会用掉你的翻译额度。

## 日常维护

| 想做什么 | 命令 |
| --- | --- |
| 查看状态 | `systemctl status fanyiqi` |
| 查看日志 | `sudo journalctl -u fanyiqi -n 50` |
| 重启 | `sudo systemctl restart fanyiqi` |
| 再次显示服务器码 | `sudo bash ~/translator-server/install.sh` |

**更新**：下载新的压缩包，重复安装的两行命令。已有的配置、证书和聊天记录都会保留，服务器码不变。

### 修改设置

设置在 `/etc/fanyiqi/env`，用 `sudo nano /etc/fanyiqi/env` 打开：

| 名称 | 含义 |
| --- | --- |
| `ROOM_HOST` | 写进服务器码的公网 IP 或域名 |
| `ROOM_PORT` | 监听端口，默认 `8765` |
| `ROOM_TOKEN` | 进入服务器的口令，包含在服务器码里 |
| `ROOM_CERT`、`ROOM_CERT_KEY` | TLS 证书和私钥的位置 |
| `TRANSLATE_SERVICE` | `azure` 或 `deepseek` |
| `TRANSLATE_KEY` | 翻译密钥 |
| `TRANSLATE_REGION` | 微软翻译的区域 |

改完后再运行一次 `sudo bash ~/translator-server/install.sh`，它会重启服务并显示服务器码。改了地址、端口或口令后，服务器码会变，所有人都要换成新的。换端口时，新端口要自己在防火墙里放行。

### 服务器码泄露了怎么办

生成新口令，然后把新的服务器码发给朋友。旧的会立刻失效：

```bash
sudo sed -i "s/^ROOM_TOKEN=.*/ROOM_TOKEN=$(openssl rand -hex 16)/" /etc/fanyiqi/env
sudo bash ~/translator-server/install.sh
```

### 聊天记录

记录以明文存在 `/var/lib/fanyiqi/messages.db`，每个房间保留最近 200 条，客户端进房间时显示最近 50 条。要清空所有记录：

```bash
sudo systemctl stop fanyiqi
sudo rm /var/lib/fanyiqi/messages.db
sudo systemctl start fanyiqi
```

### 卸载

下面的命令会删除程序、密钥、证书和所有聊天记录：

```bash
sudo systemctl disable --now fanyiqi
sudo rm -rf /etc/systemd/system/fanyiqi.service /opt/fanyiqi /etc/fanyiqi /var/lib/fanyiqi
sudo systemctl daemon-reload
sudo userdel fanyiqi
```

## 限制

- 同时最多 50 个连接
- 每条消息最多 500 个字
- 目前支持中文和日文互译

## 常见问题

**客户端一直显示“连接断开，正在重连”**
先运行 `systemctl status fanyiqi`，确认服务在运行。再检查云服务商的安全组是否放行了 TCP 8765，以及服务器码里的 IP 对不对。IP 填错时，按上面的方法改 `ROOM_HOST`。

**“服务器拒绝了连接”**
客户端用的服务器码是旧的，或者没有复制完整。

**“服务器身份和服务器码不符”**
服务器的证书换过，例如重装过系统。请使用新的服务器码。如果你没有动过服务器，就先不要连接，检查一下网络环境。

**“翻译失败：服务器上的翻译密钥无效”**
检查 `TRANSLATE_KEY` 和 `TRANSLATE_REGION`。使用微软翻译时，区域必须和 Azure 里显示的一致。

**“翻译失败：额度用完或请求太频繁”**
到 Azure 或 DeepSeek 后台查看用量。
