# サーバーの使い方

[中文](server.md) · [トップへ戻る](../README.ja.md)

サーバーの役割は、ルーム内での文字の中継、翻訳サービスの呼び出し、直近の履歴の保存の 3 つです。Python の標準ライブラリだけで動き、追加パッケージもドメインも不要です。

## 必要なもの

- 公開 IP を持つ、systemd 搭載の Linux サーバー（Ubuntu、Debian など）
- Python 3.8 以降と `openssl`
- `sudo` を使えるアカウント
- **TCP 8765** ポートの開放
- 翻訳サービスのキー（次の節を参照）

## 1. 翻訳キーを用意する

### Microsoft Translator（推奨）

1. [Azure ポータルで Translator リソースを作成](https://portal.azure.com/#create/Microsoft.CognitiveServicesTextTranslation)します。
2. リージョン（例：`Japan East`）を選び、価格レベルは **Free F0** にします。毎月 200 万文字まで無料です。最新の条件は[公式の価格ページ](https://azure.microsoft.com/ja-jp/pricing/details/translator/)で確認してください。
3. 作成したリソースの「キーとエンドポイント」で、**キー**と**場所/地域**（例：`japaneast`）を確認します。インストール時に両方を入力します。

### DeepSeek（任意）

インストール時に DeepSeek も選べます。[DeepSeek のプラットフォーム](https://platform.deepseek.com/)で API キーを作成してください。料金は従量制です。この選択肢は、実際のキーではまだテストしていません。

キーはサーバーにだけ保存され、クライアントには送られません。

## 2. インストール

[Releases](https://github.com/oriwika/Translator/releases/latest) から `translator-server.tar.gz` をダウンロードし、自分の PC でそのフォルダーに移動して次の 2 行を実行します。`user@server-ip` は自分の環境に合わせてください。

```bash
scp translator-server.tar.gz user@server-ip:~
ssh -t user@server-ip "tar xzf translator-server.tar.gz && sudo bash translator-server/install.sh"
```

インストーラーの表示は中国語です。次の順に入力します。

| 表示 | 入力する内容 |
| --- | --- |
| 翻译服务 | 翻訳サービス。そのまま Enter で Microsoft、`2` で DeepSeek |
| 粘贴翻译密钥 | 翻訳キーを貼り付けて Enter（画面には表示されません） |
| 微软翻译的区域 | Microsoft Translator のリージョン（例：`japaneast`） |
| 公网 IP 或域名 | 公開 IP またはドメイン。角かっこ内の値がプライベート IP の場合は、公開 IP を入力 |

専用のシステムユーザー `fanyiqi`、自己署名証明書、自動起動するサービスが作成され、最後に `FY1-` で始まる**サーバーコード**が表示されます。

`ufw` が有効な場合、ポートは自動で開放されます。クラウド事業者のセキュリティグループやファイアウォールでは、TCP 8765 を自分で許可してください。

## 3. サーバーコードを共有する

サーバーコードを自分のクライアントに入力し、相手にも非公開の方法で送ります。同じルーム番号を入力すれば会話できます。

> **サーバーコードは鍵と同じです。公開しないでください。** コードを持つ人は、名前を知っているどのルームにも入室でき、あなたの翻訳枠も消費します。

## 運用

| 目的 | コマンド |
| --- | --- |
| 状態の確認 | `systemctl status fanyiqi` |
| ログの確認 | `sudo journalctl -u fanyiqi -n 50` |
| 再起動 | `sudo systemctl restart fanyiqi` |
| サーバーコードの再表示 | `sudo bash ~/translator-server/install.sh` |

**更新**：新しいアーカイブをダウンロードし、インストールの 2 行をもう一度実行します。設定、証明書、履歴は残り、サーバーコードも変わりません。

### 設定の変更

設定は `/etc/fanyiqi/env` にあります。`sudo nano /etc/fanyiqi/env` で開きます。

| 名前 | 意味 |
| --- | --- |
| `ROOM_HOST` | サーバーコードに入る公開 IP またはドメイン |
| `ROOM_PORT` | 待ち受けポート（初期値 `8765`） |
| `ROOM_TOKEN` | サーバーに入るための合言葉。サーバーコードに含まれます |
| `ROOM_CERT`、`ROOM_CERT_KEY` | TLS 証明書と秘密鍵の場所 |
| `TRANSLATE_SERVICE` | `azure` または `deepseek` |
| `TRANSLATE_KEY` | 翻訳キー |
| `TRANSLATE_REGION` | Microsoft Translator のリージョン |

変更後に `sudo bash ~/translator-server/install.sh` を実行すると、サービスが再起動し、サーバーコードが表示されます。アドレス、ポート、合言葉を変えるとコードも変わるので、全員が新しいコードに入れ替えてください。ポートを変えた場合は、新しいポートを自分で開放する必要があります。

### サーバーコードが漏れたとき

新しい合言葉を作り、新しいコードを相手に送ります。古いコードはすぐに使えなくなります。

```bash
sudo sed -i "s/^ROOM_TOKEN=.*/ROOM_TOKEN=$(openssl rand -hex 16)/" /etc/fanyiqi/env
sudo bash ~/translator-server/install.sh
```

### 履歴

履歴は `/var/lib/fanyiqi/messages.db` に平文で保存されます。ルームごとに直近 200 件を残し、入室時には直近 50 件を表示します。すべて消すには次を実行します。

```bash
sudo systemctl stop fanyiqi
sudo rm /var/lib/fanyiqi/messages.db
sudo systemctl start fanyiqi
```

### アンインストール

次のコマンドは、プログラム、キー、証明書、すべての履歴を削除します。

```bash
sudo systemctl disable --now fanyiqi
sudo rm -rf /etc/systemd/system/fanyiqi.service /opt/fanyiqi /etc/fanyiqi /var/lib/fanyiqi
sudo systemctl daemon-reload
sudo userdel fanyiqi
```

## 制限

- 同時接続は最大 50
- 1 件のメッセージは最大 500 文字
- 現在の対応言語は中国語と日本語

## 困ったとき

**クライアントに「接続が切れました。再接続中…」と表示され続ける**
`systemctl status fanyiqi` でサービスが動いているか確認します。次に、クラウド側で TCP 8765 が許可されているか、コード内の IP が正しいかを確認します。IP が間違っている場合は `ROOM_HOST` を修正してください。

**「サーバーに拒否されました」**
サーバーコードが古いか、全体をコピーできていません。

**「サーバーがコードと一致しないため、接続を中止しました」**
OS の再インストールなどで証明書が変わっています。新しいサーバーコードを使ってください。サーバーに変更を加えていない場合は、接続せずにネットワーク環境を確認してください。

**「翻訳失敗：サーバーの翻訳キーが無効です」**
`TRANSLATE_KEY` と `TRANSLATE_REGION` を確認します。リージョンは Azure の表示と同じにしてください。

**「翻訳失敗：利用枠を超えたか、リクエストが多すぎます」**
Azure または DeepSeek の管理画面で使用量を確認してください。
