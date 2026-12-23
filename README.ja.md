# Translator

[中文](README.md)

違う言語を話す友達とゲームをするための、音声翻訳チャットルームです。それぞれ自分の言語で話し、ゲーム画面の上で翻訳を読めます。

現在の対応言語は日本語と中国語です。

![](docs/images/window-ja.png)

![](docs/images/overlay.png)

_オーバーレイの表示イメージ（背景は合成です）。_

## 特長

- **押して話す**：マウスのサイドボタンを押しながら話し、離すと送信します。常に聞き取る設定にもできます。
- **ゲーム用オーバーレイ**：半透明のカードがゲームの上に表示されます。マウス操作はゲームに届き、位置、大きさ、背景の濃さを変えられます。
- **PC 内で音声認識**：音声は自分の PC 内で認識され、送信されません。
- **二言語の履歴**：原文と翻訳を並べて表示します。文字入力もできます。
- **自分のサーバー**：接続は TLS で暗号化され、サーバーコードだけで入室できます。アカウント登録は不要です。
- **ポータブル**：設定もモデルもアプリのフォルダー内に保存されます。フォルダーを削除すれば何も残りません。

## 使い始める

1 人がサーバーを用意し、2 人がそれぞれクライアントを起動します。

1. **サーバー**：公開 IP を持つ Linux サーバーと、[Microsoft Translator](https://azure.microsoft.com/ja-jp/pricing/details/translator/) のキー（無料枠は毎月 200 万文字）を用意します。[サーバーの使い方](docs/server.ja.md)に沿ってインストールすると、サーバーコードが表示されます。
2. **クライアント**：Windows で [`translator-client-windows-x64.zip`](https://github.com/oriwika/Translator/releases/latest) をダウンロードして展開し、`start.bat` をダブルクリックします。サーバーコード、ルーム番号、名前を入力してください。詳しくは[クライアントの使い方](docs/client.ja.md)をご覧ください。

ゲームはボーダーレスウィンドウに設定してください。

## 仕組み

```mermaid
flowchart LR
    A["あなたの PC<br>音声認識：Parakeet"] <-->|文字、TLS| S["自分のサーバー<br>中継と履歴の保存"]
    B["相手の PC<br>音声認識：SenseVoice"] <-->|文字、TLS| S
    S <-->|文字| T["Microsoft Translator または DeepSeek"]
```

| フォルダー | 内容 |
| --- | --- |
| `client/` | Windows クライアント（Python 3.12、CustomTkinter、sherpa-onnx） |
| `server/` | Linux サーバーとインストーラー（Python 標準ライブラリのみ） |
| `packaging/` | パッケージ作成スクリプトと同梱の説明書 |
| `docs/` | 使い方 |

## ソースからの実行とパッケージ作成

Windows に Python 3.12 をインストールし、次を実行します。

```bat
py -3.12 -m pip install -r client\requirements.txt
py -3.12 client\start.py
```

設定と音声モデルはリポジトリ直下の `data` に保存されます（Git の対象外です）。

Linux で `bash packaging/build.sh` を実行すると、Releases と同じ内容のクライアントとサーバーのアーカイブが `dist/` に作成されます。

## プライバシー

音声は自分の PC から出ません。認識した文字は、自分のサーバーと選んだ翻訳サービスを通ります。サーバーにはルームごとに直近 200 件が平文で保存されます。サーバーコードは鍵と同じなので、公開しないでください。

## ライセンス

このプロジェクトのコードは [MIT ライセンス](LICENSE)です。使用しているコンポーネントと音声モデルにはそれぞれのライセンスがあります。[第三者ライセンス](THIRD_PARTY_NOTICES.md)をご覧ください。
