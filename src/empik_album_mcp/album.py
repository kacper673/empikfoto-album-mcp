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
        self.dirty = True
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
        self.dirty = True
        return self.page_label(pid)

    def set_background(self, page: str | int, color: str) -> None:
        self.pages[self.resolve_page(page)]["selectedBackgroundColor"] = color
        self.dirty = True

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
