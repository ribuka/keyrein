開発に使う Python、開発版の起動、設定とデータの置き場所、docstring の様式、テストの基準、版の決まり。

# 開発

## Python（2026-12-23 決定）

- 開発には、GIL のない Python 3.15 を使う（`.python-version` の `3.15t`）。exe にも同じ版を同梱する。
- 理由は、本家と条件をそろえるため。本家は exe にこの版を同梱し、リリース前のテストもこの版で行う（[packaging.md](../dev/packaging.md)）。`build.ps1` は GIL のある `.venv` を受け付けない。
- GIL がないと、PuiKit は画面を別のスレッドで描く。重い処理がキーフックを待たせにくくなる見込みだが、効果は測っていない。
- 確かめたこと（2026-12-23、Python 3.15.3t）：起動、設定の読み込み、レイヤーと無変換・変換の単押しによるキー変換 11 項目（キーは同じ PC のプログラムから送った）。放置時の CPU は 1 コアの 0.8〜1.6%（起動の直後、12 秒ずつ 4 回）。
- 動く版の範囲（`pyproject.toml` の `requires-python`）は、本家と同じ `>=3.12` のまま変えない。
- uv は 0.14.0 以上が要る（`pyproject.toml` の `required-version`）。古い uv は 3.15 のベータ版を選ぶことがある（0.11.16 で確認）。
- 設定で使うライブラリには、GIL のない Python に対応していないものがある。

## 開発版（`--dev`）を試す（2026-12-23 決定）

普段使いの keyrein を起動したまま、同じ PC で開発版を試せる。

```bash
# 開発版を起動する。その間、普段使いはキーをすべて素通しする
uv run keyrein --dev

# 設定ファイルを指定して試す
uv run keyrein --dev --config <設定ファイル>

# 応答しなくなった開発版を強制終了する。普段使いは自動で処理を再開する
powershell -NoProfile -Command 'Get-CimInstance Win32_Process | Where-Object Name -in python.exe,keyrein.exe | Where-Object CommandLine -match keyrein.*--dev | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }'
```

- 開発版は、コンソールの題名とトレイに `keyrein (dev)` と出る。トレイアイコンは紫。普段使いのトレイは、休んでいる間 `paused while keyrein (dev) is running` と出る。
- 開発版が動いている間は、「Keyboard hook」を外していても、応答しなくなっていても、普段使いは休み続ける。
- 普段使いがこの機能より前の版だと、休まない。両方がキーを処理するので、普段使いを先に更新する。
- `extensions/`、`requirements.txt`、`mcp.json` は、普段使いも開発版も同じ `config/` にある。`keyrein deps` と `keyhac-mcp-bridge` は、開発版と同じワークツリーから実行すれば、そのまま届く。
  - `--config` でほかの場所の設定を指した開発版では、どちらのコマンドにも同じ `--config <設定ファイル>` を付ける。
  - 同じワークツリーで両方の MCP サーバーを有効にすると、`mcp.json` は後から有効にしたほうを指す。サーバーは、止まるときに自分が書いた `mcp.json` だけを消す。

しくみと理由：

- 普段使いは、開発版のミューテックスがあるかを `OpenMutexW` で調べ、あればキーを処理しない（`keyrein/stand_aside.py`）。ミューテックスは、プロセスがどう終わっても Windows が消すので、強制終了の後も自動で再開できる。
  - 普段使いも処理を続けると、開発版が処理しなかったキーを普段使いが処理し、開発版の不具合が隠れる。
- 調べるのは、キーが来るたびと、約 0.1 秒ごとの両方。前者は切り替わった後の最初のキーから正しく扱うため、後者は強制終了した開発版が残した修飾キーを、次のキーを待たずに離すため。
- 調べる場所は `Keymap._on_key_event()` の先頭。フックは `main.py` の 2 か所と `console.py` の `_on_hook_toggle()` で付けていて、どれもこのメソッドを渡している。
- 調べるのにかかる時間（2026-12-23、Python 3.15.3t、10 万回を 3 回ずつ）：中央値 1.4〜2.2 µs、99.9% が 8 µs 未満、最大 160 µs。フックの制限時間の約 300 ms に対して十分短い。
- 休み始めと再開のたびに、エンジンの修飾キー、単押し、マルチストロークの状態を消し、Windows が押下中とみなす修飾キーを離す。その間も押し続けていた修飾キーは、押し直しが要る。
- 実機で確かめたこと（2026-12-23、RDP を接続した開発用の PC。キーは同じ PC のプログラムから自前のウィンドウに送った）：
  - 開発版の起動中は開発版の割り当てだけが効き、普段使いにだけある割り当ては元のキーのまま届いた。
  - 開発版の正常終了と強制終了の後は、どちらも普段使いの割り当てが操作なしで効いた。
  - 開発版が送った Shift を押したままにして強制終了しても、Shift は離された。どの場面でも、押されたままのキーは残らなかった。
  - 2 つ目の開発版は終了コード 1 で終わり、先に動いている開発版の窓だけが前に出た。トレイでは紫と青緑のアイコンが並んだ。
  - 接続元のキーボードから RDP 越しに打った場合は、まだ確かめていない。

## 設定とデータの置き場所（2026-12-23 ユーザー判断）

設定は、起動したワークツリーの `config/` から読む。次の順で最初に見つかった 1 つだけを読み、重ねない。

| 優先 | ファイル | 用途 | 読む側 | git |
| --- | --- | --- | --- | --- |
| 1 | `keymap.dev.py` | そのワークツリーだけで試す設定 | 開発版だけ | 入れない |
| 2 | `keymap.local.py` | 自分用の設定。全ワークツリーで共用する | 両方 | 入れない |
| 3 | `keymap.py` | 既定の設定。個人的な割り当ては書かない | 両方 | 入れる |

```bash
# 新しいワークツリーに keymap.local.py のリンクが張られるようにする（クローンごとに 1 回）
git config core.hooksPath .githooks
```

- リンクを張るのは `.githooks/post-checkout`。リンクには、Windows の開発者モードか管理者権限が要る。`keymap.dev.py` はリンクしない。
- 重ねない理由：上のファイルの割り当てが下のファイルの同じキーを隠し、試したつもりで試せていないことが起こるため。
- リポジトリに置く理由：リポジトリの外を参照させず、既定の設定をコードと同じブランチで変えられるようにするため。

クリップボードの履歴（`clipboard.json`）と画面の設定（`settings.json`）は、普段使いは `%LOCALAPPDATA%\keyrein\`、開発版は `%LOCALAPPDATA%\keyrein-dev\` に置く。

- コピーした内容を、AI や `git clean` が触れるリポジトリの中に入れないため。
- `mcp.json` には接続用のトークンが入る。`config/` はほかのアカウントから読める場所にもなりうるので、本人と管理者だけが開ける権限で作る（`keyrein/endpoint_file.py`）。
- `--config` を付けると、普段使いの 2 つは設定ファイルの隣に置く。開発版は、付けても `keyrein-dev` のまま。

## docstring の様式（2026-12-23 決定）

- keyrein 自身のコードの docstring は Google スタイルで書く。ruff が `pyproject.toml` の `convention` に従って検査する。
- 理由は、Keyhac 由来のコードとそろえるため。API リファレンスを作る lazydocs も Google スタイルの見出しを読むので、`keyrein/` の API を載せることになっても書き直さずに済む。

## テスト

- 基準（2026-12-23、Windows 11 日本語、Python 3.15.3t、`-m "not slow"`）：成功 1912、失敗 1、スキップ 154。
- 失敗の 1 件は `tests/test_mcp.py::test_the_endpoint_file_is_private_and_complete`。本家のテストが `icacls` の日本語の出力を UTF-8 として読むため（Python 3.15 は UTF-8 が既定）。keyrein の不具合ではない。
- RDP の切断中は、`tests/test_win_hook_recovery.py` の 3 件も失敗する。キーの入力がロック画面の側に移るため。接続中に実行する。
- スキップの多くは、実際にキーを送ったり窓を動かしたりする `desktop` のテスト。
- 複数のプロセスに分けるときは、それぞれの中でテストのファイルを名前順に並べる。`tests/test_win_uielement.py` の後に `tests/test_api_snapshot.py` を実行すると、前者が `Keymap.get_instance` を元と違う形で戻すため失敗する。
- CI はまだない。本家にもなく、本家はリリースの前に仮想マシンで全件を実行している（[testing.md](../dev/testing.md)）。

## 版（2026-12-22 決定）

- keyrein の版は `VERSION` に書き、`0.1.0` から始める。最初のタグは R01〜R06 が動いてから付ける。
- `keyhac/__init__.py` の `__version__` は元にした Keyhac の版を表す。手では変えず、本家の更新で変わるのに任せる。
- 不具合の修正は 0.1.1、機能の追加や設定の書き方の変更は 0.2.0 のように上げる。1.0.0 は、R01〜R07 が実機で安定し、普段使いのキー操作をすべて keyrein でまかなえたとき。
- 画面には `keyrein 0.1.0 (Keyhac 2.10.1)` のように両方の版を出す（2026-12-23 決定）。

## exe（未対応）

`windows_app/` と `Makefile` は Keyhac のまま。開発用の PC にビルド用のツール（`make`、`cl.exe`）が見当たらず、直しても確かめられないため、exe を作るときに次を直す（2026-12-23 決定）。

- exe とインストーラーの名前、作者。`launcher.c` が使う `~/.keyhac`。
- 設定の置き場所。exe にはソースのフォルダがなく、`config/` を読めない。
- exe の説明文（`windows_app/resources/Keyhac.rc` の `FileDescription`）を `keyrein` にする。Windows の設定の「タスク バー」にあるトレイアイコンの一覧は、この説明文を表示しているとみられ、`python.exe` で動かす今は「Python」と出る。
- 版を `keyhac/__init__.py` ではなく `VERSION` から取る。
- `keyrein/` と、keyrein のパッケージ情報（dist-info）を同梱する。起動時に `keyrein.identity` が版をそこから読むので、ないと起動しない。
