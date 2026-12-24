import pytest

from conftest import picture, says, tree, verdict
from snapharvest import config, notes, pipeline
from snapharvest.cli import main
from test_pipeline import rows, run

NO_VLM = AssertionError("VLM は呼ばれないはず")


def promote(cfg, *names, field=None, v=NO_VLM):
    from pathlib import Path
    return pipeline.to_research(cfg, [Path(n) for n in names], field, classify=says(v), log=lambda s: None)


def test_low_confidence_research_uses_saved_verdict(cfg):
    picture(cfg.inbox / "1.HEIC")
    (cfg.inbox / "1.MOV").write_bytes(b"m")
    run(cfg, verdict(confidence=0.4, title="保存済みの題名"))
    r = promote(cfg, "1.HEIC")
    assert not r.errors and r.counts["研究"] == 1
    assert tree(cfg.review) == set()
    assert tree(cfg.research) == {"AI_ML.md", "AI_ML/1.HEIC", "AI_ML/1.MOV", "AI_ML/1.jpg", "AI_ML/1.md"}
    assert "# 保存済みの題名" in (cfg.research / "AI_ML/1.md").read_text()
    assert [x["destination"] for x in rows(cfg)] == ["needs_review", "research"]


def test_field_required_when_vlm_chose_none(cfg):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict("trash_candidate", confidence=0.8))
    r = promote(cfg, "1.jpg")
    assert "--field" in r.errors[0] and (cfg.review / "1.jpg").is_file()
    assert not promote(cfg, str(cfg.review / "1.jpg"), field="Other").errors  # 絶対パスも可
    assert (cfg.research / "Other/1.md").is_file()


def test_unread_image_is_read_by_vlm(cfg):
    picture(cfg.review / "sub/x.png")
    assert not promote(cfg, "sub/x.png", v=verdict("life_keep"), field="AI_ML").errors
    assert (cfg.research / "AI_ML/x.md").is_file()


def test_only_review_images_are_accepted(cfg, tmp_path):
    outside = picture(tmp_path / "o.jpg")
    kept = picture(cfg.life / "k.jpg")
    (cfg.review / "link.jpg").symlink_to(outside)
    (cfg.review / "a.txt").write_text("x")
    r = promote(cfg, str(outside), str(kept), "../02_Life_Keep/k.jpg", "link.jpg", "a.txt", "none.jpg", field="Other")
    assert len(r.errors) == 6 and outside.is_file() and kept.is_file()
    with pytest.raises(config.ConfigError, match="一覧にありません"):
        promote(cfg, "x.jpg", field="Nope")


def test_duplicate_found_after_promotion_renamed_file(cfg):
    picture(cfg.inbox / "1.jpg", "red")
    run(cfg, verdict())
    picture(cfg.inbox / "1.jpg", "blue")
    run(cfg, verdict(confidence=0.1))
    promote(cfg, "1.jpg")
    assert len([p for p in tree(cfg.research / "AI_ML") if p.endswith(".jpg")]) == 2
    picture(cfg.inbox / "copy.jpg", "blue")
    assert run(cfg, NO_VLM).counts["重複"] == 1


def test_interrupted_promotion_is_completed(cfg, monkeypatch):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict(confidence=0.1))
    with monkeypatch.context() as m:
        def crash(*a, **k):
            raise KeyboardInterrupt
        m.setattr(notes, "write_new", crash)
        with pytest.raises(KeyboardInterrupt):
            promote(cfg, "1.jpg")
    assert run(cfg, NO_VLM).recovered == 1
    assert (cfg.research / "AI_ML/1.md").is_file()


def test_cli(cfg, tmp_path, capsys):
    picture(cfg.inbox / "1.jpg")
    run(cfg, verdict(confidence=0.1))
    c = tmp_path / "c.toml"
    c.write_text(f'[paths]\nwork_dir="{cfg.work_dir}"\nvault_dir="{cfg.vault_dir}"\n')
    assert main(["--config", str(c), "to-research", "1.jpg", "--field", "DevTools_Git"]) == 0
    assert "研究: 1 枚" in capsys.readouterr().out
    assert main(["--config", str(c), "to-research", "1.jpg"]) == 1
