"""The standard parts library: the size tables of the assembly's standard parts as data (assets/stdparts.json),
with a file of your own beside it, as the profile library has."""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import numpy as np  # noqa: E402
import pytest  # noqa: E402

from freeshape import assembly as A, kernel as K, stdparts as SP  # noqa: E402


def like(fid, **over):
    """A family in its file form: the built-in family `fid`, with what `over` changes."""
    return dict(SP.family_data(SP.builtin()[fid]), **over)


# ------------------------------------------------------------------------------------------ the built-in library

def test_the_built_in_library_lists_the_families_in_order():
    fams = SP.families()
    assert list(fams) == ["iso4762", "iso10642", "iso7380", "iso7045", "iso7046", "iso14580", "iso4017", "iso4014",
                          "iso4026", "iso4027", "iso4029", "din975", "iso4032", "iso4035", "din985", "iso4161",
                          "din1587", "din557", "iso7089", "iso7092", "iso7093", "din127", "iso8734", "iso2338",
                          "iso8752", "din471", "din472", "din6885", "iso1234", "bearing", "insert"]
    m5 = fams["iso4762"]["sizes"]["M5"]
    assert m5 == {"d": 5.0, "dk": 8.5, "k": 5.0, "s": 4.0, "t": 2.5}
    assert fams["iso4762"]["shape"] == "socket_head_screw" and fams["iso4762"]["standard"] == "ISO 4762"
    assert fams["bearing"]["sizes"]["608"] == {"d": 8.0, "D": 22.0, "B": 7.0} and fams["bearing"]["lengths"] is None
    assert fams["bearing"]["standard"] == "DIN 625-1" and fams["bearing"]["label"].endswith("— DIN 625-1")
    for fam in fams.values():
        assert set(fam["dims"]) == set(SP.SHAPES[fam["shape"]][0]) and fam["default"] in fam["sizes"]
        assert (fam["lengths"] is not None) == SP.has_length(fam["shape"]), fam["id"]


def test_the_built_in_file_is_written_as_the_library_writes_it():
    with open(SP.BUILTIN, encoding="utf-8") as fh:
        text = fh.read()
    assert text == SP.library_text(SP.library_data(SP.builtin()))


def test_names_are_as_they_were():
    assert SP.name({"family": "iso4762", "size": "M5", "length": 16}) == "ISO 4762 M5 × 16"
    assert SP.name({"family": "iso4032", "size": "M8"}) == "ISO 4032 M8"
    assert SP.name({"family": "iso8734", "size": "4", "length": 16}) == "ISO 8734 dowel Ø4 × 16"
    assert SP.name({"family": "bearing", "size": "608"}) == "Bearing 608 (8×22×7)"
    assert SP.name({"family": "insert", "size": "M3"}) == "Heat-set insert M3"


# ------------------------------------------------------------------------------------------ reading a family

def test_a_family_reads_from_its_file_form():
    fam = SP.read_family(like("iso4032", label_translations={"de": " Sechskantmutter "}))
    assert fam["label_translations"] == {"de": "Sechskantmutter"}
    assert list(SP.family_data(fam))[:3] == ["id", "label", "label_translations"]
    assert SP.read_family(SP.family_data(fam)) == fam
    # dims in another order: each row is read in that order
    raw = like("iso4032", dims=["m", "d", "s"], sizes=[["M8", 6.8, 8, 13]])
    assert SP.read_family(raw)["sizes"]["M8"] == {"m": 6.8, "d": 8.0, "s": 13.0}


@pytest.mark.parametrize("change, says", [
    (dict(shape="star"), "unknown shape 'star'"),
    (dict(dims=["d", "s"]), "dims must be d, s, m"),
    (dict(sizes=[["M8", 8, 13]]), "a size is its name and 3 numbers"),
    (dict(sizes=[["M8", 8, 13, "x"]]), "M8: its sizes must be numbers"),
    (dict(sizes=[["M8", 8, 13, 6.8], ["M8", 8, 13, 6.8]]), "'M8' is used twice"),
    (dict(sizes=[["M8", 8, 7, 6.8]]), "M8: the nut (s) must be wider than its hole (d)"),
    (dict(sizes=[["M8", 8, 13, 0]]), "M8: every size must be more than 0"),
    (dict(sizes=[]), "at least one size"),
    (dict(color=[1, 2, 3]), "color must be"),
    (dict(name="{standard} {thread}"), "name can use"),
    (dict(label_translations={"de": ""}), "label_translations"),
])
def test_a_family_that_cant_be_used_says_why(change, says):
    with pytest.raises(SP.LibraryError, match=says.replace("(", r"\(").replace(")", r"\)")):
        SP.read_family(like("iso4032", **change))


@pytest.mark.parametrize("change, says", [
    (dict(lengths=None), "lengths must be a list"),
    (dict(lengths=[10, -5]), "lengths must be a list"),
    (dict(length_ranges={"M7": [20, 30]}), "a size 'M7' the family hasn't got"),
    (dict(length_ranges={"M3": [30, 20]}), "M3: its length range must be"),
    (dict(length_ranges={"M3": [21, 24]}), "M3: none of the lengths is in its range"),
])
def test_lengths_that_cant_be_used_say_why(change, says):
    with pytest.raises(SP.LibraryError, match=says):
        SP.read_family(like("iso4014", **change))


def test_a_name_can_use_the_sizes():
    fam = SP.read_family(like("iso7089", name="Washer {d1}/{d2} × {h}"))
    assert SP.spec("iso7089", "M8") and SP.name({"family": "iso7089", "size": "M8"}) == "ISO 7089 M8"
    assert SP._name(fam["name"], fam, "M8", fam["sizes"]["M8"], None) == "Washer 8.4/16 × 1.6"


# ------------------------------------------------------------------------------------------ your own library

@pytest.fixture()
def own(tmp_path, monkeypatch):
    """write(families) puts them in your own library's file (None: takes the file away)."""
    path = tmp_path / "stdparts.json"
    monkeypatch.setenv("FREESHAPE_STDPARTS", str(path))

    def write(families, raw=None):
        if families is None and raw is None:
            path.unlink()
        else:
            path.write_text(raw if raw is not None else json.dumps({"version": 1, "families": families}),
                            encoding="utf-8")
    return write


UNC = like("iso4017", id="unc_hex", label="Hex cap screw — UNC", standard="ASME B18.2.1", default="1/4",
           sizes=[["1/4", 6.35, 11.11, 4.37], ["3/8", 9.53, 14.29, 6.35]], lengths=[12.7, 19.05, 25.4, 38.1])
NUT = like("iso4032", sizes=[["M8", 8, 13, 6.5]])


def test_with_no_file_of_your_own_the_library_is_the_built_in_one(own):
    assert SP.user_path().endswith("stdparts.json")
    assert SP.user() == {} and SP.user_error() == "" and SP.families() is SP.builtin()


def test_your_families_are_added_after_the_built_in_ones(own):
    own([UNC])
    fams = SP.families()
    assert list(fams)[-2:] == ["insert", "unc_hex"]
    assert SP.lengths_for("unc_hex", "1/4") == [12.7, 19.05, 25.4, 38.1]
    spec = SP.spec("unc_hex", "1/4", 25.4)
    assert SP.name(spec) == "ASME B18.2.1 1/4 × 25.4"
    lo, hi = K.bbox(SP.build(spec))
    assert abs(lo[2] + 25.4) < 1e-6 and abs(hi[2] - 4.37) < 1e-6


def test_a_family_of_yours_takes_the_place_of_the_built_in_one_with_its_id(own):
    own([NUT])
    fams = SP.families()
    assert list(fams).index("iso4032") == 12 and list(fams["iso4032"]["sizes"]) == ["M8"]
    assert SP.builtin()["iso4032"]["sizes"]["M8"]["m"] == 6.8                  # (the built-in one is untouched)
    lo, hi = K.bbox(SP.build(SP.spec("iso4032", "M8")))
    assert abs(hi[2] - 6.5) < 1e-6


def test_the_file_is_read_again_when_it_changes(own):
    own([UNC])
    assert "unc_hex" in SP.families()
    own([dict(UNC, id="unc2")])
    assert "unc_hex" not in SP.families() and "unc2" in SP.families()
    own(None)
    assert SP.families() is SP.builtin()


def test_a_file_of_yours_that_cant_be_used_is_left_out_and_says_why(own):
    own(None, raw="{ not json")
    assert SP.families() is SP.builtin() and "stdparts.json can't be read" in SP.user_error()
    own([dict(UNC, shape="star")])
    assert SP.families() is SP.builtin() and "unc_hex: unknown shape 'star'" in SP.user_error()
    own([UNC])
    assert "unc_hex" in SP.families() and SP.user_error() == ""


def test_a_library_is_written_as_it_is_read(tmp_path):
    path = str(tmp_path / "out" / "stdparts.json")
    fams = {f["id"]: f for f in (SP.read_family(UNC), SP.builtin()["bearing"])}
    SP.save_file(path, fams)
    assert SP.load_file(path) == fams
    with pytest.raises(SP.LibraryError, match="unknown shape"):
        SP.save_file(path, [dict(SP.read_family(UNC), shape="star")])
    assert SP.load_file(path) == fams                                           # (left as it was)


# ------------------------------------------------------------------------------------------ in an assembly

def T(x, y, z):
    M = np.eye(4)
    M[:3, 3] = (x, y, z)
    return M


def test_a_part_keeps_its_size_when_the_library_changes(own, tmp_path):
    """An inserted part keeps a copy of its size: the assembly is the same with another library, or none."""
    a = A.AssemblyDoc()
    spec = SP.spec("iso4032", "M8")
    assert spec["dims"] == {"d": 8, "s": 13, "m": 6.8} and spec["name"] == "ISO 4032 M8" and spec["shape"] == "hex_nut"
    nut = a.insert(spec, T(0, 0, 0), checkpoint=False)
    a.save(str(tmp_path / "a.fasm"))
    own([NUT])                                                                  # the library's M8 nut is now 6.5 high
    b = A.AssemblyDoc.load(str(tmp_path / "a.fasm"))
    assert abs(K.bbox(b.parts[nut].shape)[1][2] - 6.8) < 1e-6
    new = b.insert(SP.spec("iso4032", "M8"), T(40, 0, 0), checkpoint=False)
    assert abs(K.bbox(b.parts[new].shape)[1][2] - 6.5) < 1e-6                   # a new one is the library's
    assert b._source_key(b.instance(nut)["source"]) != b._source_key(b.instance(new)["source"])


def test_a_part_from_before_the_copy_is_looked_up_in_the_library(tmp_path):
    a = A.AssemblyDoc()
    old = a.insert({"kind": "std", "family": "iso4762", "size": "M5", "length": 16}, T(0, 0, 0), checkpoint=False)
    assert a.parts[old].name == "ISO 4762 M5 × 16"
    lo, hi = K.bbox(a.parts[old].shape)
    assert abs(lo[2] + 16) < 1e-6 and abs(hi[2] - 5) < 1e-6


def test_a_copy_that_cant_be_built_says_why():
    with pytest.raises(K.KernelError, match="nut \\(s\\) must be wider"):
        SP.build(dict(SP.spec("iso4032", "M8"), dims={"d": 8, "s": 6, "m": 6.8}))
    with pytest.raises(K.KernelError, match="needs the sizes d, s, m"):
        SP.build(dict(SP.spec("iso4032", "M8"), dims={"d": 8, "s": 13}))
    with pytest.raises(K.KernelError, match="Choose a length"):
        SP.spec("iso4762", "M5")
    with pytest.raises(K.KernelError, match="has no family"):
        SP.spec("din999", "M5")


# ------------------------------------------------------------------------------------------ the Insert panel

def _panel():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from types import SimpleNamespace
    from PySide6.QtWidgets import QApplication, QWidget
    from freeshape.ui.assembly_ui import InsertPanel
    QApplication.instance() or QApplication([])
    got = []
    ctl = SimpleNamespace(w=SimpleNamespace(viewport=QWidget(), studio_docs=lambda: [], assembly_docs=lambda: []),
                          doc=None,
                          insert_std=lambda spec, qty: got.append((spec, qty)) or qty)
    return InsertPanel(ctl), got


def test_the_insert_panel_offers_the_library_and_inserts_a_copy(own):
    own([UNC])
    p, got = _panel()
    ids = [p.std_family.itemData(i) for i in range(p.std_family.count())]
    assert ids == list(SP.families()) and ids[-1] == "unc_hex"
    p.std_family.setCurrentIndex(ids.index("bearing"))
    assert p.std_size.currentText() == "608" and not p.std_len.isVisibleTo(p)
    p.std_family.setCurrentIndex(ids.index("iso4014"))
    p.std_size.setCurrentText("M8")
    assert [p.std_len.itemData(i) for i in range(p.std_len.count())] == SP.lengths_for("iso4014", "M8")
    p.std_len.setCurrentIndex(2)
    p.std_qty.setValue(3)
    p._insert_std()
    assert got == [(SP.spec("iso4014", "M8", 50), 3)] and got[0][0]["dims"]["s"] == 13
    assert p.msg.text() == "Inserted 3 × ISO 4014 M8 × 50"


def test_the_insert_panel_shows_the_part_before_it_is_inserted(own):
    p, _got = _panel()
    ids = [p.std_family.itemData(i) for i in range(p.std_family.count())]
    p.std_family.setCurrentIndex(ids.index("iso4762"))
    p.std_size.setCurrentText("M5")
    p.std_len.setCurrentIndex(p.std_len.findData(16.0))
    assert p.std_name.text() == "ISO 4762 M5 × 16  ·  d 5, dk 8.5, k 5, s 4, t 2.5"
    assert len(p.std_picture.tris) > 50 and p.std_picture.message == ""

    def height():                                       # (the picture's height in mm: the screw stands up in it)
        y = [s[:, 1] for s, _ in p.std_picture.tris]
        return max(map(max, y)) - min(map(min, y))
    short = height()
    p.std_len.setCurrentIndex(p.std_len.findData(50.0))
    assert p.std_name.text().startswith("ISO 4762 M5 × 50") and height() > short + 25
    p.std_family.setCurrentIndex(ids.index("bearing"))  # (no length)
    assert p.std_name.text() == "Bearing 608 (8×22×7)  ·  d 8, D 22, B 7" and len(p.std_picture.tris)


def test_the_insert_panels_picture_and_name_never_overlap(own):
    from PySide6.QtWidgets import QApplication
    p, _got = _panel()
    p.parentWidget().resize(900, 900)                   # (the viewport it floats on, shown: so it is laid out)
    p.parentWidget().show()
    p.show()
    QApplication.processEvents()
    height = p.height()
    for i in range(p.std_family.count()):               # (long names wrap to two lines; the Length row comes and goes)
        p.std_family.setCurrentIndex(i)
        p.std_size.setCurrentIndex(p.std_size.count() - 1)
        QApplication.processEvents()
        pic, name = p.std_picture.geometry(), p.std_name.geometry()
        assert pic.bottom() < name.top() and name.bottom() < p.std_name.parentWidget().height(), \
            p.std_family.currentData()
        assert p.height() == height                      # (the panel doesn't jump about)
    p.parentWidget().close()


def test_the_insert_panel_says_when_your_library_cant_be_used(own):
    own(None, raw="{ not json")
    p, _got = _panel()
    from PySide6.QtWidgets import QLabel
    assert any("Your standard parts library isn't used: stdparts.json can't be read" in w.text()
               for w in p.findChildren(QLabel))
