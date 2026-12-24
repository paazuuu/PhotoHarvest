"""VLM の判定と、それを最終的な行き先に変える安全ルール。"""
from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass

RESEARCH, LIFE, TRASH, REVIEW = "research", "life_keep", "trash_candidate", "needs_review"
DESTINATIONS = (RESEARCH, LIFE, TRASH, REVIEW)
_LISTS = ("urls", "repos", "code_snippets", "tags")


class InvalidVerdict(Exception):
    pass


@dataclass
class Verdict:
    destination: str
    field: str
    confidence: float
    title: str
    summary: str
    ocr_text: str
    urls: list[str]
    repos: list[str]
    code_snippets: list[str]
    tags: list[str]
    reason: str

    def to_json(self) -> str:
        return json.dumps(asdict(self), ensure_ascii=False)


def schema(fields: tuple[str, ...]) -> dict:
    text, texts = {"type": "string"}, {"type": "array", "items": {"type": "string"}}
    props = {
        "ocr_text": text, "title": text, "summary": text,
        "urls": texts, "repos": texts, "code_snippets": texts, "tags": texts,
        "reason": text,
        "destination": {"type": "string", "enum": list(DESTINATIONS)},
        "field": {"type": "string", "enum": [*fields, ""]},
        "confidence": {"type": "number"},
    }
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


def parse(raw: str, fields: tuple[str, ...]) -> Verdict:
    raw = raw.strip()
    if m := re.fullmatch(r"```(?:json)?\s*(.*?)\s*```", raw, re.S):
        raw = m[1]
    try:
        d = json.loads(raw)
    except ValueError as e:
        raise InvalidVerdict(f"JSON として読めません: {e}") from e
    if not isinstance(d, dict):
        raise InvalidVerdict("JSON オブジェクトではありません")
    if d.get("destination") not in DESTINATIONS:
        raise InvalidVerdict(f"destination が不正です: {d.get('destination')!r}")
    c = d.get("confidence")
    if isinstance(c, bool) or not isinstance(c, (int, float)) or not 0 <= c <= 1:
        raise InvalidVerdict(f"confidence が不正です: {c!r}")
    out: dict = {"destination": d["destination"], "confidence": float(c)}
    for k in ("title", "summary", "ocr_text", "reason"):
        if not isinstance(d.get(k), str):
            raise InvalidVerdict(f"{k} が文字列ではありません")
        out[k] = d[k].strip()
    for k in _LISTS:
        v = d.get(k)
        if not isinstance(v, list) or not all(isinstance(x, str) for x in v):
            raise InvalidVerdict(f"{k} が文字列の配列ではありません")
        out[k] = list(dict.fromkeys(x.strip("\n") if k == "code_snippets" else x.strip() for x in v if x.strip()))
    field = d.get("field")
    out["field"] = (field if field in fields else "Other") if d["destination"] == RESEARCH else ""
    return Verdict(**out)


_TECH = re.compile(
    r"https?://|www\.|git@|github|gitlab|hugging\s?face|arxiv"
    r"|\b[\w-]+\.(?:com|org|net|io|dev|ai|app|jp|sh)\b"
    r"|\b(?:pip3?|npm|npx|apt|brew|cargo|docker|git|sudo|curl|ollama)\s+(?:-\S+\s+)*[a-z]"
    r"|^\s*(?:def|class|import|from|const|let|function|fn|func|public|private|return)\s+\w"
    r"|#include|=>|\(\)\s*[{:;]|</\w+>|\bSELECT\b.+\bFROM\b",
    re.I | re.M,
)


def has_tech_signal(v: Verdict) -> bool:
    return bool(v.urls or v.repos or v.code_snippets or _TECH.search(v.ocr_text))


def decide(v: Verdict, needs_review_below: float, trash_min: float) -> tuple[str, str]:
    """(最終的な行き先, ルールで変更した場合の理由)。迷ったら必ず要確認へ倒す。"""
    if v.destination == REVIEW:
        return REVIEW, ""
    if v.confidence < needs_review_below:
        return REVIEW, f"確信度 {v.confidence:.2f} が {needs_review_below} 未満（VLM の判定: {v.destination}）"
    if v.destination == TRASH:
        if v.confidence < trash_min:
            return REVIEW, f"削除候補には確信度 {trash_min} 以上が必要（{v.confidence:.2f}）"
        if has_tech_signal(v):
            return REVIEW, "URL・コード・リポジトリ名らしき文字があるため削除候補にしない"
    return v.destination, ""
