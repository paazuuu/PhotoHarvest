# SnapHarvest 設計まとめ（グリル結果）

用語は `GLOSSARY.md`、判断理由は `docs/adr/` を参照。ここは実装のための決定事項一覧。

## 環境
- Pop!_OS（Ubuntu 22.04 ベース）/ RTX 2070 Max-Q 8GB / i7-10850H / 31GiB
- スマホは iPhone（HEIC あり）。スマホ→PC のコピーは対象外（README に推奨手順のみ）
- 作業フォルダ: `/home/spacesimple/Pictures/myPhoto/`
- Vault: `/home/spacesimple/Documents/Obsidian/PhotoHarvest/`（同一ファイルシステム必須、起動時に `st_dev` 検査）

## 実装形態
- Python 3.11+、CLI `snapharvest run`、GUI なし（Q2）
- Obsidian からは Shell commands プラグインで呼び出す。フォルダ監視・常駐はしない（Q11）

## VLM
- OpenAI 互換 `/v1/chat/completions` のみ（ADR-0002）。既定は Ollama `http://localhost:11434/v1`、`qwen2.5vl:7b`（Q3, Q20）
- 送信前に長辺 1280px に縮小し JPEG 化（メモリ上のみ）。1 枚ずつ直列（Q17）
- タイムアウト / JSON 不正は 2 回まで再試行。失敗したら**インボックスに残し**台帳にエラー記録（Q17）
- 判定スキーマ: `destination, field, confidence, title, summary, ocr_text, urls[], repos[], code_snippets[], tags[], reason`（Q13）

## 仕分け
- 行き先: 研究 / 生活保持 / 削除候補 / 要確認（Q5）
- 分野は設定ファイルの固定一覧から選択、該当なしは `Other`（ADR-0003）
  初期一覧: `AI_ML, Web_Frontend, Backend_Infra, DevTools_Git, Hardware_IoT, Papers_Academic, Other`
  VLM には分野名だけでなく説明（`[research.field_hints]`）も渡す。名前だけだと何でも `AI_ML` に寄る
- 安全ルール（Q12）
  - confidence < 0.7 → 要確認
  - 削除候補には confidence ≥ 0.85 が必要
  - OCR 文字列・判定に URL / コード / リポジトリ名があれば削除候補にせず要確認へ
  - 研究と判定されても、ひどくぶれた画像（鮮明さ < 0.08）は要確認へ。VLM が全文ごと作り上げ、文字の照合では検出できない実例があるため。`to-research` で研究に移すとノートに警告を付ける
- 重複（SHA-256 が台帳に既存）は `03_Trash_Candidates/duplicates/` へ移動（Q7）
  - ただし元の画像が作業フォルダにも Vault にも見つからないときは、最後の 1 枚かもしれないので要確認へ送る。元の画像が削除候補だった場合は、人が確認して消したものとみなし重複として扱う
- 生活保持は `02_Life_Keep/YYYY/MM/`。撮影年月は EXIF、無ければファイルの更新日時（Q21）
- 削除候補は `low_value/` と `duplicates/` に分け、`run` のたびに `_review.html` を作り直す（Q22）

## ファイル操作
- 削除 API（`os.remove` / `unlink` / `rmtree` / `shutil.move` / `os.rename` など）はソースに書かない。テストで走査（ADR-0001, Q8）
- 移動は上書きしない rename（`renameat2` + `RENAME_NOREPLACE`）のみ。ファイル名は元のまま、衝突時のみハッシュ先頭 8 文字を付加（Q14）
- 対象拡張子 `.heic .jpg .jpeg .png`。同名 `.MOV` / `.AAE` は静止画と同じ行き先へ一緒に移動。その他は放置しレポートに列挙（Q16）

## 研究ノート
- 研究画像は `Vault/Research_Inbox/<分野>/` へ移動（ADR-0004）
- 画像 1 枚につきノート 1 つ、画像と同フォルダ・同名 `.md`。HEIC には同名 `.jpg`（表示用JPEG）を作り埋め込む（Q10a, Q18）
- frontmatter は `title, field, tags, urls, repos, captured_at, sha256, confidence, source`。本文は 要約 → 画像 → リンク → コード → 読み取った全文（折りたたみ）（Q23）
- 要確認の画像は `snapharvest to-research` で人が研究に変更できる。台帳の判定を再利用し、無いときだけ VLM を呼ぶ。人の判断なので閾値は適用しない。対象は要確認フォルダ内の画像だけ
- URL・リポジトリ名・コードが読み取った全文に見当たらないときは、ノートに警告を付ける。ぶれた写真で VLM が存在しないコードを作った実例があるため。情報を失わないよう、消さずに印だけ付ける
- 分野ごとの一覧ノート `Research_Inbox/<分野>.md` にリンクを追記（Q18）
- 一度作ったノートと画像には二度と触らない。台帳はハッシュで識別（Q19）

## 台帳
- SQLite: `myPhoto/.snapharvest/ledger.sqlite`。ハッシュ・元ファイル名・行き先・判定 JSON・処理日時・エラー・表示用JPEG の有無（Q7）
- 移動の直前に `pending` として記録し、後処理が終わったら `done` にする。途中で落ちたら次回の `run` が続きを行う

## 設定
- `~/.config/snapharvest/config.toml` に集約（Q24）
