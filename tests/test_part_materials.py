"""A part's material and coating (right-click ▸ Material…): kept with the part in the Part Studio and its file, one
undo step, the mass they give in Mass properties."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

from freeshape import materials as M  # noqa: E402
from freeshape.document import Document  # noqa: E402


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "materials.json"))


@pytest.fixture()
def win():
    from test_list_selection import _two_parts
    app, w, _vp = _two_parts()               # (two 20 × 20 × 10 boxes)
    yield app, w
    w.doc.dirty = False
    w.close()


def test_a_part_mass_is_its_volume_times_density_and_its_coating_on_its_surface():
    steel, galv = M.get("s235jr"), M.get_coating("hot_dip_galvanizing")
    assert M.part_mass(4000, 1600, steel) == (pytest.approx(31.4), 0.0)
    total, coating = M.part_mass(4000, 1600, steel, galv, "steel > 6 mm")
    assert coating == pytest.approx(1600e-6 * 610) and total == pytest.approx(31.4 + 0.976)
    assert M.part_mass(4000, 1600, None) == (None, None)
    assert M.part_mass(4000, 1600, steel, M.get_coating("passivation")) == (pytest.approx(31.4), 0.0)


def test_the_document_keeps_the_material_and_coating_in_one_undo_step_and_in_its_file(tmp_path):
    from test_plane_pick_resize import _square
    from freeshape import features as F
    doc = Document()
    f = doc.make_feature("sketch")
    f["params"]["sketch"] = _square(10).to_dict()
    doc.add_feature(f)
    sr = doc.state.sketches[f["id"]]
    e = doc.make_feature("extrude")
    e["params"].update(regions=[F.region_ref(sr, f["id"], sr.regions[0])], depth=10, op="new")
    doc.add_feature(e)
    pid = next(iter(doc.state.parts))
    assert doc.part_material(pid) == {"material": None, "coating": None, "coating_class": None}
    doc.set_part_materials([pid], "s235jr", "hot_dip_galvanizing", "steel > 6 mm", color=(0.5, 0.5, 0.5))
    assert doc.part_material(pid) == {"material": "s235jr", "coating": "hot_dip_galvanizing",
                                      "coating_class": "steel > 6 mm"}
    assert doc.state.parts[pid].color == (0.5, 0.5, 0.5) and doc.dirty
    path = str(tmp_path / "plate.fshape")
    doc.save(path)
    again = Document.load(path)
    assert again.part_material(pid)["coating_class"] == "steel > 6 mm"
    doc.set_part_materials([pid], "en_aw_6082_t6")
    assert doc.part_material(pid) == {"material": "en_aw_6082_t6", "coating": None, "coating_class": None}
    doc.undo()
    assert doc.part_material(pid)["material"] == "s235jr"
    doc.set_part_materials([pid], None)
    assert doc.part_material(pid)["material"] is None and doc.part_overrides[pid] == {"color": [0.5, 0.5, 0.5]}


def test_the_dialog_offers_the_coatings_for_the_material_and_shows_the_mass(win):
    from freeshape.ui.part_material_ui import PartMaterialDialog
    _app, w = win
    pid = next(iter(w.doc.state.parts))
    d = PartMaterialDialog(w, w.doc, [pid])
    box = d.c_material
    assert box.itemText(0) == "None" and box.itemText(1) == "Steel"
    assert not box.model().item(1).isEnabled() and d.l_mass.text() == "Choose a material"
    box.setCurrentIndex(box.findData("s235jr"))
    assert "7.85 g/cm³" in d.l_about.text() and "yield ≥ 235 MPa" in d.l_about.text()
    coats = [d.c_coating.itemData(i) for i in range(d.c_coating.count())]
    assert "hot_dip_galvanizing" in coats and "anodizing" not in coats
    assert d.l_mass.text() == "31.4 g" and d.c_class.isHidden()
    d.c_coating.setCurrentIndex(d.c_coating.findData("hot_dip_galvanizing"))
    assert not d.c_class.isHidden() and d.c_class.currentText() == "Not given"
    d.c_class.setCurrentIndex(d.c_class.findData("steel > 6 mm"))
    assert d.l_mass.text() == "32.38 g (the coating 0.976 g)"
    d.c_coating.setCurrentIndex(d.c_coating.findData("passivation") if d.c_coating.findData("passivation") >= 0
                                else d.c_coating.findData("black_oxide"))
    assert d.l_mass.text() == "31.4 g (the coating's mass isn't known)"
    d.c_coating.setCurrentIndex(d.c_coating.findData("hot_dip_galvanizing"))
    d.c_class.setCurrentIndex(d.c_class.findData("steel > 6 mm"))
    d.x_color.setChecked(True)
    d.accept()
    assert w.doc.part_material(pid) == {"material": "s235jr", "coating": "hot_dip_galvanizing",
                                        "coating_class": "steel > 6 mm"}
    assert w.doc.state.parts[pid].color == tuple(M.get_coating("hot_dip_galvanizing")["color"])
    again = PartMaterialDialog(w, w.doc, [pid])                       # (opened again: what the part has)
    assert (again.material(), again.coating(), again.coating_class()) == ("s235jr", "hot_dip_galvanizing",
                                                                          "steel > 6 mm")


def test_several_parts_at_once(win):
    from freeshape.ui.part_material_ui import PartMaterialDialog
    _app, w = win
    a, b = list(w.doc.state.parts)
    w.doc.set_part_materials([a], "pa6")
    d = PartMaterialDialog(w, w.doc, [a, b])
    assert d.material() is None and d.l_mass.isHidden()                # (they differ, and no one mass)
    d.c_material.setCurrentIndex(d.c_material.findData("pom_c"))
    old = {p: w.doc.state.parts[p].color for p in (a, b)}
    d.accept()
    assert {w.doc.part_material(p)["material"] for p in (a, b)} == {"pom_c"}
    assert {p: w.doc.state.parts[p].color for p in (a, b)} == old       # (the colour only when asked)
    w.doc.undo()
    assert w.doc.part_material(a)["material"] == "pa6" and w.doc.part_material(b)["material"] is None


def test_a_material_the_library_doesnt_have_is_kept_and_said(win):
    from freeshape.ui.part_material_ui import PartMaterialDialog
    _app, w = win
    pid = next(iter(w.doc.state.parts))
    w.doc.set_part_materials([pid], "unobtainium")
    d = PartMaterialDialog(w, w.doc, [pid])
    assert d.material() == "unobtainium" and "unobtainium" in d.l_missing.text()
    assert d.c_material.currentText() == "unobtainium (not in your library)"
    text = w.mass_props_text("Part", w.doc.state.parts[pid].shape, w.doc.part_material(pid))
    assert "unobtainium isn't in your material library" in text and "Mass (PLA" in text


def test_mass_properties_use_the_material(win):
    _app, w = win
    pid = next(iter(w.doc.state.parts))
    shape = w.doc.state.parts[pid].shape
    assert "Mass (PLA, 1.24 g/cm³): 4.96 g" in w.mass_props_text("Part", shape, w.doc.part_material(pid))
    w.doc.set_part_materials([pid], "s235jr", "hot_dip_galvanizing", "steel > 6 mm")
    text = w.mass_props_text("Part", shape, w.doc.part_material(pid))
    assert f"Material: {M.get('s235jr')['name']} + {M.get_coating('hot_dip_galvanizing')['name']} steel > 6 mm" \
        " (7.85 g/cm³)" in text
    assert "Mass: 32.38 g (the coating 0.976 g)" in text and "PLA" not in text


def test_the_part_menu_opens_it(win, monkeypatch):
    from freeshape.ui import part_material_ui
    _app, w = win
    pid = next(iter(w.doc.state.parts))
    opened = []
    monkeypatch.setattr(part_material_ui.PartMaterialDialog, "exec", lambda self: opened.append(self.pids) or 0)
    assert w.part_material([pid, "nope"]).pids == [pid] and opened == [[pid]]
    assert w.part_material(["nope"]) is None
