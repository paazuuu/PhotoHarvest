# 研究画像は作業フォルダではなく Obsidian Vault の中へ移動する

作業フォルダは `/home/spacesimple/Pictures/myPhoto/`、Vault は `/home/spacesimple/Documents/Obsidian/PhotoHarvest/`。当初の図では `01_Research_Tech/` が作業フォルダ側にあったが、Obsidian の埋め込みは Vault 内のファイルしか参照できないため、**研究**画像は `Vault/Research_Inbox/<分野>/` へ直接移動し、`01_Research_Tech/` は作らない。コピーにしないのは、同じ画像が 2 か所に存在すると片方だけ消したときに整合が崩れるため。両パスは同一ファイルシステム（`/home`）上にある必要がある（ADR-0001）。

## Considered Options

- 作業フォルダ全体を Vault 内に置く：生活写真や削除候補まで Vault の検索・グラフに混ざるため却下。
- 研究画像を Vault へコピーする：画像が二重化するため却下。
