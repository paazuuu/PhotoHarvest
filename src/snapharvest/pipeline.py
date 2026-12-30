"""インボックスの画像を 1 枚ずつ仕分ける。"""
from __future__ import annotations

import fcntl
import json
import os
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Callable

from . import fsops, imaging, notes, review, vlm
from .config import Config, ConfigError
from .ledger import Ledger
from .verdict import LIFE, RESEARCH, REVIEW, TRASH, Verdict, decide

IMAGE_EXT = frozenset({".heic", ".jpg", ".jpeg", ".png"})
COMPANION_EXT = frozenset({".mov", ".aae"})
LABELS = {RESEARCH: "研究", LIFE: "生活保持", TRASH: "削除候補", REVIEW: "要確認"}
Classifier = Callable[[bytes, Config], Verdict]


@dataclass
class Report:
    counts: Counter = field(default_factory=Counter)
    errors: list[str] = field(default_factory=list)
    others: list[Path] = field(default_factory=list)
    recovered: int = 0
    stopped: str = ""
    review_page: Path | None = None


def prepare(cfg: Config) -> None:
    """フォルダを用意し、すべてが同じファイルシステムにあることを確かめる。"""
    for p, name in ((cfg.work_dir, "作業フォルダ"), (cfg.vault_dir, "Vault")):
        if not p.is_dir():
            raise ConfigError(f"{name}がありません: {p}")
    dirs = [cfg.inbox, cfg.life, cfg.trash / "low_value", cfg.trash / "duplicates", cfg.review, cfg.research]
    for d in dirs:
        d.mkdir(parents=True, exist_ok=True)
    if not fsops.same_filesystem(cfg.work_dir, cfg.vault_dir, *dirs):
        raise ConfigError("作業フォルダと Vault は同じファイルシステム上に置いてください（ADR-0001）")


@contextmanager
def single_instance(cfg: Config):
    cfg.state_dir.mkdir(parents=True, exist_ok=True)
    with (cfg.state_dir / "lock").open("a") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ConfigError("別の snapharvest が実行中です") from None
        yield


def scan(cfg: Config) -> tuple[list[Path], list[Path]]:
    """(処理対象の画像, 触らないその他のファイル)。隠しファイルとシンボリックリンクは無視する。"""
    files = []
    for root, dirs, names in os.walk(cfg.inbox):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        files += [Path(root) / n for n in sorted(names)
                  if not n.startswith(".") and not (Path(root) / n).is_symlink()]
    images = [f for f in files if f.suffix.lower() in IMAGE_EXT]
    stills = {(f.parent, f.stem) for f in images}
    others = [f for f in files if f not in set(images)
              and not (f.suffix.lower() in COMPANION_EXT and (f.parent, f.stem) in stills)]
    return images, others


def run(cfg: Config, *, dry_run: bool = False, limit: int | None = None,
        classify: Classifier | None = None, log: Callable[[str], None] = print) -> Report:
    classify = classify or vlm.classify
    if dry_run:
        if not cfg.inbox.is_dir():
            raise ConfigError(f"インボックスがありません: {cfg.inbox}")
        ledger = Ledger(cfg.ledger, read_only=True)
        try:
            return _Runner(cfg, ledger, classify, log, True).run(limit)
        finally:
            ledger.close()
    prepare(cfg)
    with single_instance(cfg):
        ledger = Ledger(cfg.ledger)
        try:
            return _Runner(cfg, ledger, classify, log, False).run(limit)
        finally:
            ledger.close()


def to_research(cfg: Config, images: list[Path], field_name: str | None = None, *,
                classify: Classifier | None = None, log: Callable[[str], None] = print) -> Report:
    """人が研究と判断した要確認の画像を、研究へ移してノートにする。"""
    if field_name is not None and field_name not in cfg.fields:
        raise ConfigError(f"分野 {field_name} は一覧にありません。使えるもの: {', '.join(cfg.fields)}")
    prepare(cfg)
    with single_instance(cfg):
        ledger = Ledger(cfg.ledger)
        try:
            return _Runner(cfg, ledger, classify or vlm.classify, log, False).to_research(images, field_name)
        finally:
            ledger.close()


class _Runner:
    def __init__(self, cfg: Config, ledger: Ledger, classify: Classifier, log, dry_run: bool):
        self.cfg, self.ledger, self.classify, self.log, self.dry_run = cfg, ledger, classify, log, dry_run
        self.report = Report()

    def run(self, limit: int | None) -> Report:
        if not self.dry_run:
            self._recover()
        images, self.report.others = scan(self.cfg)
        self._each(images[:limit], self._process, lambda p: p.relative_to(self.cfg.inbox))
        if not self.dry_run:
            self.report.review_page = review.build(self.cfg, self.ledger, IMAGE_EXT)
        return self.report

    def to_research(self, images: list[Path], field_name: str | None) -> Report:
        self._recover()
        self._each(images, lambda p: self._promote(p, field_name), str)
        return self.report

    def _each(self, images: list[Path], action: Callable[[Path], str], label: Callable[[Path], object]) -> None:
        for i, path in enumerate(images, 1):
            name = label(path)
            try:
                result = action(path)
            except vlm.VLMUnavailable as e:
                self.report.stopped = str(e)
                break
            except Exception as e:  # 1 枚の失敗で残りを止めない。画像は元の場所に残る
                self.report.errors.append(f"{name}: {e}")
                result = f"エラー: {e}"
            self.log(f"[{i}/{len(images)}] {name} → {result}")

    def _promote(self, given: Path, field_name: str | None) -> str:
        cfg = self.cfg
        path = self._in_review(given)
        digest = fsops.sha256(path)
        if saved := self.ledger.verdict(digest):
            v = Verdict(**json.loads(saved))
        else:  # 人が直接置いた画像など、まだ読み取っていないもの
            v = self.classify(imaging.to_jpeg(path, cfg.max_edge), cfg)
        chosen = field_name or v.field
        if chosen not in cfg.fields:
            raise ValueError(f"分野が決まっていません。--field で指定してください: {', '.join(cfg.fields)}")
        v = replace(v, destination=RESEARCH, field=chosen)
        base = {"sha256": digest, "source_path": str(path), "captured_at": imaging.captured_at(path).isoformat()}
        return self._settle(path, base, RESEARCH, cfg.research / chosen, f"研究/{chosen}",
                            verdict=v.to_json(), note="人が要確認から研究に変更")

    def _in_review(self, given: Path) -> Path:
        """パス、または要確認フォルダ内での名前を受け付ける。要確認の外にある画像は動かさない。"""
        root = self.cfg.review
        for p in (given.absolute(), root / given):
            if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root.resolve()):
                if p.suffix.lower() not in IMAGE_EXT:
                    raise ValueError("対象の画像形式ではありません")
                return root / p.resolve().relative_to(root.resolve())
        raise ValueError(f"要確認にありません（{root}）")

    def _process(self, path: Path) -> str:
        cfg = self.cfg
        digest = fsops.sha256(path)
        taken = imaging.captured_at(path)
        base = {"sha256": digest, "source_path": str(path), "captured_at": taken.isoformat()}

        if original := self.ledger.original(digest):
            if self._still_kept(original):
                return self._settle(path, base, TRASH, cfg.trash / "duplicates", "重複",
                                    duplicate_of=original["id"])
            # 残っているはずの元画像が無い。これが最後の 1 枚かもしれないので削除候補にしない
            return self._settle(path, base, REVIEW, cfg.review, "要確認",
                                note="仕分け済みの画像と同じ内容だが、元の画像が見つからない",
                                duplicate_of=original["id"])
        try:
            v = self.classify(imaging.to_jpeg(path, cfg.max_edge), cfg)
        except vlm.VLMUnavailable:
            raise
        except Exception as e:
            if not self.dry_run:
                self.ledger.add(**base, status="error", error=str(e))
            raise
        dest, note = decide(v, cfg.needs_review_below, cfg.trash_min)
        if dest == RESEARCH and self._blurred(path):
            dest, note = REVIEW, "ひどくぶれているため、読み取った内容が正しいとは限らない"
        folder = {
            RESEARCH: cfg.research / v.field,
            LIFE: cfg.life / f"{taken:%Y}" / f"{taken:%m}",
            TRASH: cfg.trash / "low_value",
            REVIEW: cfg.review,
        }[dest]
        label = LABELS[dest] + (f"/{v.field}" if dest == RESEARCH else "")
        result = self._settle(path, base, dest, folder, label, verdict=v.to_json(), note=note)
        return f"{result}\n      確信度 {v.confidence:.2f}「{v.title}」{v.reason}"

    def _blurred(self, path: Path) -> bool:
        return imaging.sharpness(path) < self.cfg.sharpness_min

    def _still_kept(self, original) -> bool:
        """元画像が今もどこかに残っているか。人が別の場所へ移していても名前と内容で探す。"""
        if original["destination"] == TRASH:
            return True  # 人が確認して消した可能性が高く、内容は不要と判定済み
        recorded = Path(original["dest_path"])
        if recorded.is_file() and fsops.sha256(recorded) == original["sha256"]:
            return True
        for root in (self.cfg.vault_dir, self.cfg.life, self.cfg.review):
            for folder, _, names in os.walk(root):
                if recorded.name in names and fsops.sha256(Path(folder) / recorded.name) == original["sha256"]:
                    return True
        return False

    def _settle(self, path: Path, base: dict, dest: str, folder: Path, label: str, **extra) -> str:
        """台帳に予定を書いてから移動する。途中で落ちても次回 _recover が続きを行う。"""
        self.report.counts[label.split("/")[0]] += 1
        if self.dry_run:
            return label + "（試行のみ）"
        folder.mkdir(parents=True, exist_ok=True)
        target = folder / (fsops.free_stem(folder, path.stem, base["sha256"]) + path.suffix)
        entry = self.ledger.add(**base, status="pending", destination=dest, dest_path=str(target), **extra)
        try:
            fsops.move(path, target)
        except OSError as e:
            self.ledger.update(entry, status="error", error=str(e))
            self.report.counts[label.split("/")[0]] -= 1
            raise
        self._finish(self.ledger.get(entry))
        return label + (f"（{extra['note']}）" if extra.get("note") else "")

    def _finish(self, row) -> None:
        """移動後の作業。何度実行しても結果が変わらないので、中断後のやり直しにも使う。"""
        source, target = Path(row["source_path"]), Path(row["dest_path"])
        self._move_companions(source, target)
        display = None
        if row["destination"] == RESEARCH:
            v = Verdict(**json.loads(row["verdict"]))
            embed = target
            if target.suffix.lower() == ".heic":
                embed = display = target.with_suffix(".jpg")
                if not display.exists():
                    data = imaging.to_jpeg(target)
                    with display.open("xb") as f:
                        f.write(data)
            note = target.with_suffix(".md")
            notes.write_new(note, notes.render(
                v, embed=embed.relative_to(self.cfg.vault_dir).as_posix(), source=source.name,
                captured_at=row["captured_at"], sha256=row["sha256"], blurred=self._blurred(target)))
            notes.append_index(self.cfg.research, self.cfg.vault_dir, note, v)
        self.ledger.update(row["id"], status="done", display_jpeg=str(display) if display else None,
                           processed_at=datetime.now().isoformat(timespec="seconds"))

    def _move_companions(self, source: Path, target: Path) -> None:
        if not source.parent.is_dir():
            return
        for c in sorted(source.parent.iterdir()):
            if c.stem == source.stem and c.suffix.lower() in COMPANION_EXT and c.is_file() and not c.is_symlink():
                fsops.move(c, target.with_name(target.stem + c.suffix))

    def _recover(self) -> None:
        for row in self.ledger.pending():
            target = Path(row["dest_path"])
            if target.is_file() and fsops.sha256(target) == row["sha256"]:
                try:
                    self._finish(row)
                    self.report.recovered += 1
                except Exception as e:
                    self.report.errors.append(f"{target}: 前回の続きに失敗: {e}")
            else:
                self.ledger.update(row["id"], status="error", error="移動前に中断された")
