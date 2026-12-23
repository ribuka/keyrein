Keyhac との関係、Keyhac 由来のコードに手を入れる方針、更新の取り込み方。

# Keyhac（本家）との関係

## 方針（2026-12-22 ユーザー判断）

- 本家 https://github.com/crftwr/keyhac の全履歴を取り込み、更新を取り込み続ける。最初に取り込んだのは `05bb98f`（2.10.1 の 37 コミット後）。
- `keyhac`・`desktop_io` のパッケージ名は変えない。全部を改名すると、ほぼ全ファイルで取り込みのたびに衝突しやすくなるため。
- keyrein に必要なら、Keyhac 由来のコードも直接変える。新しいロジックは `keyrein/` に置き、Keyhac 側には呼び出しだけを足す。
- 利用者に見える名前は keyrein にする。名前は `keyrein/identity.py` に置き、Keyhac 側はそれを読む（2026-12-23 決定）。exe とアイコンはまだ Keyhac のまま（[development.md](development.md)、[overview.md](overview.md)）。
- 設定の書き方（`from keyhac import *`、`define_keytable(app="Keyhac", title="Chooser")`）は変えない。Keyhac の資料をそのまま使えるようにするため。
- `docs/` の利用者向けの資料は書き換えない。本家の更新と衝突しやすいので、読み替えを README に書く。ひな形の `_config.py`、MCP のツールの説明、`keyhac/skills/` は、利用者や AI がそのとおりに動くので書き換える。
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

## 本家と変えている点

| 対象 | 本家 | keyrein |
| --- | --- | --- |
| 文書の置き場所 | `doc/` | `docs/`（2026-12-22 ユーザー判断）。本家のサイトの URL は `doc/` のまま |
| `CLAUDE.md`、`.claude/skills/` | Keyhac の開発用の指示 | 外して、自前の `AGENTS.md` に置き換えた |
| ルートの README | 英語の `README.md` と日本語の `README.ja.md` | 日本語の `README.md` だけ（2026-12-22 ユーザー判断） |
| 名前とフォルダ | `Keyhac`、`~/.keyhac` | `keyrein`、`~/.keyrein`。二重起動を防ぐ名前も別なので、Keyhac と同時に起動できてしまう |
| Keyhac 1.x の設定を取り込む案内 | 初回の起動で出す | 出さない（`keyhac/main.py` から呼び出しを外した） |
| `CONTRIBUTING.md`、`SECURITY.md`、Issue のテンプレート | Keyhac の窓口 | keyrein 用の日本語 |
| `PRIVACY.md` | Keyhac の作者名義の方針 | 外した。Microsoft Store 用で、連絡先も Keyhac の作者のため |
| `pyproject.toml` | `keyhac`、版は `keyhac/__init__.py` | `keyrein`、版は `VERSION`。起動コマンドも `keyrein` |

## 更新の取り込み方

```bash
# 本家を登録する（クローンごとに 1 回。タグは取り込まない）
git remote add --no-tags -t main upstream https://github.com/crftwr/keyhac.git

# 作業用のブランチで取り込む
git fetch upstream
# .gitattributes に書いたファイルは、常に自前のものが残る
git -c merge.directoryRenames=true -c merge.ours.driver=true merge --no-ff --no-commit upstream/main

# 本家で変わると戻ってくる、外したファイルを消す
git rm -rfq --ignore-unmatch README.ja.md PRIVACY.md .claude/skills/keyhac-release .claude/skills/quality-loop

# 本家が足した doc/ への参照を探し、docs/ に直す（本家の URL は直さない）
git grep -nE '(^|[^a-zA-Z0-9_])doc/'

# 画面に出る文字列に Keyhac の名前が増えていないか見る（~/.keyhac はテストが見つける）
git diff HEAD -- 'keyhac/*.py' | grep -E '^\+.*Keyhac'
```

- 残った衝突を直し、テストを通してからコミットする。
- `main` へは必ずマージコミットで入れる。スカッシュやリベースをすると、本家との共通の履歴が切れる。
- 本家の `CLAUDE.md` が変わっていたら、コードの決まりに関わる部分だけを `AGENTS.md` に写す。
