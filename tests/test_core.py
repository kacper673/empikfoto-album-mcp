from datetime import datetime, timezone

import pytest

from empik_album_mcp import layout as L
from empik_album_mcp.album import Draft, Photo
from empik_album_mcp.api import decode_editor_data, encode_editor_data, parse_design_id


def page(pid, w=216, h=216, text=False):
    items = {
        "pack": {"id": "pack", "type": "ItemsPack", "vertices": L.box(0, 0, w, h), "params": {}},
        "coll": {"id": "coll", "type": "Collage", "vertices": L.box(0, 0, w, h),
                 "params": {"tree": {"type": "leaf", "photoId": "p0"}, "gutter": 4, "padding": 0}},
    }
    if text:
        items = {"t": {"id": "t", "type": "Text", "vertices": L.box(0, 0, 10, h),
                       "params": {"text": "", "fill": ["#000000", [0, 0, 0, 100]]}}}
    return {"id": pid, "selectedTemplate": {"templatePageId": pid}, "itemsIds": list(items), "itemsGroup": items}


def make_draft(inner=6):
    pages = {"1": page("1", 234, 245), "2": page("2", 234, 245), "3": page("3", text=True)}
    for i in range(4, 4 + inner):
        pages[str(i)] = page(str(i))
    assets = {f"a{i}": {"id": f"a{i}", "widthPx": 4000 if i % 2 else 3000, "heightPx": 3000 if i % 2 else 4000,
                        "url": f"https://x/{i}.jpg"} for i in range(1, 10)}
    editor = {"creator": {"work": {"currentProjectId": "P", "projectsGroup": {"P": {"pagesIds": list(pages), "pagesGroup": pages}}},
                          "resources": {"assets": {"itemsIds": list(assets), "itemsGroup": assets}}}}
    kinds = {"1": "front", "2": "back", "3": "spine", **{str(i): "inner" for i in range(4, 4 + inner)}}
    d = Draft("0" * 32, {"designTypeCode": "test"}, editor, 1, kinds)
    d.photos = [Photo(i, f"a{i}", f"IMG_{i}.jpg", assets[f"a{i}"]["widthPx"], assets[f"a{i}"]["heightPx"],
                      datetime(2025, 8, 1, i, tzinfo=timezone.utc), None, assets[f"a{i}"]["url"]) for i in range(1, 10)]
    return d


def test_parse_design_id():
    did = "0123456789abcdef0123456789abcdef"
    assert parse_design_id(f"https://creator.empikfoto.pl/pl?clientDesignId={did}") == did
    assert parse_design_id(did) == did
    with pytest.raises(ValueError):
        parse_design_id("nope")


def test_editor_data_roundtrip():
    e = {"a": [1, 2, {"ł": "ż"}]}
    assert decode_editor_data({"editorData": encode_editor_data(e), "editorDataType": "GZIP"}) == e


def test_rects_tile_the_page():
    tree, _ = L.best_layout(["a", "b", "c", "d"], {"a": 1.33, "b": 0.75, "c": 1.33, "d": 0.75}, hero="a",
                            padding=10, gutter=4)
    rs = L.rects(tree, 10, 10, 196, 196, 4)
    area = sum(w * h for _, _, w, h in rs.values())
    assert area < 196 * 196 and area > 196 * 196 * 0.9  # only gutters missing
    for x, y, w, h in rs.values():
        assert x >= 10 - 1e-6 and y >= 10 - 1e-6 and x + w <= 206 + 1e-6 and y + h <= 206 + 1e-6


def test_hero_gets_largest_slot():
    asp = {"a": 1.33, "b": 1.33, "c": 1.33}
    tree, _ = L.best_layout(["a", "b", "c"], asp, hero="b")
    rs = L.rects(tree, 10, 10, 196, 196, 4)
    areas = {k: w * h for k, (_, _, w, h) in rs.items()}
    assert max(areas, key=areas.get) == "b"


def test_cover_fit_covers_slot():
    v = L.cover(100, 50, 3000, 4000)
    assert v[0]["x"] <= 0 and v[0]["y"] <= 0 and v[2]["x"] >= 100 and v[2]["y"] >= 50


def test_pages_and_spreads():
    d = make_draft(inner=6)
    assert d.resolve_page("front") == "1" and d.resolve_page("spine") == "3"
    assert d.resolve_page("1") == "4"
    assert d.spreads() == [[None, 1], [2, 3], [4, 5], [6, None]]
    with pytest.raises(ValueError):
        d.resolve_page("7")


def test_set_page_places_photos_in_order():
    d = make_draft()
    res = d.set_page("2", [1, 2, 3], hero=2, background="#1c2331")
    assert d.page_photos("5") == [1, 2, 3]
    assert d.pages["5"]["selectedBackgroundColor"] == "#1c2331"
    assert len(res["slots"]) == 3
    d.set_page("2", [4])
    assert d.page_photos("5") == [4]
    slot = next(v for v in d.pages["5"]["itemsGroup"].values() if v["type"] == "ImageSlot")
    assert slot["vertices"][0] == {"x": 0, "y": 0}  # single photo bleeds by default
    assert d.usage() == {4: ["2"]}


def test_set_page_empty_keeps_placeholder():
    d = make_draft()
    d.set_page("1", [])
    slots = [v for v in d.pages["4"]["itemsGroup"].values() if v["type"] == "ImageSlot"]
    assert len(slots) == 1 and "assetId" not in slots[0]["params"]


def test_texts():
    d = make_draft()
    d.set_text("spine", "WUHAN 2025")
    assert d.pages["3"]["itemsGroup"]["t"]["params"]["text"] == "WUHAN 2025"
    d.set_text("front", "WUHAN", color="#ffffff")
    d.set_text("front", "WUHAN!")
    titles = [v for v in d.pages["1"]["itemsGroup"].values() if v["type"] == "Text"]
    assert len(titles) == 1 and titles[0]["params"]["text"] == "WUHAN!"


def test_spine_rejects_photos():
    with pytest.raises(ValueError):
        make_draft().set_page("spine", [1])


def test_style_defaults_full_bleed_white_and_equal_pairs():
    d = make_draft()
    d.pages["5"]["selectedBackgroundColor"] = "#492420"
    d.set_page("2", [2, 4])  # two portraits
    pg = d.pages["5"]
    assert pg["selectedBackgroundColor"] == "#ffffff"
    coll = next(v for v in pg["itemsGroup"].values() if v["type"] == "Collage")
    assert coll["params"]["padding"] == 0 and coll["params"]["gutter"] == 3
    slots = [v for v in pg["itemsGroup"].values() if v["type"] == "ImageSlot"]
    widths = sorted(s["vertices"][2]["x"] - s["vertices"][0]["x"] for s in slots)
    assert abs(widths[0] - widths[1]) < 1  # equal 50/50 pair
    d.set_page("3", [1, 2, 3, 4, 5, 6, 7], hero=1)
    coll = next(v for v in d.pages["6"]["itemsGroup"].values() if v["type"] == "Collage")
    assert coll["params"]["gutter"] == 4 and len(d.page_photos("6")) == 7


def test_style_guide_is_available():
    from empik_album_mcp.server import style_guide_text
    assert "STYLE" in style_guide_text() or "Styl" in style_guide_text()


def test_fit_contain_shows_whole_photo():
    d = make_draft()
    res = d.set_page(1, [2], fit="contain")  # photo 2 is a 3000x4000 portrait on a square page
    s = res["slots"][0]
    assert res["fit"] == "contain" and s["crop"] == 0
    assert s["h"] == 216 and abs(s["w"] - 162) < 0.01 and abs(s["x"] - 27) < 0.01
    with pytest.raises(ValueError):
        d.set_page(1, [2], fit="stretch")
