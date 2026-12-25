# keyrein

YAML で設定を書く、Windows 用のキーボードカスタマイズアプリ。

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

- 最初は `config/keymap.yml` の割り当てで動く。左 Win がレイヤーのキーになり、Win+E などのショートカットは効かなくなる。右 Win は何もしないキー、右 Alt はメニューキーになるので、右 Alt を AltGr として使う人は注意（[元に戻す方法](docs/keymap.md#既定の設定で変わるキー)）。
- 自分用にするには、`config/keymap.local.yml` に写して起動し直す。その後は、トレイのメニューの Edit Config で編集し、Reload Config で反映する。Reload Config on Save にチェックを付けると、保存するだけで反映する。

## 文書

- [インストール](docs/installation.ja.md)：動作環境、起動時の警告、更新、データの保存先、プライバシー
- [キーの割り当て](docs/keymap.md)：設定ファイルの書き方
- [仕様](docs/spec/README.md)：keyrein の要件、設計の決定、確かめた事実
- [Keyhac の開発資料](docs/dev/README.md)：エンジンと Windows の層の内部の設計（英語）

## 由来とライセンス

- [Keyhac 2](https://github.com/crftwr/keyhac)（craftware 作）から派生した、独立したプロジェクト。keyrein の不具合を Keyhac に報告しないこと。
- MIT ライセンス。[LICENSE](LICENSE) に Keyhac の著作権表示を残している。
