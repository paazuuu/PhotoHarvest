import os

import pytest

from conftest import picture
from snapharvest import config, imaging
from snapharvest.cli import main


def write(tmp_path, extra=""):
    p = tmp_path / "c.toml"
    p.write_text(f'[paths]\nwork_dir="{tmp_path}/w"\nvault_dir="{tmp_path}/v"\n{extra}')
    return p


def test_default_toml_matches_defaults(tmp_path):
    p = tmp_path / "c.toml"
    p.write_text(config.DEFAULT_TOML)
    c = config.load(p)
    assert c == config.Config(c.work_dir, c.vault_dir)


@pytest.mark.parametrize("extra", [
    '[research]\nfields=["AI"]', '[research]\nfields=["../x","Other"]', "[thresholds]\ntrash_min=85",
    "[research]\nfield_hints=1", "[thresholds]\ntypo=1", "[vlm]\nretries=1.5", '[vlm]\nbase_url="file:///x"', "= broken",
])
def test_bad_config(tmp_path, extra):
    with pytest.raises(config.ConfigError):
        config.load(write(tmp_path, extra))


def test_cli_flow(tmp_path, capsys):
    p = write(tmp_path, '[vlm]\nbase_url="http://127.0.0.1:1/v1"')
    assert main(["--config", str(p), "init"]) == 2  # Vault が無い
    (tmp_path / "v").mkdir()
    assert main(["--config", str(p), "init"]) == 0
    assert main(["--config", str(p), "check"]) == 1
    assert main(["--config", str(p), "run"]) == 0
    picture(tmp_path / "w/00_Unprocessed/1.jpg")
    assert main(["--config", str(p), "run"]) == 1
    assert "接続できません" in capsys.readouterr().err
    assert (tmp_path / "w/00_Unprocessed/1.jpg").is_file()
    assert main(["--config", str(p), "review"]) == 0


def test_captured_at_and_resize(tmp_path):
    p = picture(tmp_path / "x.png", size=(2000, 1000), taken=None)
    os.utime(p, (1_700_000_000, 1_700_000_000))
    assert imaging.captured_at(p).timestamp() == 1_700_000_000
    import io
    from PIL import Image
    assert Image.open(io.BytesIO(imaging.to_jpeg(p, 1280))).size == (1280, 640)
    assert imaging.captured_at(picture(tmp_path / "y.heic")).isoformat() == "2025-03-04T05:06:07"


def test_old_config_without_hints_gets_defaults(tmp_path):
    c = config.load(write(tmp_path, '[research]\nfields=["AI_ML","Other"]'))
    assert "LLM" in c.field_hints["AI_ML"]
