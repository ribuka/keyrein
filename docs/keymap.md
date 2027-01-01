設定ファイル（`config/keymap.local.yml`）の書き方。

# キーの割り当て

- 自分用の設定は `config/keymap.local.yml` に書く。最初は `config/keymap.yml` を写して作る。あれば、こちらだけが読まれる。
- トレイのメニューの Edit Config で開き、保存してから Reload Config で反映する。
- 保存するだけで反映するには、同じメニューの Reload Config on Save にチェックを付ける。結果は、入力位置の近くに短く出る。
  - 起動したときに選ばれた 1 つのファイルだけを見る。Ctrl などの修飾キーやレイヤーのキーを押している間は、離すまで待つ。
  - エディターの自動保存を使っていると、書きかけの内容も反映する。とくに [`clipboard_history`](#クリップボードの履歴) の `persist` や `max_items` は、書きかけの値で履歴が消えることがある。
- 書き間違いがあると、コンソールに行番号と理由がすべて出る。直して反映するまで、前の割り当てが働く。
- 既定の設定（`config/keymap.yml`）は、書ける動作の見本を兼ねる。左 Win がレイヤーのキーになるなど、ふつうの Windows と変わるところは[既定の設定で変わるキー](#既定の設定で変わるキー)にある。
- 起動したときに書き間違いがあると、割り当てなしで動く。直して反映するまで、クリップボードの履歴も記録しない。前に保存した履歴は残る。
- 文字コードは UTF-8。

## 例

```yaml
keys:                         # いつも有効な割り当て
  # 単押しで IME を OFF、押している間は Move レイヤー
  Muhenkan: {tap: {ime: off}, hold: {layer: Move, immediately: true}}
  # 単押しで IME を ON
  Henkan: {tap: {ime: on}, hold: {layer: Move, immediately: true}}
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
| `{text: 文字}` | 文字をそのまま入れる。300 文字まで。`:` や `#` を含むときは `"…"` で囲む |
| `{date: "%Y-%m-%d"}` | 日時を入れる。[書式の一覧](https://docs.python.org/ja/3/library/datetime.html#format-codes) |
| `{ime: on}`、`{ime: off}` | IME を ON、OFF にする。何度押しても同じ状態になる |
| `[…, …]` | 上の動作を、書いた順に、間隔を空けて行う（[続けて行う動作](#続けて行う動作)） |
| `{wait: 300}` | 次の動作までの待ち（ミリ秒）。`[…, …]` の中にだけ書ける |
| `block` | 何もしない。キーはアプリに届かない |
| `{ime: toggle}` | IME が ON なら OFF に、OFF なら ON にする。押し続けても 1 回だけ。状態が分からないときは何もせず、コンソールに出す |
| `{then: {C: Ctrl-C, V: Ctrl-V}}` | 2 打目のキーを待つ。待っている間、`Main: X` のように名前が出る |
| `{show: …}` | 一覧の窓を開く（[一覧の窓](#一覧の窓)） |
| `{move_window: left, distance: 20}` | 前面のウィンドウを動かす。向きは `left`、`right`、`up`、`down`。`distance` はピクセル数か、ほかのウィンドウか画面の端まで動く `to_edge`。省略すると 10 |
| `{snap_window: left}` | 前面のウィンドウを画面の半分にそろえる。`left`、`right`、`top`、`bottom`、画面全体の `full` |
| `minimize_window` | 前面のウィンドウを最小化する |
| `{activate_window: "chrome"}` | そのアプリのウィンドウを前に出す |
| `{activate_app: "chrome", launch: chrome.exe}` | 前に出す。もう前にあれば次のウィンドウへ移り、なければ `launch` を起動する。`reverse: true` を足すと、逆の順に移る。`launch` と `reverse` は省略できる |
| `record_macro`、`play_macro` | キー入力の記録の開始と終了、再生 |
| `{balloon: 文字}` | 文字を 2 秒間、入力位置の近くに出す |
| `report_caret` | 入力位置をどう読み取ったかをコンソールに出す。窓の開く位置がおかしいときに使う |
| `{tap: …, hold: {layer: 名前}}` | 押している間はレイヤーを有効にし、単押しでは `tap` の動作をする。どちらかが決まるまで待つ（[単押しと hold の決め方](#単押しと-hold-の決め方)）。`tap` は省略できる |
| `{tap: …, double_tap: …}` | 続けて 2 回押すと `double_tap`、1 回だけなら `tap` の動作をする（[ダブルタップ](#ダブルタップ)） |
| `{tap: …}` | 修飾キーだけに書ける。単押しでは `tap` の動作をし、押している間は元の修飾キーのまま働く |

- `text` と `date` の半角のハイフン（`-`）は、IME が ON でも半角のまま入る。送る間だけ IME を OFF にし、ON に戻す。Microsoft IME で確かめた。IME の状態が分からないアプリでは、`ー` になることがある。
- `then` の 2 打目は、書いたとおりに押したときだけ働く。レイヤーのキーは離してから押す。書いていないキーを押すと、待つのをやめる。そのキーはアプリに届かない。2 打目には、`RCtrl` のような修飾キーだけのキーと、レイヤーを出すキーは書けない（`Ctrl-C` は書ける）。`then` の中に `then` も書けない。
- アプリの名前は、exe の名前から `.exe` を除いたもの。`"code|chrome"` のように `|` で並べられ、`*` は何文字にでも合う。大文字と小文字は区別しない。
- `hold` は、最上位の `keys` の、修飾キーを付けていないキーにだけ書ける。
- `Shift-RCtrl: {tap: …}` のように、修飾キーを先に押しておく単押しも書ける。
- 単押しは、ほかのキーを打たずに、200 ミリ秒以内に離すこと。時間は [`settings`](#動作の調整) で変えられ、[キーごとにも書ける](#キーごとの時間)。間にクリックやホイールの操作があると、単押しにはならない。
- `{tap: …}` を書いた Alt や Win を長く押して離すと、割り当てのないときと同じく、メニューが開くことがある。

## 続けて行う動作

```yaml
keys:
  F1: [Ctrl-Slash, Down]                                 # 30 ミリ秒空けて送る
  F2: [Win-R, {wait: 300}, {text: notepad}, Enter]       # 窓が開くのを待つ
```

- 中に書けるのは、キー、`text`、`date`、`ime: on`、`ime: off`、`wait` だけ。
- 動作と動作の間は、30 ミリ秒空ける。続けて送ると、キーが欠けるアプリがあるため。[`settings`](#動作の調整) で変えられる。
- `wait` を書いたところは、その時間だけ待つ。0〜10000 の整数。続けて書いた `wait` は足し合わせる。先頭にも末尾にも書ける。`wait` だけの `[…]` は書けない。
- `text` は、並べた分を合わせて 300 文字まで。絵文字の多くは 2 文字と数える。長い文は [`snippets`](#一覧の窓) に書く。
- `date` は、それを入れる時点の日時になる。
- 送っている途中に、
  - 別の `[…, …]` のキーを押すと、前の分が終わってから、押した順に送る。
  - ほかのキーを打つと、すぐに届く。送っている動作の間に混ざることがある。
  - Esc を押すと、残りをやめる。Esc はアプリにも届く。
  - 設定を読み直したり、RDP の画面に移ったりすると、残りをやめる。ほかのウィンドウに移っただけなら、残りはそこに届く。
- キーを押し続けると、押している間くり返す。1 回だけにするには、[`settings`](#動作の調整) の `repeat_while_held` を `false` にする。
- `play_macro` で再生したときは、間隔を空けず、`wait` もしない。

## ダブルタップ

```yaml
keys:
  Muhenkan: {hold: {layer: Move}}

layers:
  Move:
    keys:
      P: {double_tap: PrintScreen}            # 1 回だけなら何もしない
      O: {tap: End, double_tap: Ctrl-End}     # 1 回なら End
```

- 1 回目を押してから 200 ミリ秒以内に、もう一度押すこと。時間は [`settings`](#動作の調整) で変えられ、[キーごとにも書ける](#キーごとの時間)。
- `double_tap` は、2 回目を押した時点で動作する。`tap` は、2 回目が来ないと分かるまで待つので、その時間だけ遅れる。その前に別のキーを押すと、すぐに `tap` の動作をしてから、そのキーが働く。
- 3 回目は、新しい 1 回目として数える。
- 1 回目を押し続けると `tap`、2 回目を押し続けると `double_tap` の動作を繰り返す。
- 最上位の `keys`、レイヤーの `keys`、`apps` の中の `keys` に書ける。`Shift-P` のように、修飾キーを付けたキーにも書ける。
- `tap` と `double_tap` には、`block` のほかの、キーに書ける動作を書ける。
- 修飾キーだけのキー、レイヤーを出すキー、`then` の 2 打目には書けない。

## レイヤー

- 4 個まで作れる。1 つのレイヤーを出すキーは 2 個まで。
- Windows キーも使える。Win+E などのショートカットは効かなくなる。Win+L（画面のロック）と Win+G（Game Bar）は Windows が先に受け取るので、そのまま働く。
- レイヤーの中で Shift、Ctrl、Alt、Win を一緒に押すと、送るキーにも付く。上の例では、無変換 + Shift + H が Shift + 左になる。
  - 文字、日付、IME、続けて行う動作は、修飾キーを押していても同じ動作をする。
  - `Shift-V: Ctrl-V` のように修飾キーを付けて書いた割り当てが優先される。
- 2 つのキーで同じレイヤーを出すときは、そのキー自身もレイヤーの中に書ける。もう一方を押している間に押すと働く。
- 2 つのレイヤーを同時に押している間は、どちらも働かない。
- レイヤーの外の `keys` には、修飾キーは引き継がれない。`H: Left` と書いても、Shift + H は変わらない。

### 単押しと hold の決め方

```yaml
keys:
  Space: {tap: Space, hold: {layer: Move}}                             # 決まるまで待つ
  Muhenkan: {tap: {ime: off}, hold: {layer: Move, immediately: true}}  # 待たない
  Henkan: {hold: {layer: Number}}                                      # tap がないので、待たない

layers:
  Move: {keys: {H: Left}}
  Number: {keys: {J: 1}}
```

`tap` と `hold` を書いたキーは、次のどれかが起きるまで、どちらの動作もせずに待つ。スペースや文字キーを兼用しても、速く打ったときに文字が化けない。

| 先に起きたこと | 決定 |
| --- | --- |
| そのキーを、200 ミリ秒以内に離した | 単押し |
| 後から押したほかのキーを、先に離した | hold |
| 200 ミリ秒を超えた | hold |
| クリックかホイールの操作をした | hold |

- 上の例でスペースと H を続けて打つと、スペースを先に離せばスペースと h、H を先に離せば左になる。
- 時間は [`settings`](#動作の調整) の `tapping_term` で変えられ、[キーごとにも書ける](#キーごとの時間)。
- 待っている間に打ったキーは、決まった後で、打った順に届く。遅れは、最長でこの時間。
- 無変換のように文字を出さないキーには、`hold` の中の `immediately: true` が向く。押した瞬間からレイヤーが有効になり、待つ間の遅れがない。書けるのは、`tap` もあるキーだけ。省略すると `false`。
- 待つキーの `tap` がキーを送る動作なら、押している Shift、Ctrl、Alt、Win も付く。`tap: Space` なら、Shift を押しながら打つと Shift + スペースになる。文字、日付、IME、続けて行う動作の `tap` は、修飾キーを押していると働かない。
- 待つキーを押し続けると hold になるので、`tap` の動作はくり返さない。
- ほかのレイヤーを出している間は、`tap` は働かない。レイヤーの中で使うには、そのレイヤーに割り当てを書く。
- 決まる前に設定を読み直したり、RDP の画面に移ったりすると、待つのをやめ、待っている間に打ったキーも捨てる。

## キーの入れ替え

```yaml
replace:
  RAlt: Apps                  # 右 Alt をメニューキーとして扱う
  RWin: (255)                 # 右 Win を何もしないキーにする
```

- ほかのすべての割り当てより先に働く。上の例では、`keys` に `Apps` の割り当てを書くと、右 Alt でも働く。
- 左右とも、修飾キーを付けずにキーを 1 つ書く。

## アプリごとの割り当て

```yaml
keys:
  LWin: {hold: {layer: Main}}

layers:
  Main:
    keys:
      K: Down

apps:
  - app: "WindowsTerminal|cmd"
    keys:
      Ctrl-W: block
    layers:
      Main: {keys: {K: Ctrl-K}}
  - app: notepad
    title: "*.md*"            # 並べた条件のすべてに合うときだけ
    keys:
      F1: {text: "# "}
```

- 条件は、次のうち 1 つ以上を書く。大文字と小文字は区別しない。`*` は何文字にでも合う。`focus_path` 以外は、`"cmd|pwsh"` のように `|` で並べられる。

| 条件 | 合わせるもの |
| --- | --- |
| `app` | アプリの名前 |
| `title` | ウィンドウのタイトル |
| `class_name` | ウィンドウのクラス名 |
| `focus_path` | 入力欄までの道筋。コンソールの Focus path に出る。例：`"*/Edit(*)"` |

- 最上位の割り当てより優先される。複数の項目に合うときは、下に書いたものほど強い。
- 同じキーの最上位の `tap` にも代わる。`RCtrl: F1` と書いたアプリでは、最上位の `RCtrl: {tap: …}` は働かない。
- `Ctrl-K` と `LCtrl-K` のように、片方だけが左右を書いているときは、実際に押した側に合うもののうち、強いほうが働く。最上位が `Ctrl-K`、`apps` が `LCtrl-K` なら、右 Ctrl + K と、両方の Ctrl + K は最上位のまま。
- `layers` には、最上位で作ったレイヤーの `keys` だけを書ける。`hold` は書けない。
- 修飾キーを付けて書いた割り当ては、どこに書いたものでも、修飾キーの引き継ぎより優先される。最上位の `Main` に `Ctrl-K` があれば、上の例のターミナルでも、レイヤー + Ctrl + K はそちらが働く。

## 一覧の窓

```yaml
snippets:                     # 定型文。text か date のどちらかを書く
  - {icon: 📧, text: me@example.com}
  - {icon: 🕒, label: 今日の日付, date: "%Y-%m-%d"}

clipboard_history: {max_items: 500} # 下の clipboard_history と clipboard_tools に要る
clipboard_tools: [quote, upper_case]

keys:
  Ctrl-Alt-V: {show: clipboard_history}
  Ctrl-Alt-P:
    show:                     # 左右のキーでページを移る
      貼り付け: [clipboard_history, snippets, clipboard_tools]
      移動: [windows, browser_tabs]
```

- 文字を打って絞り込み、Enter で選ぶ。
- `icon` と `label` は省略できる。`label` を省くと、`text` か `date` に書いたものが出る。

| 一覧 | 中身と、選んだときの動作 |
| --- | --- |
| `clipboard_history` | クリップボードの履歴。貼り付ける |
| `snippets` | 定型文。貼り付ける |
| `clipboard_tools` | クリップボードの文字の変換。`quote`（行頭に `> `）、`unindent`（全部の行に共通の字下げを取る）、`upper_case`（大文字）、`half_width`（半角）、`full_width`（全角） |
| `key_bindings` | いま有効な割り当て。実行する |
| `actions` | `config/extensions/` に置いた動作。実行する |
| `applications` | アプリ。起動する |
| `bookmarks` | ブラウザーのブックマーク。開く |
| `controls` | 前面のウィンドウのボタンなど。押す |
| `windows` | 開いているウィンドウ。前に出す |
| `browser_tabs` | ブラウザーのタブ。移る |

- 単独で `{show: 一覧}` と書けるのは、上の 3 つだけ。ほかはページに入れる。
- `clipboard_history` と `clipboard_tools` には、[クリップボードの履歴](#クリップボードの履歴)が要る。無効のまま `show` に書くと間違いになる。

## クリップボードの履歴

```yaml
clipboard_history:
  max_items: 500              # 残す件数。省略すると 0 で、履歴は無効
  persist: true               # ディスクにも保存する。省略すると false
  max_data_size: 10485760     # 1 件の大きさの上限（バイト）。省略すると 10485760
```

- 既定では無効。使うには `max_items` を 1 以上にする。無効の間は、コピーした内容を読まない。`snippets` の貼り付けは働く。
- `max_items` だけなら、履歴はメモリーに置き、keyrein を終了すると消える。
- `persist: true` も書くと、`clipboard.json`（[置き場所](installation.ja.md#データファイル)）に保存し、次に起動したときも残る。
- 保存しない設定を読み込むと、前に保存した `clipboard.json` を消す。そこから読み込んだ分は、一覧からも消える。設定を元に戻しても、消えた分は戻らない。設定に書き間違いがあって読み込めないときは、消さない。
- 動作中に有効にすると、そのときのクリップボードの内容から記録を始める。

## 動作の調整

```yaml
settings:
  tapping_term: 200             # 単押しとダブルタップの時間の上限（ミリ秒）。省略すると 200
  pass_to_remote_desktop: true  # RDP の画面では、キーを変換せずに接続先へ渡す。省略すると true
  key_sequence:                 # [Ctrl-Slash, Down] のように並べた動作の設定
    delay_between_keys: 30      # 動作と動作の間（ミリ秒）。省略すると 30
    repeat_while_held: true     # 押し続けたとき、くり返す。省略すると true
```

- `tapping_term` は 1〜10000 の整数。これより長く押して離したキーは、`tap` の動作をしない。普段の単押しが効かないことがあれば、増やす。
- [ダブルタップ](#ダブルタップ)では、2 回目の押し下げを待つ時間になる。増やすと、1 回だけ押したときの動作がその分遅れる。
- `tap` と `hold` を書いたキーでは、[hold に決まるまでの時間](#単押しと-hold-の決め方)にもなる。
- 修飾キーと、`hold` に `immediately: true` を書いたキーのレイヤーは、この時間を待たず、押した瞬間から働く。
- 1 つのキーだけ変えるには、[そのキーの割り当てに書く](#キーごとの時間)。
- `pass_to_remote_desktop` が `true` なら、Windows 標準のリモートデスクトップ接続（`mstsc.exe`）のウィンドウが前面にある間、割り当ては働かない。接続先の PC でも keyrein を動かして、そこで割り当てを使う。
  - keyrein を入れられない PC に接続するときは、`false` にする。接続元の割り当てが、RDP の画面でも働く。ただし、`text`、`date`、IME の切り替えは、接続先に届かないことがある。
  - 全画面では、`false` にするだけでは働かないことがある。[Tips の手順](#rdp-の接続先でも接続元の割り当てと-alttab-を使う)も行う。
  - 接続先で左 Win のレイヤーを使うには、リモートデスクトップ接続の「ローカル リソース」タブにある「Windows のキーの組み合わせ」を、接続先に渡す設定にする。「このコンピューター」では、左 Win を接続元の Windows が受け取るので使えない。

- `delay_between_keys` は 0〜1000 の整数。[続けて行う動作](#続けて行う動作)でキーが欠けるアプリがあれば、増やす。0 なら間隔を空けない。
- `repeat_while_held` が `false` なら、続けて行う動作は、キーを押し続けても 1 回だけになる。`H: Left` のようなキーは、どちらでもくり返す。

### キーごとの時間

`tap` か `double_tap` と並べて `tapping_term` を書くと、そのキーだけ、単押し、hold、ダブルタップの時間が変わる。

```yaml
settings:
  tapping_term: 200   # 書いていないキーは、この時間

keys:
  Muhenkan: {tap: {ime: off}, hold: {layer: Move, immediately: true}, tapping_term: 150}
  RCtrl: {tap: F1, tapping_term: 300}

layers:
  Move:
    keys:
      P: {double_tap: PrintScreen, tapping_term: 300}
```

- 値は、`settings` の `tapping_term` と同じ 1〜10000 の整数。
- `tap` か `double_tap` を書けるところなら、`apps` の中でも、どこにでも書ける。`hold` だけのキーには書けない。
- `Shift-RCtrl` と `RCtrl` のように、修飾キーの違う割り当ては、それぞれの値を使う。
- `apps` で割り当てを置き換えたキーは、最上位のキーに書いた値を引き継がない。`apps` の側に書いていなければ、`settings` の値になる。

## 既定の設定で変わるキー

既定の設定は、[クリップボードの履歴](#クリップボードの履歴)を使う割り当てを除いて、元にした Keyhac の既定の設定と同じ割り当てにしてある。ふつうの Windows と変わるのは次のところ。戻すには、`config/keymap.local.yml` から右の行を消す。

| キー | 変わること | 消す行 |
| --- | --- | --- |
| 左 Win | レイヤー `Main` を出す。Win+E などは効かない（Win+L と Win+G は働く） | `keys` の `LWin: …` |
| 右 Win | 何もしない | `replace` の `RWin: …` |
| 右 Alt | メニューキーになる | `replace` の `RAlt: …` |
| 右 Ctrl の単押し | ターミナルを前に出す。なければ起動する | `keys` の `RCtrl: …` と `Shift-RCtrl: …` |

- `replace` のように、中の行をすべて消したときは、見出しの行も消す。
- 左 Win を戻しても `Main` を使うには、`LWin` を `Muhenkan`（無変換）や `CapsLock` に書き換える。

## 書けないこと

- 同じキーを 2 回書くこと。`Enter` と `Return` のように、別の名前でも同じキーなら間違いになる。
- Python の処理を呼ぶこと。Python で書いた設定ファイルも読まない。

## Tips

### RDP の接続先でも、接続元の割り当てと Alt+Tab を使う

keyrein を入れられない PC に、全画面で接続するとき。

1. リモートデスクトップ接続の「ローカル リソース」タブで、「Windows のキーの組み合わせ」を「このコンピューター」にして、接続し直す。
2. 接続元の設定を次のように変え、Reload Config で反映する。`settings` と `apps` がすでにあれば（既定の設定を写したものにはある）、見出しは増やさず、その中を変える。同じ見出しが 2 つあると、書き間違いになる。

```yaml
settings:
  pass_to_remote_desktop: false     # true の行があれば、書き換える

apps:
  - app: mstsc                      # ほかのアプリの項目があれば、その下に並べる
    keys:
      Alt-Tab: Alt-PageUp           # 接続先のウィンドウを切り替える、RDP のショートカット
      Alt-Shift-Tab: Alt-PageDown   # 逆の順に切り替える
```

- RDP の画面が前面の間、Alt+Tab は接続先のウィンドウを切り替える。接続元のウィンドウに移るには、RDP の画面を最小化する。
