"""画像の読み込み・撮影日時・JPEG 変換。原本は読み取るだけ。"""
from __future__ import annotations

import io
from datetime import datetime
from pathlib import Path

from PIL import Image, ImageOps
from pillow_heif import register_heif_opener

register_heif_opener()


def captured_at(path: Path) -> datetime:
    """EXIF の撮影日時。無ければファイルの更新日時。"""
    try:
        with Image.open(path) as im:
            exif = im.getexif()
            values = [exif.get_ifd(0x8769).get(0x9003), exif.get(0x0132)]
    except Exception:  # EXIF は壊れていることがある。日時だけのために処理を止めない
        values = []
    for v in values:
        try:
            return datetime.strptime(str(v).strip("\x00 "), "%Y:%m:%d %H:%M:%S")
        except ValueError:
            continue
    return datetime.fromtimestamp(path.stat().st_mtime).replace(microsecond=0)


def to_jpeg(path: Path, max_edge: int | None = None, quality: int = 90) -> bytes:
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if max_edge:
            im.thumbnail((max_edge, max_edge), Image.Resampling.LANCZOS)
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            rgba = im.convert("RGBA")
            im = Image.new("RGB", rgba.size, "white")
            im.paste(rgba, mask=rgba.getchannel("A"))
        out = io.BytesIO()
        im.convert("RGB").save(out, "JPEG", quality=quality)
        return out.getvalue()
