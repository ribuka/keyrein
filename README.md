# keyrein

Python で設定を書く、Windows 用のキーボードカスタマイズアプリ。レイヤー、マクロ、IME の切り替えを、リモートデスクトップ（RDP）越しでも使えるようにすることを目指している。

- 開発中（0.x）。exe やインストーラーはまだなく、ソースから起動する。
- 対象は Windows だけ。macOS では動かないので、元にした [Keyhac 2](https://github.com/crftwr/keyhac) を使う。

## Quickstart

[uv](https://docs.astral.sh/uv/) が必要。

```powershell
# 依存パッケージを入れる
uv sync

# 起動する（ほかのキーボードカスタマイズアプリは先に終了する）
uv run keyrein
```

- 最初は `config/keymap.py` の割り当てで動く。自分用にするには、`config/keymap.local.py` に写して起動し直す。その後は、トレイのメニューの Edit Config で編集し、Reload Config で反映する。

## 文書

設定、API リファレンス、開発資料は Keyhac から引き継いだもの。Keyhac の AI 連携（MCP サーバー）は、keyrein では使えない。アプリ名の Keyhac は keyrein に、`~/.keyhac/config.py` は `config/keymap.local.py` に、`~/.keyhac/extensions/` などの設定の隣のファイルは `config/` に読み替える。クリップボードの履歴（`clipboard.json`）と画面の設定（`settings.json`）だけは `%LOCALAPPDATA%\keyrein\` にある。設定に書く `from keyhac import *` と `app="Keyhac"` は、そのまま使う。

- [インストール](docs/installation.ja.md)：動作環境、データの保存先、プライバシー
- [設定](docs/configuration.ja.md)：設定ファイルの書き方
- [API リファレンス](docs/config-api.md)：設定ファイルで使えるクラスと関数（英語）
- [仕様](docs/spec/README.md)：keyrein の要件、設計の決定、確かめた事実
- [Keyhac の開発資料](docs/dev/README.md)：エンジンと Windows の層の内部の設計（英語）

## 由来とライセンス

- [Keyhac 2](https://github.com/crftwr/keyhac)（craftware 作）から派生した、独立したプロジェクト。keyrein の不具合を Keyhac に報告しないこと。
- MIT ライセンス。[LICENSE](LICENSE) に Keyhac の著作権表示を残している。
