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
