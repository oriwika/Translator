# 服务端使用文档

[日本語](server.ja.md) · [返回首页](../README.md)

服务端负责三件事：在房间成员之间转发文字、调用翻译服务、保存最近的聊天记录。它附带一个网页管理面板，用来更换翻译服务、查看用量和管理服务器码。它只用 Python 标准库，不需要安装额外的包，也不需要域名。

## 需要准备什么

- 一台有公网 IP 的 Linux 服务器，带 systemd，例如 Ubuntu 或 Debian
- Python 3.8 或更新版本，以及 `openssl`
- 能用 `sudo` 的账号
- 放行 **TCP 8765**（聊天）和 **TCP 8766**（管理面板）端口
- 微软翻译的密钥，或者一个大模型接口的密钥，见下一节

## 1. 获取翻译密钥

两种服务选一种就能用。也可以两种都填，平时用大模型，出错时自动改用微软翻译。

### 微软翻译

1. 登录 [Azure 门户，创建 Translator 资源](https://portal.azure.com/#create/Microsoft.CognitiveServicesTextTranslation)。
2. 选一个区域，例如 `Japan East`。定价层选 **Free F0**，每月有 200 万字符的免费额度，以 [官方价格页](https://azure.microsoft.com/pricing/details/translator/) 为准。
3. 创建完成后打开资源，在“密钥和终结点”里找到**密钥**和**位置/区域**（例如 `japaneast`）。安装时要填这两项。

### DeepSeek 或其他大模型

支持 [DeepSeek](https://platform.deepseek.com/)，以及其他兼容 OpenAI 接口（Responses 或 Chat Completions 格式）的服务商，费用由服务商收取。准备好**接口地址**、**模型名**和**密钥**，装好后在管理面板里填写。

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
| 微软翻译的密钥 | 粘贴密钥后回车，屏幕上不会显示。只用大模型的话直接回车 |
| 微软翻译的区域 | 例如 `japaneast`。上一步没填密钥时不会出现 |
| 公网 IP 或域名 | 检查方括号里的值对不对。有些云服务器会显示内网地址，这时要手动填公网 IP |

安装脚本会创建专用的系统用户 `fanyiqi`、生成自签名证书、注册开机自启的服务，最后显示：

- 以 `FY1-` 开头的**服务器码**
- **管理面板**的地址和密码。密码只显示这一次，请记下来
- 证书的 SHA-256 指纹，第一次打开面板时要用

如果服务器启用了 `ufw`，脚本会自动放行端口。云服务商控制台里的安全组或防火墙需要你自己放行 TCP 8765 和 8766。如果能限制来源 IP，建议 8766 只允许你自己的 IP 访问。

## 3. 分享服务器码

把服务器码填进自己的客户端，并私下发给朋友，两边再填相同的房间号就能聊天。

> **服务器码等于钥匙，不要公开。** 拿到它的人可以进入这台服务器上任何一个知道名字的房间，也会用掉你的翻译额度。

## 4. 管理面板

用浏览器打开 `https://服务器IP:8766`。证书是服务器自己生成的，所以浏览器会提示不受信任。请在证书详情里核对 SHA-256 指纹，和安装时显示的一样再继续访问，然后输入面板密码。

![](images/panel.png)

### 使用 DeepSeek 或其他大模型

1. 在“翻译服务”里选“DeepSeek / 自定义模型”。
2. 填接口地址、模型名和密钥，并选择服务商支持的格式。DeepSeek 官方接口的地址是 `https://api.deepseek.com`，选 Chat Completions 格式。
3. 点“测试”，看到译文后点“保存”，马上生效，不用重启。

填了微软翻译的密钥并打开“出错时改用微软翻译”后，大模型超时、报错或额度用完时，会自动用微软翻译。大模型连续失败 3 次后，60 秒内会直接用微软翻译。

“翻译风格”是发给模型的提示词，可以按自己的喜好修改，但要保留 `{译文语言}`。

### 其他功能

- 查看在线的人、本月用量和最近的错误
- 复制或更换服务器码
- 修改面板密码

同一个 IP 连续输错 5 次密码后，要等 10 分钟才能再试。

## 日常维护

| 想做什么 | 命令 |
| --- | --- |
| 查看状态 | `systemctl status fanyiqi` |
| 查看日志 | `sudo journalctl -u fanyiqi -n 50` |
| 重启 | `sudo systemctl restart fanyiqi` |
| 再次显示服务器码 | 在管理面板里复制，或运行 `sudo bash ~/translator-server/install.sh` |
| 忘记面板密码时换一个新的 | `sudo bash ~/translator-server/install.sh password` |

**更新**：下载新的压缩包，重复安装的两行命令。已有的配置、证书和聊天记录都会保留，服务器码不变。更新时大家会断开几秒，然后自动重连。

从 v1.2.0 或更早的版本更新后，会第一次显示面板地址和密码，还需要在云服务商那里放行 TCP 8766。

### 修改地址和端口

翻译设置、服务器码和面板密码都在管理面板里改。地址和端口在 `/etc/fanyiqi/env`，用 `sudo nano /etc/fanyiqi/env` 打开：

| 名称 | 含义 |
| --- | --- |
| `ROOM_HOST` | 写进服务器码的公网 IP 或域名 |
| `ROOM_PORT` | 聊天端口，默认 `8765` |
| `PANEL_PORT` | 面板端口，默认 `8766`，要改时自己加上这一行 |
| `ROOM_CERT`、`ROOM_CERT_KEY` | TLS 证书和私钥的位置 |

改完后再运行一次 `sudo bash ~/translator-server/install.sh`，它会重启服务并显示服务器码。文件里的其他项目是安装时的初始值，在面板里改过之后就以面板为准。改了地址或聊天端口后，服务器码会变，所有人都要换成新的。换端口时，新端口要自己在防火墙里放行。

### 服务器码泄露了怎么办

在管理面板的“服务器码”里点“更换”，再把新的服务器码发给朋友。旧的会立刻失效，所有人都会断开。

### 聊天记录

记录以明文存在 `/var/lib/fanyiqi/messages.db`，每个房间保留最近 200 条，客户端进房间时显示最近 50 条。本月用量也存在这个文件里。要全部清空：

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
在管理面板里检查密钥，用“测试”确认。使用微软翻译时，区域必须和 Azure 里显示的一致。

**“翻译失败：额度用完或请求太频繁”**
到翻译服务商的后台查看用量。

**打不开管理面板**
检查云服务商的安全组是否放行了 TCP 8766，地址是不是以 `https://` 开头。
