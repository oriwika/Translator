# Translator

[日本語](README.ja.md)

和不同语言的朋友一起打游戏时用的语音翻译聊天室。各说各的语言，都能在游戏画面上看到译文。

目前支持中文和日文互译。

![](docs/images/window-zh.png)

![](docs/images/overlay.png)

_悬浮窗效果图，背景为模拟画面。_

## 特点

- **按住说话**：按住鼠标侧键说话，松开就发送。也可以改成一直听。
- **游戏悬浮窗**：半透明卡片显示在游戏上层，鼠标会穿透，位置、大小和背景深浅都能调。
- **本地语音识别**：语音只在自己的电脑上识别，声音不会上传。
- **发送方式可选**：停顿后自动发送，或先积累几句，按快捷键一起发出。
- **双语聊天记录**：每条消息同时显示原文和译文，可以搜索、筛选和导出。
- **VRChat 聊天框**：可以把自己说的话和译文显示在 VRChat 的头顶，默认关闭。
- **自己的服务器**：连接用 TLS 加密，凭一行服务器码进入，不用注册账号。
- **翻译服务可选**：微软翻译，或 DeepSeek 等兼容 OpenAI 接口的大模型，在网页管理面板里切换。
- **绿色软件**：设置和模型都在程序文件夹里，删掉文件夹就干净了。

## 开始使用

需要一个人架设服务器，两个人各自打开客户端。

1. **服务端**：准备一台有公网 IP 的 Linux 服务器和一个翻译密钥，可以用[微软翻译](https://azure.microsoft.com/pricing/details/translator/)（免费档每月 200 万字符）或 DeepSeek 等大模型。按[服务端使用文档](docs/server.md)安装，得到一行服务器码。
2. **客户端**：在 Windows 上下载 [`translator-client-windows-x64.zip`](https://github.com/oriwika/Translator/releases/latest)，解压后双击 `start.bat`，填服务器码、房间号和昵称。详见[客户端使用文档](docs/client.md)。

游戏请设成无边框窗口模式。

## 工作方式

```mermaid
flowchart LR
    A["你的电脑<br>语音识别：SenseVoice"] <-->|文字，TLS| S["你的服务器<br>转发、保存记录"]
    B["朋友的电脑<br>语音识别：Parakeet"] <-->|文字，TLS| S
    S <-->|文字| T["微软翻译、DeepSeek 等"]
```

| 目录 | 内容 |
| --- | --- |
| `client/` | Windows 客户端，Python 3.12、CustomTkinter、sherpa-onnx |
| `server/` | Linux 服务端和安装脚本，只用 Python 标准库 |
| `packaging/` | 打包脚本和安装包里的说明 |
| `docs/` | 使用文档 |

## 从源码运行和打包

在 Windows 上安装 Python 3.12，然后运行：

```bat
py -3.12 -m pip install -r client\requirements.txt
py -3.12 client\start.py
```

设置和语音模型会存在仓库根目录的 `data` 里，Git 会忽略它。

在 Linux 上运行 `bash packaging/build.sh`，会在 `dist/` 里生成和 Releases 相同内容的客户端和服务端压缩包。

## 隐私

声音不离开自己的电脑。识别出的文字会经过你的服务器和你选的翻译服务，服务器上每个房间以明文保存最近 200 条。客户端也会把聊天记录以明文保存在自己电脑的程序文件夹里。打开 VRChat 功能后，同一个 VRChat 房间里的人默认都看得到你说的话。服务器码等于钥匙，请不要公开。

## 许可证

本项目代码使用 [MIT 许可证](LICENSE)。用到的第三方组件和语音模型有各自的许可证，见[第三方许可说明](THIRD_PARTY_NOTICES.md)。
