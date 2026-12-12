"""Collage geometry for Antigro pages.

A page layout is a slicing tree (the same structure the creator stores in a
``Collage`` item)::

    {"type": "split", "direction": "ROW", "ratio": 0.6,
     "a": {"type": "leaf", "photoId": "p1"}, "b": {...}}

``ROW`` places ``a`` and ``b`` side by side, ``COLUMN`` stacks them.
``ratio`` is the share of the free space that goes to ``a``. All units are
millimetres of the page item (bleed included).
"""
from __future__ import annotations

from typing import Iterator

Rect = tuple[float, float, float, float]  # x, y, w, h


def leaves(tree: dict) -> list[str]:
    if tree["type"] == "leaf":
        return [tree["photoId"]]
    return leaves(tree["a"]) + leaves(tree["b"])


def rects(tree: dict, x: float, y: float, w: float, h: float, gutter: float) -> dict[str, Rect]:
    if tree["type"] == "leaf":
        return {tree["photoId"]: (x, y, w, h)}
    r = tree.get("ratio", 0.5)
    if tree["direction"] == "ROW":
        wa = (w - gutter) * r
        return {**rects(tree["a"], x, y, wa, h, gutter),
                **rects(tree["b"], x + wa + gutter, y, w - wa - gutter, h, gutter)}
    ha = (h - gutter) * r
    return {**rects(tree["a"], x, y, w, ha, gutter),
            **rects(tree["b"], x, y + ha + gutter, w, h - ha - gutter, gutter)}


def box(x: float, y: float, w: float, h: float) -> list[dict]:
    return [{"x": x, "y": y}, {"x": x + w, "y": y}, {"x": x + w, "y": y + h}, {"x": x, "y": y + h}]


def cover(slot_w: float, slot_h: float, img_w: float, img_h: float, fx: float = 0.5, fy: float = 0.45) -> list[dict]:
    """Image vertices relative to the slot so that the image covers the slot.
    ``fx``/``fy`` is the focal point of the image (0..1) kept as central as possible."""
    s = max(slot_w / img_w, slot_h / img_h)
    w, h = img_w * s, img_h * s
    ox = min(0.0, max(slot_w - w, slot_w / 2 - fx * w))
    oy = min(0.0, max(slot_h - h, slot_h / 2 - fy * h))
    return box(ox, oy, w, h)


def contain(x: float, y: float, w: float, h: float, aspect: float) -> tuple[float, float, float, float]:
    """The largest rectangle of the given aspect (w/h) centred inside the cell (x, y, w, h)."""
    if aspect >= w / h:
        cw, ch = w, w / aspect
    else:
        cw, ch = h * aspect, h
    return x + (w - cw) / 2, y + (h - ch) / 2, cw, ch


def crop_loss(slot_aspect: float, image_aspect: float) -> float:
    """Fraction of the image cut away when it covers a slot."""
    return 1 - min(slot_aspect, image_aspect) / max(slot_aspect, image_aspect)


def _ratio_choices(n_total: int, ideal: float) -> list[float]:
    extra = (0.38, 0.5, 0.62) if n_total <= 4 else (0.5, 0.62) if n_total == 5 else (0.5,) if n_total == 6 else ()
    return sorted({round(min(0.7, max(0.3, x)), 3) for x in (ideal, *extra)})


def _trees(ids: list[str], aspects: dict[str, float], n_total: int | None = None) -> Iterator[tuple[dict, float]]:
    n_total = n_total or len(ids)
    if len(ids) == 1:
        yield {"type": "leaf", "photoId": ids[0]}, aspects[ids[0]]
        return
    for k in range(1, len(ids)):
        for ta, aa in _trees(ids[:k], aspects, n_total):
            for tb, ab in _trees(ids[k:], aspects, n_total):
                for d in ("ROW", "COLUMN"):
                    ideal = aa / (aa + ab) if d == "ROW" else (1 / aa) / (1 / aa + 1 / ab)
                    for r in _ratio_choices(n_total, ideal):
                        asp = aa + ab if d == "ROW" else 1 / (1 / aa + 1 / ab)
                        yield {"type": "split", "direction": d, "ratio": r, "a": ta, "b": tb}, asp


HERO_SHARE = {1: 1.0, 2: 0.55, 3: 0.5, 4: 0.4, 5: 0.34, 6: 0.3, 7: 0.3}


def score_layout(tree: dict, aspects: dict[str, float], hero: str | None, w: float, h: float,
                 padding: float, gutter: float, min_side: float = 40) -> float:
    rs = rects(tree, padding, padding, w - 2 * padding, h - 2 * padding, gutter)
    total = sum(rw * rh for _, _, rw, rh in rs.values())
    score = 0.0
    for pid, (_, _, rw, rh) in rs.items():
        score += crop_loss(rw / rh, aspects[pid])
        if min(rw, rh) < min_side:
            score += 2
    if not hero and len(rs) == 2:
        a, b = (rw * rh for _, _, rw, rh in rs.values())
        score += abs(a - b) / total  # pairs should be equal (50/50)
    if hero:
        target = HERO_SHARE.get(len(rs), 0.3)
        share = rs[hero][2] * rs[hero][3] / total
        score += max(0.0, target - share) * 6 - 0.15 * max(0.0, share - target)
        if any(rw * rh > rs[hero][2] * rs[hero][3] + 1e-6 for pid, (_, _, rw, rh) in rs.items() if pid != hero):
            score += 1.0  # the hero must be the biggest photo on the page
    return score


def best_layout(ids: list[str], aspects: dict[str, float], hero: str | None = None, w: float = 216,
                h: float = 216, padding: float = 0, gutter: float = 4, keep_order: bool = True) -> tuple[dict, float]:
    """Search every slicing tree that keeps ``ids`` in reading order (or, with
    ``keep_order=False`` and up to 4 photos, in any order) and return the one that
    crops least while giving ``hero`` the biggest slot."""
    if not keep_order and 1 < len(ids) <= 4:
        from itertools import permutations
        results = [best_layout(list(o), aspects, hero, w, h, padding, gutter) for o in permutations(ids)]
        return min(results, key=lambda r: r[1])
    if not ids:
        raise ValueError("no photos")
    if len(ids) > 7:
        raise ValueError("at most 7 photos per page")
    best: tuple[float, dict] | None = None
    for tree, _ in _trees(ids, aspects):
        s = score_layout(tree, aspects, hero, w, h, padding, gutter)
        if best is None or s < best[0]:
            best = (s, tree)
    assert best
    return best[1], round(best[0], 3)
