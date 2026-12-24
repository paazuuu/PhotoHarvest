import json

import pytest

from conftest import raw, verdict
from snapharvest.verdict import InvalidVerdict, decide, parse

FIELDS = ("AI_ML", "Other")


@pytest.mark.parametrize("v,expected", [
    (verdict("research", confidence=0.7), "research"),
    (verdict("research", confidence=0.69), "needs_review"),
    (verdict("life_keep", confidence=0.5), "needs_review"),
    (verdict("life_keep", confidence=0.8), "life_keep"),
    (verdict("trash_candidate", confidence=0.84), "needs_review"),
    (verdict("trash_candidate", confidence=0.85), "trash_candidate"),
    (verdict("trash_candidate", ocr_text="12:34 バッテリー残量"), "trash_candidate"),
    (verdict("trash_candidate", urls=["https://a.b"]), "needs_review"),
    (verdict("trash_candidate", repos=["a/b"]), "needs_review"),
    (verdict("trash_candidate", code_snippets=["x=1"]), "needs_review"),
    (verdict("trash_candidate", ocr_text="詳しくは example.com へ"), "needs_review"),
    (verdict("trash_candidate", ocr_text="$ pip install torch"), "needs_review"),
    (verdict("trash_candidate", ocr_text="x\n  def main():"), "needs_review"),
    (verdict("needs_review", confidence=1.0), "needs_review"),
])
def test_decide(v, expected):
    assert decide(v, 0.7, 0.85)[0] == expected


def test_parse_fenced_and_unknown_field():
    assert parse(f"```json\n{raw(verdict(field='LLM'))}\n```", FIELDS).field == "Other"
    assert parse(raw(verdict("life_keep", field="AI_ML")), FIELDS).field == ""


@pytest.mark.parametrize("change", [
    {"destination": "delete"}, {"confidence": 95}, {"confidence": True}, {"confidence": "0.9"},
    {"urls": "https://a"}, {"title": None}, {"confidence": float("nan")},
])
def test_parse_rejects(change):
    with pytest.raises(InvalidVerdict):
        parse(json.dumps({**json.loads(raw(verdict())), **change}), FIELDS)


def test_parse_rejects_non_json():
    for s in ("", "[]", "すみません"):
        with pytest.raises(InvalidVerdict):
            parse(s, FIELDS)
