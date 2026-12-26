"""A part's material where it's used: the assembly's bill of materials (material, mass, total mass; known with the
Part Studio closed), a drawing's parts list (MATERIAL and MASS columns) and its title block's Material."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402

from freeshape import assembly as A  # noqa: E402
from freeshape import materials as M  # noqa: E402
from freeshape.drawing import DrawingDoc  # noqa: E402
from freeshape.features import Part  # noqa: E402

STEEL = {"material": "s235jr"}
GALV = {"material": "s235jr", "coating": "hot_dip_galvanizing", "coating_class": "steel > 6 mm"}


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "materials.json"))


def box(x, y, z):
    return BRepPrimAPI_MakeBox(x, y, z).Shape()


def test_material_text_and_mass():
    assert M.chosen_text({}) == "" and M.chosen_text(None) == ""
    assert M.chosen_text(STEEL) == M.get("s235jr")["name"]
    assert M.chosen_text(GALV) == M.get("s235jr")["name"] + " + " + M.get_coating("hot_dip_galvanizing")["name"] \
        + " steel > 6 mm"
    assert M.chosen_text({"material": "unobtainium"}) == "unobtainium"
    assert M.chosen_mass(4000, 1600, STEEL) == pytest.approx(31.4)
    assert M.chosen_mass(4000, 1600, GALV) == pytest.approx(31.4 + 0.976)
    assert M.chosen_mass(4000, 1600, {"material": "unobtainium"}) is None


def _assembly():
    """An assembly of two 20 × 20 × 10 plates (steel, galvanized) and three 10 mm cubes (no material); its resolver
    passes the parts' materials on as the main window's does."""
    shapes = {"plate": box(20, 20, 10), "cube": box(10, 10, 10)}
    made = {"plate": GALV}

    def resolve(src):
        if made.get(src["part"]):
            src["material"] = dict(made[src["part"]])
        return Part("x", src["part"], shapes[src["part"]], (0.7, 0.7, 0.7), None)
    a = A.AssemblyDoc()
    a.resolver = resolve
    for name, n in (("plate", 2), ("cube", 3)):
        for _ in range(n):
            a.insert({"kind": "studio", "uid": "u1", "part": name})
    return a


def test_the_bill_of_materials_has_each_parts_material_and_mass(tmp_path):
    a = _assembly()
    rows = {r["name"]: r for r in a.bom()}
    assert rows["plate"]["material"] == M.chosen_text(GALV) and rows["plate"]["mass"] == pytest.approx(32.376)
    assert rows["cube"]["material"] == "" and rows["cube"]["mass"] is None and rows["cube"]["volume"] == pytest.approx(1000)
    path = str(tmp_path / "a.fasm")
    a.save(path)
    b = A.AssemblyDoc.load(path)                         # (no Part Studio: the material came with the link)
    assert {r["name"]: r["material"] for r in b.bom()} == {"plate": M.chosen_text(GALV), "cube": ""}


def test_the_bom_window_shows_material_mass_and_total():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.assembly_ui import BOM_COLUMNS, BomDialog
    a = _assembly()
    d = BomDialog(None, a)
    head = [d.table.horizontalHeaderItem(c).text() for c in range(d.table.columnCount())]
    assert head == BOM_COLUMNS
    cells = {d.table.item(r, 1).text(): [d.table.item(r, c).text() for c in range(len(BOM_COLUMNS))]
             for r in range(d.table.rowCount())}
    assert cells["plate"][4:] == [M.chosen_text(GALV), "4000", "32.38", "64.75"]
    assert cells["cube"][4:] == ["—", "1000", "—", "—"]
    assert d.summary.text() == "2 different part(s), 5 in total · total mass 64.75 g — without cube, which have " \
                               "no material"
    csv = d.csv().splitlines()
    assert csv[0] == "Item,Part,Quantity,From,Material,Volume (mm3),Mass (g),Total mass (g)"
    assert csv[1].endswith(",4000.0,32.38,64.75") and csv[2].endswith(",,1000.0,,")


def _drawing(rows):
    g = DrawingDoc()
    g.source = {"kind": "studio"}
    g.resolver = lambda src: rows[0]["shapes"][0]
    g.bom_resolver = lambda src: rows
    g.refresh(notify=False)
    return g


def test_a_drawings_parts_list_and_title_block_show_the_material():
    plate, cube = box(20, 20, 10), box(10, 10, 10)
    g = _drawing([{"name": "Plate", "qty": 1, "shapes": [plate], "material": "S235JR", "mass": 31.4},
                  {"name": "Cube", "qty": 2, "shapes": [cube], "material": "", "mass": None}])
    assert [(r["name"], r["material"]) for r in g.bom] == [("Plate", "S235JR"), ("Cube", "")]
    g.add_bom_table()
    texts = [it[4] for it in g.items() if it[0] == "text"]
    assert "MATERIAL" in texts and "S235JR" in texts and "MASS (g)" in texts
    assert g.title_value("material") == ""                       # (they're not all of one material)
    one = _drawing([{"name": "Plate", "qty": 1, "shapes": [plate], "material": "S235JR", "mass": 31.4}])
    assert one.title_value("material") == "S235JR"
    one.title["material"] = "EN AW-6082"
    assert one.title_value("material") == "EN AW-6082"            # (what you type comes first)
    bare = _drawing([{"name": "Cube", "qty": 1, "shapes": [cube]}])
    bare.add_bom_table()
    assert "MATERIAL" not in [it[4] for it in bare.items() if it[0] == "text"]


def test_the_main_window_passes_the_material_on(tmp_path, monkeypatch):
    from test_plane_pick_resize import _window_with_centred_box
    app, w, _vp = _window_with_centred_box()
    try:
        doc = w.doc
        pid = next(iter(doc.state.parts))
        doc.set_part_materials([pid], "s235jr", "hot_dip_galvanizing", "steel > 6 mm")
        src = {"kind": "studio", "uid": doc.uid, "part": pid}
        w._resolve_source(src)
        assert src["material"] == GALV
        doc.set_part_materials([pid], None)
        w._resolve_source(src)
        assert "material" not in src
        doc.set_part_materials([pid], "s235jr")
        rows = w._drawing_bom({"kind": "studio", "uid": doc.uid, "part": pid})
        assert rows[0]["material"] == M.get("s235jr")["name"] and rows[0]["mass"] == pytest.approx(31.4)
        assert w._drawing_bom({"kind": "studio", "uid": doc.uid, "part": "*"})[0]["mass"] == pytest.approx(31.4)
    finally:
        w.doc.dirty = False
        w.close()
