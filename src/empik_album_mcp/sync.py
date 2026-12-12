"""Working alongside the browser: design status, what changed since we loaded it, merging our pages
onto newer versions, and local backups taken before every write.

The creator autosaves the whole document from every open tab and the server does not reject stale
versions, so these helpers keep the user's edits safe on our side."""
from __future__ import annotations

import copy
import gzip
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from .album import Draft
from .api import decode_editor_data

CACHE = Path.home() / ".cache" / "empik-album-mcp"
_BACKUP_RE = re.compile(r"v(\d+)_(\d{8}T\d{6})\.json\.gz$")


# ---- status ----------------------------------------------------------------------
def status(design: dict, draft: Draft | None = None) -> dict:
    """Server state of a design plus warnings that block or endanger saving."""
    editor = decode_editor_data(design)
    pages_in_layout = None
    if editor:
        w = editor["creator"]["work"]
        pages_in_layout = len(w["projectsGroup"][w["currentProjectId"]]["pagesIds"]) - 3  # front, back, spine
    product_pages = (design.get("customizedParameters") or {}).get("dynamicPages")
    out = {
        "server_version": design.get("editorDataVersion"),
        "last_change": design.get("lastUpdateAt"),
        "status": design.get("status"),
        "read_only": bool(design.get("readOnly")),
        "product_pages": product_pages,
        "pages_in_layout": pages_in_layout,
        "backups": len(list_backups(design["id"])) if design.get("id") else 0,
        "warnings": [],
    }
    if out["read_only"]:
        out["warnings"].append(
            "Read-only: the design was added to the cart (status ACCEPTED). Nothing can be saved until the user "
            "removes it from the cart and chooses to edit the project in the creator.")
    if product_pages and pages_in_layout is not None and product_pages != pages_in_layout:
        out["warnings"].append(
            f"The product has {product_pages} pages but the saved layout has {pages_in_layout}. The creator has "
            "not saved its page change yet: ask the user to open the design, wait until it saves, and close it.")
    if draft is not None:
        out["draft_version"] = draft.version
        out["changed_on_server_since_load"] = design.get("editorDataVersion") != draft.version
        out["unsaved_pages"] = sorted((draft.page_label(p) for p in draft.touched if p in draft.pages), key=_page_key)
        if out["changed_on_server_since_load"]:
            out["warnings"].append(
                "The design was changed in the browser since it was loaded. Call diff to see what changed; "
                "save will put only your changed pages on top of it.")
    return out


def _page_key(label: str) -> tuple[int, str]:
    order = {"front": -3, "back": -2, "spine": -1}
    return (order[label], "") if label in order else (int(label), "")


# ---- comparing -------------------------------------------------------------------
def _r(v: float) -> float:
    return round(float(v), 1)


def page_signature(page: dict) -> dict:
    """What the user sees on a page, ignoring how the creator formats numbers or orders keys."""
    slots, texts = [], []
    for iid in page.get("itemsIds", []):
        it = page["itemsGroup"].get(iid)
        if not it:
            continue
        if it["type"] == "ImageSlot" and it["params"].get("assetId"):
            v = it["vertices"]
            iv = it["params"].get("imageVertices") or [{"x": 0, "y": 0}] * 3
            slots.append({"asset": it["params"]["assetId"],
                          "rect": [_r(v[0]["x"]), _r(v[0]["y"]), _r(v[2]["x"]), _r(v[2]["y"])],
                          "crop": [_r(iv[0]["x"]), _r(iv[0]["y"]), _r(iv[2]["x"]), _r(iv[2]["y"])]})
        elif it["type"] in ("Text", "Clipart"):
            v = it["vertices"]
            texts.append({"type": it["type"], "text": it["params"].get("text"),
                          "fill": json.dumps(it["params"].get("fill")),
                          "rect": [_r(v[0]["x"]), _r(v[0]["y"]), _r(v[2]["x"]), _r(v[2]["y"])]})
    return {"slots": slots, "texts": texts, "background": (page.get("selectedBackgroundColor") or "").lower()}


def _pages(editor: dict) -> tuple[list[str], dict]:
    w = editor["creator"]["work"]
    p = w["projectsGroup"][w["currentProjectId"]]
    return p["pagesIds"], p["pagesGroup"]


def diff(base_editor: dict, latest: Draft) -> dict:
    """What changed on the server (``latest``) compared with ``base_editor``, the state our draft started
    from. Photo numbers are the latest ones."""
    byid = latest.photo_by_asset()
    num = lambda aid: byid[aid].n if aid in byid else aid  # noqa: E731
    base_ids, base_pages = _pages(base_editor)
    _, new_pages = _pages(latest.editor)
    if len(base_ids) != len(latest.project["pagesIds"]):
        # pages were inserted or removed and the creator renumbered the rest: compare page contents
        # by photos instead of page ids
        where = {}
        for pid in latest.project["pagesIds"]:
            for s_ in page_signature(new_pages[pid])["slots"]:
                where.setdefault(s_["asset"], latest.page_label(pid))
        base_assets = set(base_editor["creator"]["resources"]["assets"]["itemsIds"])
        return {"pages_added_or_removed": [len(base_ids) - 3, len(latest.project["pagesIds"]) - 3],
                "note": "Page count changed, so pages after the change were renumbered; reload before editing.",
                "pages_now": {latest.page_label(pid): latest.page_photos(pid) for pid in latest.project["pagesIds"]},
                "new_photos": [p.n for p in latest.photos if p.asset_id not in base_assets]}
    changes = []
    for pid in latest.project["pagesIds"]:
        label = latest.page_label(pid)
        if pid not in base_pages:
            changes.append({"page": label, "change": "page added",
                            "photos": [num(s["asset"]) for s in page_signature(new_pages[pid])["slots"]]})
            continue
        a, b = page_signature(base_pages[pid]), page_signature(new_pages[pid])
        if a == b:
            continue
        c: dict = {"page": label}
        pa, pb = [s["asset"] for s in a["slots"]], [s["asset"] for s in b["slots"]]
        if pa != pb:
            added = [num(x) for x in pb if x not in pa]
            removed = [num(x) for x in pa if x not in pb]
            if added:
                c["photos_added"] = added
            if removed:
                c["photos_removed"] = removed
            if not added and not removed:
                c["photos_reordered"] = [num(x) for x in pb]
        same = {s["asset"]: s for s in a["slots"]}
        moved = [num(s["asset"]) for s in b["slots"] if s["asset"] in same and same[s["asset"]]["rect"] != s["rect"]]
        recropped = [num(s["asset"]) for s in b["slots"] if s["asset"] in same
                     and same[s["asset"]]["rect"] == s["rect"] and same[s["asset"]]["crop"] != s["crop"]]
        if moved:
            c["slots_resized_or_moved"] = moved
        if recropped:
            c["photos_recropped"] = recropped
        if a["background"] != b["background"]:
            c["background"] = [a["background"] or None, b["background"] or None]
        if a["texts"] != b["texts"]:
            c["texts"] = [t["text"] for t in b["texts"] if t["type"] == "Text"]
        changes.append(c)
    removed_pages = [pid for pid in base_ids if pid not in new_pages]
    if removed_pages:
        changes.append({"change": f"{len(removed_pages)} page(s) removed"})
    base_assets = set(base_editor["creator"]["resources"]["assets"]["itemsIds"])
    new_photos = [p.n for p in latest.photos if p.asset_id not in base_assets]
    return {"pages_changed": changes, "new_photos": new_photos,
            "photo_numbers_shifted": bool(new_photos) or len(latest.photos) != len(base_assets & set(byid))}


# ---- merging -----------------------------------------------------------------------
def rebase(local: Draft, latest: Draft, force: bool = False) -> tuple[list[str], list[str]]:
    """Put the pages changed in ``local`` onto ``latest`` (modified in place).
    A page that was also changed on the server is a conflict and is left alone unless ``force``.
    Returns (applied page labels, conflicts)."""
    base_ids, base_pages = _pages(local.base_editor)
    if len(base_ids) != len(latest.project["pagesIds"]):
        # the creator numbers pages 1..N and renumbers everything after inserted/removed pages,
        # so page ids no longer point at the same pages: never merge by id then, not even with force
        return [], [f"pages were added or removed in the browser ({len(base_ids) - 3} -> "
                    f"{len(latest.project['pagesIds']) - 3} inner pages), so page numbers moved; "
                    "reload the design and redo your changes"]
    applied, conflicts = [], []
    for pid in local.touched:
        label = local.page_label(pid)
        if pid not in latest.pages:
            conflicts.append(f"{label}: removed in the browser")
            continue
        server_changed = pid not in base_pages or page_signature(base_pages[pid]) != page_signature(latest.pages[pid])
        if server_changed and not force:
            conflicts.append(f"{label}: also changed in the browser")
            continue
        applied.append(latest.page_label(pid))
    if conflicts and not force:
        return [], conflicts
    for pid in local.touched:
        if pid in latest.pages:
            latest.pages[pid] = copy.deepcopy(local.pages[pid])
            latest.touched.add(pid)
    # photos our pages use that the server copy does not list yet
    ids = latest.editor["creator"]["resources"]["assets"]["itemsIds"]
    for aid, item in local.assets.items():
        if aid not in latest.assets:
            latest.assets[aid] = copy.deepcopy(item)
            ids.append(aid)
    return sorted(applied, key=_page_key), conflicts


# ---- backups -------------------------------------------------------------------------
def backup_dir(design_id: str) -> Path:
    return CACHE / design_id / "backups"


def backup(design: dict) -> Path | None:
    """Keep the server copy (as it is now) before we overwrite it."""
    if not design.get("editorData"):
        return None
    d = backup_dir(design["id"])
    d.mkdir(parents=True, exist_ok=True)
    ts = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S")
    path = d / f"v{design.get('editorDataVersion') or 0}_{ts}.json.gz"
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        json.dump({k: design.get(k) for k in ("id", "editorData", "editorDataType", "editorDataVersion", "lastUpdateAt")}, fh)
    return path


def list_backups(design_id: str) -> list[dict]:
    out = []
    for p in sorted(backup_dir(design_id).glob("v*.json.gz")):
        m = _BACKUP_RE.search(p.name)
        if m:
            out.append({"version": int(m.group(1)), "taken_at_utc": m.group(2), "file": str(p)})
    return sorted(out, key=lambda b: (b["version"], b["taken_at_utc"]))


def load_backup(design_id: str, version: int) -> dict:
    hits = [b for b in list_backups(design_id) if b["version"] == version]
    if not hits:
        raise ValueError(f"No backup of version {version}; available: {[b['version'] for b in list_backups(design_id)]}")
    with gzip.open(hits[-1]["file"], "rt", encoding="utf-8") as fh:
        return decode_editor_data(json.load(fh))
