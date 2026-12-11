"""MCP server: lets an assistant look at the photos of an Empik Foto design,
curate them and lay out the pages, then save the result for the user to polish
in the creator."""
from __future__ import annotations

import copy
import functools
import json
import logging
import tempfile
from pathlib import Path
from typing import Annotated, Any

import httpx
from pydantic import Field
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import analysis, render
from .album import Draft
from .api import AntigroClient, ApiError, VersionConflict, creator_url, parse_design_id

logging.getLogger("httpx").setLevel(logging.WARNING)

INSTRUCTIONS = """\
Tools for curating photo books in the Empik Foto creator (creator.empikfoto.pl, built on Antigro).

Workflow
1. open_design(link) - loads the design into a local draft. Photos are numbered 1..N chronologically;
   every tool uses these numbers. Pages: 'front', 'back', 'spine', or the inner page number the creator
   shows as 'Strona N'. Page 1 is alone on the right; then spreads (2,3), (4,5)...
2. list_photos + contact_sheet - read metadata (local time, orientation, colour, tone, sharpness,
   duplicates, events) AND look at every photo yourself before deciding anything.
3. Plan the whole book first (chapters, which photos, which hero shots, what faces what on each spread),
   then set_page for each page, set_text for title/spine.
4. preview - always look at the spreads and fix bad crops (crop > 0.35 on an important photo) before saving.
5. save - writes the draft. It refuses if the design changed meanwhile; the user must not edit the same
   design in the browser while you work. Tell the user to reload the creator tab afterwards.

Default curation style (adjust to what the user asks for)
- Keep chronology at chapter level (trip days / events), but inside a chapter group by theme and colour:
  similar subjects and palettes on the same spread; night photos together.
- Pick the strongest, most artistic frames as full-bleed single pages (1 photo => padding 0), and
  pair them with a facing page holding 2-4 related everyday photos.
- Prefer equal pairs of same-orientation photos; mix orientations only in 3-5 photo grids with a hero.
- Use everyday/people photos too, but drop duplicates, bursts, screenshots, blurry and dull shots.
- A darker background colour (e.g. #1c2331) suits pages of night photos; most pages stay white.
- Use the time-zone offset of the trip when reading times (photo times are stored in UTC).
- Never save over the user's original design unless they asked; offer copy_design into a new design
  (create_design) for experiments.
"""

mcp = MCPServer("empik-album", instructions=INSTRUCTIONS)


def tool(fn):
    """Register a tool whose expected failures reach the model as readable messages."""
    @functools.wraps(fn)
    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except (ValueError, KeyError, ApiError, OSError) as e:
            raise ToolError(f"{type(e).__name__}: {e}") from e
        except httpx.HTTPError as e:
            raise ToolError(f"Network error: {e}") from e
    return mcp.tool()(wrapper)
client = AntigroClient()
drafts: dict[str, Draft] = {}
settings: dict[str, float] = {}


def _draft(design: str) -> Draft:
    did = parse_design_id(design)
    if did not in drafts:
        drafts[did] = Draft.load(client, did)
    return drafts[did]


def _tz(design: str, tz: float | None) -> float:
    did = parse_design_id(design)
    if tz is not None:
        settings[did] = tz
    return settings.get(did, 0.0)


def _parse_range(spec: str | None, maximum: int) -> list[int]:
    if not spec:
        return list(range(1, maximum + 1))
    out: list[int] = []
    for part in spec.replace(" ", "").split(","):
        if "-" in part:
            a, b = part.split("-")
            out += list(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return [n for n in out if 1 <= n <= maximum]


DesignArg = Annotated[str, Field(description="Creator link (…clientDesignId=…) or the 32-character design id")]


@tool
def open_design(design: DesignArg,
                tz_offset_hours: Annotated[float | None, Field(description="Local time zone of the photos, e.g. 8 for China")] = None,
                reload: Annotated[bool, Field(description="Discard unsaved changes and reload from the server")] = False) -> str:
    """Load a design and summarise it: product, pages, spreads, photos and which page uses which photo."""
    did = parse_design_id(design)
    if reload or did not in drafts:
        drafts[did] = Draft.load(client, did)
    _tz(design, tz_offset_hours)
    s = drafts[did].summary()
    s["creator_link"] = creator_url(did)
    return json.dumps(s, ensure_ascii=False)


@tool
def list_photos(design: DesignArg, tz_offset_hours: float | None = None,
                gap_hours: Annotated[float, Field(description="Gap that starts a new event")] = 3.0) -> str:
    """Metadata for every photo: number, local time, orientation, colour, tone, sharpness, duplicates,
    event number and pages that already use it. Look at contact sheets too - this is only a helper."""
    d = _draft(design)
    rows = analysis.analyze(client, d, _tz(design, tz_offset_hours), gap_hours)
    return json.dumps(rows, ensure_ascii=False)


@tool
def contact_sheet(design: DesignArg,
                  photos: Annotated[str | None, Field(description="Numbers/ranges like '1-24' or '3,7,10-12'. Default: first 24")] = None,
                  tz_offset_hours: float | None = None) -> Image:
    """Grid of up to 30 thumbnails labelled with photo numbers, local time and pages where used (✓)."""
    d = _draft(design)
    nums = _parse_range(photos or "1-24", len(d.photos))[:30]
    return Image(data=analysis.contact_sheet(client, d, nums, _tz(design, tz_offset_hours)), format="jpeg")


@tool
def view_photo(design: DesignArg, photo: int) -> Image:
    """One photo at 500 px, to judge details (faces, sharpness, composition, focal point)."""
    return Image(data=analysis.photo_image(client, _draft(design), photo), format="jpeg")


@tool
def set_page(design: DesignArg,
             page: Annotated[str, Field(description="'front', 'back' or inner page number ('Strona N')")],
             photos: Annotated[list[int], Field(description="Photo numbers in reading order, 0-6 photos; [] empties the page")],
             hero: Annotated[int | None, Field(description="Photo that should get the largest slot")] = None,
             background: Annotated[str | None, Field(description="Page colour like '#ffffff'")] = None,
             padding_mm: Annotated[float | None, Field(description="Page margin; default 0 for one photo, else 10")] = None,
             gutter_mm: float = 4,
             focus: Annotated[dict[str, list[float]] | None, Field(description="Per-photo focal point {'12': [0.5, 0.3]} (x, y in 0..1)")] = None,
             keep_order: Annotated[bool, Field(description="False lets the layout reorder up to 4 photos to crop less")] = True) -> str:
    """Lay out a page in the local draft. The layout (collage tree) is chosen automatically to crop as
    little as possible and give the hero the most space. Returns slots with crop loss per photo."""
    d = _draft(design)
    foc = {int(k): (float(v[0]), float(v[1])) for k, v in (focus or {}).items()}
    res = d.set_page(page, photos, hero, background, padding_mm, gutter_mm, foc, keep_order)
    return json.dumps(res, ensure_ascii=False)


@tool
def set_text(design: DesignArg,
             page: Annotated[str, Field(description="'spine', 'front', 'back' or an inner page number")],
             text: str, color: str | None = None,
             font_size: float | None = None,
             top_mm: Annotated[float | None, Field(description="Distance of the title box from the top edge (default 26 mm)")] = None) -> str:
    """Set the spine text, or add/replace a single title text box on a page (e.g. the front cover)."""
    return f"text set on {_draft(design).set_text(page, text, color, font_size, top_mm)}"


@tool
def set_background(design: DesignArg, page: str, color: str) -> str:
    """Change a page's background colour in the draft."""
    _draft(design).set_background(page, color)
    return "ok"


@tool
def preview(design: DesignArg,
            pages: Annotated[str | None, Field(description="Inner page range like '1-9'. Default: all")] = None,
            include_cover: bool = False) -> Image:
    """Render spreads of the local draft (unsaved changes included) so you can check the result."""
    d = _draft(design)
    n = len(d.inner_pages())
    rng = _parse_range(pages, n) or [1]
    return Image(data=render.render_spreads(client, d, min(rng), max(rng), include_cover), format="jpeg")


@tool
def save(design: DesignArg) -> str:
    """Write the draft to the creator. Fails without writing if the design was changed elsewhere."""
    d = _draft(design)
    try:
        res = client.save_editor_data(d.design_id, d.editor, d.version)
    except VersionConflict as e:
        return f"NOT SAVED: {e}"
    d.version = res.get("editorDataVersion")
    d.dirty = False
    return f"Saved (version {d.version}). Reload the creator tab: {creator_url(d.design_id)}"


@tool
def upload_photos(design: DesignArg,
                  paths: Annotated[list[str], Field(description="Image files or folders on this computer")]) -> str:
    """Upload local photos into the design (jpg, png, heic). They become available as new photo numbers."""
    d = _draft(design)
    files: list[Path] = []
    for p in map(Path, paths):
        if p.is_dir():
            files += sorted(f for f in p.iterdir() if f.suffix.lower() in {".jpg", ".jpeg", ".png", ".heic", ".gif"})
        elif p.is_file():
            files.append(p)
    ok, failed = 0, []
    for f in files:
        try:
            client.upload_asset(d.design_id, f)
            ok += 1
        except Exception as e:  # keep going
            failed.append(f"{f.name}: {e}")
    d.refresh_photos(client.list_assets(d.design_id))
    return json.dumps({"uploaded": ok, "failed": failed, "photos_now": len(d.photos),
                       "note": "Photo numbers were reassigned chronologically; call list_photos again. "
                               "Call save to keep them in the design."}, ensure_ascii=False)


@tool
def create_design(product_id: Annotated[int, Field(description="Numeric id from a product page's '/product/create?productId=' link")]) -> str:
    """Create a new empty design for an Empik Foto product (not added to cart)."""
    did = client.create_design(product_id)
    return json.dumps({"design_id": did, "creator_link": creator_url(did)})


@tool
def copy_design(source: DesignArg, target: DesignArg,
                only_used_photos: Annotated[bool, Field(description="Copy just the photos placed on pages")] = False) -> str:
    """Copy pages and photos of one design into another one of the same product, e.g. to experiment
    without touching the original. Uploads photo originals into the target (can take minutes)."""
    src = _draft(source)
    tid = parse_design_id(target)
    target_design = client.get_design(tid)
    if target_design.get("designTypeCode") != src.design.get("designTypeCode"):
        return f"Different products ({src.design.get('designTypeCode')} vs {target_design.get('designTypeCode')}); not copied."
    have = {a["assetId"] for a in client.list_assets(tid)}
    used = set(src.usage()) if only_used_photos else {p.n for p in src.photos}
    src_reg = {a["assetId"]: a for a in client.list_assets(src.design_id)}
    copied, failed = 0, []
    with tempfile.TemporaryDirectory() as tmp:
        for n in sorted(used):
            p = src.photo(n)
            if p.asset_id in have:
                continue
            org = next((f for f in src_reg[p.asset_id]["savedFiles"] if f["fileType"] == "ORG_IMAGE"), None)
            if not org:
                failed.append(p.name)
                continue
            path = Path(tmp) / org["originalFileName"]
            try:
                client.download(org["accessUrl"], path)
                lm = (org.get("metadata") or {}).get("lastModified")
                client.upload_asset(tid, path, asset_id=p.asset_id, last_modified=lm)
                copied += 1
            except Exception as e:
                failed.append(f"{p.name}: {e}")
            finally:
                path.unlink(missing_ok=True)
    editor = copy.deepcopy(src.editor)
    tgt = Draft(tid, target_design, editor, target_design.get("editorDataVersion"), dict(src.page_kinds))
    tgt.refresh_photos(client.list_assets(tid))
    for pid in tgt.project["pagesIds"]:  # point slots at the target's copies
        for it in tgt.pages[pid]["itemsGroup"].values():
            aid = it.get("params", {}).get("assetId") if it["type"] == "ImageSlot" else None
            if aid and aid in tgt.assets:
                it["params"]["src"] = it["params"]["originalSrc"] = tgt.assets[aid]["url"]
    res = client.save_editor_data(tid, tgt.editor, tgt.version)
    tgt.version = res.get("editorDataVersion")
    tgt.dirty = False
    drafts[tid] = tgt
    return json.dumps({"copied_photos": copied, "failed": failed, "creator_link": creator_url(tid)}, ensure_ascii=False)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
