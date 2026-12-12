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
from typing import Annotated, Any, Literal

import httpx
from pydantic import Field
from mcp.server.mcpserver import Image, MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from . import analysis, render, sync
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
5. save - backs up the server copy, then writes. If the user edited the design in the browser meanwhile,
   only the pages you changed are put on top of their version; a page changed on both sides is a conflict
   (call diff, then redo it on the fresh version or save with force). An open creator tab autosaves its
   older copy over yours, so ask the user to close the tab before you save and reload it afterwards.

Working with the user's own edits
- design_status: version, last change, cart lock (read-only), page-count mismatch, unsaved pages.
- diff: what the user changed in the browser since you loaded or saved (photos, crops, backgrounds, texts).
  Check it whenever the user says they edited something, and never undo their changes.
- Small changes keep the user's layout: restyle_page (margins/gutters/background/fit), set_background for
  many pages at once, swap_photos, move_photo. set_page lays a page out from scratch.
- list_backups / restore_backup: every save keeps the previous server copy locally.
- set_page_count adds empty pages (in steps the product allows, 4 for photo books) after a chosen page,
  or removes empty pages. It changes the price: it reports the old and new price; tell the user.
  Pages after the insertion point get new numbers.

Album style: follow STYLE.md (call get_style_guide before planning a book). In short:
- Story about people and places. Select ~40-50% of photos; group photos and everyday moments count.
- Similar shots of one scene are NOT duplicates: put them side by side as an equal pair (diptych).
  Drop only true duplicates, screenshots, blurry/dark/accidental and "technical" shots.
- Chapters by place in travel order; inside a chapter group by theme, mood and colour, not by the hour.
- Open and close the book with the best group photos, even out of chronology. Never repeat a photo.
- Pages: ~1/3 single full-bleed photos, ~1/3 equal pairs, the rest grids of 3-4 (one hero, 30-50%)
  and a few 5-7 photo "memory" pages. Two similar panoramas on facing pages read as one wide image.
- Full bleed (padding 0), thin white gutters (3 mm for pairs, 4 mm otherwise), white background.
  These are set_page defaults; change them only if the user asks.
- A single photo whose shape differs a lot from the page (crop > 0.2, e.g. a portrait photo on a square
  page) gets fit="contain": the whole photo at full page height with white bands, instead of a crop.
- One palette per spread; keep night photos away from bright daytime ones.
- Front cover: one photo (the crew or the most characteristic scene), no title unless asked;
  a requested title uses red #b93131 Tektur Bold at the top (set_text default).
- Use the trip's time-zone offset when reading times (photo times are stored in UTC).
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


def style_guide_text() -> str:
    """STYLE.md ships inside the package; in a source checkout it sits at the repository root."""
    for path in (Path(__file__).with_name("STYLE.md"), Path(__file__).resolve().parents[2] / "STYLE.md"):
        if path.exists():
            return path.read_text(encoding="utf-8")
    return "STYLE.md not found; follow the style summary in the server instructions."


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
def get_style_guide() -> str:
    """The user's photo-book style (STYLE.md): selection, structure, page layouts, colour, cover.
    Read it before planning an album."""
    return style_guide_text()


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
             photos: Annotated[list[int], Field(description="Photo numbers in reading order, 0-7 photos; [] empties the page")],
             hero: Annotated[int | None, Field(description="Photo that should get the largest slot")] = None,
             background: Annotated[str | None, Field(description="Page colour; default white as in STYLE.md, None keeps the current one")] = "#ffffff",
             padding_mm: Annotated[float | None, Field(description="Page margin in mm; default 0 (full bleed)")] = None,
             gutter_mm: Annotated[float | None, Field(description="White gap between photos in mm; default 3 for pairs, 4 otherwise")] = None,
             focus: Annotated[dict[str, list[float]] | None, Field(description="Per-photo focal point {'12': [0.5, 0.3]} (x, y in 0..1)")] = None,
             keep_order: Annotated[bool, Field(description="False lets the layout reorder up to 4 photos to crop less")] = True,
             fit: Annotated[Literal["cover", "contain"], Field(description="'cover' (default) fills each slot and crops; 'contain' shows the whole photo, centred, with white space around it (e.g. a portrait photo alone on a square page)")] = "cover") -> str:
    """Lay out a page in the local draft. The layout (collage tree) is chosen automatically to crop as
    little as possible and give the hero the most space. Returns slots with crop loss per photo."""
    d = _draft(design)
    foc = {int(k): (float(v[0]), float(v[1])) for k, v in (focus or {}).items()}
    res = d.set_page(page, photos, hero, background, padding_mm, gutter_mm, foc, keep_order, fit)
    return json.dumps(res, ensure_ascii=False)


@tool
def set_text(design: DesignArg,
             page: Annotated[str, Field(description="'spine', 'front', 'back' or an inner page number")],
             text: str, color: str | None = None,
             font_size: float | None = None,
             top_mm: Annotated[float | None, Field(description="Distance of the title box from the top edge (default 26 mm)")] = None) -> str:
    """Set the spine text, or add/replace a single title text box on a page (e.g. the front cover).
    Default title look follows STYLE.md: red #b93131 Tektur Bold, centred near the top."""
    return f"text set on {_draft(design).set_text(page, text, color, font_size, top_mm)}"


def _page_labels(d: Draft, spec: str) -> list[str]:
    """'all', 'inner', 'front', '8-11,21' ... -> page labels."""
    key = spec.strip().lower()
    if key == "all":
        return [d.page_label(p) for p in d.project["pagesIds"]]
    if key == "inner":
        return [d.page_label(p) for p in d.inner_pages()]
    out: list[str] = []
    for part in key.replace(" ", "").split(","):
        if part in ("front", "back", "spine", "przód", "przod", "tył", "tyl", "grzbiet"):
            out.append(part)
        elif part:
            out += [str(n) for n in _parse_range(part, len(d.inner_pages()))]
    return out


@tool
def set_background(design: DesignArg,
                   pages: Annotated[str, Field(description="One page, a list/range like '8-11,21', 'inner' or 'all'")],
                   color: str,
                   only_if: Annotated[list[str] | None, Field(description="Change only pages whose current colour is one of these, e.g. ['#ffffff']")] = None) -> str:
    """Change the background colour of one or many pages without touching their layout."""
    d = _draft(design)
    changed = d.set_backgrounds(_page_labels(d, pages), color, only_if)
    return json.dumps({"changed_pages": changed}, ensure_ascii=False)


@tool
def restyle_page(design: DesignArg, page: str,
                 padding_mm: Annotated[float | None, Field(description="New page margin; None keeps it")] = None,
                 gutter_mm: Annotated[float | None, Field(description="New gap between photos; None keeps it")] = None,
                 background: Annotated[str | None, Field(description="New background colour; None keeps it")] = None,
                 fit: Annotated[Literal["cover", "contain"] | None, Field(description="None keeps each photo's current fit")] = None) -> str:
    """Change margins, gutters, background or fit of a page while keeping its photos, their places and
    the user's crops. Use it instead of set_page for pages the user arranged themselves."""
    return json.dumps(_draft(design).restyle_page(page, padding_mm, gutter_mm, background, fit), ensure_ascii=False)


@tool
def swap_photos(design: DesignArg, photo_a: int, photo_b: int) -> str:
    """Exchange two placed photos in their slots (also across pages) without changing any layout.
    If photo_a is not placed yet, it takes photo_b's slot."""
    return json.dumps(_draft(design).swap_photos(photo_a, photo_b), ensure_ascii=False)


@tool
def move_photo(design: DesignArg, photo: int,
               to_page: Annotated[str, Field(description="Target page")],
               position: Annotated[int | None, Field(description="1-based place in the target's reading order; default chronological")] = None) -> str:
    """Move a photo to another page. Both pages are laid out again with their margins, background
    and hero kept."""
    return json.dumps(_draft(design).move_photo(photo, to_page, position), ensure_ascii=False)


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
def design_status(design: DesignArg) -> str:
    """Server state of the design: version and time of the last change, cart lock (read-only),
    product page count vs saved layout, whether it changed since you loaded it, your unsaved pages."""
    did = parse_design_id(design)
    st = sync.status(client.get_design(did), drafts.get(did))
    st["creator_link"] = creator_url(did)
    return json.dumps(st, ensure_ascii=False)


@tool
def diff(design: DesignArg) -> str:
    """What changed in the creator since you loaded or last saved the design: pages whose photos,
    slots, crops, background or texts changed, added/removed pages and newly uploaded photos.
    Photo numbers are the current ones (they shift when photos are uploaded)."""
    did = parse_design_id(design)
    d = drafts.get(did)
    if d is None:
        return "Open the design first; diff compares with the version you loaded."
    latest = Draft.load(client, did)
    out = sync.diff(d.base_editor, latest)
    out.update({"loaded_version": d.version, "server_version": latest.version,
                "your_unsaved_pages": sync.status(latest.design, d)["unsaved_pages"]})
    return json.dumps(out, ensure_ascii=False)


@tool
def save(design: DesignArg,
         force: Annotated[bool, Field(description="Also overwrite pages that the user changed in the browser too")] = False) -> str:
    """Write your changes to the creator. The server copy is backed up first. If the design changed
    in the browser since you loaded it, only the pages you changed are put on top of the user's
    version; pages changed on both sides are reported and nothing is written (unless force)."""
    d = _draft(design)
    did = d.design_id
    server = client.get_design(did)
    st = sync.status(server, d)
    if st["read_only"]:
        return "NOT SAVED: " + st["warnings"][0]
    if not d.dirty and server.get("editorDataVersion") == d.version:
        return "Nothing to save."
    sync.backup(server)
    note = ""
    target = d
    if server.get("editorDataVersion") != d.version:
        latest = Draft.load(client, did)
        applied, conflicts = sync.rebase(d, latest, force)
        if conflicts:
            return json.dumps({"saved": False, "conflicts": conflicts,
                               "next": "Call diff to see the user's changes, then reload (open_design reload=true) and "
                                       "redo your edits on those pages, or save with force=true to overwrite them."},
                              ensure_ascii=False)
        target = latest
        note = (f"The design had been changed in the browser (version {d.version} -> {latest.version}); "
                f"only your pages {applied} were put on top of it. Photo numbers may have changed: "
                "call open_design again before further edits.")
    try:
        res = client.save_editor_data(did, target.editor, target.version)
    except VersionConflict as e:
        return f"NOT SAVED: {e} Try again."
    target.mark_saved(res.get("editorDataVersion"))
    drafts[did] = target
    warn = [w for w in st["warnings"] if "page" in w and "product" in w]
    return json.dumps({"saved": True, "version": target.version, "note": note or None, "warnings": warn or None,
                       "tell_user": "Close any open creator tab before a save (it autosaves its older copy) and reload "
                                    f"it now: {creator_url(did)}"}, ensure_ascii=False)


@tool
def set_page_count(design: DesignArg,
                   pages: Annotated[int, Field(description="New number of inner pages (as the shop counts them, e.g. 28, 32, 36...)")],
                   insert_after: Annotated[int | None, Field(description="Add the new empty pages after this inner page; default: at the end")] = None,
                   remove: Annotated[list[int] | None, Field(description="When shrinking: inner page numbers to remove (must be empty); default: the last empty pages")] = None) -> str:
    """Change the number of pages of the book, like 'Add 4 pages' in the creator, and save at once.
    Changes the price. Your other unsaved edits are saved with it."""
    d = _draft(design)
    did = d.design_id
    server = client.get_design(did)
    st = sync.status(server, d)
    if st["read_only"]:
        return "NOT CHANGED: " + st["warnings"][0]
    if server.get("editorDataVersion") != d.version:
        return ("NOT CHANGED: the design was changed in the browser since you loaded it. Save or drop your edits, "
                "reload it (open_design reload=true) and try again.")
    cfg = client.page_count_config(server)
    if not cfg:
        return "NOT CHANGED: this product has a fixed number of pages."
    cur = len(d.inner_pages())
    product = (server.get("customizedParameters") or {}).get("dynamicPages")
    if product is not None and product != cur:
        return f"NOT CHANGED: product says {product} pages but the layout has {cur}; " + " ".join(st["warnings"])
    if not cfg["min"] <= pages <= cfg["max"] or (pages - cfg["min"]) % cfg["step"]:
        return f"NOT CHANGED: this product allows {cfg['min']}-{cfg['max']} pages in steps of {cfg['step']}."
    if pages == cur:
        return "Nothing to change."
    before = client.price(did, cur)
    sync.backup(server)
    work = Draft(did, server, copy.deepcopy(d.editor), d.version, dict(d.page_kinds), d.photos,
                 base_editor=d.base_editor)
    change = work.change_page_count(pages, insert_after, remove)
    # Order matters: the creator trims pages beyond the product count and appends missing ones at the end.
    # Growing: raise the count first. Shrinking: save the shorter layout first.
    if pages > cur:
        client.set_page_count_parameter(server, pages)
        try:
            res = client.save_editor_data(did, work.editor, work.version)
        except Exception:
            client.set_page_count_parameter(server, cur)
            raise
    else:
        res = client.save_editor_data(did, work.editor, work.version)
        client.set_page_count_parameter(server, pages)
    work.mark_saved(res.get("editorDataVersion"))
    drafts[did] = Draft.load(client, did)
    after = client.price(did, pages)
    return json.dumps({"saved": True, **change, "price_before_pln": before, "price_after_pln": after,
                       "note": "Pages after the change were renumbered; check open_design before further edits.",
                       "tell_user": f"Reload the creator tab: {creator_url(did)}"}, ensure_ascii=False)


@tool
def list_backups(design: DesignArg) -> str:
    """Local backups of the design, one taken before every save (version and UTC time)."""
    did = parse_design_id(design)
    return json.dumps([{k: b[k] for k in ("version", "taken_at_utc")} for b in sync.list_backups(did)])


@tool
def restore_backup(design: DesignArg, version: Annotated[int, Field(description="Version number from list_backups")]) -> str:
    """Put a backed-up version back into the creator (the current server copy is backed up first)."""
    did = parse_design_id(design)
    editor = sync.load_backup(did, version)
    server = client.get_design(did)
    st = sync.status(server)
    if st["read_only"]:
        return "NOT RESTORED: " + st["warnings"][0]
    sync.backup(server)
    res = client.save_editor_data(did, editor, server.get("editorDataVersion"))
    drafts.pop(did, None)
    return json.dumps({"restored_version": version, "new_version": res.get("editorDataVersion"),
                       "tell_user": f"Reload the creator tab: {creator_url(did)}"})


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
    tgt.mark_saved(res.get("editorDataVersion"))
    drafts[tid] = tgt
    return json.dumps({"copied_photos": copied, "failed": failed, "creator_link": creator_url(tid)}, ensure_ascii=False)


def main() -> None:
    mcp.run()


if __name__ == "__main__":
    main()
