"""Local preview of pages and spreads, drawn from the draft and thumbnails.
Nothing is sent anywhere: this is how the assistant checks a layout before saving."""
from __future__ import annotations

import io

from PIL import Image, ImageDraw

from .album import Draft
from .analysis import ensure_thumbs, font, open_thumb
from .api import AntigroClient

SCALE = 2.2  # px per mm


def _fill(v) -> str:
    return v if isinstance(v, str) else (v[0] if v else "#000000")


def render_page(draft: Draft, pid: str, scale: float = SCALE) -> Image.Image:
    page = draft.pages[pid]
    w, h = draft.page_size(pid)
    im = Image.new("RGB", (max(1, int(w * scale)), max(1, int(h * scale))), page.get("selectedBackgroundColor") or "#ffffff")
    d = ImageDraw.Draw(im)
    byid = draft.photo_by_asset()
    for iid in page["itemsIds"]:
        it = page["itemsGroup"][iid]
        v = it.get("vertices") or []
        if it["type"] == "ImageSlot" and it["params"].get("assetId") in byid:
            p = byid[it["params"]["assetId"]]
            sx, sy = v[0]["x"], v[0]["y"]
            sw, sh = v[2]["x"] - sx, v[2]["y"] - sy
            iv = it["params"]["imageVertices"]
            ix, iy = iv[0]["x"], iv[0]["y"]
            iw, ih = iv[2]["x"] - ix, iv[2]["y"] - iy
            ph = open_thumb(draft, p).resize((max(1, int(iw * scale)), max(1, int(ih * scale))))
            crop = ph.crop((int(-ix * scale), int(-iy * scale), int((-ix + sw) * scale), int((-iy + sh) * scale)))
            im.paste(crop, (int(sx * scale), int(sy * scale)))
        elif it["type"] == "ImageSlot":
            sx, sy = v[0]["x"], v[0]["y"]
            d.rectangle([sx * scale, sy * scale, v[2]["x"] * scale, v[2]["y"] * scale], outline="#bbbbbb", width=3)
        elif it["type"] == "Text" and it["params"].get("text") and v:
            size = max(10, int(float(it["params"].get("fontSize") or 12) * scale * 1.3))
            cx = (v[0]["x"] + v[2]["x"]) / 2 * scale
            cy = (v[0]["y"] + v[2]["y"]) / 2 * scale
            d.text((cx, cy), it["params"]["text"], fill=_fill(it["params"].get("fill")), font=font(size), anchor="mm")
    return im


def render_spreads(client: AntigroClient, draft: Draft, inner_from: int = 1, inner_to: int | None = None,
                   include_cover: bool = False, max_width: int = 1400) -> bytes:
    ensure_thumbs(client, draft, [draft.photo(n) for pid in draft.project["pagesIds"] for n in draft.page_photos(pid)])
    inner = draft.inner_pages()
    inner_to = min(inner_to or len(inner), len(inner))
    label_font = font(22)
    rows: list[Image.Image] = []
    if include_cover:
        front, back = render_page(draft, draft.resolve_page("front")), render_page(draft, draft.resolve_page("back"))
        r = Image.new("RGB", (back.width + front.width + 10, max(back.height, front.height) + 30), "#cccccc")
        r.paste(back, (0, 30))
        r.paste(front, (back.width + 10, 30))
        ImageDraw.Draw(r).text((5, 3), "okładka: tył | przód", fill="black", font=label_font)
        rows.append(r)
    for left, right in draft.spreads():
        nums = [n for n in (left, right) if n is not None]
        if not any(inner_from <= n <= inner_to for n in nums):
            continue
        pw, ph = (int(x * SCALE) for x in draft.page_size(inner[0]))
        r = Image.new("RGB", (2 * pw, ph + 30), "#cccccc")
        for slot, n in enumerate((left, right)):
            if n is None:
                continue
            r.paste(render_page(draft, inner[n - 1]), (slot * pw, 30))
            ImageDraw.Draw(r).text((slot * pw + 5, 3), f"strona {n}", fill="black", font=label_font)
        rows.append(r)
    if not rows:
        raise ValueError("No pages in that range")
    width = max(r.width for r in rows)
    sheet = Image.new("RGB", (width, sum(r.height + 10 for r in rows)), "white")
    y = 0
    for r in rows:
        sheet.paste(r, (0, y))
        y += r.height + 10
    if sheet.width > max_width:
        sheet = sheet.resize((max_width, int(sheet.height * max_width / sheet.width)))
    buf = io.BytesIO()
    sheet.save(buf, "JPEG", quality=82)
    return buf.getvalue()
