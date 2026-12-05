# 万能型高機能BOT（Stage 1：土台＋運営基盤）

どんなサーバーでも対応できる万能型BOTの新規実装。Stage 1 は土台と
運営基盤のみで、残りのカテゴリ（参加・活性化・支援・便利・統計・
ツール・娯楽）は今後の Stage で1つずつ追加する。

## Stage 1 の内容

土台:
- Guild 単位の設定ストア（全テーブルに `guild_id`、全クエリを Guild でスコープ）
- サーバーごとの機能 ON/OFF（`/設定`：カテゴリ → 機能 → ON/OFF、セレクトメニュー式）
- 権限チェック（管理者専用コマンド保護、運営権限／運営ロール）
- 監査ログ（DB に記録。誰が・何を・いつ）
- 永続 View（案内パネル：`timeout=None`＋固定 `custom_id`、起動時に `add_view` 登録）
- 日本語スラッシュコマンド、セレクトメニュー式 UI（ボタン式メニューは不使用、入力はモーダル）

コマンド:
- `/設定`（管理者のみ）
- `/ヘルプ`
- `/ボット情報`
- `/案内パネル設置`（管理者のみ）
- `/埋め込み投稿`（管理者のみ。プレビュー編集式：自分にだけ見える編集パネルで下書きEmbedをライブプレビューしながら、セレクトメニューで項目ごとに編集する。タイトル／本文／フッター／画像は項目ごとの単項目モーダル、色はプリセット12色セレクトまたはカスタムHEXモーダル、投稿先は引数・実行チャンネル・チャンネルセレクトで指定。投稿すると完成EmbedをBOT名義で投稿し、メッセージIDを ephemeral で返す。監査ログに記録）
- `/埋め込み編集`（管理者のみ。`embed_post` 機能トグルを共有。実行したチャンネルの直近100件からBOTが投稿したEmbed付きメッセージを新しい順に最大25件、タイトル＋投稿日時（JST）のセレクトメニューで提示し、選ぶとその内容を読み込んだプレビュー編集パネルが開く。最終操作は「上書き保存する」で、元のメッセージをその場で書き換える。エディタで扱わない要素（フィールド・著者・サムネイル・タイムスタンプ等）はそのまま保持。編集は監査ログに記録。編集できるEmbedが無い場合はその旨を ephemeral で返す）
- `/埋め込み定期登録`（管理者のみ。`embed_schedule` 機能トグル。プレビュー編集パネルは `/埋め込み投稿` と同じで、最終操作が「時刻を設定して登録」になる。モーダルで再投稿時刻をカンマ区切り `HH:MM` で最大5件まで指定（JST、重複は除去され昇順に整列）。登録時にまず1回投稿し、以後は毎日その時刻に前回分を削除して最下部へ再投稿する。登録はDB保存で、再起動しても自動再開。監査ログに記録）
- `/埋め込み定期一覧`（管理者のみ。`embed_schedule` 機能トグル。そのサーバーの定期再投稿を全件セレクトメニューで提示し、選ぶと管理メニュー（時刻を編集／今すぐ再投稿／削除）が開く。削除は登録レコードのみで、最後に投稿されたメッセージは残る。各操作は監査ログに記録）
- `/警告 追加` / `/警告 一覧` / `/警告 削除`（ケース管理、Guild ごとに採番）
- `/タイムアウト` / `/キック` / `/バン` / `/バン解除`

## セットアップ

```bash
python -m venv .venv
source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env           # UNIVERSAL_DISCORD_TOKEN を記入
python universal_bot.py
```

環境変数:
- `UNIVERSAL_DISCORD_TOKEN`（必須）: BOT トークン。`.env` のみで管理し、コードやログには出さない
- `UNIVERSAL_DB_PATH`（任意、既定 `data.db`）: SQLite ファイルのパス

## Developer Portal の設定

1. https://discord.com/developers/applications で新規アプリケーションを作成
2. Bot ページでトークンを発行し `.env` に設定
3. Privileged Gateway Intents で **Server Members Intent** を ON
   （運営コマンドのメンバー解決に必要。Message Content Intent は不要）
4. OAuth2 → URL Generator で `bot` + `applications.commands` を選び、
   必要な権限（メッセージ送信 / メンバー管理系）を付けて招待

## データベース

- SQLite（aiosqlite）＋リポジトリ層（`database/`）。後から PostgreSQL へ
  差し替える場合も、変更は `database/` 内に閉じる設計
- スキーマはバージョン管理（`schema_version` テーブル、現在 v2。v2 で
  `embed_schedules` テーブルを追加。v1 のDBは起動時に自動で v2 へ
  マイグレーションされ、既存データは保持される）
- サーバー退出時のデータは**即削除しない**。退出時刻を記録し、30日保持
  する方針（`DATA_RETENTION_DAYS`）。再参加でそのまま復元される

## テスト

```bash
pip install -r requirements-dev.txt
python -m pytest tests/ -q
```

Guild 分離・設定デフォルト／トグル・権限・警告ケース・入力検証を検証する。

## 構成

```
universal_bot.py   エントリ（トークン読込・起動）
core.py            Bot クラス（接続・Cog 読込・永続 View 登録・参加/退出処理）
cogs/              general / settings_cog / panel / embed_post / moderation
database/          db.py（接続・マイグレーション）/ repositories.py（SQL はここだけ）
services/          permissions / settings / audit
utils/             embeds / validation / timeutil
config/            defaults.py（機能レジストリ・既定値）
tests/             pytest
```
