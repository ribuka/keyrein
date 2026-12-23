開発に使う Python、docstring の様式、テストの基準と、版の決まり。

# テストと版

## Python（2026-12-23 決定）

- 開発には、GIL のない Python 3.15 を使う（`.python-version` の `3.15t`）。exe にも同じ版を同梱する。
- 理由は、本家と条件をそろえるため。本家は exe にこの版を同梱し、リリース前のテストもこの版で行う（[packaging.md](../dev/packaging.md)）。`build.ps1` は GIL のある `.venv` を受け付けない。
- GIL がないと、PuiKit は画面を別のスレッドで描く。重い処理がキーフックを待たせにくくなる見込みだが、効果は測っていない。
- 確かめたこと（2026-12-23、Python 3.15.3t）：起動、`config.py` の読み込み、レイヤーと無変換・変換の単押しによるキー変換 11 項目（キーは同じ PC のプログラムから送った）。放置時の CPU は 1 コアの 0.8〜1.6%（起動の直後、12 秒ずつ 4 回）。
- 動く版の範囲（`pyproject.toml` の `requires-python`）は、本家と同じ `>=3.12` のまま変えない。
- uv は 0.14.0 以上が要る（`pyproject.toml` の `required-version`）。古い uv は 3.15 のベータ版を選ぶことがある（0.11.16 で確認）。
- `config.py` で使うライブラリには、GIL のない Python に対応していないものがある。

## docstring の様式（2026-12-23 決定）

- keyrein 自身のコードの docstring は Google スタイルで書く。ruff が `pyproject.toml` の `convention` に従って検査する。
- 理由は、Keyhac 由来のコードとそろえるため。API リファレンスを作る lazydocs も Google スタイルの見出しを読むので、`keyrein/` の API を載せることになっても書き直さずに済む。

## テスト

- 基準（2026-12-23、Windows 11 日本語、Python 3.15.3t、`-m "not slow"`）：成功 1874、失敗 1、スキップ 154。
- 失敗の 1 件は `tests/test_mcp.py::test_the_endpoint_file_is_private_and_complete`。本家のテストが `icacls` の日本語の出力を UTF-8 として読むため（Python 3.15 は UTF-8 が既定）。keyrein の不具合ではない。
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
- exe の説明文（`windows_app/resources/Keyhac.rc` の `FileDescription`）を `keyrein` にする。Windows の設定の「タスク バー」にあるトレイアイコンの一覧は、この説明文を表示しているとみられ、`python.exe` で動かす今は「Python」と出る。
- 版を `keyhac/__init__.py` ではなく `VERSION` から取る。
- `keyrein/` と、keyrein のパッケージ情報（dist-info）を同梱する。起動時に `keyrein.identity` が版をそこから読むので、ないと起動しない。
