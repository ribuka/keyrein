置き換えた決定の記録。今の決定は各領域のファイルにある。

# 過去の決定

## Python 3.13 での開発（2026-12-22 決定、2026-12-23 に置き換え）

- 開発には Python 3.13 を使う（`.python-version`）。
- 本家の exe は、GIL のない Python 3.15 を同梱している。exe を作るときに、どの版を同梱するかを決める。
- 取り込んだ直後の基準（2026-12-22、Windows 11 日本語、Python 3.13、`-m "not slow"`）：成功 1890、失敗 1、スキップ 250。
- 失敗の 1 件は `tests/test_action_authoring_evals.py::test_the_skill_and_its_references_exist`。本家のテストが文字コードを指定せずにファイルを読み、日本語の Windows では cp932 になるため。keyrein の不具合ではない。

置き換えた理由：3.13 は、最初に作った環境の版をそのまま固定したもので、本家の版とは比べていなかった。今の決定は [development.md](development.md) にある。

## macOS 用のコードを残す（2026-12-22 決定、2026-12-23 に置き換え）

- Keyhac の macOS 用のコードは、消すと本家の更新のたびに衝突するので、残して手を入れない。

置き換えた理由：macOS 専用のファイルの衝突は、取り込みの手順でもう一度消せば済み、残す理由としては弱かった。今の決定は [upstream.md](upstream.md) にある。

## 設定とデータを `~/.keyrein` に置く（2026-12-23 に置き換え）

- 本家の `~/.keyhac` を、名前だけ変えて `~/.keyrein` にする。`config.py`、クリップボードの履歴、画面の設定、`extensions/` などを、すべてここに置く。

置き換えた理由：開発版（`--dev`）を足すときに、設定はリポジトリの中に置き、コードと同じブランチで変えられるようにした。コピーした内容はリポジトリに入れたくないので、データは別の場所に分けた。今の決定は [development.md](development.md) にある。

## 読み替えを README に書く（2026-12-23 に置き換え）

- `docs/` の利用者向けの資料は、本家の更新と衝突しやすいので、名前の違いでは書き換えず、読み替えを README に書く。

置き換えた理由：README の「文書」の節に長い段落ができ、リンクの一覧が読みにくくなった。今の決定は [upstream.md](upstream.md) にある。

## 最初の版を 0.1.0 にし、R01〜R06 が動いてからタグを付ける（2026-12-22 決定、2026-12-23 に置き換え）

- keyrein の版は `VERSION` に書き、`0.1.0` から始める。最初のタグは R01〜R06 が動いてから付ける。

置き換えた理由：R07 の確認に使う exe が、R01〜R06 の実装より前に要るようになった。タグは `VERSION` の変更に連動させたので、最初のリリースを `0.0.1` に下げた。今の決定は [development.md](development.md) にある。

## exe は未対応（2026-12-23 決定、同日に置き換え）

`windows_app/` と `Makefile` は Keyhac のまま。開発用の PC にビルド用のツール（`make`、`cl.exe`）が見当たらず、直しても確かめられないため、exe を作るときに次を直す。

- exe とインストーラーの名前、作者。`launcher.c` が使う `~/.keyhac`。
- 設定の置き場所。exe にはソースのフォルダがなく、`config/` を読めない。
- exe の説明文（`windows_app/resources/Keyhac.rc` の `FileDescription`）を `keyrein` にする。Windows の設定の「タスク バー」にあるトレイアイコンの一覧は、この説明文を表示しているとみられ、`python.exe` で動かす今は「Python」と出る。
- 版を `keyhac/__init__.py` ではなく `VERSION` から取る。
- `keyrein/` と、keyrein のパッケージ情報（dist-info）を同梱する。起動時に `keyrein.identity` が版をそこから読むので、ないと起動しない。

置き換えた理由：GitHub Actions のランナーには `cl.exe` があり、ビルドと起動の確認ができるため、zip に関わるところを直した。インストーラーと `Makefile` は Keyhac のまま残した。今の決定は [development.md](development.md) にある。

## 設定は Python で書く（2026-12-22 決定、2026-12-24 に置き換え）

- 設定の書き方（`from keyhac import *`、`define_keytable(app="Keyhac", title="Chooser")`）は変えない。Keyhac の資料をそのまま使えるようにするため。
- ファイルの名前は `config/keymap.dev.py`、`config/keymap.local.py`、`config/keymap.py`。exe の隣に `config.py` を置くと、ポータブルモードになる。

置き換えた理由：割り当ては対応表なのに、`import` や `lambda` が要り、キー名の書き間違いは、そのキーを押すまで分からなかった。GUI での編集にも、プログラムで安全に書き換えられる形式が要る。今の決定は [keymap.md](keymap.md) にある。

## 開発版の終了後に離したキーは、いつも単押しにする（2026-12-23 ユーザー判断、2026-12-24 に置き換え）

- 開発版が終わった後も押し続けていたユーザー修飾キー（無変換など）は、ほかのキーを打たずに離すと、単押しが働く。

置き換えた理由：単押しに時間の上限（`tapping_term`）を足したので、再開後に長く押していたキーは、単押しとみなさなくなった。今の決定は [development.md](development.md) にある。
