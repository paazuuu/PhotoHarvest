"""削除候補を目視確認するための HTML。隔離フォルダに今あるファイルから毎回作り直す。"""
from __future__ import annotations

import base64
import json
from datetime import datetime
from html import escape
from pathlib import Path
from urllib.parse import quote

from . import imaging
from .config import Config
from .ledger import Ledger

NAME = "_review.html"
_CSS = """
body{font:15px/1.6 system-ui,sans-serif;margin:24px;background:#fafafa;color:#222}
.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(230px,1fr));gap:16px}
.c{background:#fff;border:1px solid #ddd;border-radius:8px;padding:10px;overflow-wrap:anywhere}
.c img{width:100%;height:220px;object-fit:contain;background:#eee}
.c b{display:block;font-size:17px}small{color:#555}
@media(prefers-color-scheme:dark){body{background:#181818;color:#eee}.c{background:#242424;border-color:#444}
.c img{background:#111}small{color:#bbb}}
"""


def build(cfg: Config, ledger: Ledger, extensions: frozenset[str]) -> Path:
    sections = []
    for folder, label in (("low_value", "不要と判定"), ("duplicates", "重複")):
        root = cfg.trash / folder
        cards = []
        for p in sorted(root.rglob("*")) if root.is_dir() else []:
            if p.is_file() and p.suffix.lower() in extensions:
                row = ledger.by_dest(p)
                when = (row and row["captured_at"]) or imaging.captured_at(p).isoformat()
                cards.append((when, _card(cfg, ledger, p, row, when)))
        cards.sort(key=lambda c: c[0])
        sections.append(f"<h2>{label}（{len(cards)} 枚）</h2><div class=g>{''.join(c for _, c in cards)}</div>")
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    html = (
        "<!DOCTYPE html><html lang=ja><meta charset=utf-8><meta name=viewport content='width=device-width'>"
        f"<title>削除候補の確認</title><style>{_CSS}</style><h1>削除候補の確認</h1>"
        f"<p>{now} 時点。このページもプログラムも画像を削除しません。不要と確認できたものだけ、"
        "ファイルマネージャーで手で削除してください。iPhone 側は撮影日時を手がかりに探せます。</p>"
        + "".join(sections))
    out = cfg.trash / NAME
    out.write_text(html, encoding="utf-8")
    return out


def _card(cfg: Config, ledger: Ledger, p: Path, row, when: str) -> str:
    try:
        src = "data:image/jpeg;base64," + base64.b64encode(imaging.to_jpeg(p, 320, 70)).decode()
    except Exception:  # 1 枚開けなくても一覧は作る
        src = ""
    why = "台帳に記録なし"
    if row:
        why = row["note"] or ""
        if row["verdict"]:
            why = json.loads(row["verdict"])["reason"] or why
        if row["duplicate_of"]:
            why = f"元の画像: {ledger.get(row['duplicate_of'])['dest_path']}"
    href = quote(p.relative_to(cfg.trash).as_posix())
    return (f"<div class=c><a href='{href}'><img src='{src}' alt=''></a><b>{escape(when.replace('T', ' '))}</b>"
            f"{escape(p.name)}<br><small>{escape(why)}</small></div>")
