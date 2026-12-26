"""The Standard parts library window (the Insert panel's Library…): looking through the families, changing size
tables and length ranges, families of your own, Save, import / export as JSON and CSV, and the Insert panel
following what is saved."""
import json
import os
import sys
from types import SimpleNamespace

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402

from freeshape import stdparts as SP  # noqa: E402


@pytest.fixture()
def lib(tmp_path, monkeypatch):
    """(the window, what it was opened from): a library file of your own that isn't there yet."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication, QWidget
    monkeypatch.setenv("FREESHAPE_STDPARTS", str(tmp_path / "own" / "stdparts.json"))
    QApplication.instance() or QApplication([])
    from freeshape.ui.stdparts_library_ui import StdPartsLibrary
    main = QWidget()
    main.asm = SimpleNamespace(insert_panel=None)
    w = StdPartsLibrary(main)
    yield w, main
    w.ask_unsaved = lambda: "discard"
    w.close()


def choose(w, fid):
    w.list.setCurrentRow([f["id"] for f in w.fams].index(fid))


def titles(w):
    return [w.list.item(i).text() for i in range(w.list.count())]


def cell(w, row, col, text):
    w.table.item(row, col).setText(text)


def head(w):
    return [w.table.horizontalHeaderItem(i).text() for i in range(w.table.columnCount())]


def typed(edit, text):
    edit.setText(text)
    edit.textEdited.emit(text)


def test_the_window_lists_the_families_and_shows_the_one_chosen(lib):
    w, _main = lib
    assert titles(w) == [f["label"] for f in SP.builtin().values()] and w.list.currentRow() == 0
    assert w.e_label.text() == "Socket head cap screw — ISO 4762" and w.e_standard.text() == "ISO 4762"
    assert w.e_id.text() == "iso4762" and not w.e_id.isEnabled() and w.l_shape.text() == "Socket head screw"
    assert head(w) == ["Name", "d", "dk", "k", "s", "t", "Shortest", "Longest"]
    assert w.table.rows()[2] == ["M3", "3", "5.5", "3", "2.5", "1.3", "", ""]
    assert w.e_lengths.text().startswith("3, 4, 5, 6, 8") and w.e_lengths.isVisibleTo(w)
    assert w.e_template.text() == "" and w.e_template.placeholderText() == "{standard} {size} × {length}"
    assert w.c_default.currentText() == "M3" and "d, dk, k, s, t" in w.legend.text()
    assert len(w.picture.tris) > 50 and w.picture.message == ""                    # (the default size, drawn)
    assert not w.b_save.isEnabled() and not w.b_delete.isEnabled() and w.b_delete.text() == "Restore"
    assert w.note.text() == f"Your library: {SP.user_path()}" and not w.unsaved()
    choose(w, "din6885")                                                           # its own length ranges
    assert w.table.rows()[0] == ["2×2", "2", "2", "6", "20"]
    choose(w, "iso4032")                                                           # a nut: no length
    assert head(w) == ["Name", "d", "s", "m"] and not w.e_lengths.isVisibleTo(w)
    assert w.e_template.placeholderText() == "{standard} {size}" and w.l_shape.text() == "Hex nut"
    def span():                                                                    # (the picture's width in mm)
        x = [s[:, 0] for s, _ in w.picture.tris]
        return max(map(max, x)) - min(map(min, x))
    small = span()                                                                 # (the default: M3)
    w.table.setCurrentCell(len(w.table.rows()) - 1, 1)                             # the picture: the row you are on
    assert span() > 3 * small


def test_a_built_in_family_you_change_goes_to_your_library_and_back(lib):
    w, _main = lib
    choose(w, "iso4032")
    row = [r[0] for r in w.table.rows()].index("M8")
    cell(w, row, 3, "7,2")                                                         # M8: m 6.8 → 7.2
    i = [f["id"] for f in w.fams].index("iso4032")
    assert titles(w)[i].endswith("  —  changed") and w.b_save.isEnabled() and w.b_delete.isEnabled()
    assert w.note.text() == "Changes not saved yet." and [f["id"] for f in w.own()] == ["iso4032"]
    assert w.save() and w.note.text() == "Saved." and not w.b_save.isEnabled()
    assert list(SP.user()) == ["iso4032"] and SP.spec("iso4032", "M8")["dims"]["m"] == 7.2
    assert SP.spec("iso4032", "M6")["dims"] == SP.builtin()["iso4032"]["sizes"]["M6"]
    assert w.list.currentRow() == i and w.table.rows()[row][3] == "7.2"
    w.delete()                                                                     # Restore: FreeShape's again
    assert not titles(w)[i].endswith("changed") and w.table.rows()[row][3] == "6.8" and w.b_save.isEnabled()
    assert w.save() and SP.user() == {} and not os.path.exists(SP.user_path())     # nothing of yours: no file


def test_a_family_of_your_own(lib):
    w, _main = lib
    choose(w, "iso4032")                                                           # it starts as a copy of one here
    w.duplicate()
    assert titles(w)[-1] == "Hex nut — ISO 4032 copy  —  yours" and w.e_id.text() == "iso4032_2"
    assert w.e_id.isEnabled() and w.b_delete.text() == "Delete"
    w.table.selectAll()
    w.remove_sizes()
    assert w.table.rowCount() == 0 and w.picture.tris == []
    assert w.note.text() == "Hex nut — ISO 4032 copy: a family needs at least one size" and not w.b_save.isEnabled()
    typed(w.e_label, "Hex nut, fine thread")
    typed(w.e_standard, "ISO 8673")
    typed(w.e_id, "iso8673")
    typed(w.e_template, "{standard} {size} (s {s})")
    w.add_size()
    assert w.note.text() == "Hex nut, fine thread: A size needs a name"
    w.table.setCurrentCell(0, 0)
    w.table.paste("M8x1\t8\t13\t6.8\r\nM10x1\t10\t16\t8.4\r\nM12x1.5\t12\t18\tten\r\n")   # from a spreadsheet
    assert w.note.text() == "Hex nut, fine thread: M12x1.5: m must be a number, not 'ten'"
    cell(w, 2, 3, "10.8")
    cell(w, 1, 2, "9")                                                             # s 9 doesn't go round M10
    assert w.note.text().startswith("Hex nut, fine thread: M10x1: ") and not w.b_save.isEnabled()
    cell(w, 1, 2, "16")
    assert w.b_save.isEnabled() and [w.c_default.itemText(i) for i in range(3)] == ["M8x1", "M10x1", "M12x1.5"]
    w.c_default.setCurrentIndex(1)
    w.c_default.activated.emit(1)
    assert w.save() and titles(w)[-1] == "Hex nut, fine thread  —  yours"
    fam = SP.families()["iso8673"]
    assert fam["default"] == "M10x1" and fam["shape"] == "hex_nut" and list(fam["sizes"]) == ["M8x1", "M10x1",
                                                                                              "M12x1.5"]
    assert SP.name(SP.spec("iso8673", "M10x1")) == "ISO 8673 M10x1 (s 16)"
    assert list(SP.families())[-1] == "iso8673" and list(SP.user()) == ["iso8673"]
    w.delete()
    assert w.save() and "iso8673" not in SP.families()


def test_lengths_and_length_ranges(lib):
    w, _main = lib
    choose(w, "iso4762")
    typed(w.e_lengths, "8, 10; 12 16 x")
    assert w.note.text() == "Socket head cap screw — ISO 4762: Lengths: 'x' isn't a length in mm"
    typed(w.e_lengths, "8, 10; 12 16 20 25")
    m5 = [r[0] for r in w.table.rows()].index("M5")
    cell(w, m5, 6, "10")
    assert w.note.text() == ("Socket head cap screw — ISO 4762: M5: give both the shortest and the longest length, "
                             "or neither")
    cell(w, m5, 7, "9")
    assert w.note.text() == "Socket head cap screw — ISO 4762: M5: its length range must be [shortest, longest]"
    cell(w, m5, 7, "16")
    assert w.b_save.isEnabled() and w.save()
    assert SP.lengths_for("iso4762", "M5") == [10, 12, 16]
    assert SP.lengths_for("iso4762", "M3") == [8, 10, 12, 16, 20, 25]          # (no range: 1.5 to 12 times d)
    assert SP.families()["iso4762"]["lengths"] == [8, 10, 12, 16, 20, 25]


def test_a_size_that_cant_be_made_isnt_saved(lib):
    w, _main = lib
    choose(w, "din6885")
    cell(w, 0, 1, "13")                                                            # 2×2 as wide as 13: L 6 is too short
    assert w.b_save.isEnabled()                                                    # (only Save makes the parts)
    assert not w.save() and not os.path.exists(SP.user_path())
    assert w.note.text() == "Parallel key, round ends — DIN 6885 A: 2×2: A key 13 mm wide must be longer than 13 mm"
    w.table.setCurrentCell(0, 1)                                                   # (the 2×2 drawn at 12: too short too)
    assert w.picture.message == "A key 13 mm wide must be longer than 13 mm" and w.picture.tris == []


def test_the_colour_and_the_picture_follow_it(lib):
    from PySide6.QtGui import QColor
    w, _main = lib
    choose(w, "iso7089")
    w.choose_color(QColor(255, 0, 0))
    assert w.current()["color"] == (1.0, 0.0, 0.0) and "#ff0000" in w.b_color.styleSheet()
    assert w.picture.color.name() == "#ff0000" and w.save()
    assert SP.families()["iso7089"]["color"] == (1.0, 0.0, 0.0) and SP.color(SP.spec("iso7089", "M8")) == (1, 0, 0)


def test_import_and_export(lib, tmp_path):
    w, _main = lib
    choose(w, "iso4026")
    path = w.export_sizes(str(tmp_path / "set"))
    assert path == str(tmp_path / "set.csv")
    text = open(path, encoding="utf-8").read().splitlines()
    assert text[0] == "name,d,s,t1,t2,dp,shortest,longest" and text[1] == "M3,3,1.5,1.2,2,2,3,20"
    with open(tmp_path / "sizes.csv", "w", encoding="utf-8") as fh:                # semicolons, columns moved,
        fh.write("Name;S;d;t1;t2;dp\nM4;2;4;1,6;2,5;2,5\nM5;2,5;5;2;3;3,5\n")     # no length ranges
    assert w.import_sizes(str(tmp_path / "sizes.csv"))
    assert w.table.rows() == [["M4", "4", "2", "1,6", "2,5", "2,5", "", ""], ["M5", "5", "2,5", "2", "3", "3,5", "", ""]]
    assert w.note.text() == "2 sizes from sizes.csv. Not saved yet."
    with open(tmp_path / "bad.csv", "w", encoding="utf-8") as fh:
        fh.write("name,d,s,t1,t2\nM4,4,2,1.6,2.5\n")
    assert not w.import_sizes(str(tmp_path / "bad.csv"))
    assert w.note.text() == ("bad.csv: The first row must name the columns: name, d, s, t1, t2, dp, shortest, "
                             "longest (it has no dp)")
    out = w.export_family(str(tmp_path / "one.json"))
    fam = SP.load_file(out)["iso4026"]
    assert list(fam["sizes"]) == ["M4", "M5"] and fam["sizes"]["M4"]["t1"] == 1.6
    assert w.export_library(str(tmp_path / "mine.json")) and list(SP.load_file(str(tmp_path / "mine.json"))) == \
        ["iso4026"]
    w.delete()                                                                     # back to FreeShape's sizes
    data = json.load(open(out, encoding="utf-8"))
    data["families"][0].update(id="mine", label="Set screw of mine")
    json.dump(data, open(tmp_path / "mine.json", "w", encoding="utf-8"))
    assert w.import_library(str(tmp_path / "mine.json"))
    assert titles(w)[-1] == "Set screw of mine  —  yours" and w.list.currentRow() == len(titles(w)) - 1
    assert w.note.text() == "1 families from mine.json: 1 new, 0 in place of the ones here. Not saved yet."
    assert not w.import_library(str(tmp_path / "bad.csv")) and "can't be read" in w.note.text()


def test_closing_with_changes_asks(lib):
    w, _main = lib
    w.show()
    choose(w, "iso7089")
    cell(w, 0, 1, "2.5")
    asked = []
    w.ask_unsaved = lambda: asked.append(1) or "cancel"
    w.close()
    assert asked and w.isVisible()
    w.ask_unsaved = lambda: "save"
    w.close()
    assert not w.isVisible() and list(SP.user()) == ["iso7089"]


def test_a_library_file_that_cant_be_read_is_kept_when_a_new_one_is_saved(tmp_path, monkeypatch):
    path = tmp_path / "stdparts.json"
    path.write_text("{ not json", encoding="utf-8")
    monkeypatch.setenv("FREESHAPE_STDPARTS", str(path))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.stdparts_library_ui import StdPartsLibrary
    w = StdPartsLibrary(None)
    assert w.note.text().startswith("Your library file can't be used (stdparts.json can't be read")
    assert w.b_save.isEnabled() and w.save()
    assert (tmp_path / "stdparts.json.bak").read_text(encoding="utf-8") == "{ not json"
    assert not path.exists() and SP.user_error() == ""


def test_the_insert_panel_opens_the_window_and_follows_a_save(lib):
    from PySide6.QtWidgets import QPushButton, QWidget
    from freeshape.ui.assembly_ui import InsertPanel
    w, main = lib
    opened = []
    ctl = SimpleNamespace(w=SimpleNamespace(viewport=QWidget(), studio_docs=lambda: [], assembly_docs=lambda: [],
                                            show_stdparts_library=lambda: opened.append(1)),
                          doc=None, insert_std=lambda spec, qty: qty)
    p = InsertPanel(ctl)
    main.asm.insert_panel = p
    next(b for b in p.findChildren(QPushButton) if b.text() == "Library…").click()
    assert opened == [1]
    ids = [p.std_family.itemData(i) for i in range(p.std_family.count())]
    p.std_family.setCurrentIndex(ids.index("iso4762"))
    p.std_size.setCurrentText("M5")
    p.std_len.setCurrentIndex(p.std_len.findData(20.0))
    choose(w, "iso4762")
    w.duplicate()
    typed(w.e_label, "Socket screw of mine")
    assert w.save()
    assert [p.std_family.itemText(i) for i in range(p.std_family.count())][-1] == "Socket screw of mine"
    assert p.std_family.currentData() == "iso4762" and p.std_size.currentText() == "M5"   # (what was chosen stays)
    assert p.std_len.currentData() == 20.0


def test_the_main_window_has_one_window(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_STDPARTS", str(tmp_path / "stdparts.json"))
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.mainwindow import MainWindow
    win = MainWindow()
    try:
        t = win.show_stdparts_library()
        assert t.isVisible() and win.show_stdparts_library() is t and t.windowTitle() == "Standard parts library"
        t.close()
    finally:
        win.close()


def test_sizes_go_out_and_in_as_csv():
    fam = SP.builtin()["din6885"]
    text = SP.sizes_csv(fam)
    assert text.splitlines()[:2] == ["name,b,h,shortest,longest", "2×2,2,2,6,20"]
    rows = SP.read_sizes_csv(text, fam["dims"], lengths=True)
    assert rows[0] == ["2×2", "2", "2", "6", "20"] and len(rows) == len(fam["sizes"])
    assert SP.read_sizes_csv("name\tb\th\n2x2\t2\t2\n", ["b", "h"], lengths=True) == [["2x2", "2", "2", "", ""]]
    with pytest.raises(SP.LibraryError, match=r"\(it has 'shortest'\)"):
        SP.read_sizes_csv("name,b,h,shortest\n", ["b", "h"])
    with pytest.raises(SP.LibraryError, match="no size table"):
        SP.read_sizes_csv("\n", ["b", "h"])
    assert SP.sizes_csv(SP.builtin()["iso4032"]).splitlines()[0] == "name,d,s,m"
