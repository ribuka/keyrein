# keyrein

Python で設定を書く、Windows 用のキーボードカスタマイズアプリ。

- 開発中（0.x）。インストーラーはまだなく、zip を展開して使う。
- 対象は Windows だけ。macOS では動かないので、元にした [Keyhac 2](https://github.com/crftwr/keyhac) を使う。

## Quickstart

1. [Releases](https://github.com/ribuka/keyrein/releases/latest) から `keyrein-<版>-win-x64.zip` をダウンロードして展開する。
2. ほかのキーボードカスタマイズアプリを終了し、`keyrein.exe` を実行する。

ソースから起動するには、[uv](https://docs.astral.sh/uv/) を入れて、次を実行する。

```powershell
# 起動する（初回は依存パッケージも入る）
uv run --no-dev keyrein
```

- 最初は `config/keymap.py` の割り当てで動く。自分用にするには、`config/keymap.local.py` に写して起動し直す。その後は、トレイのメニューの Edit Config で編集し、Reload Config で反映する。

## 文書

- [インストール](docs/installation.ja.md)：動作環境、起動時の警告、更新、データの保存先、プライバシー
- [設定](docs/configuration.ja.md)：設定ファイルの書き方。Keyhac の資料なので、[名前とパスを読み替える](docs/installation.ja.md#keyhac-の資料の読み替え)
- [API リファレンス](docs/config-api.md)：設定ファイルで使えるクラスと関数（英語）
- [仕様](docs/spec/README.md)：keyrein の要件、設計の決定、確かめた事実
- [Keyhac の開発資料](docs/dev/README.md)：エンジンと Windows の層の内部の設計（英語）

## 由来とライセンス

- [Keyhac 2](https://github.com/crftwr/keyhac)（craftware 作）から派生した、独立したプロジェクト。keyrein の不具合を Keyhac に報告しないこと。
- MIT ライセンス。[LICENSE](LICENSE) に Keyhac の著作権表示を残している。
