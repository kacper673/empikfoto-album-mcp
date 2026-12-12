"""In-memory editable copy ("draft") of a creator design."""
from __future__ import annotations

import copy
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from . import layout as L
from .api import AntigroClient, asset_item_from_registry, decode_editor_data, random_id

COVER_TYPES = {"FRONT_COVER": "front", "BACK_COVER": "back", "SPINE": "spine"}

# Defaults follow STYLE.md: full-bleed pages, thin white gutters, white background.
DEFAULT_BACKGROUND = "#ffffff"
DEFAULT_PADDING_MM = 0.0
TITLE_COLOR = "#b93131"  # red Tektur Bold title, as on one of the author's covers


def default_gutter(n_photos: int) -> float:
    return 3.0 if n_photos == 2 else 4.0


TITLE_TEMPLATE = {
    "isStatic": False, "isMovable": True, "allowRotate": True, "isRemovable": True,
    "type": "Text", "name": "Text",
    "params": {
        "fill": TITLE_COLOR, "fillOpacity": 100, "fontSize": 20, "fontFamily": "tektur-bold", "fontId": "tektur",
        "fontFile": "tektur-bold.woff", "fontType": "bold", "lineHeight": 100, "textDecoration": "none",
        "textAlign": "center", "textVertical": "top", "text": "", "defaultTemplateText": "",
        "isRequireChangeText": False, "hasEnabledVariants": False, "variantsParams": [], "allowChangeColor": True,
    },
    "domAttributes": {},
}


@dataclass
class Photo:
    n: int                      # 1-based chronological number used in all tools
    asset_id: str
    name: str
    width: int
    height: int
    taken: datetime | None
    thumb_url: str | None
    url: str | None

    @property
    def aspect(self) -> float:
        return self.width / self.height if self.height else 1.0


@dataclass
class Draft:
    design_id: str
    design: dict
    editor: dict
    version: int | None
    page_kinds: dict[str, str]          # page id -> "front"/"back"/"spine"/"inner"
    photos: list[Photo] = field(default_factory=list)
    dirty: bool = False
    # pages changed locally since load/save, and the server state they were based on;
    # save() uses both to put only our pages on top of edits made meanwhile in the browser
    touched: set[str] = field(default_factory=set)
    base_editor: dict | None = None

    def __post_init__(self) -> None:
        if self.base_editor is None:
            self.base_editor = copy.deepcopy(self.editor)

    def _touch(self, pid: str) -> None:
        self.touched.add(pid)
        self.dirty = True

    def mark_saved(self, version: int | None) -> None:
        self.version = version
        self.base_editor = copy.deepcopy(self.editor)
        self.touched.clear()
        self.dirty = False

    # ---- loading ---------------------------------------------------------
    @classmethod
    def load(cls, client: AntigroClient, design_id: str) -> "Draft":
        design = client.get_design(design_id)
        editor = decode_editor_data(design)
        if editor is None:
            raise ValueError("This design has never been opened in the creator, so it has no pages yet. "
                             "Open the link once in a browser, then try again.")
        kinds: dict[str, str] = {}
        d = cls(design_id, design, editor, design.get("editorDataVersion"), kinds)
        # page types come from the template each page was created from (it can differ from design.templateId)
        by_tpl_page: dict[tuple[str, str], str] = {}
        tpl_ids = {d.pages[pid].get("selectedTemplate", {}).get("templateId") for pid in d.project["pagesIds"]}
        for tid in filter(None, tpl_ids | {design.get("templateId")}):
            try:
                for p in client.get_template(tid).get("pageTemplates", []):
                    by_tpl_page[(tid, p["id"])] = COVER_TYPES.get(p.get("type", ""), "inner")
            except Exception:
                pass
        for i, pid in enumerate(d.project["pagesIds"]):
            sel = d.pages[pid].get("selectedTemplate", {})
            kind = by_tpl_page.get((sel.get("templateId"), sel.get("templatePageId")))
            if kind is None:
                kind = ["front", "back", "spine"][i] if i < 3 else "inner"
            # templates reuse inner page templates for extra pages; only the first 3 can be covers
            kinds[pid] = kind if (i < 3 or kind == "inner") else "inner"
        d.refresh_photos(client.list_assets(design_id))
        return d

    def refresh_photos(self, registry: list[dict]) -> None:
        """Sync editorData asset entries with the server-side registry and number photos chronologically."""
        assets = self.assets
        ids = self.editor["creator"]["resources"]["assets"]["itemsIds"]
        for reg in registry:
            item = asset_item_from_registry(reg)
            if not item["url"]:
                continue
            if reg["assetId"] in assets:
                old = assets[reg["assetId"]]
                for k in ("savedFileIds", "savedFileGroup", "url", "thumbUrl", "mainSavedFileId", "widthPx", "heightPx"):
                    if item.get(k):
                        if old.get(k) != item[k]:
                            self.dirty = self.dirty or k == "url"
                        old[k] = item[k]
            else:
                assets[reg["assetId"]] = item
                ids.append(reg["assetId"])
                self.dirty = True
        reg_ids = {r["assetId"] for r in registry}
        photos = []
        for aid in ids:
            a = assets.get(aid)
            if not a or aid not in reg_ids or not a.get("widthPx"):
                continue
            taken = a.get("dateOriginal") or a.get("lastModified")
            try:
                t = datetime.fromisoformat(taken.replace("Z", "+00:00")) if taken else None
            except ValueError:
                t = None
            photos.append(Photo(0, aid, a.get("originalFileName") or aid, a["widthPx"], a["heightPx"], t,
                                a.get("thumbUrl"), a.get("url")))
        photos.sort(key=lambda p: (p.taken is None, p.taken or datetime.min, p.name))
        for i, p in enumerate(photos, 1):
            p.n = i
        self.photos = photos

    # ---- accessors ---------------------------------------------------------
    @property
    def project(self) -> dict:
        w = self.editor["creator"]["work"]
        return w["projectsGroup"][w["currentProjectId"]]

    @property
    def pages(self) -> dict:
        return self.project["pagesGroup"]

    @property
    def assets(self) -> dict:
        return self.editor["creator"]["resources"]["assets"]["itemsGroup"]

    def photo(self, n: int) -> Photo:
        if not 1 <= n <= len(self.photos):
            raise ValueError(f"No photo #{n} (design has {len(self.photos)} photos)")
        return self.photos[n - 1]

    def photo_by_asset(self) -> dict[str, Photo]:
        return {p.asset_id: p for p in self.photos}

    def inner_pages(self) -> list[str]:
        return [pid for pid in self.project["pagesIds"] if self.page_kinds[pid] == "inner"]

    def resolve_page(self, page: str | int) -> str:
        """Accepts 'front', 'back', 'spine' or the inner page number shown in the creator ('Strona N')."""
        key = str(page).strip().lower()
        aliases = {"przod": "front", "przód": "front", "tył": "back", "tyl": "back", "grzbiet": "spine"}
        key = aliases.get(key, key)
        if key in ("front", "back", "spine"):
            return next(pid for pid, k in self.page_kinds.items() if k == key)
        inner = self.inner_pages()
        n = int(key)
        if not 1 <= n <= len(inner):
            raise ValueError(f"Page {page} out of range 1..{len(inner)}")
        return inner[n - 1]

    def page_label(self, pid: str) -> str:
        kind = self.page_kinds[pid]
        return kind if kind != "inner" else str(self.inner_pages().index(pid) + 1)

    def spreads(self) -> list[list[int | None]]:
        """Inner page numbers as printed: page 1 is alone on the right, the last page may be alone on the left."""
        n = len(self.inner_pages())
        out: list[list[int | None]] = [[None, 1]]
        i = 2
        while i <= n:
            out.append([i, i + 1] if i + 1 <= n else [i, None])
            i += 2
        return out

    def page_size(self, pid: str) -> tuple[float, float]:
        page = self.pages[pid]
        coll = self._collage(page)
        item = coll or next(iter(page["itemsGroup"].values()))
        v = item["vertices"]
        return v[2]["x"] - v[0]["x"], v[2]["y"] - v[0]["y"]

    @staticmethod
    def _collage(page: dict) -> dict | None:
        return next((v for v in page["itemsGroup"].values() if v["type"] == "Collage"), None)

    def page_photos(self, pid: str) -> list[int]:
        byid = self.photo_by_asset()
        out = []
        for iid in self.pages[pid]["itemsIds"]:
            it = self.pages[pid]["itemsGroup"][iid]
            if it["type"] == "ImageSlot" and it["params"].get("assetId") in byid:
                out.append(byid[it["params"]["assetId"]].n)
        return out

    def usage(self) -> dict[int, list[str]]:
        u: dict[int, list[str]] = {}
        for pid in self.project["pagesIds"]:
            for n in self.page_photos(pid):
                u.setdefault(n, []).append(self.page_label(pid))
        return u

    # ---- editing -----------------------------------------------------------
    def set_page(self, page: str | int, photos: list[int], hero: int | None = None,
                 background: str | None = DEFAULT_BACKGROUND, padding: float | None = None,
                 gutter: float | None = None, focus: dict[int, tuple[float, float]] | None = None,
                 keep_order: bool = True, fit: str = "cover") -> dict:
        """Lay out a page. ``fit="cover"`` fills every slot and crops the photo to it;
        ``fit="contain"`` shrinks each slot to its photo's proportions inside the layout cell, so the
        whole photo is shown with white space around it (e.g. a portrait photo on a square page)."""
        if fit not in ("cover", "contain"):
            raise ValueError("fit must be 'cover' or 'contain'")
        pid = self.resolve_page(page)
        if self.page_kinds[pid] == "spine":
            raise ValueError("The spine holds text only; use set_text")
        pg = self.pages[pid]
        coll = self._collage(pg)
        if coll is None:
            raise ValueError("This page has no photo collage in its template")
        if hero is not None and hero not in photos:
            raise ValueError("hero must be one of photos")
        w, h = self.page_size(pid)
        if padding is None:
            padding = DEFAULT_PADDING_MM
        if gutter is None:
            gutter = default_gutter(len(photos))
        focus = focus or {}
        # remove old slots of this collage
        for k in [k for k, v in pg["itemsGroup"].items()
                  if v["type"] == "ImageSlot" and v.get("collageProjectItemId") == coll["id"]]:
            del pg["itemsGroup"][k]
            pg["itemsIds"].remove(k)
        result = {"page": self.page_label(pid), "score": 0.0, "slots": []}
        if photos:
            ids = [f"p{n}" for n in photos]
            aspects = {f"p{n}": self.photo(n).aspect for n in photos}
            tree, score = L.best_layout(ids, aspects, f"p{hero}" if hero else None, w, h, padding, gutter, keep_order)
            rs = L.rects(tree, padding, padding, w - 2 * padding, h - 2 * padding, gutter)
            for leaf in L.leaves(tree):
                n = int(leaf[1:])
                ph = self.photo(n)
                x, y, sw, sh = rs[leaf]
                if fit == "contain":
                    x, y, sw, sh = L.contain(x, y, sw, sh, ph.aspect)
                fx, fy = focus.get(n, (0.5, 0.45))
                sid = "ImageSlot_" + random_id(8)
                pg["itemsGroup"][sid] = {
                    "isStatic": False, "isMovable": False, "allowRotate": False, "isRemovable": False,
                    "id": sid, "type": "ImageSlot", "name": "ImageSlot", "vertices": L.box(x, y, sw, sh),
                    "params": {"isReplaceable": True, "imageVertices": L.cover(sw, sh, ph.width, ph.height, fx, fy),
                               "imageWidthPx": ph.width, "imageHeightPx": ph.height, "hasEnabledVariants": False,
                               "variantsParams": [], "assetId": ph.asset_id, "src": ph.url, "originalSrc": ph.url,
                               "isVector": False},
                    "domAttributes": {}, "collageProjectItemId": coll["id"]}
                pg["itemsIds"].append(sid)
                result["slots"].append({"photo": n, "x": round(x, 1), "y": round(y, 1), "w": round(sw, 1), "h": round(sh, 1),
                                        "crop": round(L.crop_loss(sw / sh, ph.aspect), 2)})
            coll["params"].update({"tree": tree, "gutter": gutter, "padding": padding,
                                   "photoAspects": {f"p{n}": self.photo(n).aspect for n in photos}})
            result["score"] = score
            result["fit"] = fit
        else:
            coll["params"].update({"tree": {"type": "leaf", "photoId": "p0"}, "photoAspects": {"p0": 1}})
            # keep one empty slot so the creator shows a placeholder
            sid = "ImageSlot_" + random_id(8)
            pg["itemsGroup"][sid] = {
                "isStatic": False, "isMovable": False, "allowRotate": False, "isRemovable": False, "id": sid,
                "type": "ImageSlot", "name": "ImageSlot", "vertices": L.box(0, 0, w, h),
                "params": {"isReplaceable": True, "imageVertices": L.box(0, 0, 0, 0), "imageWidthPx": 0,
                           "imageHeightPx": 0, "hasEnabledVariants": False, "variantsParams": []},
                "domAttributes": {}, "collageProjectItemId": coll["id"]}
            pg["itemsIds"].append(sid)
        if background:
            pg["selectedBackgroundColor"] = background
        self._touch(pid)
        return result

    def set_text(self, page: str | int, text: str, color: str | None = None, font_size: float | None = None,
                 top_mm: float | None = None, height_mm: float | None = None) -> str:
        """Spine: sets the spine text. Other pages: adds or replaces one title text box."""
        pid = self.resolve_page(page)
        pg = self.pages[pid]
        texts = [v for v in pg["itemsGroup"].values() if v["type"] == "Text"]
        if self.page_kinds[pid] == "spine":
            if not texts:
                raise ValueError("Spine has no text field in this template")
            t = texts[0]
            t["params"]["text"] = text
            if color:
                t["params"]["fill"] = [color, t["params"]["fill"][1]] if isinstance(t["params"].get("fill"), list) else color
        else:
            w, h = self.page_size(pid)
            t = next((v for v in texts if v["id"].startswith("Text_title_")), None)
            if t is None:
                t = copy.deepcopy(TITLE_TEMPLATE)
                t["id"] = t["templateItemId"] = "Text_title_" + random_id(8)
                pg["itemsGroup"][t["id"]] = t
                pg["itemsIds"].append(t["id"])
            top = 26 if top_mm is None else top_mm
            hh = 34 if height_mm is None else height_mm
            margin = w * 0.115
            t["vertices"] = L.box(margin, top, w - 2 * margin, hh)
            t["params"]["text"] = text
            if color:
                t["params"]["fill"] = color
            if font_size:
                t["params"]["fontSize"] = font_size
        self._touch(pid)
        return self.page_label(pid)

    def set_background(self, page: str | int, color: str) -> None:
        pid = self.resolve_page(page)
        self.pages[pid]["selectedBackgroundColor"] = color
        self._touch(pid)

    def set_backgrounds(self, pages: list[str], color: str, only_if: list[str] | None = None) -> list[str]:
        """Set the background of several pages; with ``only_if`` only pages whose current colour is one of
        those (case-insensitive, '' = no colour set) change. Returns the labels of changed pages."""
        allowed = {c.lower() for c in only_if} if only_if else None
        changed = []
        for page in pages:
            pid = self.resolve_page(page)
            cur = (self.pages[pid].get("selectedBackgroundColor") or "").lower()
            if allowed is not None and cur not in allowed:
                continue
            if cur != color.lower():
                self.pages[pid]["selectedBackgroundColor"] = color
                self._touch(pid)
                changed.append(self.page_label(pid))
        return changed

    # ---- changes that keep the existing layout ----------------------------------
    def _slots(self, pid: str) -> list[dict]:
        pg = self.pages[pid]
        return [pg["itemsGroup"][i] for i in pg["itemsIds"]
                if pg["itemsGroup"][i]["type"] == "ImageSlot" and pg["itemsGroup"][i]["params"].get("assetId")]

    @staticmethod
    def _rect(item: dict) -> tuple[float, float, float, float]:
        v = item["vertices"]
        return v[0]["x"], v[0]["y"], v[2]["x"] - v[0]["x"], v[2]["y"] - v[0]["y"]

    @staticmethod
    def _focus(slot: dict) -> tuple[float, float]:
        """Focal point (0..1 of the image) currently at the centre of the slot, so re-cropping keeps it."""
        _, _, sw, sh = Draft._rect(slot)
        iv = slot["params"].get("imageVertices") or []
        if len(iv) < 3:
            return 0.5, 0.45
        ox, oy = iv[0]["x"], iv[0]["y"]
        iw, ih = iv[2]["x"] - ox, iv[2]["y"] - oy
        if iw <= 0 or ih <= 0:
            return 0.5, 0.45
        return min(1.0, max(0.0, (sw / 2 - ox) / iw)), min(1.0, max(0.0, (sh / 2 - oy) / ih))

    def page_style(self, page: str | int) -> dict:
        """What a page looks like now: photos in reading order, hero, margins, background and fit."""
        pid = self.resolve_page(page)
        slots = self._slots(pid)
        byid = self.photo_by_asset()
        coll = self._collage(self.pages[pid]) or {"params": {}}
        w, h = self.page_size(pid)
        photos = [byid[s["params"]["assetId"]].n for s in slots if s["params"]["assetId"] in byid]
        areas = [self._rect(s)[2] * self._rect(s)[3] for s in slots]
        hero = photos[areas.index(max(areas))] if len(photos) >= 3 and areas else None
        fit = "cover"
        if len(slots) == 1:
            x, y, sw, sh = self._rect(slots[0])
            if sw * sh < 0.97 * w * h:
                fit = "contain"
        return {"page": self.page_label(pid), "photos": photos, "hero": hero,
                "padding": coll["params"].get("padding", DEFAULT_PADDING_MM),
                "gutter": coll["params"].get("gutter"), "fit": fit,
                "background": self.pages[pid].get("selectedBackgroundColor")}

    def restyle_page(self, page: str | int, padding: float | None = None, gutter: float | None = None,
                     background: str | None = None, fit: str | None = None) -> dict:
        """Change margins, gutters, background or fit and keep the photos, their places and their crop."""
        pid = self.resolve_page(page)
        st = self.page_style(page)
        if not st["photos"]:
            if background:
                self.set_background(page, background)
            return {"page": st["page"], "photos": [], "kept_layout": True}
        pg = self.pages[pid]
        coll = self._collage(pg)
        w, h = self.page_size(pid)
        old_pad = float(coll["params"].get("padding", 0) or 0)
        old_gut = float(coll["params"].get("gutter", default_gutter(len(st["photos"]))) or 0)
        new_pad = old_pad if padding is None else padding
        new_gut = old_gut if gutter is None else gutter
        tree = coll["params"].get("tree")
        slots = self._slots(pid)
        match: dict[str, str] = {}
        if tree and len(L.leaves(tree)) == len(slots):
            cells = L.rects(tree, old_pad, old_pad, w - 2 * old_pad, h - 2 * old_pad, old_gut)
            for s in slots:
                x, y, sw, sh = self._rect(s)
                cx, cy = x + sw / 2, y + sh / 2
                hit = [k for k, (rx, ry, rw, rh) in cells.items()
                       if rx - 0.5 <= cx <= rx + rw + 0.5 and ry - 0.5 <= cy <= ry + rh + 0.5 and k not in match.values()]
                if len(hit) != 1:
                    match = {}
                    break
                match[s["id"]] = hit[0]
        if not match:  # layout was changed by hand: lay the same photos out again
            res = self.set_page(page, st["photos"], st["hero"], background or st["background"],
                                new_pad, None if gutter is None and old_gut == default_gutter(len(st["photos"])) else new_gut,
                                keep_order=True, fit=fit or st["fit"])
            res["kept_layout"] = False
            return res
        new_cells = L.rects(tree, new_pad, new_pad, w - 2 * new_pad, h - 2 * new_pad, new_gut)
        byid = self.photo_by_asset()
        out = []
        for s in slots:
            ph = byid.get(s["params"]["assetId"])
            ox, oy, ow, oh = old_cell = cells[match[s["id"]]]
            x, y, sw, sh = self._rect(s)
            was_contain = sw < ow - 0.5 or sh < oh - 0.5
            use_contain = fit == "contain" or (fit is None and was_contain)
            nx, ny, nw, nh = new_cells[match[s["id"]]]
            if use_contain and ph:
                nx, ny, nw, nh = L.contain(nx, ny, nw, nh, ph.aspect)
            fx, fy = self._focus(s)
            s["vertices"] = L.box(nx, ny, nw, nh)
            if ph:
                s["params"]["imageVertices"] = L.cover(nw, nh, ph.width, ph.height, fx, fy)
                out.append({"photo": ph.n, "crop": round(L.crop_loss(nw / nh, ph.aspect), 2)})
        coll["params"].update({"padding": new_pad, "gutter": new_gut})
        if background:
            pg["selectedBackgroundColor"] = background
        self._touch(pid)
        return {"page": st["page"], "kept_layout": True, "padding": new_pad, "gutter": new_gut, "slots": out}

    def _find_slot(self, n: int, page: str | int | None = None) -> tuple[str, dict]:
        aid = self.photo(n).asset_id
        pids = [self.resolve_page(page)] if page is not None else self.project["pagesIds"]
        for pid in pids:
            for s in self._slots(pid):
                if s["params"]["assetId"] == aid:
                    return pid, s
        raise ValueError(f"Photo {n} is not placed" + (f" on page {page}" if page is not None else ""))

    def _put(self, slot: dict, ph: Photo, focus: tuple[float, float] = (0.5, 0.45)) -> float:
        _, _, sw, sh = self._rect(slot)
        slot["params"].update({"assetId": ph.asset_id, "src": ph.url, "originalSrc": ph.url,
                               "imageWidthPx": ph.width, "imageHeightPx": ph.height,
                               "imageVertices": L.cover(sw, sh, ph.width, ph.height, *focus)})
        return round(L.crop_loss(sw / sh, ph.aspect), 2)

    def swap_photos(self, a: int, b: int) -> dict:
        """Exchange two photos in place (also across pages); slot sizes stay as they are.
        A photo that is not placed yet takes the other one's slot."""
        try:
            pa, sa = self._find_slot(a)
        except ValueError:
            pa, sa = None, None
        pb, sb = self._find_slot(b)
        if sa is None:
            crop = self._put(sb, self.photo(a))
            self._touch(pb)
            return {"replaced": b, "with": a, "page": self.page_label(pb), "crop": crop}
        ca = self._put(sa, self.photo(b))
        cb = self._put(sb, self.photo(a))
        self._touch(pa)
        self._touch(pb)
        return {"swapped": [a, b], "pages": [self.page_label(pa), self.page_label(pb)], "crop": {b: ca, a: cb}}

    def move_photo(self, n: int, to_page: str | int, position: int | None = None) -> dict:
        """Move a photo to another page; both pages are laid out again with their margins, gutters,
        background and hero kept. ``position`` is the 1-based place in the target's reading order
        (default: chronological)."""
        src_pid, _ = self._find_slot(n)
        dst_pid = self.resolve_page(to_page)
        if src_pid == dst_pid:
            raise ValueError("The photo is already on that page")
        src = self.page_style(self.page_label(src_pid))
        dst = self.page_style(self.page_label(dst_pid))
        rest = [p for p in src["photos"] if p != n]
        target = list(dst["photos"])
        if position is None:
            target = sorted(target + [n], key=lambda k: (self.photo(k).taken is None, self.photo(k).taken or datetime.min, k))
        else:
            target.insert(max(0, position - 1), n)
        if len(target) > 7:
            raise ValueError("A page holds at most 7 photos")
        r1 = self.set_page(self.page_label(src_pid), rest, src["hero"] if src["hero"] in rest else None,
                           src["background"], src["padding"], None,
                           fit=src["fit"] if len(rest) == 1 else "cover")
        r2 = self.set_page(self.page_label(dst_pid), target, dst["hero"], dst["background"], dst["padding"], None,
                           keep_order=position is not None or len(target) > 4,
                           fit=dst["fit"] if len(target) == 1 else "cover")
        return {"from": r1, "to": r2}

    # ---- page count ------------------------------------------------------------
    def _empty_page_like(self, near_pid: str) -> dict:
        """A new empty page in the creator's format: the collage of an existing page with one placeholder."""
        src_pid = next((p for p in [near_pid, *self.inner_pages()] if self._collage(self.pages[p])), None)
        if src_pid is None:
            raise ValueError("No page with a photo collage to copy the empty page format from")
        src = self.pages[src_pid]
        w, h = self.page_size(src_pid)
        coll = copy.deepcopy(self._collage(src))
        coll["id"] = "Collage_" + random_id(8)
        coll.pop("templateItemId", None)
        coll["params"].update({"tree": {"type": "leaf", "photoId": "p0"}, "photoAspects": {"p0": 1}})
        sid = "ImageSlot_" + random_id(8)
        slot = {"isStatic": False, "isMovable": False, "allowRotate": False, "isRemovable": False, "id": sid,
                "type": "ImageSlot", "name": "ImageSlot", "vertices": L.box(0, 0, w, h),
                "params": {"isReplaceable": True, "imageVertices": L.box(0, 0, 0, 0), "imageWidthPx": 0,
                           "imageHeightPx": 0, "hasEnabledVariants": False, "variantsParams": []},
                "domAttributes": {}, "collageProjectItemId": coll["id"]}
        page = {"id": "", "selectedTemplate": copy.deepcopy(src.get("selectedTemplate", {})),
                "isOrientationChanged": False, "manipulator": {"editedItemsIds": [], "points": [], "mode": "base"},
                "itemsIds": [sid, coll["id"]], "itemsGroup": {sid: slot, coll["id"]: coll},
                "selectedBackgroundColor": self.pages[near_pid].get("selectedBackgroundColor") or DEFAULT_BACKGROUND}
        return page

    def page_is_empty(self, pid: str) -> bool:
        items = self.pages[pid]["itemsGroup"].values()
        return not any((i["type"] == "ImageSlot" and i["params"].get("assetId"))
                       or (i["type"] == "Text" and (i["params"].get("text") or "").strip())
                       or i["type"] == "Clipart" for i in items)

    def change_page_count(self, inner_pages: int, insert_after: int | None = None,
                          remove: list[int] | None = None) -> dict:
        """Add empty pages after inner page ``insert_after`` (default: at the end) or remove empty pages
        (``remove``: inner page numbers; default: the last empty ones). Pages are renumbered 1..N as the
        creator does. Only the layout changes here; the product's page count is set by the caller."""
        inner = self.inner_pages()
        cur = len(inner)
        order = list(self.project["pagesIds"])
        if inner_pages > cur:
            k = inner_pages - cur
            after = cur if insert_after is None else insert_after
            if not 0 <= after <= cur:
                raise ValueError(f"insert_after must be 0..{cur}")
            near = inner[max(after, 1) - 1]
            new_pages = [self._empty_page_like(near) for _ in range(k)]
            pos = order.index(inner[after - 1]) + 1 if after else order.index(inner[0])
            tmp_ids = [f"__new{i}" for i in range(k)]
            for t, pg in zip(tmp_ids, new_pages):
                self.pages[t] = pg
                self.page_kinds[t] = "inner"
            order[pos:pos] = tmp_ids
            change = {"added": list(range(after + 1, after + k + 1))}
        elif inner_pages < cur:
            k = cur - inner_pages
            nums = sorted(remove) if remove else [n for n in range(cur, 0, -1) if self.page_is_empty(inner[n - 1])][:k]
            if len(nums) != k or len(set(nums)) != k:
                raise ValueError(f"Need {k} empty pages to remove, found {len(nums)}: {sorted(nums)}")
            busy = [n for n in nums if not 1 <= n <= cur or not self.page_is_empty(inner[n - 1])]
            if busy:
                raise ValueError(f"Pages {busy} are not empty; move or remove their photos and texts first")
            drop = {inner[n - 1] for n in nums}
            order = [p for p in order if p not in drop]
            for p in drop:
                del self.pages[p]
                del self.page_kinds[p]
            change = {"removed": sorted(nums)}
        else:
            return {"changed": False}
        # renumber like the creator: ids are positions 1..N
        old_groups = {p: self.pages[p] for p in order}
        kinds = {p: self.page_kinds[p] for p in order}
        self.pages.clear()
        self.page_kinds.clear()
        for i, p in enumerate(order, 1):
            nid = str(i)
            pg = old_groups[p]
            pg["id"] = nid
            self.pages[nid] = pg
            self.page_kinds[nid] = kinds[p]
        self.project["pagesIds"] = [str(i) for i in range(1, len(order) + 1)]
        self.project["currentPageId"] = "1"
        self.touched = set(self.project["pagesIds"])
        self.dirty = True
        change.update({"inner_pages": len(self.inner_pages()), "changed": True})
        return change

    # ---- summaries -----------------------------------------------------------
    def summary(self) -> dict:
        d = self.design
        inner = self.inner_pages()
        w, h = self.page_size(inner[0]) if inner else (0, 0)
        u = self.usage()
        return {
            "design_id": self.design_id,
            "product": (d.get("externalData") or {}).get("offerId") or d.get("designTypeCode"),
            "inner_pages": len(inner),
            "inner_page_size_mm_with_bleed": [round(w, 1), round(h, 1)],
            "spreads": self.spreads(),
            "photos_uploaded": len(self.photos),
            "photos_used": len(u),
            "editor_data_version": self.version,
            "unsaved_changes": self.dirty,
            "pages": {self.page_label(pid): self.page_photos(pid) for pid in self.project["pagesIds"]},
        }


def local_time(p: Photo, tz_offset_hours: float) -> datetime | None:
    return p.taken + timedelta(hours=tz_offset_hours) if p.taken else None
