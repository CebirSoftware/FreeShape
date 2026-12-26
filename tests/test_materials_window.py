"""The Material library window: the materials by group with each value's kind, condition and source, the coatings
with their classes, changing a built-in one, ones of your own, Save, import / export, and the main window opening
it."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import materials as M  # noqa: E402


@pytest.fixture()
def win(tmp_path, monkeypatch):
    """The window, with a library file of your own that isn't there yet."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "own" / "materials.json"))
    QApplication.instance() or QApplication([])
    from freeshape.ui.materials_library_ui import MaterialsLibrary
    w = MaterialsLibrary(None)
    yield w
    w.ask_unsaved = lambda: "discard"
    w.close()


def choose(w, xid):
    for r in range(w.list.count()):
        i = w.list.item(r).data(256)                       # (Qt.UserRole)
        if i is not None and w.items[w.part][i]["id"] == xid:
            w.list.setCurrentRow(r)
            return
    raise AssertionError(f"{xid} isn't in the list")


def titles(w):
    return [w.list.item(i).text().strip() for i in range(w.list.count())]


def row(w, key):
    keys = M.COATING_KEYS if w.part == "coatings" else M.KEYS
    return w.table.rows()[keys.index(key)]


def cell(w, key, col, text):
    from freeshape.ui.materials_library_ui import VALUE
    keys = M.COATING_KEYS if w.part == "coatings" else M.KEYS
    w.table.item(keys.index(key), VALUE + col).setText(text)


def typed(edit, text):
    edit.setText(text)
    edit.textEdited.emit(text)


def test_the_materials_are_listed_by_group_and_show_each_values_kind_and_source(win):
    w = win
    t = titles(w)
    assert t[0] == "Steel" and "S235JR" in " ".join(t)
    assert t.index("Aluminium") < t.index("Plastics") and len([x for x in t if x]) > 59
    choose(w, "s235jr")
    assert w.e_name.text() == M.get("s235jr")["name"] and not w.e_id.isEnabled()
    assert row(w, "density")[0] == "7.85"
    assert row(w, "tensile")[:2] == ["360 – 510", "range"]
    assert row(w, "k")[1] == "derived" and row(w, "density")[3].startswith("http")
    tip = w.table.item(M.KEYS.index("density"), 1).toolTip()
    assert M.get("s235jr")["properties"]["density"]["source"]["url"] in tip
    assert w.subs_box.isHidden() and w.classes.isHidden()
    assert w.note.text().startswith("Your library: ") and not w.b_save.isEnabled()


def test_find_narrows_the_list(win):
    w = win
    typed(w.e_find, "316L")
    assert [x for x in titles(w) if x not in ("Stainless steel",)] == [M.get("1.4404")["name"]]
    w.e_find.setText("")
    assert len(titles(w)) > 59


def test_a_built_in_material_you_change_goes_to_your_library_and_back(win):
    w = win
    choose(w, "en_aw_6082_t6")
    old = M.get("en_aw_6082_t6")["properties"]["E"]
    cell(w, "E", 0, "69000")
    assert w.list.currentItem().text().endswith("—  changed") and w.b_save.isEnabled()
    assert w.note.text() == "Changes not saved yet."
    assert w.save() and w.note.text() == "Saved."
    mine = M.user()["materials"]["en_aw_6082_t6"]
    assert mine["properties"]["E"]["value"] == 69000 and "quote" not in mine["properties"]["E"]
    assert mine["properties"]["E"]["source"]["url"] == old["source"]["url"]
    assert mine["properties"]["density"] == M.builtin()["materials"]["en_aw_6082_t6"]["properties"]["density"]
    assert M.value(M.get("en_aw_6082_t6"), "E") == 69000
    choose(w, "en_aw_6082_t6")
    assert w.b_delete.text() == "Restore"
    w.delete()
    assert w.save() and not os.path.exists(M.user_path())
    assert M.value(M.get("en_aw_6082_t6"), "E") == 70000


def test_a_material_of_your_own(win):
    w = win
    choose(w, "pa6")
    new = w.duplicate()
    assert new["id"] == "pa6_2" and w.current() is new and w.e_id.isEnabled()
    typed(w.e_name, "PA6 GF30")
    typed(w.e_id, "pa6_gf30")
    cell(w, "density", 0, "1,36")
    cell(w, "tensile", 0, "160 – 190")
    box = w.table.cellWidget(M.KEYS.index("tensile"), 2)
    box.setCurrentIndex(box.findData("range"))
    cell(w, "E", 0, "")
    cell(w, "E", 2, "")
    cell(w, "E", 3, "")
    cell(w, "melting", 3, "https://example.com/pa6gf30.pdf")
    assert w.list.currentItem().text().strip() == "PA6 GF30  —  yours"
    assert w.save()
    mine = M.get("pa6_gf30")
    assert M.density(mine) == 1.36 and mine["properties"]["tensile"]["value"] == [160, 190]
    assert mine["properties"]["tensile"]["kind"] == "range" and mine["properties"]["E"] is None
    assert mine["properties"]["melting"]["source"]["url"] == "https://example.com/pa6gf30.pdf"
    assert mine["group"] == "plastic" and list(M.user()["materials"]) == ["pa6_gf30"]
    w.c_group.setCurrentIndex(w.c_group.findData("other"))
    w.c_group.activated.emit(0)
    assert w.current()["group"] == "other" and w.list.currentItem().text().strip() == "PA6 GF30  —  yours"
    w.delete()
    assert w.save() and M.get("pa6_gf30") is None


def test_what_cant_be_read_isnt_saved(win):
    w = win
    choose(w, "abs")
    cell(w, "density", 0, "heavy")
    assert not w.b_save.isEnabled() and "density must be a number" in w.note.text()
    cell(w, "density", 0, "")
    assert not w.b_save.isEnabled() and "density" in w.note.text()
    cell(w, "density", 0, "1.05")
    w.duplicate()
    typed(w.e_id, "pc")
    assert not w.b_save.isEnabled() and w.note.text() == "The id pc is used twice"


def test_coatings_show_what_they_are_for_and_their_classes(win):
    w = win
    w.show_part("coatings")
    assert "Hot-dip galvanizing" in " ".join(titles(w))
    choose(w, "hot_dip_galvanizing")
    assert w.part == "coatings" and not w.subs_box.isHidden() and not w.classes.isHidden()
    assert w.c_group.isHidden()
    assert w.x_subs["steel"].isChecked() and not w.x_subs["plastic"].isChecked()
    assert row(w, "density")[0] == "7.2"
    designations = [w.classes.item(r, 0).text() for r in range(w.classes.rowCount())]
    assert "steel > 6 mm" in designations
    r = designations.index("steel > 6 mm")
    assert w.classes.item(r, 1 + M.COATING_KEYS.index("mass_per_area")).text() == "610"
    choose(w, "powder_coating_aluminium")
    assert w.x_color.isChecked() and not w.b_color.isEnabled()


def test_a_coating_of_your_own(win):
    w = win
    w.show_part("coatings")
    choose(w, "zinc_plating")
    w.duplicate()
    typed(w.e_name, "Cerakote")
    typed(w.e_id, "cerakote")
    w.x_subs["aluminium"].setChecked(True)
    w.x_color.setChecked(True)
    w.add_class()
    w.classes.item(w.classes.rowCount() - 1, 0).setText("thin")
    w.classes.item(w.classes.rowCount() - 1, 1 + M.COATING_KEYS.index("thickness")).setText("12")
    assert w.save()
    c = M.get_coating("cerakote")
    assert c["color"] is None and "aluminium" in c["substrates"] and "steel" in c["substrates"]
    assert M.coating_value(c, "thickness", "thin") == 12
    assert "cerakote" in M.coatings_for(M.get("en_aw_6082_t6"))


def test_import_and_export(win, tmp_path):
    w = win
    choose(w, "pom_c")
    w.duplicate()
    typed(w.e_id, "pom_black")
    typed(w.e_name, "POM-C black")
    out = w.export_library(str(tmp_path / "mine"))
    assert out == str(tmp_path / "mine.json") and w.note.text() == f"Written: {out}"
    data = json.loads((tmp_path / "mine.json").read_text(encoding="utf-8"))
    assert [m["id"] for m in data["materials"]] == ["pom_black"] and data["sources"]
    one = w.export_one(str(tmp_path / "one.json"))
    assert M.load_file(one)["materials"]["pom_black"]["name"] == "POM-C black"
    w.delete()
    assert w.import_library(str(tmp_path / "mine.json"))
    assert w.current()["id"] == "pom_black" and "Not saved yet." in w.note.text()
    assert w.note.text().startswith("1 materials and 0 coatings from mine.json")
    (tmp_path / "bad.json").write_text("[1]", encoding="utf-8")
    assert not w.import_library(str(tmp_path / "bad.json")) and "bad.json" in w.note.text()


def test_closing_with_changes_asks(win):
    w = win
    w.show()
    choose(w, "abs")
    cell(w, "density", 0, "1.06")
    asked = []
    w.ask_unsaved = lambda: asked.append(1) or "cancel"
    w.close()
    assert asked and w.isVisible()
    w.ask_unsaved = lambda: "save"
    w.close()
    assert not w.isVisible() and list(M.user()["materials"]) == ["abs"]


def test_a_library_file_that_cant_be_read_is_kept_when_a_new_one_is_saved(tmp_path, monkeypatch):
    path = tmp_path / "materials.json"
    path.write_text("{ not json", encoding="utf-8")
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(path))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.materials_library_ui import MaterialsLibrary
    w = MaterialsLibrary(None)
    assert w.note.text().startswith("Your library file can't be used (")
    assert w.b_save.isEnabled() and w.save()
    assert (tmp_path / "materials.json.bak").read_text(encoding="utf-8") == "{ not json"
    assert not path.exists() and M.user_error() == ""


def test_every_built_in_one_is_kept_as_it_is_by_the_window():
    from freeshape.ui.materials_library_ui import item, working
    for part in ("materials", "coatings"):
        for x in M.builtin()[part].values():
            assert item(working(x)) == x, x["id"]


def test_values_are_typed_as_numbers_or_ranges():
    from freeshape.ui.materials_library_ui import read_value, value_text
    assert read_value(" 7,85 ") == 7.85 and read_value("") is None
    assert read_value("360 – 510") == [360, 510] == read_value("360..510") == read_value("360 - 510")
    assert read_value("-40 to -10") == [-40, -10] and read_value("-5") == -5
    with pytest.raises(ValueError):
        read_value("abc")
    assert value_text({"value": [360, 510]}) == "360 – 510" and value_text({"value": 0.3}) == "0.3"


def test_the_main_window_has_one_window(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "materials.json"))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.mainwindow import MainWindow
    win = MainWindow()
    try:
        t = win.show_materials_library()
        assert t.isVisible() and win.show_materials_library() is t and t.windowTitle() == "Material library"
        t.close()
    finally:
        win.close()
