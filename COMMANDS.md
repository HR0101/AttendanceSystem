# コマンド・操作早見表

[READMEに戻る](README.md)

セットアップ後は、どのフォルダでも `att` で実行できます。以下の `./att` は `att` に置き換えられます。例の `642`・ユーザーネーム・学生番号は自分のものに置き換えてください。教室番号には、QRの出席URL用の番号を指定します（全角数字や7号館の `7301` のような4桁番号も指定できます）。

<a id="setup"></a>

## 初回セットアップ

### Homebrew（1コマンド導入）

```sh
brew install HR0101/tap/attendance
```

個人設定（`config.json`・`schedule.json`・`logs/`・`browser_data/`・`start.command`）は既定で `~/AttendanceSystem`（または環境変数 `ATTENDANCE_HOME`）に保存されます。

### git clone / ZIP

```sh
git clone https://github.com/HR0101/AttendanceSystem.git
cd AttendanceSystem
bash install.sh
```

Python 3.10以降が必要です。ZIPで取得した場合は、展開したフォルダで `bash install.sh` を実行するか、`install.command` をダブルクリックしてください。

`install.sh` によるセットアップは仮想環境・依存ライブラリ・Chromiumを準備し、初回のみ `config.json` を作ります。`~/.local/bin/att` にリンクを作り、zshなら `~/.zshrc`（`ZDOTDIR` 設定時はその配下）、bashなら `~/.bash_profile` にPATH設定を追加します。管理者権限は不要です。既存の設定ファイルを保持し、同名の別コマンドは上書きしません。

完了後は新しいターミナルを開いて実行します。今のターミナルですぐ使う場合は、セットアップ完了時に表示される `source` コマンドを実行してください（Homebrew 導入時は Homebrew の `bin` に PATH が通っていればそのまま使えます）。

```sh
att user add             # 自分の認証情報を登録
att --ui                 # GUIを開く
```

`git clone` / ZIP でダウンロードしたフォルダは削除・移動せず保管してください。移動する場合は `~/.local/bin/att` のリンクだけを削除し、移動先で `bash install.sh` を再実行します。Homebrew 導入時は本体を Homebrew が管理し、`~/AttendanceSystem`（または `ATTENDANCE_HOME`）に設定とログを保持します。

<a id="update"></a>

## 更新

通常起動では正式リリースの更新情報だけをバックグラウンドで確認し、新しい版がある時にコマンドを案内します。成功した情報は原則24時間再利用し、通信を待たずに出席操作を開始できます。UIでは画面内に通知し、起動後に確認が完了した場合も反映します。CLIでは入力中に通知を割り込ませず、保存済みの情報を起動時、新情報を取得できた場合は終了時に案内します。終了時も通信の完了を待ちません。手動の `att update` と `att update --notes` はその時点の情報を取得します。更新がない時は通知を表示しません。ユーザー・認証情報・授業予定は保持します。

```sh
att update               # 手動で最新の正式リリースへ更新（Homebrew導入時は案内を表示）
att update --notes       # 更新内容を表示（取得・適用なし）
att --version            # バージョンを表示
att update --rollback    # 直前の更新前の版へ戻す
brew upgrade attendance  # Homebrew で導入した場合のアップデート
ATTENDANCE_NO_UPDATE=1 att --ui  # 更新の確認・通知を止めて起動
```

v0.2.3以降は、依存パッケージとChromiumも別環境へ自動で準備します。初回の移行やAPI制限で旧版が更新できない場合の手順は[READMEの自動アップデート](README.md#自動アップデート)を参照してください。

<a id="attendance"></a>

## 出席確認・登録

```sh
./att --ui                # GUIを開く
./att --ui 642            # 指定教室の確認画面を開く
./att --ui --check        # GUIで登録を無効にする
./att --ui --demo 642     # 大学に接続せずGUIを試す
./att --check 642         # 状態を確認する（登録しない）
./att 642                 # 出席登録まで実行する
./att                     # 教室番号を対話入力して登録する
```

`./attendance` でも同じコマンドを使えます。`start.command` をダブルクリックすると GUI（`--ui`）で起動します。

ターミナルから出席確認・登録を実行すると、小さなチェックマークが表示されます。画面モードでは右上に大きく表示します。

### GUIの基本操作

メイン画面の「スケジュール登録 S」をTab・↑↓で選び、Enterを押すと予定画面が開きます。教室番号の入力・授業情報の取得前でも利用できます。Sキーでも直接開けます。

| キー | 操作 |
| --- | --- |
| 数字 / Backspace | QR番号の入力 / 削除 |
| Tab / ↑↓ | 項目を選択 |
| Enter | 授業情報の取得・選択項目の実行 |
| R | 授業情報を更新 |
| U | 出席するユーザーの選択・管理・個別結果 |
| S | 自動出席の予定 |
| C | 配色を切り替える |
| L | 実行ログ・自動実行ログ・更新ログを表示 |
| H / ? | ヘルプ |
| Q | 終了（処理中は中断） |
| Tab / ←→ → Enter | 出席登録の確認画面で選択・決定（↑↓ / PgUp / PgDn で一覧をスクロール） |
| Esc | 確認・入力をキャンセル（処理中は中断） |

ログ画面（`L`）では、`Tab` / `←→` / `1`～`3` で `logs/attendance-*.log`（実行ログ）・`logs/launchagent.log`（自動実行ログ）・`.updates/updater.log`（更新ログ）を切り替え、`↑↓` / `PgUp` / `PgDn` / `Home` / `End` でスクロール、`R` で再読込、`Esc` / `Q` で戻ります。デモモードでは実ファイルのログを読み込まず案内を表示します。

デモではQR番号の入力欄以外を選んだ状態で、1:未出席、2:出席済み、3:受付対象なし、4:履修未登録、5:通信エラーを試せます。デモ中の変更は保存されません。

### 画面の配色・白背景・NO_COLOR対応

メイン画面で `C` を押し、↑↓と Enter で「レインボー」「ロゴカラー」「単色」を選びます。選んだ配色は次回起動時にも復元します。256色対応のターミナルでは、レインボーとロゴカラーにグラデーションが流れます。動きを止めたまま起動するには `ATTENDANCE_UI_MOTION=0 att --ui` を使ってください。

白背景のターミナル（macOS標準のターミナル既定プロファイル「Basic」など）で見づらい場合や、色を使わずに利用したい場合は環境変数で切り替えられます。`COLORFGBG` が設定されている環境では明るい背景色を自動判別して高コントラスト配色にします。

```sh
ATTENDANCE_UI_THEME=light ./att --ui  # 白・明るい背景向けの高コントラスト配色
ATTENDANCE_UI_THEME=dark ./att --ui   # 暗い背景向けの配色（既定は auto）
NO_COLOR=1 ./att --ui                 # 色を使わず太字・反転と文字表示のみで描画
```

<a id="users"></a>

## ユーザー管理

```sh
./att user add                            # 対話形式でユーザーを追加
./att user add はるか --student-id K1234567 # パスワードを入力して追加
./att user list                           # 一覧（* は既定ユーザー）
./att user use はるか                     # 通常実行・自動実行の既定ユーザーを変更
./att user rename はるか Haruka           # 表示名を変更
./att user password Haruka               # 保存パスワードを変更（確認入力あり）
./att user password                      # 既定ユーザーの保存パスワードを変更
./att user student-id Haruka K7654321     # 学籍番号を変更（保存パスワードを引き継ぐ）
./att user remove Haruka                  # 確認後にユーザーと保存パスワードを削除
./att user remove Haruka --yes            # 確認なしでユーザーを削除（-y も可）
./att 642 --user Haruka                   # 指定ユーザーで出席登録
./att --ui 642 --user Haruka              # 指定ユーザーでGUIを開く
```

名前に空白がある場合は引用符で囲みます。`--user` を省略すると既定ユーザーを使います。

大学側でパスワードを変更した後は `att user password` でKeychainの保存内容を更新してください。大学側のパスワードを変更する機能ではありません。入力は非表示で、パスワードをコマンドの引数や設定ファイルには保存しません。起動中の別のGUIには、再起動またはユーザーを選び直した後に反映されます。

学籍番号を変更する場合は `att user student-id ユーザー名 新学籍番号` を使います。半角英数字のみ指定でき、Keychainの保存パスワードを新しい番号へ引き継ぎます（登録済みの番号やKeychainに別データがある番号は上書きしません）。ユーザーを削除する場合は `att user remove ユーザー名` を使います（`--yes` / `-y` で確認プロンプトを省略）。アプリの登録とKeychainの保存パスワードだけを削除し、大学側のアカウントは削除しません。既定ユーザーを削除すると残った一覧の先頭へ切り替わり、最後のユーザーを削除した場合は `att user add` で再登録できます。変更後は、起動中の別画面があれば再起動してください。

### GUIのユーザー管理（U）

↑↓でユーザーを移動し、Spaceで出席する人を選択・解除します。複数人にチェックを付けてEnterを押すと選択を保存・適用し、QR番号が入力済みなら全員の授業情報を取得します。次回のGUI起動でも復元します。未保存の選択がある状態でEsc/Qを押すと、保存・破棄・編集継続を選べます。

授業情報を確認後、メイン画面の「○人を出席登録」を選んでEnterを押し、確認画面で登録します。確認画面では選択した全ユーザーの氏名・学籍番号と登録対象／対象外の理由を確認でき、人数が多い場合は ↑↓ / PgUp / PgDn で一覧をスクロールできます。選択したユーザーは最大4人ずつ並行して処理します。出席済み・履修未登録・受付対象なし・確認失敗・授業情報が他の人と異なるユーザーは登録対象から外れます。一部が失敗しても、他のユーザーの処理は続きます。結果はUで一覧、Vで詳細を確認できます。

| キー | 操作 |
| --- | --- |
| ↑↓ → Space | GUIで使うユーザーを選択・解除（複数選択可） |
| Enter | 選択したユーザーを保存・適用（1人以上） |
| V | カーソル位置のユーザーの結果詳細 |
| A | ユーザーを追加 |
| N | ユーザーネームを変更 |
| P | 選んだユーザーの保存パスワードを変更 |
| I | 選んだユーザーの学籍番号を変更（保存パスワードを引き継ぐ） |
| X → Tab → Enter | 選んだユーザーを確認して削除（初期選択はキャンセル） |
| D → Tab → Enter | 既定ユーザーと現在の画面・自動実行の対象をその1人へ切替（初期選択はキャンセル） |

フォームはTab・↑↓で移動し、途中の項目でもCtrl+Sで保存できます（最後の項目ではEnterでも保存できます）。変更後にEscで戻ると「保存して戻る・保存せず戻る・編集を続ける」を選べます。途中の項目からでも保存を選べます。学籍番号の全角文字・空白・重複や日付・時刻の書式ミスは項目の移動時にも具体的に案内し、保存時にエラーがある場合は入力内容とカーソル位置を保持したまま最初の不正項目へフォーカスを移します（パスワードは自動補正やエラー表示への露出を行いません）。入力エラーや保存失敗時は内容を保持し、編集を続けられます。

確認は↑↓/Tabで選んでEnterで決定します。初期選択は「編集を続ける」で、確認中のEsc/Qも編集へ戻ります。変更がない場合は確認せず戻れます。一覧・確認画面ではQでも戻れますが、入力欄のq/Qは文字として入力されます。予定・期間の編集でも同じ保存確認を使います。

パスワード入力ではF2またはCtrl+Tで表示・非表示を切り替えます（MacのTouch BarやFn設定でF2が押しにくい場合はCtrl+Tを使えます）。開くたびに非表示から始まります。保存確認と送信時は非表示に戻し、保存成功または破棄で入力を消去します。保存失敗時は非表示のまま再編集でき、表示状態は保存しません。

入力欄は←→でカーソル移動、Home/EndまたはCtrl+A/Ctrl+Eで先頭・末尾へ移動できます。途中への文字挿入、Backspaceで直前の削除、Deleteでカーソル位置の削除ができます。Ctrl+Uは全消去です。QR番号・ユーザー情報・予定・期間の各入力欄で共通です。

ユーザーの選択は`config.json`に保存し、次回のGUIでも復元します。通常のコマンド実行・自動実行には既定ユーザーを使います。`--user NAME`でGUIを開いた時は、その起動だけ指定ユーザーを優先します。デモの選択は保存しません。

GUIでDを押すと、変更前後の既定ユーザー（名前・学生番号）、現在の出席対象（選択人数）と保存済み選択が1人のみに切り替わること、および自動実行（有効中／停止中）の今後の実行対象を確認できます。初期選択は「キャンセル」で、Tab・←→で「切り替える」を選んでEnterを押すと切り替わります。Esc/Qで戻る際も、変更があれば同じ影響を表示した保存確認から保存・破棄を選べます。画面の再起動は不要です。以前の授業情報は破棄し、QR入力済みなら新ユーザーの情報を確認し直します（出席登録はしません）。複数人を使いたい場合はUで再選択してください。パスワード取得・設定保存に失敗した場合は変更前の状態を維持します。

パスワード変更では新しい値を2回入力します。使用中のユーザーを変更した場合、このGUIの次の出席操作にもすぐ反映されます。デモではKeychainへ保存しません。

学籍番号変更では半角英数字を入力し、Enterで保存します。登録済みの番号は指定できません。Keychainに別の認証情報がある番号も上書きしません。削除・番号変更後は授業情報を再確認してください。削除では登録と保存パスワードを取り除き、既定ユーザーなら残った一覧の先頭へ切り替えます。最後のユーザーを削除した場合もAで新規登録できます。大学側のアカウントは変更しません。

<a id="schedule"></a>

## 自動出席の予定

```sh
./att --ui                # 「スケジュール登録」を選択してEnter（Sでも開く）
./att schedule status     # 自動実行の状態・設定ずれ・前提条件を確認
./att schedule install    # 自動実行を開始・設定を反映
./att schedule remove     # 自動実行を停止
```

`att schedule status` は LaunchAgent と `schedule.json` の起動時刻が一致しているか（設定ずれ時は `att schedule install` を案内）、別フォルダ移動などで旧 LaunchAgent が残っていないか、および自動実行の前提条件（`config.json`・`browser.headless == true`・既定ユーザー・Keychain パスワード・授業期間・有効な授業数）を表示します。フォルダ移動後に `install` / `remove` が拒否された場合は、表示される登録先パスと `launchctl bootout` / `rm` コマンドで旧設定を解除してから `att schedule install` を再実行してください。

### CLI での予定操作

| コマンド | 内容 |
| --- | --- |
| `att schedule status --json` | LaunchAgent、同期状態、授業期間、既定ユーザー、Keychain などの診断を `diagnostics` に返す |
| `att schedule list` | ファイル順の授業番号、曜日、開始時刻、教室番号、授業名、有効・無効、登録時刻または範囲、授業期間、休講日を表示する |
| `att schedule today` | 今日の授業と日付に応じて決まる登録時刻を表示する。休講日、期間外、授業なしも表示する |
| `att schedule next` | 次の自動実行日時と授業を表示する。JSON の日時はローカル時刻の UTC オフセット付きで、予定がなければ `next` は `null` |
| `att schedule skip DATE` | 休講日を追加する |
| `att schedule unskip DATE` | 休講日を削除する |
| `att schedule enable N` | 一覧の N 番の授業を有効にする |
| `att schedule disable N` | 一覧の N 番の授業を無効にする |

表の各コマンドは `--json` に対応します。番号は 1 から始まります。日付には `YYYY-MM-DD`、`M/D`、`M-D` を使えます。年を省略すると、授業期間内の該当日を使います。該当日が複数ある場合は年を含めて指定してください。

すでに指定された状態なら成功を返し、JSON の `changed` は `false` になります。変更があれば稼働中の LaunchAgent を更新し、有効な授業がなくなれば停止します。予定を保存した後で反映に失敗すると終了コードは 1 になり、JSON の `changed: true` と `agent_sync: "failed"` で保存済みと分かります。 `status --json` は診断の取得に成功すれば 0 を返します。設定の不備は `diagnostics` 内の状態やエラー項目で確認してください。

### GUIの予定管理（S）

| キー | 操作 |
| --- | --- |
| A | 授業を追加 |
| ↑↓ → Enter | 選んだ授業を編集 |
| T | 選んだ授業を有効 / 無効にする |
| D → Tab → Enter | 選んだ授業を確認して削除（初期選択はキャンセル） |
| P | 授業期間・休講日を設定 |
| I | 自動実行全体を開始（確認画面あり） / 停止 |
| L | ログを表示 |
| Z / Ctrl+Z | 直前の予定変更を1段階だけ元に戻す |
| R | 予定を再読込 |
| Esc | 戻る・キャンセル |
| Tab / ↑↓ | 入力項目を移動 |
| Ctrl+U | 現在の入力欄を空にする |
| Ctrl+S / 最後の項目でEnter | 保存（途中の項目からも保存可） |

授業名は出席画面と一致させます。曜日は `mon`～`sun` または「月」～「日」、時刻は `14:00` の形式です。休講日を複数指定する場合は `2026-11-03,2026-11-23` のように入力します。
授業情報を取得してからAで追加すると、授業名・開始時刻・QR番号が入力済みになります。

| 登録方法 | 登録時刻 / 範囲開始 | 範囲終了 |
| --- | --- | --- |
| 固定時刻 | `14:05` | 空欄 |
| 範囲内から日ごとに選択 | `14:05` | `14:15` |
| 授業開始5分後 | 空欄 | 空欄 |

一覧の `14:00→14:05～14:15` は「授業開始→登録時刻の範囲」です。範囲は同日内で、両端を含め1分単位で選びます。同じ授業・日付では再起動しても選択は変わりません。別の日でも同じ時刻になる場合があります。

授業ごとの有効／無効と、自動実行全体の開始／停止は別です。停止中にIを押すと、既定ユーザー・次回実行日時と授業・適用期間・有効な予定件数の確認画面を開き、初期選択は「キャンセル」です（Tab/←→で「開始する」を選んでEnterで開始、Esc/Qでキャンセル）。実行可能な予定がない場合や期間終了後は理由を表示し開始しません。自動実行中の保存は起動時刻にも反映され、有効な授業がなくなると停止します。反映に失敗した場合はIで停止・再開してください。
自動実行は既定ユーザーで行います。GUIを閉じても動作しますが、Macは起動・ログイン・スリープ解除しておいてください。自動実行のログは `logs/attendance-*.log` と `logs/launchagent.log` に保存されます。遅延時の扱いは[READMEの自動実行について](README.md#automation)を参照してください。
同じUIセッションで直前に確定した授業の削除・編集などの予定変更は、一覧画面で `Z`（または `Ctrl+Z`）を押すと1段階だけ元に戻せます（対象がない場合は不可と表示されます。ユーザー削除やパスワード変更は対象外です）。自動実行が有効な場合はLaunchAgentにも反映し、他の画面やCLIで `schedule.json` が変更されていた場合は上書きせず `R` での再読込を案内します。デモ中の変更は保存されません。

### JSONを直接編集する場合

```sh
cp schedule.example.json schedule.json # 初めて予定ファイルを作る場合のみ
chmod 600 schedule.json               # 本人だけが読み書きできるよう権限を設定
# schedule.json に授業期間・休講日・授業を設定
./att schedule install                # 編集した起動時刻を反映
```

既存の `schedule.json` がある場合はコピーせず、そのファイルを編集してください。設定項目は[READMEの設定ファイル](README.md#configuration)を参照してください。

## ヘルプ

```sh
./att --help
./att user --help
./att schedule --help
./att log --help
```

<a id="automation-cli"></a>

## ボットなどからの実行

```sh
ATTENDANCE_NO_UPDATE=1 NO_COLOR=1 att --check 642 --json
ATTENDANCE_NO_UPDATE=1 NO_COLOR=1 att 642 --json
att schedule today --json
att log --limit 5 --json
```

出席の `--json` は既定ユーザーを使い、教室番号と Keychain の保存パスワードが必要です。対話入力は行いません。 `--ui`、`--demo`、`--scheduled`、`--user` とは併用できません。プログラムからは引数リストで渡し、標準入力に `DEVNULL` を指定できます。

`--json` の標準出力は UTF-8 の JSON オブジェクト 1 個と末尾の改行です。メッセージは標準エラー出力に出ます。終了コードは成功 0、失敗 1、Ctrl+C による中断 130 です。JSON の `ok` は処理の成否を表し、失敗時の `error` に `type` と `message` が入ります。出席できたかどうかは `status` で判定します。

| 出席結果の `status` | 意味 |
| --- | --- |
| `registered` | 出席登録成功 |
| `already` | 出席済み |
| `not_open` | 出席受付対象なし |
| `not_enrolled` | 履修登録なし |
| `needs_review` | 仮登録の可能性など、画面の確認が必要 |
| `checked` | 確認のみで終了 |
| `error` | 実行失敗または中断 |

`att log [--limit N] [--json]` は直近の実行を新しい順に表示します。件数は既定 10、最大 100 です。JSON の `entries` には起動日時 `started_at`、結果 `result`、失敗の種別と理由 `error`、秒単位の所要時間 `duration_seconds` が入ります。ユーザーが判別できる行は既定ユーザーの分を使います。ユーザー情報を持たない旧ログも含みます。

<a id="tests"></a>

## 開発用テスト

```sh
python3 scripts/check_version_bump.py
python3 scripts/check_update_notes.py
python3 scripts/generate_homebrew_formula.py --check
.venv/bin/python -m unittest discover -s tests
```

テストは匿名の模擬画面を使い、大学システムにはアクセスしません。

### 依存ライブラリのロックファイル

`install.sh` とCIは、`requirements.lock` に記録した版とSHA-256ハッシュに一致する wheel パッケージだけを導入します（`pip install --no-input --require-hashes --only-binary=:all:`）。更新用ZIP展開環境など `requirements.lock` がないフォルダで `install.sh` を実行した場合は、同梱の `src/dependency_lock.py` を `requirements.txt` のSHA-256と突き合わせて検証したうえで `requirements.lock` を復元し、有効なロック情報がない場合はエラーで停止します。`requirements.txt` を変更したときや依存ライブラリを更新するときは、[uv](https://docs.astral.sh/uv/) で次を実行して再生成し、両方をコミットしてください。

```sh
uv pip compile requirements.txt --universal --generate-hashes --python-version 3.10 --exclude-newer "14 days" --no-header -o requirements.lock
python3 scripts/generate_dependency_lock.py
```

`--universal` はmacOSとCI（Linux）、Python 3.10以降の差をまとめて記録します。`--exclude-newer "14 days"` は、公開から14日未満の版を避けます（公開直後に乗っ取られた版の混入対策）。再生成したら、追加・変更されたパッケージ名が正規のものかを確認してください。

既知の脆弱性は、CIで `requirements-audit.lock` からハッシュ検証・wheel 限定で導入した `pip-audit` が確認します。手元で確認する場合や `requirements-audit.lock` を再生成する場合は次を実行します。

```sh
uvx pip-audit@2.10.1 -r requirements.lock --require-hashes --disable-pip
printf 'pip-audit==2.10.1\n' | uv pip compile - --universal --generate-hashes --python-version 3.11 --exclude-newer "14 days" --no-header -o requirements-audit.lock
```
