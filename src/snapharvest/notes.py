"""研究ノートと分野一覧ノート。既存のノートは書き換えない（一覧への追記のみ）。"""
from __future__ import annotations

import json
import re
from pathlib import Path

from .verdict import Verdict


def _line(s: str) -> str:
    return " ".join(s.split())


def _tag(s: str) -> str:
    t = re.sub(r"[^\w\-/]+", "_", s.lstrip("#")).strip("_/")
    return f"n{t}" if t.isdigit() else t  # Obsidian は数字だけのタグを認めない


def _repo(s: str) -> str | None:
    m = re.fullmatch(r"(?:https?://)?(?:www\.)?(?:github\.com/)?([\w.-]+/[\w.-]+?)(?:\.git)?/?", s)
    return m[1] if m else None


def _fence(code: str) -> str:
    longest = max((len(m) for m in re.findall(r"`+", code)), default=0)
    f = "`" * max(3, longest + 1)
    return f"{f}\n{code}\n{f}"


def render(v: Verdict, *, embed: str, source: str, captured_at: str, sha256: str) -> str:
    def q(x) -> str:  # JSON の文字列・配列はそのまま正しい YAML になる
        return json.dumps(x, ensure_ascii=False)

    title = _line(v.title) or Path(source).stem
    tags = list(dict.fromkeys(["snapharvest", *filter(None, map(_tag, v.tags))]))
    out = [
        "---",
        f"title: {q(title)}", f"field: {q(v.field)}", f"tags: {q(tags)}",
        f"urls: {q(v.urls)}", f"repos: {q(v.repos)}",
        f"captured_at: {captured_at}", f"sha256: {q(sha256)}",
        f"confidence: {v.confidence:.2f}", f"source: {q(source)}",
        "---", "", f"# {title}", "", v.summary, "", f"![[{embed}]]", "",
    ]
    links = [f"- {_line(u)}" for u in v.urls]
    for r in v.repos:
        name = _repo(r)
        links.append(f"- [{name}](https://github.com/{name})" if name else f"- {_line(r)}")
    if links:
        out += ["## リンク", "", *links, ""]
    if v.code_snippets:
        out += ["## コード", ""]
        for c in v.code_snippets:
            out += [_fence(c), ""]
    if v.ocr_text:
        out += ["> [!note]- 読み取った全文"]
        out += [f"> {l}" for l in _fence(v.ocr_text).splitlines()] + [""]
    return "\n".join(out)


def write_new(path: Path, text: str) -> None:
    if not path.exists():
        with path.open("x", encoding="utf-8") as f:
            f.write(text)


def append_index(research: Path, vault: Path, note: Path, v: Verdict) -> None:
    index = research / f"{v.field}.md"
    target = note.relative_to(vault).with_suffix("").as_posix()
    title = re.sub(r"[\[\]|]+", " ", _line(v.title)).strip() or note.stem
    old = index.read_text(encoding="utf-8") if index.exists() else ""
    if f"[[{target}|" in old:
        return
    head = "" if old else f"# {v.field}\n\n"
    gap = "\n" if old and not old.endswith("\n") else ""
    with index.open("a", encoding="utf-8") as f:
        f.write(f"{head}{gap}- [[{target}|{title}]]\n")
