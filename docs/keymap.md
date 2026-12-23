設定ファイル（`config/keymap.local.yml`）の書き方。

# キーの割り当て

- 自分用の設定は `config/keymap.local.yml` に書く。最初は `config/keymap.yml` を写して作る。あれば、こちらだけが読まれる。
- トレイのメニューの Edit Config で開き、保存してから Reload Config で反映する。
- 書き間違いがあると、コンソールに行番号と理由がすべて出る。直して反映するまで、前の割り当てが働く。
- 起動したときに書き間違いがあると、割り当てなしで動く。直して反映するまで、クリップボードの履歴もディスクに保存しない。
- 文字コードは UTF-8。

## 例

```yaml
keys:                         # いつも有効な割り当て
  # 単押しで IME を OFF、押している間は Move レイヤー
  Muhenkan: {tap: {ime: off}, hold: {layer: Move}}
  # 単押しで IME を ON
  Henkan: {tap: {ime: on}, hold: {layer: Move}}
  Ctrl-Shift-F1: Win-E

layers:
  Move:                       # 名前は自由
    unlisted: block           # 書いていないキーは何もしない。省略すると、そのまま届く
    keys:
      H: Left
      J: Down
      K: Up
      L: Right
      W: block                # このキーは何もしない
      A: {text: abc}
      T: {date: "%Y-%m-%d"}
      Slash: [Ctrl-Slash, {text: "↓"}]
      Shift-V: Ctrl-V         # Shift を一緒に押したとき
```

## キーの書き方

- 修飾キーは、キーの前に `Ctrl-`、`Shift-`、`Alt-`、`Win-` を付ける。短く `C-`、`S-`、`A-`、`W-` とも書ける。
- 左右を分けるには `LCtrl-`、`RCtrl-` のように書く。
- 大文字と小文字は区別しない。`:` や `,` などの記号は、下の名前で書く。

| キー | 名前 |
| --- | --- |
| 文字、数字 | `A`〜`Z`、`0`〜`9` |
| ファンクションキー | `F1`〜`F24` |
| 移動 | `Left`、`Right`、`Up`、`Down`、`Home`、`End`、`PageUp`、`PageDown` |
| 編集 | `Enter`（`Return`）、`Tab`、`Space`、`Back`、`Delete`、`Insert`、`Escape` |
| 日本語キーボード | `Muhenkan`、`Henkan`、`Kana`（IME を ON）、`Eisu`（IME を OFF） |
| 記号 | `Minus`、`Comma`、`Period`、`Slash`、`Semicolon`、`Colon`、`Atmark`、`Caret`、`OpenBracket`、`CloseBracket`、`BackSlash`、`Yen` |
| 修飾キー | `LCtrl`、`RCtrl`、`LShift`、`RShift`、`LAlt`、`RAlt`、`LWin`、`RWin`、`CapsLock` |
| テンキー | `Num0`〜`Num9`、`Add`、`Subtract`、`Multiply`、`Divide`、`Decimal` |
| そのほか | `PrintScreen`、`Pause`、`ScrollLock`、`Apps`、名前のないキーは仮想キーコードで `(255)` |

## 動作の書き方

| 書き方 | 動作 |
| --- | --- |
| `Ctrl-C` | そのキーを送る |
| `{text: 文字}` | 文字をそのまま入れる。`:` や `#` を含むときは `"…"` で囲む |
| `{date: "%Y-%m-%d"}` | 押した時点の日時を入れる。[書式の一覧](https://docs.python.org/ja/3/library/datetime.html#format-codes) |
| `{ime: on}`、`{ime: off}` | IME を ON、OFF にする。何度押しても同じ状態になる |
| `[…, …]` | 上の動作を、書いた順に続けて行う |
| `block` | 何もしない。キーはアプリに届かない |
| `{tap: …, hold: {layer: 名前}}` | 押している間はレイヤーを有効にし、単押しでは `tap` の動作をする。`tap` は省略できる |

- `{tap: …, hold: …}` は、最上位の `keys` の、修飾キーを付けていないキーにだけ書ける。
- 単押しは、ほかのキーを打たずに離すこと。押していた時間は問わない。間にクリックやホイールの操作があると、単押しにはならない。

## レイヤー

- 4 個まで作れる。1 つのレイヤーを出すキーは 2 個まで。左右の Windows キーは使えない。
- レイヤーの中で Shift、Ctrl、Alt、Win を一緒に押すと、送るキーにも付く。上の例では、無変換 + Shift + H が Shift + 左になる。
  - 文字、日付、IME、続けて行う動作は、修飾キーを押していても同じ動作をする。
  - `Shift-V: Ctrl-V` のように修飾キーを付けて書いた割り当てが優先される。
- 2 つのキーで同じレイヤーを出すときは、そのキー自身もレイヤーの中に書ける。もう一方を押している間に押すと働く。
- 2 つのレイヤーを同時に押している間は、どちらも働かない。
- レイヤーの外の `keys` には、修飾キーは引き継がれない。`H: Left` と書いても、Shift + H は変わらない。

## クリップボードの履歴

```yaml
clipboard_history:
  persist: false              # ディスクに保存しない（既定は true）
  max_items: 1000             # 残す件数
  max_data_size: 10485760     # 1 件の大きさの上限（バイト）
```

## 書けないこと

- 同じキーを 2 回書くこと。`Enter` と `Return` のように、別の名前でも同じキーなら間違いになる。
- Python の処理を呼ぶこと。Python で書いた設定ファイルも読まない。
