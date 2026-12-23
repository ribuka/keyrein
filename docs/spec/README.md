keyrein の設計の決定と確かめた事実の記録。領域ごとのファイルに分けている。

# keyrein 仕様

Python で設定を書く、Windows 用のキーボードカスタマイズアプリ。RDP の接続元と接続先の両方で使えることを目指す。

## ファイル

| ファイル | 中身 | いつ読むか |
| --- | --- | --- |
| [overview.md](overview.md) | 必須要件、受け入れテスト、開発の段階、未決定の点 | 要件や前提を確かめるとき。未決定の点を足すとき |
| [rdp.md](rdp.md) | 接続元と接続先の分担、RDP で確かめた事実と仮説 | キーの取得・送出や IME を変えるとき。RDP で試すとき |
| [upstream.md](upstream.md) | Keyhac との関係、手を入れる方針、更新の取り込み方 | Keyhac 由来のコードを変えるとき。本家の更新を取り込むとき |
| [development.md](development.md) | 開発に使う Python、開発版（`--dev`）の起動、設定とデータの置き場所、docstring の様式、テストの基準、CI、版の決まり、リリース、exe の作り方 | 環境を作るとき。keyrein を起動して試すとき。設定ファイルの場所を変えるとき。docstring を書くとき。テストを実行するとき。CI を変えるとき。版を上げるとき。exe やリリースを変えるとき |
| [history.md](history.md) | 置き換えた過去の決定 | 決定が変わった経緯を知りたいとき |

- `docs/` のここ以外は Keyhac から引き継いだ資料。設定の書き方は [configuration.ja.md](../configuration.ja.md)、内部の設計は [dev/](../dev/README.md) にある。
