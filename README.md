# SnapHarvest

iPhone の写真・スクリーンショットをローカルの VLM で読み取り、**研究 / 生活保持 / 削除候補 / 要確認** に仕分ける CLI です。研究に振り分けた画像は Obsidian のノートにします。

- 画像はローカルの推論エンジンにだけ送ります
- プログラムは画像を削除も上書きもしません。削除するのは常に人間です（[ADR-0001](docs/adr/0001-no-deletion-rename-only.md)）

用語は [GLOSSARY.md](GLOSSARY.md)、仕様は [docs/design.md](docs/design.md) にあります。

## セットアップ（Pop!_OS 22.04）

### 1. 推論エンジン

[Ollama](https://ollama.com/download/linux) を入れて、モデルを取得します。

```bash
ollama pull qwen2.5vl:7b
```

文字の多い画像で「出力が途中で切れた」というエラーが続くときは、`sudo systemctl edit ollama` で次を追加し、`sudo systemctl restart ollama` で再起動すると、コンテキスト長が広がります（VRAM の使用量も増えます）。

```ini
[Service]
Environment="OLLAMA_CONTEXT_LENGTH=8192"
```

### 2. SnapHarvest

Python 3.11 以上が必要です。Pop!_OS 22.04 の標準は 3.10 なので、[uv](https://docs.astral.sh/uv/) に用意させます。このリポジトリのフォルダで実行してください。

```bash
uv tool install --python 3.11 .
```

### 3. 設定とフォルダ

Vault のフォルダは先に Obsidian で作っておきます。

```bash
snapharvest init
```

```bash
snapharvest check
```

設定は `~/.config/snapharvest/config.toml` にあります。パス、モデル、閾値、分野の一覧を変えられます。VLM は `[research.field_hints]` の説明を読んで分野を選ぶので、分野を足したら説明も 1 行足してください。作業フォルダと Vault は同じファイルシステムに置いてください。

## 使い方

1. 画像を `myPhoto/00_Unprocessed/` にコピーする。**コピーが終わってから**次に進む
2. 初回は少ない枚数で、何も動かさずに判定だけ試す

   ```bash
   snapharvest run --dry-run --limit 10
   ```

3. 仕分ける

   ```bash
   snapharvest run
   ```

4. `03_Trash_Candidates/_review.html` をブラウザで開き、不要と確認できたものだけ手で削除する。iPhone 側は撮影日時を手がかりに探して削除する
5. `04_Needs_Review/` を見て、研究ノートにしたい画像は次のように指定する。それ以外は手で好きな場所へ移す

   ```bash
   snapharvest to-research IMG_1234.HEIC IMG_1235.PNG --field AI_ML
   ```

   `--field` を省くと VLM が選んだ分野を使う（研究以外と判定された画像では省略できない）

途中で止めても、次の `run` が続きから再開します。判定に失敗した画像はインボックスに残り、次回また試します。

| コマンド | 内容 |
|---|---|
| `init` | 設定ファイルとフォルダを作る |
| `check` | フォルダと推論エンジンの状態を確かめる |
| `run [--dry-run] [--limit N]` | インボックスを仕分ける |
| `to-research 画像... [--field 分野]` | 要確認の画像を研究に移してノートを作る |
| `review` | 削除候補の確認ページを作り直す |

### 知っておくこと

`qwen2.5vl:7b` に合成画像 11 枚（スクリーンショット 9 枚、真っ暗な写真、ひどくぶれた写真）を判定させた結果です。実際の写真での精度は、これとは違う可能性があります。

- 研究・生活保持の画像が削除候補に入ることはなかった
- 分野は外れることがある（FastAPI のコードが `Web_Frontend` になるなど）
- ひどくぶれた写真では、VLM が**写っていない文字やコードを作り上げる**ことがある。読み取った全文と食い違えばノートに ⚠️ が付く。全文ごと作り上げた場合に備え、ひどくぶれた画像は研究にせず要確認へ送る（`sharpness_min`）。軽いぶれは対象外なので、大事な内容は画像で確かめる

### フォルダ

```text
myPhoto/
├── 00_Unprocessed/          インボックス
├── 02_Life_Keep/YYYY/MM/    生活保持（撮影年月別）
├── 03_Trash_Candidates/     削除候補
│   ├── low_value/           不要と判定
│   ├── duplicates/          重複
│   └── _review.html         確認ページ
├── 04_Needs_Review/         要確認
└── .snapharvest/ledger.sqlite   台帳

Vault/Research_Inbox/
├── AI_ML.md                 分野の一覧ノート
└── AI_ML/IMG_1234.{HEIC,jpg,md}
```

### Obsidian から実行する

1. コミュニティプラグイン **Shell commands** を入れる
2. 新しいコマンドとして `/home/spacesimple/.local/bin/snapharvest run` を登録する（Obsidian からは `PATH` が通っていないことがあるので絶対パスで書く）
3. ホットキーを割り当てるか、コマンドパレットから実行する

### iPhone からのコピー

SnapHarvest の担当範囲外です。USB で接続して Shotwell で取り込む方法や、iCloud の Web サイトからダウンロードする方法があります。

## llama.cpp を使う

`llama-server` をモデル本体と `mmproj` ファイルを指定して起動し、設定の `base_url` を `http://localhost:8080/v1` に、`model` を `snapharvest check` が表示する名前に変えます。

## 開発

```bash
uv venv --python 3.11 && uv pip install -e '.[dev]'
```

```bash
.venv/bin/python -m pytest
```
