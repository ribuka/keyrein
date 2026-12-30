開発に使う Python、開発版の起動、設定とデータの置き場所、docstring の様式、テストの基準、CI、版の決まり、リリースと exe。

# 開発

## Python（2026-12-23 決定）

- 開発には、GIL のない Python 3.15 を使う（`.python-version` の `3.15t`）。exe にも同じ版を同梱する。
- 理由は、本家と条件をそろえるため。本家は exe にこの版を同梱し、リリース前のテストもこの版で行う（[packaging.md](../dev/packaging.md)）。`build.ps1` は GIL のある `.venv` を受け付けない。
- GIL がないと、PuiKit は画面を別のスレッドで描く。そのため、描画がキーフックを待たせにくい。毎秒 60 回描かせて比べると、CPU の合計は変わらず、主スレッドの分は約 300 から約 120 Mcycle/s に減った（2026-12-23、非表示のウィンドウ、Python 3.13 と 3.15.3t）。
- 確かめたこと（2026-12-23、Python 3.15.3t）：起動、設定の読み込み、レイヤーと無変換・変換の単押しによるキー変換 11 項目（キーは同じ PC のプログラムから送った）。放置時の CPU は 1 コアの 0.8〜1.6%（起動の直後、12 秒ずつ 4 回。コンソールの表示状態は記録していない）。
- 放置時の CPU（2026-12-23）：
  - コンソールを表示していると、内容が変わらなくても毎秒 60 回描き直し、1 コアの 9.4〜15.6% を使っていた（Python 3.13）。隠すと 1.6〜4.4%。最小化では減らなかった。
  - 描き直しをなくした後（[upstream.md](upstream.md) の「コンソールの定期処理」）は、非表示のウィンドウで測ったコンソールの CPU が 31〜34 から 6〜7 Mcycle/s に減り、描き直しの要求は毎秒 60 回から 0 回になった（Python 3.15.3t、5 秒ずつ 3 回）。画面に表示したコンソールでは、1 コアの 5.6〜7.8% から 0〜0.3% に減った（Python 3.15.3t、フックとトレイなし、5 秒ずつ 3 回）。
- 動く版の範囲（`pyproject.toml` の `requires-python`）は、本家と同じ `>=3.12` のまま変えない。
- uv は 0.14.0 以上が要る（`pyproject.toml` の `required-version`）。古い uv は 3.15 のベータ版を選ぶことがある（0.11.16 で確認）。
- 利用者向けの起動の手順は `uv run --no-dev keyrein` にする（2026-12-24 ユーザー判断）。`uv sync --no-dev` の後でも、`--no-dev` のない `uv run` は pytest や ruff などを入れ直すため（同日に確認。環境は 97 MB から 168 MB になる）。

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
- 普段使いを起動しているワークツリーで `pyproject.toml` か `VERSION` が変わると、`uv run` は `keyrein.exe` を置き換えられずに失敗する（2026-12-23 に確認）。普段使いを終了してから `uv sync` を実行する。
- 普段使いがこの機能より前の版だと、休まない。両方がキーを処理するので、普段使いを先に更新する。
- `extensions/` と `requirements.txt` は、普段使いも開発版も同じ `config/` にある。`keyrein deps` は、開発版と同じワークツリーから実行すれば、そのまま届く。
  - `--config` でほかの場所の設定を指した開発版では、`keyrein deps` にも同じ `--config <設定ファイル>` を付ける。

しくみと理由：

- 普段使いは、開発版のミューテックスがあるかを `OpenMutexW` で調べ、あればキーを処理しない（`keyrein/stand_aside.py`）。ミューテックスは、プロセスがどう終わっても Windows が消すので、強制終了の後も自動で再開できる。
  - 普段使いも処理を続けると、開発版が処理しなかったキーを普段使いが処理し、開発版の不具合が隠れる。
- 調べるのは、キーが来るたびと、約 0.1 秒ごとの両方。前者は切り替わった後の最初のキーから正しく扱うため、後者は強制終了した開発版が残した修飾キーを、次のキーを待たずに離すため。
- 調べる場所は `Keymap._on_key_event()` の先頭。フックは `main.py` の 2 か所と `console.py` の `_on_hook_toggle()` で付けていて、どれもこのメソッドを渡している。
- 調べるのにかかる時間（2026-12-23、Python 3.15.3t、10 万回を 3 回ずつ）：中央値 1.4〜2.2 µs、99.9% が 8 µs 未満、最大 160 µs。フックの制限時間の約 300 ms に対して十分短い。
- 休み始めと再開のたびに、エンジンの修飾キー、単押し、マルチストロークの状態を消し、Windows が押下中とみなす修飾キーを離す。その間も押し続けていた修飾キーは、押し直しが要る。
  - ユーザー修飾キー（無変換など）は、押し続けていると自動リピートが届き、離すまでは押しているものとして扱う。新しく押したキーと区別できず、時間で推測すると、終了直後に押したキーが効かなくなることがあるので、そのままにする（2026-12-23 ユーザー判断）。
  - 押していた長さは、再開後に最初に届いた自動リピートから測る。そこから `tapping_term`（[keymap.md](keymap.md)）以内に、ほかのキーを打たずに離したときだけ、単押しが働く。
- 実機で確かめたこと（2026-12-23、RDP を接続した開発用の PC。キーは同じ PC のプログラムから自前のウィンドウに送った）：
  - 開発版の起動中は開発版の割り当てだけが効き、普段使いにだけある割り当ては元のキーのまま届いた。
  - 開発版の正常終了と強制終了の後は、どちらも普段使いの割り当てが操作なしで効いた。
  - 開発版が送った Shift を押したままにして強制終了しても、Shift は離された。どの場面でも、押されたままのキーは残らなかった。
  - 2 つ目の開発版は終了コード 1 で終わり、先に動いている開発版の窓だけが前に出た。トレイでは紫と青緑のアイコンが並んだ。
  - 接続元のキーボードから RDP 越しに打った場合は、まだ確かめていない。

## 設定とデータの置き場所（2026-12-23 ユーザー判断）

設定は、起動したワークツリーの `config/` から読む（exe では、exe の隣の `config\`）。次の順で最初に見つかった 1 つだけを読み、重ねない。

| 優先 | ファイル | 用途 | 読む側 | git |
| --- | --- | --- | --- | --- |
| 1 | `keymap.dev.yml` | そのワークツリーだけで試す設定 | 開発版だけ | 入れない |
| 2 | `keymap.local.yml` | 自分用の設定。全ワークツリーで共用する | 両方 | 入れない |
| 3 | `keymap.yml` | 既定の設定。個人的な割り当ては書かない | 両方 | 入れる |

```bash
# 新しいワークツリーに、自分用の設定（*.local.*）のリンクが張られるようにする（クローンごとに 1 回）
git config core.hooksPath .githooks
```

- リンクを張るのは `.githooks/post-checkout`。リンクには、Windows の開発者モードか管理者権限が要る。対象は `keymap.local.yml` と `develop.local.toml`。`keymap.dev.yml` はリンクしない。
- 重ねない理由：上のファイルの割り当てが下のファイルの同じキーを隠し、試したつもりで試せていないことが起こるため。
- 書き方は YAML（[keymap.md](keymap.md)）。`.py` の設定は、残っていても見つからないものとして扱う（2026-12-24 決定）。
- `--config` には、`.yml` か `.yaml` のファイルだけを指定できる。ないファイルを指定すると、既定の設定を写して作る（2026-12-24 決定）。
- リポジトリに置く理由：リポジトリの外を参照させず、既定の設定をコードと同じブランチで変えられるようにするため。

クリップボードの履歴（`clipboard.json`）と画面の設定（`settings.json`）は、普段使いは `%LOCALAPPDATA%\keyrein\`、開発版は `%LOCALAPPDATA%\keyrein-dev\` に置く。

- コピーした内容を、AI や `git clean` が触れるリポジトリの中に入れないため。
- `--config` を付けると、普段使いの 2 つは設定ファイルの隣に置く。開発版は、付けても `keyrein-dev` のまま。

### 開発用のコマンドの設定（2026-12-30 ユーザー判断）

`devtools/` のコマンドの設定は、キー割り当てとは別のファイルに書く。keyrein 自身は読まず、exe にも入れない。

| ファイル | 用途 | git |
| --- | --- | --- |
| `config/develop.toml` | 全項目の既定値と説明。個人の PC の情報は書かない | 入れる |
| `config/develop.local.toml` | 自分用。変えたい項目だけを書く | 入れない |

- `develop.local.toml` は、`develop.toml` を項目ごとに上書きする。`keymap.local.yml` と違って重ねるのは、割り当てが隠れる問題がなく、既定値を写さずに済むため。
- `develop.toml` にない項目や、型の違う値はエラーにする。書き間違いに気づかず、既定値のまま動くのを防ぐため。
- 名前を `dev.toml` にしないのは、開発版の割り当ての `keymap.dev.yml` と紛れるため。`settings.toml` にしないのは、アプリの設定に見えるため。

## docstring の様式（2026-12-23 決定）

- keyrein 自身のコードの docstring は Google スタイルで書く。ruff が `pyproject.toml` の `convention` に従って検査する。
- 理由は、Keyhac 由来のコードとそろえるため。API リファレンスを作る lazydocs も Google スタイルの見出しを読むので、`keyrein/` の API を載せることになっても書き直さずに済む。

## テスト

- 基準（2026-12-23、Windows 11 日本語、Python 3.15.3t、`-m "not slow"`）：成功 1923、失敗 0、スキップ 154。
- RDP の切断中と画面のロック中は、`tests/test_win_hook_recovery.py` の `test_the_input_desktop_is_ours_while_the_tests_run` をスキップする。キーの入力がロック画面の側に移り、手元のデスクトップに入力があることを確かめられないため。
- スキップの多くは、実際にキーを送ったり窓を動かしたりする `desktop` のテスト。
- 本物のタイマーを使うテストで、経過時間の下限を確かめない。`threading.Timer` は、`time.perf_counter()` で測ると指定より 1 ms 未満早く終わることがあるため（2026-12-25 に確認、最大 0.34 ms）。長さは偽の時計で確かめる。
- 本家には CI がなく、リリースの前に仮想マシンで全件を実行している（[testing.md](../dev/testing.md)）。

## CI（2026-12-23 決定）

- `.github/workflows/ci.yml` が、PR と `main` への push で、`AGENTS.md` の検証コマンド（lint、型チェック、テスト）を実行する。Python は開発と同じ `.python-version` の版。
- Windows のランナーだけで動かす。対象が Windows だけで、テストの一部も Windows の API を呼ぶため。
- ジョブは 1 つにまとめる。分けると、環境の用意をジョブごとに繰り返し、private リポジトリの実行時間の枠を余分に使うため。
- `ci.yml` では、`desktop` と `slow` のテストを実行しない。`desktop` のテストは、下の手動のワークフローで流す。
- 改行は `.gitattributes`（`* text=auto eol=lf`）で LF に決めている。Git の設定が違う PC やランナーでも、CI に対処を書かずに同じ内容になる（2026-12-23 決定）。
- 初回の結果（2026-12-23、PR #7）：成功 1878、失敗 0、スキップ 151。全体で 3 分 53 秒、うちテストが 3 分 25 秒。
- テストの時間を短くした結果（2026-12-27、#66）：`Test` のステップの中央値は 382 秒から 98 秒になった。変更の前は `main`（`3b54a30`）までの直近 20 回、後は同じコミットの 3 回（108、98、96 秒）。設定を読むたびに、全モジュールのパスを解決し直すのをやめた（[upstream.md](upstream.md#本家と変えている点)）。
- CI が失敗しても、マージは止まらない。GitHub の今のプランでは、private リポジトリにブランチの保護を設定できないため（2026-12-23 に API の応答で確認）。

### `desktop` のテスト（2026-12-25 決定）

`.github/workflows/desktop.yml`（`Desktop tests`）が、`desktop` の印が付いたテストを `windows-latest` で流す。起動は手動だけ。

```bash
# 指定したブランチのコードで desktop のテストを流す
gh workflow run desktop.yml --ref <ブランチ>
```

- PR ごとには流さない。実行時間を余分に使わず、ふだんの CI を遅くしないため。流し忘れると不具合を見逃すが、受け入れる。流す目安は `AGENTS.md` にある。
- `slow` のテストは含めない。メモ帳の版に左右され、開発用の PC と結果がそろわないおそれがあるため。
- ランナーでも、フォーカスを取ってキーを送れる。同じコミットで 3 回流した結果（2026-12-25、イメージは `windows-2025-vs2026`）は次のとおりで、`tests/test_win_send_text.py` の 4 件は 3 回とも成功した。

| 回 | 成功 | 失敗 | スキップ | テストの時間 | ジョブ全体の時間 |
| --- | --- | --- | --- | --- | --- |
| 1 | 115 | 0 | 5 | 41 秒 | 1 分 8 秒 |
| 2 | 115 | 0 | 5 | 41 秒 | 1 分 6 秒 |
| 3 | 115 | 0 | 5 | 44 秒 | 1 分 10 秒 |

- フォーカスを取れないと、失敗ではなくスキップになるテストが多い。結果を見るときは、ログの `SKIPPED` の行の理由も読む。
- 失敗したテストは、原因がランナーの環境なら、ワークフローの `--deselect` で外して下の表に足す。keyrein か Keyhac の不具合なら、外さずに Issue を作る。原因が分からないか、時々だけ失敗するなら、Issue を作ってから外し、その番号をワークフローのコメントに書く。通すために、テストの確認を緩めたり、待ち時間を延ばしたりしない。

ランナーで確かめられないテスト：

| テスト | 理由 | 代わりに確かめる方法 |
| --- | --- | --- |
| `tests/test_win_ime.py` の `TestUnderAnImeLayout`（5 件、スキップ） | 日本語 IME が入っていない。実行のたびに入れると時間がかかり、うまく入るかも分からないので、入れない | `run_on = "ssh"` で流す（下の節） |
| `tests/test_win_start_menu.py` の `TestLive::test_launch_by_display_name_starts_the_application` のうち、電卓の 1 件（`--deselect`） | ランナーは Windows Server で、電卓（ストアアプリ）がスタートメニューにない | 同上 |

### 自分の PC で流す `desktop` のテスト（2026-12-30 決定）

`devtools/desktop_tests/` が、`desktop` のテストを、作業中の PC ではない場所で流す。流し先は[開発用の設定](#開発用のコマンドの設定2026-12-30-ユーザー判断)で選ぶ。

```bash
# 今のコミットで全件を流す（コミットしていない変更は含まない）
uv run -m devtools.desktop_tests
# コミットとテストを選ぶ（--tests は run_on = "ssh" のときだけ）
uv run -m devtools.desktop_tests --ref origin/main --tests tests/test_win_ime.py
```

| `run_on` | 流す場所 | 対象 |
| --- | --- | --- |
| `github`（既定） | 上の `desktop.yml` を起動して待つ。push したブランチだけ | `slow` を除く |
| `ssh` | SSH でつなぐ、自分の Windows の PC。push していないコミットも流せる | `slow` を含む全件 |

- 終了コードは、0 が成功、1 がテストの失敗、2 が流せなかった（理由を `NOT RUN:` に出す）。
- `ssh` の流し先に要るもの：SSH サーバー、サインインしたままの画面、日本語 IME（IME のテストのため）。uv と Python は、初回にホームの `keyrein-desktop` に入る。
- SSH にはデスクトップがないので、流し先にタスク `keyrein-desktop-tests` を登録し、サインイン中の画面で動かす。
- 流し先を GitHub Actions の自前のランナーとしては登録しない。リポジトリを Public にすると、他人の PR のコードが家の中の PC で動くおそれがあるため。
- 流し先と RDP でつないでいるなら、つないだままにしておく。入力が届かないとき（[rdp.md](rdp.md#確かめた事実)）は、コマンドが RDP の窓を表示し直す。
- 流す間は、流し先の `rdpclip.exe` を止める。テストがクリップボードを書き換え、RDP の接続元にも伝わるため。
- 流す間は、流し先に小さな窓を 1 つ開いておく。管理者権限の窓が手前にあると、Windows がマウスの移動を拒むため。テストが自分の窓を閉じると、その後ろにあった窓が手前に来る（2026-12-30 に確認。`tests/test_win_mouse.py` の `test_cursor_pos_and_relative_move` が失敗した）。
- `wait_for_runners` を書くと、流し先を使う GitHub Actions のランナーが空くまで待つ。待つのは始める前だけなので、途中で重なることはある。失敗したときにランナーが動いていれば、空いてから 1 回だけ流し直す。
- `tests/test_win_start_menu.py` の `test_launch_from_an_absolute_path_entry_starts_the_application` は、自分で作ったショートカットを消し損ねることがある。残ると、次の回のショートカットがスタートメニューに出ず、失敗することがある（2026-12-28 に確認）。コマンドが、流す前に残りを消す。
- 結果（2026-12-30、Windows 11、日本語 IME あり、Python 3.15.3t）：132 件のうち成功 128、失敗 0、スキップ 4。全体で約 1 分 10 秒。
  - スキップの 4 件は、`tests/test_win_ime.py` の `TestUnderALayoutWithNoIme`。IME のない配列が要る。GitHub のランナーで流せている。

## 版

- keyrein の版は `VERSION` に書く。最初のリリースは `0.0.1`（2026-12-23 ユーザー判断）。`0.1.0` を、R01〜R06 が動いた版に取っておくため。
- 上げ方：
  - R01〜R06 が動くまでは、変更の種類によらず `0.0.2`、`0.0.3` と上げる。要件を満たす前は、不具合の修正と機能の追加を分ける意味が小さいため。
  - R01〜R06 が動いたら `0.1.0` にする。その後は、不具合の修正は 0.1.1、機能の追加や設定の書き方の変更は 0.2.0 のように上げる。
  - 1.0.0 は、R01〜R07 が実機で安定し、普段使いのキー操作をすべて keyrein でまかなえたとき。
- `keyhac/__init__.py` の `__version__` は元にした Keyhac の版を表す。手では変えず、本家の更新で変わるのに任せる。
- 画面には `keyrein 0.0.1 (Keyhac 2.10.1)` のように両方の版を出す（2026-12-23 決定）。

### リリース（2026-12-23 ユーザー判断）

`main` で `VERSION` が変わると、`.github/workflows/release.yml` が次の順に進める。途中で失敗したら、公開しない。

1. そのコミットにタグ `v<版>` を付ける。すでにあれば動かさない。
2. `exe.yml` が、タグのコミットから zip を作り、起動を確かめる。
3. 下書きのリリースに zip を添付してから公開する（`packaging/release.py`）。

```bash
# 失敗したリリースをやり直す。公開済みなら、タグから作り直して zip だけを差し替える
gh workflow run release.yml --ref main
```

- 一時的な失敗は、上のコマンドでやり直す。下書きが残っていれば、それを使う。
- 公開済みの zip は、新しい zip を別の名前で添付してから、古いものを消して名前を戻す。`gh release upload --clobber` は先に消すので、アップロードに失敗すると zip がなくなるため。
- コードの不具合で失敗したときは、直して `VERSION` を上げ直す。やり直しても、タグの付いた同じコミットが使われるため。
- PR や、`VERSION` が変わらない push ではビルドしない。そのため、PR で exe が壊れても、リリースのときまで気づかない。
- `main` 以外のブランチで手動で実行しても、何もしない。ブランチのコミットにタグが付くのを防ぐため。
- 自動で付く「Source code」には、`.gitattributes` の `export-ignore` に書いたファイルが入らない。README から `docs/spec/` へのリンクは、その中では切れる。

## exe（2026-12-23 決定）

x64 の zip を配る。展開して `keyrein.exe` を実行すれば、Python も uv も要らない。

- 作るのは GitHub Actions（`exe.yml`）。開発用の PC には `cl.exe` がないため。中では、Keyhac の `windows_app/build.ps1` を keyrein 用に直したものを使う。

```powershell
# cl.exe と rc.exe のある PC で作る（windows_app\build\keyrein-<版>-win-x64.zip ができる）
uv sync
powershell -ExecutionPolicy Bypass -File windows_app\build.ps1 -Zip

# 中身と起動を確かめる。キーフックを付けて窓を出すので、keyrein を終了してから実行する
uv run packaging/smoke.py windows_app\build\keyrein-<版>-win-x64.zip
```

- 大きさと時間（2026-12-23、GitHub の `windows-latest`）：zip は 69 MB。ビルドが 38 秒、起動の確認が 9 秒、環境の用意を含む全体が約 1 分 10 秒。
- ランナーでも窓は出る。`uv run keyrein` の窓が、起動から約 2 秒で見つかった（2026-12-23）。
- `VERSION` と同じ版の keyrein が `.venv` に入っていないと、ビルドは失敗する。exe は、同梱したパッケージ情報（dist-info）から版を読むため。
- PyInstaller は使わない。使うと判断したモジュールだけを同梱するので、本家と中身がそろわなくなる。`Sync Python Packages` が使う `python.exe` も入らない。
- `keyhac-mcp-bridge` は同梱するが、使えない（[upstream.md](upstream.md) の「AI 連携」）。外すと `build.ps1` の変更が増え、本家の更新と衝突しやすくなるので残す。

### 設定とデータ

- 設定は、exe の隣の `config\` から、上の「設定とデータの置き場所」と同じ名前と優先順で読む。フォルダごとほかの PC へ写せるようにするため。カレントフォルダには左右されない。
- 普段使いでは、exe の隣に `keymap.yml` があると、それが先に読まれ、`config\` は読まれない。Keyhac のポータブルモードを、ファイル名だけ変えて残している。
- `clipboard.json` と `settings.json` は、ソース版と同じ `%LOCALAPPDATA%` の下に置く。フォルダを写しても、コピーした内容が付いていかない。
- ミューテックスもソース版と同じ。普段使いの exe とソース版の普段使いは同時に起動できず、普段使いの exe はソース版の `--dev` の間は休む。

### 起動の失敗

exe にはコンソールがないので、メッセージボックス `keyrein failed to start` で知らせる。

| 原因 | 終了コード | 出す所 |
| --- | --- | --- |
| `config\keymap.yml` がない、引数の誤り | 2 | `keyrein/launch.py`。C に書くより、pytest で確かめやすい |
| 例外 | 1 | `windows_app/src/launcher.c`。keyrein を import できない場合もあるため。トレースバックを `%LOCALAPPDATA%\keyrein\keyrein-error.log` にも書く |

### 使えないスクリプト

Keyhac のまま残していて、keyrein では使えない：`build.ps1 -Install`、`install_zip.ps1`、`build_msix.ps1`、`Makefile` の Windows 用のターゲット。
