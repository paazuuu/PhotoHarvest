import errno
import sqlite3

import pytest
from PIL import Image

from conftest import picture, says, tree, verdict
from snapharvest import config, fsops, notes, pipeline, vlm


def run(cfg, *verdicts, **kw):
    return pipeline.run(cfg, classify=says(*verdicts), log=lambda s: None, **kw)


def rows(cfg):
    db = sqlite3.connect(cfg.ledger)
    db.row_factory = sqlite3.Row
    return db.execute("SELECT * FROM entries ORDER BY id").fetchall()


def test_research_heic_becomes_note(cfg):
    src = picture(cfg.inbox / "IMG_1.HEIC")
    before = src.read_bytes()
    (cfg.inbox / "IMG_1.MOV").write_bytes(b"mov")
    (cfg.inbox / "IMG_1.AAE").write_bytes(b"aae")
    r = run(cfg, verdict(title='A "quoted" | title', urls=["https://github.com/a/b"], repos=["a/b"],
                         code_snippets=["```x```"], ocr_text="1行目\n2行目", tags=["機械 学習", "2025"]))
    assert not r.errors and tree(cfg.inbox) == set()
    assert tree(cfg.research) == {"AI_ML.md", *(f"AI_ML/IMG_1.{e}" for e in ("HEIC", "MOV", "AAE", "jpg", "md"))}
    assert (cfg.research / "AI_ML/IMG_1.HEIC").read_bytes() == before
    with Image.open(cfg.research / "AI_ML/IMG_1.jpg") as im:
        assert im.format == "JPEG" and im.size == (60, 40)
    note = (cfg.research / "AI_ML/IMG_1.md").read_text()
    assert "![[Research_Inbox/AI_ML/IMG_1.jpg]]" in note
    assert 'title: "A \\"quoted\\" | title"' in note
    assert "captured_at: 2025-03-04T05:06:07" in note
    assert 'tags: ["snapharvest", "機械_学習", "n2025"]' in note
    assert "[a/b](https://github.com/a/b)" in note and "````\n```x```\n````" in note
    assert "> 1行目\n> 2行目" in note
    assert "- [[Research_Inbox/AI_ML/IMG_1|" in (cfg.research / "AI_ML.md").read_text()
    row = rows(cfg)[0]
    assert row["status"] == "done" and row["display_jpeg"].endswith("IMG_1.jpg")


def test_each_destination(cfg):
    for i, c in enumerate(("red", "green", "blue", "white")):
        picture(cfg.inbox / f"{i}.png", c)
    r = run(cfg, verdict("research"), verdict("life_keep"), verdict("trash_candidate"), verdict("needs_review"))
    assert dict(r.counts) == {"研究": 1, "生活保持": 1, "削除候補": 1, "要確認": 1}
    assert (cfg.life / "2025/03/1.png").is_file()
    assert (cfg.trash / "low_value/2.png").is_file()
    assert (cfg.review / "3.png").is_file()
    assert not (cfg.research / "AI_ML/0.jpg").exists()
    page = r.review_page.read_text()
    assert "2.png" in page and "2025-03-04 05:06:07" in page and "理由" in page


def test_name_collision_never_overwrites(cfg):
    picture(cfg.inbox / "a/IMG_1.jpg", "red")
    picture(cfg.inbox / "b/IMG_1.jpg", "blue")
    (cfg.inbox / "b/IMG_1.mov").write_bytes(b"m")
    digest = fsops.sha256(cfg.inbox / "b/IMG_1.jpg")[:8]
    assert not run(cfg, verdict()).errors
    assert tree(cfg.research / "AI_ML") == {
        "IMG_1.jpg", "IMG_1.md", f"IMG_1_{digest}.jpg", f"IMG_1_{digest}.md", f"IMG_1_{digest}.mov"}


def test_move_refuses_to_overwrite(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    a.write_text("a")
    b.write_text("b")
    with pytest.raises(OSError) as e:
        fsops.move(a, b)
    assert e.value.errno == errno.EEXIST and (a.read_text(), b.read_text()) == ("a", "b")


def test_duplicate_is_quarantined_without_vlm(cfg):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict("life_keep"))
    picture(cfg.inbox / "copy.jpg")
    r = run(cfg, AssertionError("VLM は呼ばれないはず"))
    assert r.counts["重複"] == 1 and (cfg.trash / "duplicates/copy.jpg").is_file()
    assert "2025/03/1.jpg" in r.review_page.read_text()


def test_duplicate_follows_original_moved_by_user(cfg):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict())
    (cfg.vault_dir / "My").mkdir()
    (cfg.research / "AI_ML/1.jpg").rename(cfg.vault_dir / "My/1.jpg")
    picture(cfg.inbox / "copy.jpg")
    assert run(cfg, verdict()).counts["重複"] == 1


def test_last_remaining_copy_is_not_quarantined(cfg):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict())
    (cfg.research / "AI_ML/1.jpg").unlink()
    picture(cfg.inbox / "copy.jpg")
    assert run(cfg, verdict()).counts["要確認"] == 1
    assert (cfg.review / "copy.jpg").is_file()


def test_failure_stays_in_inbox_and_is_retried(cfg):
    picture(cfg.inbox / "1.jpg", "red")
    picture(cfg.inbox / "2.jpg", "blue")
    (cfg.inbox / "3.jpg").write_bytes(b"not an image")
    r = run(cfg, vlm.VLMError("だめ"), verdict("life_keep"))
    assert len(r.errors) == 2 and tree(cfg.inbox) == {"1.jpg", "3.jpg"}
    assert [x["status"] for x in rows(cfg)] == ["error", "done", "error"]
    assert run(cfg, verdict("life_keep")).counts["生活保持"] == 1


def test_unavailable_engine_stops_run(cfg):
    picture(cfg.inbox / "1.jpg", "red")
    picture(cfg.inbox / "2.jpg", "blue")
    r = run(cfg, vlm.VLMUnavailable("停止中"))
    assert r.stopped and tree(cfg.inbox) == {"1.jpg", "2.jpg"} and rows(cfg) == []


def test_other_files_untouched_and_reported(cfg, tmp_path):
    picture(cfg.inbox / "1.jpg")
    for n in ("movie.MOV", "2.AAE", ".hidden.jpg"):
        (cfg.inbox / n).write_bytes(b"x")
    outside = picture(tmp_path / "outside.jpg", "blue")
    (cfg.inbox / "link.jpg").symlink_to(outside)
    r = run(cfg, verdict("life_keep"))
    assert {p.name for p in r.others} == {"movie.MOV", "2.AAE"}
    assert {"movie.MOV", "2.AAE", ".hidden.jpg"} <= {p.name for p in cfg.inbox.iterdir()}
    assert outside.is_file()


def test_dry_run_changes_nothing(cfg, tmp_path):
    picture(cfg.inbox / "1.HEIC")
    before = tree(tmp_path)
    assert run(cfg, verdict(), dry_run=True).counts["研究"] == 1
    assert tree(tmp_path) == before


def test_interrupted_run_is_completed(cfg, monkeypatch):
    picture(cfg.inbox / "1.HEIC")
    (cfg.inbox / "1.MOV").write_bytes(b"m")
    with monkeypatch.context() as m:
        def crash(*a, **k):
            raise KeyboardInterrupt
        m.setattr(notes, "write_new", crash)
        with pytest.raises(KeyboardInterrupt):
            run(cfg, verdict())
    assert not (cfg.research / "AI_ML/1.md").exists()
    r = run(cfg, verdict())
    assert r.recovered == 1 and rows(cfg)[0]["status"] == "done"
    assert {"1.HEIC", "1.MOV", "1.jpg", "1.md"} == tree(cfg.research / "AI_ML")
    assert run(cfg, verdict()).recovered == 0


def test_interrupted_before_move_is_reprocessed(cfg, monkeypatch):
    picture(cfg.inbox / "1.jpg")
    with monkeypatch.context() as m:
        def crash(*a):
            raise KeyboardInterrupt
        m.setattr(fsops, "move", crash)
        with pytest.raises(KeyboardInterrupt):
            run(cfg, verdict("life_keep"))
    assert run(cfg, verdict("life_keep")).counts["生活保持"] == 1
    assert [x["status"] for x in rows(cfg)] == ["error", "done"]


def test_user_edits_survive(cfg):
    picture(cfg.inbox / "1.jpg", "red")
    run(cfg, verdict())
    note = cfg.research / "AI_ML/1.md"
    note.write_text("自分のメモ")
    (cfg.research / "AI_ML.md").write_text("手書きの前書き")
    picture(cfg.inbox / "1.jpg", "blue")
    run(cfg, verdict())
    assert note.read_text() == "自分のメモ"
    assert (cfg.research / "AI_ML.md").read_text().startswith("手書きの前書き\n- [[")


def test_concurrent_run_and_other_filesystem_are_refused(cfg, monkeypatch):
    with pipeline.single_instance(cfg), pytest.raises(config.ConfigError, match="実行中"):
        run(cfg, verdict())
    monkeypatch.setattr(fsops, "same_filesystem", lambda *a: False)
    with pytest.raises(config.ConfigError, match="ファイルシステム"):
        run(cfg, verdict())


def test_limit(cfg):
    for i, c in enumerate(("red", "green", "blue")):
        picture(cfg.inbox / f"{i}.jpg", c)
    run(cfg, verdict("life_keep"), limit=2)
    assert tree(cfg.inbox) == {"2.jpg"}


def blurry_page(path, radius):
    from PIL import ImageDraw, ImageFilter
    im = Image.new("RGB", (1200, 1600), "white")
    d = ImageDraw.Draw(im)
    for y in range(40, 1560, 40):
        d.text((40, y), "def main(): return 1  # snapharvest " * 2, fill="black", font_size=24)
    im.filter(ImageFilter.GaussianBlur(radius)).save(path)


def test_blurred_research_goes_to_review_and_warns_when_promoted(cfg):
    from pathlib import Path
    blurry_page(cfg.inbox / "sharp.png", 0)
    blurry_page(cfg.inbox / "blur.png", 6)
    r = run(cfg, verdict())
    assert (r.counts["研究"], r.counts["要確認"]) == (1, 1)
    assert (cfg.review / "blur.png").is_file()
    assert "[!warning]" not in (cfg.research / "AI_ML/sharp.md").read_text()
    pipeline.to_research(cfg, [Path("blur.png")], classify=says(verdict()), log=lambda s: None)
    assert "[!warning]" in (cfg.research / "AI_ML/blur.md").read_text()


def test_blur_rule_only_affects_research_and_can_be_disabled(cfg):
    from dataclasses import replace
    blurry_page(cfg.inbox / "1.png", 6)
    assert run(cfg, verdict("life_keep")).counts["生活保持"] == 1
    blurry_page(cfg.inbox / "2.png", 7)
    assert run(replace(cfg, sharpness_min=0), verdict()).counts["研究"] == 1
