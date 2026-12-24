import json
from pathlib import Path

import pytest
from PIL import Image

from snapharvest import config, pipeline
from snapharvest.verdict import Verdict


@pytest.fixture
def cfg(tmp_path):
    c = config.Config(work_dir=tmp_path / "myPhoto", vault_dir=tmp_path / "Vault")
    c.work_dir.mkdir()
    c.vault_dir.mkdir()
    pipeline.prepare(c)
    return c


def picture(path: Path, color="red", size=(60, 40), taken="2025:03:04 05:06:07") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    exif = Image.Exif()
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    Image.new("RGB", size, color).save(path, "HEIF" if path.suffix.lower() == ".heic" else None, exif=exif.tobytes())
    return path


def verdict(destination="research", **kw) -> Verdict:
    base = dict(destination=destination, field="AI_ML" if destination == "research" else "", confidence=0.95,
                title="題名", summary="要約", ocr_text="", urls=[], repos=[], code_snippets=[], tags=[], reason="理由")
    return Verdict(**{**base, **kw})


def says(*verdicts):
    """呼ばれた順に判定（または例外）を返す偽の VLM。最後の 1 つは使い回す。"""
    queue = list(verdicts)

    def classify(jpeg, cfg):
        v = queue.pop(0) if len(queue) > 1 else queue[0]
        if isinstance(v, BaseException):
            raise v
        return v
    return classify


def tree(root: Path) -> set[str]:
    return {p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()}


def raw(v: Verdict) -> str:
    return json.dumps(json.loads(v.to_json()), ensure_ascii=False)
