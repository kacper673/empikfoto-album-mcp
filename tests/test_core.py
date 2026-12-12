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


# ---- working alongside the browser -------------------------------------------------
import copy as _copy

from empik_album_mcp import sync


def _server_copy(d):
    """A Draft standing for the newer server version (the user edited in the browser)."""
    s = Draft(d.design_id, d.design, _copy.deepcopy(d.base_editor), (d.version or 0) + 3, dict(d.page_kinds))
    s.photos = d.photos
    return s


def test_rebase_puts_our_pages_on_top_of_browser_edits():
    d = make_draft()
    d.set_page(1, [1, 2])
    d.mark_saved(1)
    latest = _server_copy(d)
    latest.set_background(3, "#eeeeee")          # user changed page 3 in the browser
    d.set_page(2, [3, 4])                         # we changed page 2
    applied, conflicts = sync.rebase(d, latest)
    assert applied == ["2"] and conflicts == []
    assert latest.page_photos(latest.resolve_page(2)) == [3, 4]
    assert latest.pages[latest.resolve_page(3)]["selectedBackgroundColor"] == "#eeeeee"


def test_rebase_reports_page_changed_on_both_sides():
    d = make_draft()
    d.mark_saved(1)
    latest = _server_copy(d)
    latest.set_page(2, [5])
    d.set_page(2, [3, 4])
    applied, conflicts = sync.rebase(d, latest)
    assert applied == [] and conflicts and conflicts[0].startswith("2")
    assert latest.page_photos(latest.resolve_page(2)) == [5]   # untouched
    applied, _ = sync.rebase(d, latest, force=True)
    assert latest.page_photos(latest.resolve_page(2)) == [3, 4]


def test_diff_describes_browser_edits():
    d = make_draft()
    d.set_page(1, [1, 2, 3], hero=1)
    d.mark_saved(1)
    latest = _server_copy(d)
    latest.swap_photos(2, 3)
    latest.set_background(4, "#1c2331")
    out = sync.diff(d.base_editor, latest)
    by = {c["page"]: c for c in out["pages_changed"]}
    assert by["1"]["photos_reordered"] == [1, 3, 2]
    assert by["4"]["background"] == [None, "#1c2331"]


def test_signature_ignores_number_formatting():
    d = make_draft()
    d.set_page(1, [1, 2])
    pg = _copy.deepcopy(d.pages[d.resolve_page(1)])
    for it in pg["itemsGroup"].values():
        for v in it.get("vertices", []):
            v["x"] = float(v["x"]) + 0.0001
    assert sync.page_signature(pg) == sync.page_signature(d.pages[d.resolve_page(1)])


def test_restyle_keeps_places_and_crop_focus():
    d = make_draft()
    d.set_page(1, [1, 2, 3], hero=1, focus={2: (0.5, 0.2)})
    pid = d.resolve_page(1)
    before = {s["params"]["assetId"]: d._rect(s) for s in d._slots(pid)}
    focus_before = d._focus(next(s for s in d._slots(pid) if s["params"]["assetId"] == "a2"))
    res = d.restyle_page(1, padding=6, background="#1c2331")
    assert res["kept_layout"]
    after = {s["params"]["assetId"]: d._rect(s) for s in d._slots(pid)}
    assert list(after) == list(before)                       # same photos, same reading order
    for aid in before:                                       # every slot moved inwards by the margin
        assert after[aid][0] >= 6 - 1e-6 and after[aid][1] >= 6 - 1e-6
    hero = max(after, key=lambda a: after[a][2] * after[a][3])
    assert hero == "a1"
    f = d._focus(next(s for s in d._slots(pid) if s["params"]["assetId"] == "a2"))
    assert abs(f[1] - focus_before[1]) < 0.05
    assert d.pages[pid]["selectedBackgroundColor"] == "#1c2331"


def test_restyle_keeps_contain_pages_whole():
    d = make_draft()
    d.set_page(1, [2], fit="contain")
    d.restyle_page(1, background="#eeeeee")
    s = d._slots(d.resolve_page(1))[0]
    assert abs(d._rect(s)[2] - 162) < 0.01 and d.page_style(1)["fit"] == "contain"


def test_swap_and_move_photos():
    d = make_draft()
    d.set_page(1, [1, 2])
    d.set_page(2, [3, 4, 5], hero=3, background="#eeeeee")
    d.swap_photos(1, 4)
    assert d.page_photos(d.resolve_page(1)) == [4, 2] and 1 in d.page_photos(d.resolve_page(2))
    d.move_photo(5, 1)
    assert sorted(d.page_photos(d.resolve_page(1))) == [2, 4, 5]
    assert sorted(d.page_photos(d.resolve_page(2))) == [1, 3]
    assert d.pages[d.resolve_page(2)]["selectedBackgroundColor"] == "#eeeeee"
    d.swap_photos(6, 2)                                   # 6 was not placed: it takes 2's slot
    assert 6 in d.page_photos(d.resolve_page(1)) and 2 not in d.usage()
    assert {d.page_label(p) for p in d.touched} == {"1", "2"}


def test_bulk_background_only_where_white():
    d = make_draft()
    d.set_page(1, [1]); d.set_page(2, [2], background="#1c2331"); d.set_page(3, [3])
    d.mark_saved(1)
    changed = d.set_backgrounds(["1", "2", "3", "4"], "#eeeeee", only_if=["#FFFFFF", ""])
    assert changed == ["1", "3", "4"]
    assert d.pages[d.resolve_page(2)]["selectedBackgroundColor"] == "#1c2331"


def test_status_warnings_and_backups(tmp_path, monkeypatch):
    monkeypatch.setattr(sync, "CACHE", tmp_path)
    d = make_draft()
    design = {"id": d.design_id, "editorData": encode_editor_data(d.editor), "editorDataType": "GZIP",
              "editorDataVersion": 5, "status": "ACCEPTED", "readOnly": True,
              "customizedParameters": {"dynamicPages": 10}}
    st = sync.status(design, d)
    assert st["read_only"] and st["pages_in_layout"] == 6
    assert any("cart" in w for w in st["warnings"]) and any("10 pages" in w for w in st["warnings"])
    assert st["changed_on_server_since_load"]
    sync.backup(design)
    assert [b["version"] for b in sync.list_backups(d.design_id)] == [5]
    assert sync.load_backup(d.design_id, 5) == d.editor
    with pytest.raises(ValueError):
        sync.load_backup(d.design_id, 4)


def test_no_merge_after_pages_were_inserted():
    d = make_draft()
    d.mark_saved(1)
    latest = _server_copy(d)
    w = latest.editor["creator"]["work"]["projectsGroup"]["P"]
    for i in (10, 11, 12, 13):                        # the creator added 4 pages
        w["pagesIds"].append(str(i)); w["pagesGroup"][str(i)] = page(str(i)); latest.page_kinds[str(i)] = "inner"
    d.set_page(2, [3, 4])
    applied, conflicts = sync.rebase(d, latest, force=True)
    assert applied == [] and "added or removed" in conflicts[0]
    assert "pages_added_or_removed" in sync.diff(d.base_editor, latest)


def test_add_pages_in_the_middle_renumbers_like_the_creator():
    d = make_draft(inner=6)
    d.set_page(2, [1]); d.set_page(3, [2]); d.set_background(6, "#123456")
    change = d.change_page_count(10, insert_after=2)
    assert change["added"] == [3, 4, 5, 6] and len(d.inner_pages()) == 10
    assert d.project["pagesIds"] == [str(i) for i in range(1, 14)]
    assert all(d.pages[p]["id"] == p for p in d.project["pagesIds"])
    assert d.page_photos(d.resolve_page(2)) == [1] and d.page_photos(d.resolve_page(7)) == [2]
    assert d.pages[d.resolve_page(10)]["selectedBackgroundColor"] == "#123456"
    assert all(d.page_is_empty(d.resolve_page(n)) for n in (3, 4, 5, 6))
    d.set_page(4, [3, 4])                                    # new pages take photos like any other
    assert d.page_photos(d.resolve_page(4)) == [3, 4]
    assert [d.page_kinds[p] for p in d.project["pagesIds"][:3]] == ["front", "back", "spine"]


def test_remove_only_empty_pages():
    d = make_draft(inner=8)
    d.set_page(1, [1]); d.set_page(8, [2])
    with pytest.raises(ValueError):
        d.change_page_count(4, remove=[1, 2, 3, 4])          # page 1 has a photo
    change = d.change_page_count(4)                          # default: last empty pages (8 is busy)
    assert change["removed"] == [4, 5, 6, 7] and len(d.inner_pages()) == 4
    assert d.page_photos(d.resolve_page(4)) == [2]
