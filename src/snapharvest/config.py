"""設定ファイル（TOML）の読み込みと検証。"""
from __future__ import annotations

import os
import re
import tomllib
from dataclasses import dataclass, field, fields
from pathlib import Path

DEFAULT_TOML = """\
# SnapHarvest 設定ファイル

[paths]
work_dir = "/home/spacesimple/Pictures/myPhoto"
vault_dir = "/home/spacesimple/Documents/Obsidian/PhotoHarvest"

[vlm]
base_url = "http://localhost:11434/v1"   # Ollama。llama-server なら http://localhost:8080/v1
model = "qwen2.5vl:7b"
response_format = "json_schema"          # json_schema / json_object / none
max_edge = 1280                          # VLM に渡す画像の長辺 (px)
max_tokens = 3000
timeout_seconds = 300
retries = 2                              # 失敗時の再試行回数

[thresholds]
needs_review_below = 0.7                 # これ未満は「要確認」
trash_min = 0.85                         # 「削除候補」に必要な確信度
sharpness_min = 0.08                     # 鮮明さがこれ未満の画像は「研究」にせず「要確認」（0 で無効）

[research]
fields = ["AI_ML", "Web_Frontend", "Backend_Infra", "DevTools_Git", "Hardware_IoT", "Papers_Academic", "Other"]

# 分野の説明。VLM はこれを読んで選ぶので、分野を足したらここにも 1 行足す
[research.field_hints]
AI_ML = "機械学習、LLM、画像生成などの AI 技術そのもの"
Web_Frontend = "ブラウザ側の技術。HTML、CSS、JavaScript、React、UI デザイン"
Backend_Infra = "サーバー側の技術。API、認証、データベース、Docker、クラウド、ネットワーク"
DevTools_Git = "開発の道具。Git、エディタ、ターミナル、OS やツールの設定"
Hardware_IoT = "電子工作、マイコン、センサー、PC 部品"
Papers_Academic = "論文や学術資料。題材が AI でも、論文そのものが写っていればこちら"
Other = "上のどれにも当てはまらない"
"""
_DEFAULT_HINTS = tomllib.loads(DEFAULT_TOML)["research"]["field_hints"]


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class Config:
    work_dir: Path
    vault_dir: Path
    base_url: str = "http://localhost:11434/v1"
    model: str = "qwen2.5vl:7b"
    response_format: str = "json_schema"
    max_edge: int = 1280
    max_tokens: int = 3000
    timeout_seconds: float = 300
    retries: int = 2
    needs_review_below: float = 0.7
    trash_min: float = 0.85
    sharpness_min: float = 0.08
    fields: tuple[str, ...] = (
        "AI_ML", "Web_Frontend", "Backend_Infra", "DevTools_Git",
        "Hardware_IoT", "Papers_Academic", "Other",
    )
    field_hints: dict[str, str] = field(default_factory=lambda: dict(_DEFAULT_HINTS))

    @property
    def inbox(self) -> Path:
        return self.work_dir / "00_Unprocessed"

    @property
    def life(self) -> Path:
        return self.work_dir / "02_Life_Keep"

    @property
    def trash(self) -> Path:
        return self.work_dir / "03_Trash_Candidates"

    @property
    def review(self) -> Path:
        return self.work_dir / "04_Needs_Review"

    @property
    def research(self) -> Path:
        return self.vault_dir / "Research_Inbox"

    @property
    def state_dir(self) -> Path:
        return self.work_dir / ".snapharvest"

    @property
    def ledger(self) -> Path:
        return self.state_dir / "ledger.sqlite"


def default_path() -> Path:
    base = os.environ.get("XDG_CONFIG_HOME") or "~/.config"
    return Path(base).expanduser() / "snapharvest" / "config.toml"


def load(path: Path) -> Config:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise ConfigError(f"設定ファイルがありません: {path}\n先に `snapharvest init` を実行してください") from None
    except (tomllib.TOMLDecodeError, UnicodeDecodeError) as e:
        raise ConfigError(f"設定ファイルを読めません: {path}: {e}") from e

    known = {f.name for f in fields(Config)}
    values: dict = {}
    for name, section in raw.items():
        if name not in ("paths", "vlm", "thresholds", "research") or not isinstance(section, dict):
            raise ConfigError(f"未知の設定です: [{name}]")
        for key, value in section.items():
            if key not in known:
                raise ConfigError(f"未知の設定です: [{name}] {key}")
            values[key] = value
    for key in ("work_dir", "vault_dir"):
        if not isinstance(values.get(key), str):
            raise ConfigError(f"[paths] {key} を指定してください")
        values[key] = Path(values[key]).expanduser().absolute()
    if "fields" in values:
        if not isinstance(values["fields"], list):
            raise ConfigError("[research] fields は配列で指定してください")
        values["fields"] = tuple(values["fields"])
    cfg = Config(**values)
    _validate(cfg)
    return cfg


def _validate(cfg: Config) -> None:
    def number(name: str, low: float, high: float, kind=(int, float)) -> None:
        v = getattr(cfg, name)
        if isinstance(v, bool) or not isinstance(v, kind) or not low <= v <= high:
            raise ConfigError(f"{name} は {low}〜{high} の数値で指定してください: {v!r}")

    number("needs_review_below", 0, 1)
    number("trash_min", 0, 1)
    number("sharpness_min", 0, 1)
    number("max_edge", 64, 10000, int)
    number("max_tokens", 100, 100000, int)
    number("timeout_seconds", 1, 86400)
    number("retries", 0, 10, int)
    if not isinstance(cfg.model, str) or not isinstance(cfg.base_url, str) \
            or not cfg.base_url.startswith(("http://", "https://")):
        raise ConfigError("[vlm] base_url / model が正しくありません")
    if cfg.response_format not in ("json_schema", "json_object", "none"):
        raise ConfigError("response_format は json_schema / json_object / none のいずれかです")
    for f in cfg.fields:
        # フォルダ名・リンクになるので、パス区切りや Obsidian のリンク記号を許さない
        if not isinstance(f, str) or not re.fullmatch(r"\w[\w \-]*", f):
            raise ConfigError(f"分野名に使えるのは文字・数字・_・-・空白だけです: {f!r}")
    if not isinstance(cfg.field_hints, dict) or not all(isinstance(h, str) for h in cfg.field_hints.values()):
        raise ConfigError("[research.field_hints] は 分野名 = \"説明\" の形で指定してください")
    if "Other" not in cfg.fields:
        raise ConfigError("分野の一覧には Other が必要です")
    if cfg.vault_dir.resolve().is_relative_to(cfg.inbox.resolve()) \
            or cfg.inbox.resolve().is_relative_to(cfg.vault_dir.resolve()):
        raise ConfigError("Vault とインボックスは入れ子にできません")
