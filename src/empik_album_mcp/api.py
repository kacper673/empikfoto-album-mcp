"""Thin client for the Antigro designer API used by the Empik Foto creator.

This is an unofficial, reverse-engineered API. Everything here works without
logging in: the 32-character design id (``clientDesignId``) is the only key,
so treat design links like passwords.
"""
from __future__ import annotations

import base64
import gzip
import json
import mimetypes
import random
import re
import string
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import httpx

API_BASE = "https://designer.antigro.com/api/puzzle-backend"
SHOP_BASE = "https://www.empikfoto.pl"
CREATOR_URL = "https://creator.empikfoto.pl/pl?clientDesignId={id}"

_ID_RE = re.compile(r"(?:clientDesignId=)?([0-9a-f]{32})")


class ApiError(RuntimeError):
    pass


class VersionConflict(ApiError):
    """The design was saved by someone else (e.g. the browser) since we loaded it."""


def parse_design_id(link_or_id: str) -> str:
    m = _ID_RE.search(link_or_id.strip())
    if not m:
        raise ValueError(f"Not a design link or id: {link_or_id!r}")
    return m.group(1)


def creator_url(design_id: str) -> str:
    return CREATOR_URL.format(id=design_id)


def random_id(n: int = 10) -> str:
    return "".join(random.choice(string.ascii_letters + string.digits) for _ in range(n))


def decode_editor_data(design: dict) -> dict | None:
    raw = design.get("editorData")
    if not raw:
        return None
    if design.get("editorDataType") == "GZIP":
        raw = gzip.decompress(base64.b64decode(raw)).decode()
    return json.loads(raw)


def encode_editor_data(editor: dict) -> str:
    data = json.dumps(editor, separators=(",", ":"), ensure_ascii=False).encode()
    return base64.b64encode(gzip.compress(data)).decode()


class AntigroClient:
    def __init__(self, timeout: float = 120.0, http: httpx.Client | None = None):
        self.http = http or httpx.Client(timeout=timeout, headers={"User-Agent": "empik-album-mcp"})

    # ---- designs -------------------------------------------------------
    def _get_json(self, path: str) -> Any:
        r = self.http.get(f"{API_BASE}/{path}")
        if r.status_code != 200:
            raise ApiError(f"GET {path}: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def get_design(self, design_id: str) -> dict:
        return self._get_json(f"designs/{design_id}")

    def get_design_type(self, code: str) -> dict:
        return self._get_json(f"design-types/{code}")

    def page_count_config(self, design: dict) -> dict | None:
        """{'min', 'max', 'step', 'extra'} for products with a variable page count; ``extra`` is the number
        of creator pages that are not inner pages (front, back, spine)."""
        spec = self.get_design_type(design["designTypeCode"]).get("designSpec", {})
        cfg = (spec.get("baseConfig") or {}).get("dynamicPages")
        if not cfg:
            return None
        extra = 0
        m = re.fullmatch(r"\s*dynamicPages\s*\+\s*(\d+)\s*", cfg.get("dynamicPagesToCreatorPages") or "dynamicPages + 0")
        if m:
            extra = int(m.group(1))
        return {"min": int(cfg["minValue"]), "max": int(cfg["maxValue"]), "step": int(cfg.get("step") or 1),
                "extra": extra}

    def set_page_count_parameter(self, design: dict, pages: int) -> None:
        """Set the product's page count, as the creator does when pages are added (PATCH of the design)."""
        params = dict(design.get("customizedParameters") or {})
        params["dynamicPages"] = pages
        r = self.http.patch(f"{API_BASE}/designs/{design['id']}",
                            json={"customizedParameters": params, "volume": design.get("volume", 1)})
        if r.status_code != 200:
            raise ApiError(f"Changing the page count failed: HTTP {r.status_code} {r.text[:200]}")

    def price(self, design_id: str, pages: int) -> float | None:
        """Gross price in PLN the shop calculator gives for this design with ``pages`` pages."""
        r = self.http.post(f"{API_BASE}/designs/{design_id}/calc-price", json={"dynamicPages": pages})
        if r.status_code != 200:
            return None
        return (r.json().get("currentPrice") or {}).get("grossPrice") or r.json().get("grossPrice")

    def get_template(self, template_id: str) -> dict:
        return self._get_json(f"templates/{template_id}")

    def list_assets(self, design_id: str) -> list[dict]:
        return self._get_json(f"designs/{design_id}/assets")

    def save_editor_data(self, design_id: str, editor: dict, expected_version: int | None) -> dict:
        """Save the whole document. The server does NOT reject stale versions,
        so we check ourselves right before writing."""
        current = self.get_design(design_id).get("editorDataVersion")
        if current != expected_version:
            raise VersionConflict(
                f"Design changed since it was loaded (version {expected_version} -> {current}). "
                "Close it in the browser and reload it with open_design."
            )
        params = {} if expected_version is None else {"editorDataVersion": expected_version}
        r = self.http.put(
            f"{API_BASE}/designs/{design_id}",
            params=params,
            json={"editorData": encode_editor_data(editor), "editorDataType": "GZIP"},
        )
        if r.status_code == 409:
            raise VersionConflict("Server reported a version conflict")
        if r.status_code != 200:
            raise ApiError(f"Save failed: HTTP {r.status_code} {r.text[:200]}")
        return r.json()

    def create_design(self, product_id: int | str) -> str:
        """Create a new, empty design for an Empik Foto product id (numeric id
        from the product page's ``/product/create?productId=`` link)."""
        r = self.http.get(f"{SHOP_BASE}/product/create", params={"productId": product_id}, follow_redirects=False)
        loc = r.headers.get("location", "")
        if r.status_code not in (301, 302, 303) or "clientDesignId" not in loc:
            raise ApiError(f"Could not create design for product {product_id}: HTTP {r.status_code}")
        return parse_design_id(loc)

    # ---- assets ----------------------------------------------------------
    def upload_asset(self, design_id: str, path: str | Path, asset_id: str | None = None,
                     last_modified: str | None = None) -> dict:
        path = Path(path)
        asset_id = asset_id or random_id()
        if last_modified is None:
            last_modified = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        ctype = mimetypes.guess_type(path.name)[0] or "image/jpeg"
        with path.open("rb") as fh:
            r = self.http.post(
                f"{API_BASE}/designs/{design_id}/assets",
                params={"assetId": asset_id},
                data={"lastModified": last_modified},
                files={"file": (path.name, fh, ctype)},
                timeout=900,
            )
        if r.status_code != 200:
            raise ApiError(f"Upload of {path.name} failed: HTTP {r.status_code} {r.text[:200]}")
        body = r.json()
        body.setdefault("assetId", asset_id)
        return body

    def download(self, url: str, dest: Path) -> Path:
        dest.parent.mkdir(parents=True, exist_ok=True)
        with self.http.stream("GET", url, timeout=600) as r:
            if r.status_code != 200:
                raise ApiError(f"Download failed: HTTP {r.status_code} {url}")
            with dest.open("wb") as fh:
                for chunk in r.iter_bytes():
                    fh.write(chunk)
        return dest


def files_by_type(registry_asset: dict) -> dict[str, dict]:
    return {f["fileType"]: f for f in registry_asset.get("savedFiles", [])}


def asset_item_from_registry(reg: dict) -> dict:
    """Build the editorData ``resources.assets`` entry for a server-side asset."""
    files = files_by_type(reg)
    org = files.get("ORG_IMAGE", {})
    img = files.get("IMAGE") or org
    thumb = files.get("IMAGE_THUMB") or img
    meta = org.get("metadata") or {}
    return {
        "id": reg["assetId"],
        "originalFileName": org.get("originalFileName") or img.get("originalFileName"),
        "loadStatus": "ready",
        "source": "upload",
        "savedFileIds": [f["id"] for f in reg.get("savedFiles", [])],
        "savedFileGroup": {f["id"]: f for f in reg.get("savedFiles", [])},
        "allFilesIntegrityProblems": [],
        "dateOriginal": meta.get("dateOriginal") or meta.get("lastModified"),
        "lastModified": meta.get("lastModified"),
        "thumbUrl": thumb.get("accessUrl"),
        "url": img.get("accessUrl"),
        "widthPx": int(img.get("imageWidth") or 0),
        "heightPx": int(img.get("imageHeight") or 0),
        "contentType": "RASTER",
        "mainSavedFileId": img.get("id"),
    }
