# インストール

[English](installation.md) \| 日本語

## 動作環境

- Windows 11。Windows 10 では確かめていません。
- exe で使うには、64 ビット（x64）の PC。Python は同梱しています。
- ソースから起動するには、[uv](https://docs.astral.sh/uv/) 0.14.0 以上。Python は uv が用意します。

keyrein は自分からはインターネットに接続しません。例外は、トレイメニューの **Advanced > Sync Python Packages** で、
`requirements.txt` に書いた[追加のライブラリ](configuration.ja.md#追加の-python-ライブラリ)をダウンロードするときです。

## 起動

### exe

インストーラーはありません。zip を展開して実行します。

1. [Releases](https://github.com/ribuka/keyrein/releases/latest) から `keyrein-<版>-win-x64.zip` をダウンロードします。
   リポジトリが private の間は、リポジトリを見られるアカウントで GitHub にログインしておきます。
2. 書き込みのできるフォルダに展開します。
3. ほかのキーボードカスタマイズアプリを終了し、`keyrein` フォルダの `keyrein.exe` を実行します。

- 署名していないので、初回に Windows の SmartScreen の警告が出ることがあります。**詳細情報 > 実行** を選びます。
- 起動できないときは、理由がメッセージボックスに出ます。
- `--config PATH` などの引数は、ソースから起動するときと同じように使えます（`keyrein.exe --config PATH`）。

更新するには、keyrein を終了し、`keyrein` フォルダの中の `config\` 以外を消してから、新しい zip を上に展開します。
[ポータブルモード](#ポータブルモード-windows)では、そこに書いたファイルも残します。
`--config` で指定する設定ファイルを `keyrein` フォルダの中に置いているときは、そのファイルと、隣にある
`clipboard.json`、`settings.json`、`extensions\`、`requirements.txt` も残します。
`config\keymap.yml` は置き換わるので、自分用の割り当ては `config\keymap.local.yml` に書きます。
Python で書いた古い設定（ポータブルモードでは `keyrein.exe` の隣の `config.py`）は読まれなくなりましたが、[YAML](keymap.md) に移し終えるまで消さずに残してください。

### ソース

```powershell
git clone https://github.com/ribuka/keyrein.git
cd keyrein

# 起動する（初回は依存パッケージも入る。ほかのキーボードカスタマイズアプリは先に終了する）
uv run --no-dev keyrein
```

### 起動した後

- 既定の設定では、左 Win がレイヤーのキーになり、Win+E などのショートカットが効かなくなります（Win+L と Win+G は働きます）。
  右 Win は何もしないキー、右 Alt はメニューキーになります。[元に戻す方法](keymap.md#既定の設定で変わるキー)
- トレイにアイコンが出ます。コンソールのウィンドウは、閉じてもトレイで動き続けます。
- 管理者権限で動くウィンドウのキーは、keyrein も管理者権限で動かさない限り変えられません。Windows の仕様です。

## データファイル

設定は、`keyrein.exe` の隣か、clone したフォルダの `config/` に置きます。アプリの状態は、`%LOCALAPPDATA%\keyrein\` に保存されます。
[クリップボードの履歴](keymap.md#クリップボードの履歴)もここに保存されるのは、`max_items` が 1 以上で `persist: true` のときだけです。
`--config PATH` を付けて起動すると、すべてその設定ファイルの隣に置かれます。ただし、開発版（`--dev`）の履歴と状態は、いつも `%LOCALAPPDATA%\keyrein-dev\` に保存されます。

| ファイル | 内容 |
|---|---|
| `config/keymap.local.yml` | 自分用の設定（[書き方](keymap.md)）。`config/keymap.yml` を写して作ります。あれば、こちらだけが読まれます |
| `config/keymap.yml` | 既定の設定 |
| `config/extensions/` | 自分で作った動作の置き場所。`actions` の[一覧](keymap.md#一覧の窓)に出ます |
| `config/diagnostics/` | **Advanced** メニューから出力したレポート |
| `%LOCALAPPDATA%\keyrein\clipboard.json` | クリップボードの履歴。`max_items` が 1 以上で `persist: true` のときだけ作ります |
| `%LOCALAPPDATA%\keyrein\settings.json` | ウィンドウの表示状態など |

動作が重いときは、その間に **Advanced > Start Profiling** と **Stop Profiling** を順に選ぶと、
[プロファイリング](configuration.ja.md#プロファイリング)のレポートができます。
[keyrein の Issue](https://github.com/ribuka/keyrein/issues) に添付してください。

### ポータブルモード (Windows)

`keyrein.exe` の隣に `keymap.yml` を置くと、そのファイルを読み、`clipboard.json`、`settings.json`、`extensions\`、
`requirements.txt` もすべてその隣に置きます。このとき `config\` の中は、`keymap.local.yml` も含めて読まれません。
元に戻すには、隣の `keymap.yml` を消します。

## Keyhac の資料の読み替え

このページと[キーの割り当て](keymap.md)以外の利用者向けの資料は、Keyhac から引き継いだものです。Python での設定の書き方は当てはまりません。keyrein が読むのは [YAML](keymap.md) だけです。
ほかの部分も、名前やパスは Keyhac のままなので、次のように読み替えてください。

| 資料の記述 | keyrein では |
|---|---|
| Keyhac（アプリ名） | keyrein |
| `~/.keyhac/config.py` | `config/keymap.local.yml`（YAML で書く） |
| `~/.keyhac/extensions/` など、設定の隣のファイル | `config/` の下 |
| `~/.keyhac/clipboard.json`、`~/.keyhac/settings.json` | `%LOCALAPPDATA%\keyrein\` の下 |
| AI 連携（MCP サーバー） | 使えない |

## プライバシーに関する注意

- keyrein はすべてのキー入力を受け取りますが、保存しません。キーボードマクロの記録中だけ、メモリに保持します。
- `-d` を付けて起動すると、押したキーがコンソールに表示されます。
- **クリップボードの履歴は、既定では記録も保存もしません。** 使うときだけ、設定ファイルに次を書きます。
  パスワードマネージャーが秘匿とした内容は、有効にしても記録しません。

  ```yaml
  clipboard_history:
    max_items: 500 # 記録する件数。これだけなら、メモリーにだけ置く
    persist: true # ディスクにも保存する
  ```

- 保存しない設定を読み込むと、前に保存した `clipboard.json` を[消します](keymap.md#クリップボードの履歴)。

## アンインストール

keyrein を終了し、展開した `keyrein` フォルダか clone したフォルダと、`%LOCALAPPDATA%\keyrein` を削除します。自分用の設定も、フォルダと一緒に消えます。
