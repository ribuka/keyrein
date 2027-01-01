Keyhac との関係、Keyhac 由来のコードに手を入れる方針、更新の取り込み方。

# Keyhac（本家）との関係

## 方針（2026-12-22 ユーザー判断）

- 本家 https://github.com/crftwr/keyhac の全履歴を取り込み、更新を取り込み続ける。最初に取り込んだのは `05bb98f`（2.10.1 の 37 コミット後）。
- `keyhac`・`desktop_io` のパッケージ名は変えない。全部を改名すると、ほぼ全ファイルで取り込みのたびに衝突しやすくなるため。
- keyrein に必要なら、Keyhac 由来のコードも直接変える。新しいロジックは `keyrein/` に置き、Keyhac 側には呼び出しだけを足す。
- 利用者に見える名前は keyrein にする。名前は `keyrein/identity.py` に置き、Keyhac 側はそれを読む（2026-12-23 決定）。exe のファイル情報は `windows_app/resources/Keyhac.rc` に書く。
- アイコンは Keyhac のものを使わず、自作の `art/icon.svg` から作る（2026-12-23 決定）。ファイル名は `keyhac.ico` のまま。
- `docs/` の利用者向けの資料は、本家の更新と衝突しやすいので、名前の違いでは書き換えず、読み替えを [installation.ja.md](../installation.ja.md#keyhac-の資料の読み替え) と英語版に書く。この 2 つは keyrein 用に書き直してあり、README は短く保ちたいため。本家の配布物や窓口へ案内するところだけ直す（2026-12-23 決定）。MCP のツールの説明、`keyhac/skills/` は、利用者や AI がそのとおりに動くので書き換える。
- 本家のタグは取り込まない。`v2.0.0` などが keyrein の版のタグと重なるため。
- `LICENSE` と著作権表示を残し、README に Keyhac 由来であることを書く。
- エンジンが本家と大きく離れたら、追従をやめることも考える。
- src 構成にはしない（2026-12-23 ユーザー判断）。`keyhac/` と `desktop_io/` を移すと、パスを書いたファイルまで変わり、本家の更新と衝突しやすくなるため。追従をやめるなら、そのときに考え直す。

## `desktop_io/` の切り出し（2026-12-22、本家 #398）

- 本家は `desktop_io/` を消し、別パッケージ [desktop-io](https://github.com/crftwr/desktop-io) に依存するようにした。同じ作者の別アプリ Yorozu でも使うため。
- これを含む更新は、まだ取り込まない。R01〜R06 の実装後に、`desktop_io/`（キーフックを含む）を直す必要があったかを見て、次から選ぶ（2026-12-23 ユーザー判断）。
  - desktop-io をそのまま使う。直さずに済むなら、これが一番手間が少ない。
  - desktop-io もフォークする。追従するリポジトリが 2 つになる。
  - 今の `desktop_io/` を残す。本家の修正は手作業で移すことになる。
- `feef909` を取り込む試算では、`desktop_io/` の 14 ファイルと `tests/test_win_ime.py` が衝突した。`desktop_io/` 側で変えたのは `doc/` から `docs/` への参照だけなので、上の 2 つを選ぶなら本家に合わせて消してよい。
- その後、設定の YAML 化（#24、#25）で、`desktop_io/` に次を足した（2026-12-24）。どれも小さく、「そのまま使う」を選ぶなら、本家に提案するか `keyrein/` に移すことになる。
  - `InputHook.is_pressed`：Windows がキーを押下中とみなしているか。
  - `InputHook.send_failures`：送ったキーか文字を、Windows が全部は受け取らなかった回数。
  - `ImeProvider.for_current_window`：今の入力先に固定した IME。
  - `Window.request_minimize`：相手を待たない最小化。
  - `KeyCondition` の表記：両側を押す条件を `LCtrl-RCtrl-K` と書く。

## macOS 用のコードの削除（2026-12-23 ユーザー判断、同日に実施）

- macOS 専用の 53 ファイル、約 1 万行を消した。消したものは、下の手順の 2 つ目の `git rm` にある。
- Windows と共通のファイルに混ざった macOS 用の処理は残す。Windows では動かず、消すと Windows 用の修正とも衝突しやすくなるため。
  - そのため、`sys.platform == "darwin"` のときの処理、`Makefile` の macOS 用のターゲット、`docs/dev/` の説明には、消したファイルへの参照が残っている。
  - 直したのは、消したことで Windows で動かなくなる所だけ。`pyproject.toml` のパッケージの一覧、`tools/make_icons.py` の出力先、`tests/` の一部、`examples/actions/README.md` のコマンドとリンク。
- 本家は 90 日間の 440 コミットのうち 63 件で、macOS 専用のファイルを変えていた（2026-12-23 に集計）。更新を取り込むと衝突するが、下の `git rm` で片付く。
- 試しに取り込んで確かめた（2026-12-23）。#398 の直前（`e3e5f06`）までなら、衝突は macOS 専用の 2 ファイルだけで、`git rm` の後は残らない。`feef909` までなら、macOS 専用の衝突は消え、`desktop_io/` の切り出しによるもの（`pyproject.toml` と `tests/test_ime.py` を含む）が残る。

## 本家と変えている点

| 対象 | 本家 | keyrein |
| --- | --- | --- |
| 文書の置き場所 | `doc/` | `docs/`（2026-12-22 ユーザー判断）。本家のサイトの URL は `doc/` のまま |
| `CLAUDE.md`、`.claude/skills/` | Keyhac の開発用の指示 | 外して、自前の `AGENTS.md` に置き換えた |
| ルートの README | 英語の `README.md` と日本語の `README.ja.md` | 日本語の `README.md` だけ（2026-12-22 ユーザー判断） |
| 名前 | `Keyhac` | `keyrein`。二重起動を防ぐ名前も別なので、Keyhac と同時に起動できてしまう |
| 設定とデータの置き場所 | どちらも `~/.keyhac` | 設定はワークツリーか exe の隣の `config/`、データは `%LOCALAPPDATA%`（[development.md](development.md)） |
| 設定の書き方 | Python（`config.py`） | YAML（[keymap.md](keymap.md)、2026-12-24 ユーザー判断）。Python の設定を読むコードは、本家のテストが使うので残し、利用者の入口からは届かないようにした。ひな形の `keyhac/_config.py` もテスト用に残る |
| `--dev` | ない | 普段使いを休ませて開発版を試す（[development.md](development.md)）。Keyhac 側に足したのは、`Keymap._on_key_event()` の先頭の判定と、名前やアイコンを受け取る引数 |
| AI 連携（MCP サーバー） | トレイとコンソールにスイッチがある | スイッチを出さず、設定から呼んでも起動しない（2026-12-23 ユーザー判断）。理由は下の「AI 連携」 |
| コンソールの定期処理（約 0.1 秒ごと） | PuiKit のアニメーション用の tick に常駐で登録する | PuiKit のタイマーで繰り返す（`keyrein/repeat.py`、2026-12-23）。PuiKit の Windows 版は、tick が 1 つでもあるとウィンドウ全体を毎秒 60 回描き直すため。PuiKit が macOS 版と同じく tick だけでは描き直さなくなれば、本家の形に戻せる |
| 設定を読むときの、モジュールのパスの解決 | 読むたびに、読み込み済みの全モジュールのパスを `os.path.realpath` で 2 回ずつ解決する | 一度解決したパスは、終了するまで覚えておく（`keyrein/module_path.py`、2026-12-27）。設定を読む時間のほとんどがこの解決で、テストと CI も遅くしていたため（[development.md](development.md#ci2026-12-23-決定)）。起動中に `extensions/` の中のリンクを張り替えたときは、再起動しないと正しく読み直せない。`extensions/` のフォルダ自体と `sys.path` は、本家と同じく毎回解決する |
| トレイのメニュー | 設定は `Reload Config` で読み直す | 保存したら読み直す `Reload Config on Save` を足した（[keymap.md](keymap.md#保存したら反映する2026-12-25-決定)）。Keyhac 側に足したのは、`install_tray` の引数と項目、`keyhac/main.py` での組み立て。Quit の上に版の項目も足した（[development.md](development.md#版)） |
| コンソールの最小化 | デスクトップの左下に小さなタイトルバーが残る（タスクバーにボタンを出さないツールウィンドウに対する Windows の動作） | × と同じくトレイに隠す（2026-12-23 ユーザー判断）。`window.minimize()` などコードからの最小化も同じ。`keyrein/minimize_to_tray.py` |
| Keyhac 1.x の設定を取り込む案内 | 初回の起動で出す | 出さない（`keyhac/main.py` から呼び出しを外した） |
| `SECURITY.md`、Issue のテンプレート | Keyhac の窓口 | keyrein 用の日本語 |
| `CONTRIBUTING.md` | Keyhac の開発への参加方法 | 外した（2026-12-23 ユーザー判断）。`AGENTS.md` と README に同じことが書いてあるため |
| `docs/installation*.md` | 本家の配布物の入れ方 | keyrein 用に書き直した |
| `docs/ai-integration*.md` | スキルを本家のリリースから入れる | このリポジトリで `tools/build_skill_bundle.py` を実行して作る。本家のものは `~/.keyhac` を操作するため |
| 本家のサイト用のファイルと `docs/images/` | ある | 外した。Keyhac のバナーと画面の画像のため |
| macOS 専用のファイル | ある | 外した（上の「macOS 用のコードの削除」） |
| `PRIVACY.md` | Keyhac の作者名義の方針 | 外した。Microsoft Store 用で、連絡先も Keyhac の作者のため |
| exe（`windows_app/` の `build.ps1`、`launcher.c`、`Keyhac.rc`） | 名前と版は Keyhac。起動引数と終了コードを捨てる | 名前と版は keyrein。`keyrein/`、パッケージ情報、既定の設定を同梱し、引数と終了コードを渡す（[development.md](development.md)）。ファイル名は `Keyhac.rc` などのまま |
| `.gitattributes`、CI、リリース | リリースは手元で作る | 改行を LF にそろえ、GitHub Actions でテストとリリースをする |
| `pyproject.toml` | `keyhac`、版は `keyhac/__init__.py` | `keyrein`、版は `VERSION`。起動コマンドも `keyrein` |

### AI 連携（2026-12-23 ユーザー判断）

- 本家の AI 連携は、ほかのアプリの操作を自動化するスクリプトを AI に書かせるためのもので、keyrein の要件（R01〜R07）では使わない。キーの割り当ては、AI が `config/` のファイルを直接編集すれば変えられる。
- コードは残す。本家が 3 か月に 32 回 `keyhac/mcp/` を変えていて、消すと更新の取り込みで衝突しやすくなるため。
- 使えるようにするには `keyrein/features.py` の `AI_INTEGRATION` を `True` にする。その前に、接続情報の `mcp.json` の置き場所を決める。今のコードは設定ファイルの隣（`config/`）に置くので、次の問題がある。
  - リポジトリの場所によっては、ほかの Windows ユーザーが中のトークンを読める。
  - 普段使いと開発版が、同じファイルを書き、止まるときに消す。
- 使えるようにする前に、YAML の設定にも対応させる。今の MCP のツールと `keyhac/skills/` は、Python の設定を読み書きする前提で作られている。

## 更新の取り込み方

```bash
# 本家を keyhac という名前で登録する（クローンごとに 1 回。タグは取り込まない）
git remote add --no-tags -t main keyhac https://github.com/crftwr/keyhac.git
# 本家に push できないようにし、gh の相手を keyrein にする
# （しないと、gh で作る Issue や PR が本家に出ることがある）
git remote set-url --push keyhac DISABLED_do_not_push_to_keyhac
gh repo set-default ribuka/keyrein

# 作業用のブランチで取り込む
git fetch keyhac
# .gitattributes に書いたファイルは、常に自前のものが残る
git -c merge.directoryRenames=true -c merge.ours.driver=true merge --no-ff --no-commit keyhac/main

# 本家で変わると戻ってくる、外したファイルを消す
git rm -rfq --ignore-unmatch README.ja.md CONTRIBUTING.md PRIVACY.md _config.yml _layouts docs/images docs/config-py-template.md .claude/skills/keyhac-release .claude/skills/quality-loop

# macOS 専用のファイルを消す（本家が新しく足したものも消えるように、フォルダとパターンで書く）
git rm -rfq --ignore-unmatch desktop_io/platform/mac keyhac/platform/mac macos_app examples/actions/mac 'tests/test_mac_*.py' 'tools/mac_*.py' art/MenuExtraTemplate.svg 'keyhac/ui/assets/MenuExtra*.png' keyhac/ui/assets/keyhac.icns

# 本家が足した doc/ への参照を探し、docs/ に直す（本家の URL は直さない）
git grep -nE '(^|[^a-zA-Z0-9_])doc/'

# 画面に出る文字列に Keyhac の名前が増えていないか見る（~/.keyhac はテストが見つける）
git diff HEAD -- 'keyhac/*.py' | grep -E '^\+.*Keyhac'
```

- リモートの名前を `upstream` にしない（2026-12-23 決定）。Orca は `upstream` という名前のリモートを `origin` より優先し、チャットの `#7` を本家の Issue へのリンクにした。Orca の画面で作る Issue も、本家に出るおそれがある。
  - すでに `upstream` で登録したクローンでは、`git remote rename upstream keyhac` を実行する。リンク先が変わらないときは、Orca のアプリを再起動する（スマホのアプリは、再起動で直った）。
- 本家のコミットには `Fixes #377` のような記述がある。GitHub の `main` に push すると、keyrein の同じ番号の Issue が閉じることがあるので、push の後に閉じた Issue を見直す。
- 残った衝突を直し、テストを通してからコミットする。
- `main` へは必ずマージコミットで入れる。スカッシュやリベースをすると、本家との共通の履歴が切れる。
- 本家の `CLAUDE.md` が変わっていたら、コードの決まりに関わる部分だけを `AGENTS.md` に写す。
