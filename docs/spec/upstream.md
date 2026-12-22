Keyhac との関係、Keyhac 由来のコードに手を入れる方針、更新の取り込み方。

# Keyhac（本家）との関係

## 方針（2026-12-22 ユーザー判断）

- 本家 https://github.com/crftwr/keyhac の全履歴を取り込み、更新を取り込み続ける。最初に取り込んだのは `05bb98f`（2.10.1 の 37 コミット後）。
- `keyhac`・`desktop_io` のパッケージ名は変えない。全部を改名すると、ほぼ全ファイルで取り込みのたびに衝突しやすくなるため。
- keyrein に必要なら、Keyhac 由来のコードも直接変える。新しいロジックは `keyrein/` に置き、Keyhac 側には呼び出しだけを足す。
- 利用者に見える名前（アプリ名、exe、アイコン、トレイ、設定フォルダ）は keyrein に変える。まだ変えていない。
- 本家のタグは取り込まない。`v2.0.0` などが keyrein の版のタグと重なるため。
- `LICENSE` と著作権表示を残し、README に Keyhac 由来であることを書く。
- エンジンが本家と大きく離れたら、追従をやめることも考える。

## 本家と変えている点

| 対象 | 本家 | keyrein |
| --- | --- | --- |
| 文書の置き場所 | `doc/` | `docs/`（2026-12-22 ユーザー判断）。本家のサイトの URL は `doc/` のまま |
| `CLAUDE.md`、`.claude/skills/` | Keyhac の開発用の指示 | 外して、自前の `AGENTS.md` に置き換えた |
| ルートの README | 英語の `README.md` と日本語の `README.ja.md` | 日本語の `README.md` だけ（2026-12-22 ユーザー判断） |
| `pyproject.toml` | `keyhac`、版は `keyhac/__init__.py` | `keyrein`、版は `VERSION`。起動コマンドも `keyrein` |

## 更新の取り込み方

```bash
# 本家を登録する（クローンごとに 1 回。タグは取り込まない）
git remote add --no-tags -t main upstream https://github.com/crftwr/keyhac.git

# 作業用のブランチで取り込む
git fetch upstream
# CLAUDE.md と README.md は .gitattributes の指定で、常に自前のものが残る
git -c merge.directoryRenames=true -c merge.ours.driver=true merge --no-ff --no-commit upstream/main

# 本家で変わると戻ってくる、外したファイルを消す
git rm -rfq --ignore-unmatch README.ja.md .claude/skills/keyhac-release .claude/skills/quality-loop

# 本家が足した doc/ への参照を探し、docs/ に直す（本家の URL は直さない）
git grep -nE '(^|[^a-zA-Z0-9_])doc/'
```

- 残った衝突を直し、テストを通してからコミットする。
- `main` へは必ずマージコミットで入れる。スカッシュやリベースをすると、本家との共通の履歴が切れる。
- 本家の `CLAUDE.md` が変わっていたら、コードの決まりに関わる部分だけを `AGENTS.md` に写す。
