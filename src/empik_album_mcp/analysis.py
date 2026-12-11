"""Photo analysis on the creator's 500 px thumbnails: colour, sharpness,
near-duplicates, time gaps, plus contact sheets the assistant can look at."""
from __future__ import annotations

import colorsys
import concurrent.futures as cf
import io
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

from .album import Draft, Photo, local_time
from .api import AntigroClient

CACHE = Path.home() / ".cache" / "empik-album-mcp"

HUE_NAMES = [(15, "red"), (45, "orange"), (70, "yellow"), (160, "green"), (200, "cyan"),
             (255, "blue"), (290, "purple"), (335, "pink"), (360, "red")]


def font(size: int, bold: bool = True) -> ImageFont.ImageFont:
    for name in (("DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"), "Arial Bold.ttf", "arialbd.ttf", "Arial.ttf"):
        for base in ("/usr/share/fonts/truetype/dejavu/", "/Library/Fonts/", "/System/Library/Fonts/Supplemental/",
                     "C:/Windows/Fonts/", ""):
            try:
                return ImageFont.truetype(base + name, size)
            except OSError:
                continue
    return ImageFont.load_default()


def thumb_path(draft: Draft, p: Photo) -> Path:
    return CACHE / draft.design_id / f"{p.asset_id}.jpg"


def ensure_thumbs(client: AntigroClient, draft: Draft, photos: list[Photo] | None = None) -> None:
    todo = [p for p in (photos or draft.photos) if not thumb_path(draft, p).exists() and (p.thumb_url or p.url)]
    with cf.ThreadPoolExecutor(8) as ex:
        list(ex.map(lambda p: client.download(p.thumb_url or p.url, thumb_path(draft, p)), todo))


def open_thumb(draft: Draft, p: Photo) -> Image.Image:
    # creator thumbnails are already rotated upright; do not apply EXIF orientation again
    return Image.open(thumb_path(draft, p)).convert("RGB")


def _hash(im: Image.Image, n: int = 16) -> np.ndarray:
    g = np.asarray(im.convert("L").resize((n + 1, n)), dtype=float)
    return (g[:, 1:] > g[:, :-1]).flatten()


def hue_name(h: float | None) -> str:
    if h is None:
        return "neutral"
    return next(name for lim, name in HUE_NAMES if h < lim)


def features(draft: Draft, p: Photo) -> dict:
    im = open_thumb(draft, p)
    sm = np.asarray(im.resize((64, 64)), dtype=float) / 255
    hsv = np.array([colorsys.rgb_to_hsv(*px) for px in sm.reshape(-1, 3)])
    sat, val = hsv[:, 1], hsv[:, 2]
    m = sat > 0.2
    hue = None
    if m.sum() > 50:
        ang = hsv[m, 0] * 2 * np.pi
        hue = float(np.degrees(np.arctan2(np.sin(ang).mean(), np.cos(ang).mean())) % 360)
    g = np.asarray(im.convert("L"), dtype=float)
    lap = g[1:-1, 1:-1] * 4 - g[:-2, 1:-1] - g[2:, 1:-1] - g[1:-1, :-2] - g[1:-1, 2:]
    bright = float(val.mean())
    return {
        "hue": hue_name(hue),
        "saturation": round(float(sat.mean()), 2),
        "brightness": round(bright, 2),
        "tone": "night/dark" if bright < 0.3 else "bright" if bright > 0.65 else "mid",
        "warm": round(float((sm[..., 0] - sm[..., 2]).mean()), 2),
        "sharpness": round(float(lap.var()), 0),
        "_hash": _hash(im),
    }


def analyze(client: AntigroClient, draft: Draft, tz_offset_hours: float = 0, gap_hours: float = 3,
            dup_threshold: int = 25) -> list[dict]:
    ensure_thumbs(client, draft)
    usage = draft.usage()
    rows = []
    for p in draft.photos:
        f = features(draft, p)
        lt = local_time(p, tz_offset_hours)
        rows.append({"n": p.n, "name": p.name, "time": lt.strftime("%Y-%m-%d %H:%M") if lt else None,
                     "orientation": "landscape" if p.aspect > 1.05 else "portrait" if p.aspect < 0.95 else "square",
                     "aspect": round(p.aspect, 2), "megapixels": round(p.width * p.height / 1e6, 1),
                     "used_on": usage.get(p.n, []), **f})
    # duplicates (any distance in time: shared copies often carry wrong dates)
    for i, a in enumerate(rows):
        for b in rows[i + 1:]:
            if int((a["_hash"] != b["_hash"]).sum()) <= dup_threshold:
                b.setdefault("duplicate_of", a.get("duplicate_of", a["n"]))
    # events: new event after a gap; identical timestamps flag forwarded/shared photos
    ev = 0
    prev = None
    seen_ts: dict[str, int] = {}
    for r, p in zip(rows, draft.photos):
        if p.taken and (prev is None or (p.taken - prev).total_seconds() > gap_hours * 3600):
            ev += 1
        r["event"] = ev
        prev = p.taken or prev
        if p.taken:
            key = p.taken.isoformat()
            seen_ts[key] = seen_ts.get(key, 0) + 1
    # series: shots of one scene taken within 2 minutes -> candidates for an equal pair (STYLE.md)
    series, prev_t = 0, None
    for r, p in zip(rows, draft.photos):
        if p.taken and prev_t and (p.taken - prev_t).total_seconds() <= 120:
            r["series"] = series
            prev_row = rows[r["n"] - 2]
            prev_row.setdefault("series", series)
        else:
            series += 1
        prev_t = p.taken
    for r, p in zip(rows, draft.photos):
        if p.taken and seen_ts[p.taken.isoformat()] >= 3:
            r["note"] = "same timestamp as other photos - probably received/forwarded, date unreliable"
        del r["_hash"]
    low = sorted(r["sharpness"] for r in rows)
    cutoff = low[len(low) // 10] if low else 0
    for r in rows:
        if r["sharpness"] <= cutoff:
            r["possibly_blurry"] = True
    return rows


def contact_sheet(client: AntigroClient, draft: Draft, numbers: list[int], tz_offset_hours: float = 0,
                  cols: int = 6, cell: int = 260) -> bytes:
    photos = [draft.photo(n) for n in numbers]
    ensure_thumbs(client, draft, photos)
    usage = draft.usage()
    rows = (len(photos) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 24)), "white")
    d = ImageDraw.Draw(sheet)
    big, small = font(22), font(15, bold=False)
    for i, p in enumerate(photos):
        im = ImageOps.contain(open_thumb(draft, p), (cell - 8, cell - 8))
        x, y = (i % cols) * cell, (i // cols) * (cell + 24)
        sheet.paste(im, (x + (cell - im.width) // 2, y + (cell - im.height) // 2))
        label = str(p.n)
        d.rectangle([x + 4, y + 4, x + 12 + 14 * len(label), y + 30], fill="black")
        d.text((x + 8, y + 5), label, fill="yellow", font=big)
        lt = local_time(p, tz_offset_hours)
        caption = (lt.strftime("%m-%d %H:%M") if lt else "?") + ("  ✓" + ",".join(usage[p.n]) if p.n in usage else "")
        d.text((x + 6, y + cell), caption, fill="black", font=small)
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=82)
    return buf.getvalue()


def photo_image(client: AntigroClient, draft: Draft, n: int) -> bytes:
    p = draft.photo(n)
    ensure_thumbs(client, draft, [p])
    buf = io.BytesIO()
    open_thumb(draft, p).save(buf, "JPEG", quality=88)
    return buf.getvalue()
