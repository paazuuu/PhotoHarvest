"""ADR-0001: ソースに削除・上書き移動の手段が存在しないことを保証する。"""
import ast
from pathlib import Path

import pytest

SRC = Path(__file__).parent.parent / "src" / "snapharvest"
BANNED = {"remove", "unlink", "rmtree", "rmdir", "removedirs", "rename", "renames", "truncate",
          "system", "popen", "send2trash"}
BANNED_MODULES = {"shutil", "subprocess", "send2trash"}


def violations(source: str) -> list[str]:
    found = []
    for n in ast.walk(ast.parse(source)):
        if isinstance(n, ast.Attribute):
            if n.attr in BANNED:
                found.append(n.attr)
            if n.attr == "replace" and isinstance(n.value, ast.Name) and n.value.id == "os":
                found.append("os.replace")
        elif isinstance(n, ast.Import):
            found += [a.name for a in n.names if a.name.split(".")[0] in BANNED_MODULES]
        elif isinstance(n, ast.ImportFrom):
            found += [a.name for a in n.names
                      if (n.module or "").split(".")[0] in BANNED_MODULES
                      or a.name in BANNED or (n.module == "os" and a.name == "replace")]
        elif isinstance(n, ast.Constant) and isinstance(n.value, str) and "DELETE FROM" in n.value.upper():
            found.append("DELETE FROM")
    return found


@pytest.mark.parametrize("path", sorted(SRC.rglob("*.py")), ids=lambda p: p.name)
def test_source_cannot_delete(path):
    assert violations(path.read_text(encoding="utf-8")) == []


@pytest.mark.parametrize("bad", ["import os\nos.remove(p)", "p.unlink()", "import shutil", "from os import replace",
                                 "import os\nos.replace(a, b)", "db.execute('delete from entries')"])
def test_scanner_detects(bad):
    assert violations(bad)
