# インストール

[English](installation.md) \| 日本語

## 動作環境

- Windows 11。Windows 10 では確かめていません。
- [uv](https://docs.astral.sh/uv/) 0.14.0 以上。Python は uv が用意します。

keyrein は自分からはインターネットに接続しません。例外は、トレイメニューの **Advanced > Sync Python Packages** で、
`requirements.txt` に書いた[追加のライブラリ](configuration.ja.md#追加の-python-ライブラリ)をダウンロードするときです。

## 起動

exe やインストーラーはまだありません。ソースから起動します。

```powershell
git clone https://github.com/ribuka/keyrein.git
cd keyrein
uv sync

# 起動する（ほかのキーボードカスタマイズアプリは先に終了する）
uv run keyrein
```

- トレイにアイコンが出ます。コンソールのウィンドウは、閉じてもトレイで動き続けます。
- 管理者権限で動くウィンドウのキーは、keyrein も管理者権限で動かさない限り変えられません。Windows の仕様です。

## データファイル

設定は、clone したフォルダの `config/` に置きます。クリップボードの履歴とアプリの状態は、`%LOCALAPPDATA%\keyrein\` に保存されます。
`--config PATH` を付けて起動すると、すべてその設定ファイルの隣に置かれます。ただし、開発版（`--dev`）の履歴と状態は、いつも `%LOCALAPPDATA%\keyrein-dev\` に保存されます。

| ファイル | 内容 |
|---|---|
| `config/keymap.local.py` | 自分用の設定。`config/keymap.py` を写して作ります。あれば、こちらだけが読まれます |
| `config/keymap.py` | 既定の設定 |
| `config/extensions/` | 自作の Python モジュール。設定ファイルから import できます |
| `config/diagnostics/` | **Advanced** メニューから出力したレポート |
| `%LOCALAPPDATA%\keyrein\clipboard.json` | クリップボードの履歴 |
| `%LOCALAPPDATA%\keyrein\settings.json` | ウィンドウの表示状態など |

動作が重いときは、その間に **Advanced > Start Profiling** と **Stop Profiling** を順に選ぶと、
[プロファイリング](configuration.ja.md#プロファイリング)のレポートができます。
[keyrein の Issue](https://github.com/ribuka/keyrein/issues) に添付してください。

### ポータブルモード (Windows)

exe の隣に `config.py` を置くと、設定と履歴をすべてそこに保存する仕組みです。keyrein の exe はまだないので使えません。
保存先を変えるには `--config PATH` を使ってください。

## Keyhac の資料の読み替え

このページ以外の利用者向けの資料は、Keyhac から引き継いだものです。名前やパスは Keyhac のままなので、次のように読み替えてください。

| 資料の記述 | keyrein では |
|---|---|
| Keyhac（アプリ名） | keyrein |
| `~/.keyhac/config.py` | `config/keymap.local.py` |
| `~/.keyhac/extensions/` など、設定の隣のファイル | `config/` の下 |
| `~/.keyhac/clipboard.json`、`~/.keyhac/settings.json` | `%LOCALAPPDATA%\keyrein\` の下 |
| 設定に書く `from keyhac import *`、`app="Keyhac"` | 読み替えず、そのまま書く |
| AI 連携（MCP サーバー） | 使えない |

## プライバシーに関する注意

- keyrein はすべてのキー入力を受け取りますが、保存しません。キーボードマクロの記録中だけ、メモリに保持します。
- `-d` を付けて起動すると、押したキーがコンソールに表示されます。
- **クリップボードの履歴はディスクに保存されます。** パスワードマネージャーが秘匿とした内容は除きます。
  保存したくないときは、設定ファイルに次を書きます。

  ```python
  keymap.clipboard_history.persist = False
  ```

## アンインストール

keyrein を終了し、clone したフォルダと `%LOCALAPPDATA%\keyrein` を削除します。自分用の設定も、clone したフォルダと一緒に消えます。
