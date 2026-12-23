テストの基準と、版の決まり。

# テストと版

## Python（2026-12-22 決定）

- 開発には Python 3.13 を使う（`.python-version`）。
- 本家の exe は、GIL のない Python 3.15 を同梱している。exe を作るときに、どの版を同梱するかを決める。

## テスト

- 取り込んだ直後の基準（2026-12-22、Windows 11 日本語、Python 3.13、`-m "not slow"`）：成功 1890、失敗 1、スキップ 250。
- 失敗の 1 件は `tests/test_action_authoring_evals.py::test_the_skill_and_its_references_exist`。本家のテストが文字コードを指定せずにファイルを読み、日本語の Windows では cp932 になるため。keyrein の不具合ではない。
- スキップの多くは、実際にキーを送ったり窓を動かしたりする `desktop` のテストと、macOS のテスト。
- CI はまだない。本家にもなく、本家はリリースの前に仮想マシンで全件を実行している（[testing.md](../dev/testing.md)）。

## 版（2026-12-22 決定）

- keyrein の版は `VERSION` に書き、`0.1.0` から始める。最初のタグは R01〜R06 が動いてから付ける。
- `keyhac/__init__.py` の `__version__` は元にした Keyhac の版を表す。手では変えず、本家の更新で変わるのに任せる。
- 不具合の修正は 0.1.1、機能の追加や設定の書き方の変更は 0.2.0 のように上げる。1.0.0 は、R01〜R07 が実機で安定し、普段使いのキー操作をすべて keyrein でまかなえたとき。
- 画面には `keyrein 0.1.0 (Keyhac 2.10.1)` のように両方の版を出す（2026-12-23 決定）。

## exe（未対応）

`windows_app/` と `Makefile` は Keyhac のまま。開発用の PC にビルド用のツール（`make`、`cl.exe`）が見当たらず、直しても確かめられないため、exe を作るときに次を直す（2026-12-23 決定）。

- exe とインストーラーの名前、作者、アイコン。`launcher.c` が使う `~/.keyhac`。
- 版を `keyhac/__init__.py` ではなく `VERSION` から取る。
- `keyrein/` と、keyrein のパッケージ情報（dist-info）を同梱する。起動時に `keyrein.identity` が版をそこから読むので、ないと起動しない。
