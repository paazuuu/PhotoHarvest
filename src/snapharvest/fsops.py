"""ファイル移動。削除も上書きも起こり得ない操作だけを置く（ADR-0001）。"""
from __future__ import annotations

import ctypes
import hashlib
import os
from pathlib import Path

_AT_FDCWD = -100
_RENAME_NOREPLACE = 1
_libc = ctypes.CDLL(None, use_errno=True)


def sha256(path: Path) -> str:
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def move(src: Path, dst: Path) -> None:
    """同一ファイルシステム内の rename。

    `os.rename` は移動先の既存ファイルを黙って上書きするため、
    RENAME_NOREPLACE 付きの renameat2 を使う。移動先が既にあれば EEXIST、
    ファイルシステムをまたぐなら EXDEV で失敗し、どちらもファイルは変化しない。
    """
    r = _libc.renameat2(_AT_FDCWD, os.fsencode(src), _AT_FDCWD, os.fsencode(dst), _RENAME_NOREPLACE)
    if r != 0:
        err = ctypes.get_errno()
        raise OSError(err, os.strerror(err), str(src), None, str(dst))


def same_filesystem(*paths: Path) -> bool:
    return len({p.stat().st_dev for p in paths}) <= 1


def free_stem(folder: Path, stem: str, digest: str) -> str:
    """folder 内で、拡張子を問わず誰も使っていないファイル名（拡張子なし）を返す。

    画像・ノート・表示用JPEG・Live Photos の動画が同じ名前を共有するため、
    拡張子違いでも衝突とみなす。
    """
    used = {p.stem.casefold() for p in folder.iterdir()} if folder.is_dir() else set()
    candidate, n = stem, 1
    while candidate.casefold() in used:
        candidate = f"{stem}_{digest[:8]}" + (f"_{n}" if n > 1 else "")
        n += 1
    return candidate
