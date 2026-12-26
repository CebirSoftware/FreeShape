"""Simulation with the material library's materials: the part's own (right-click ▸ Material…) by default, any other
from the list, and a material that lacks what the simulation needs refused with what it lacks."""
import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
sys.path.insert(0, os.path.dirname(__file__))

import pytest  # noqa: E402

pytest.importorskip("gmsh")
pytest.importorskip("skfem")

from freeshape import materials as M, simulation as sim  # noqa: E402


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "materials.json"))


def test_library_materials_as_the_simulation_takes_them():
    s235 = sim.material("s235jr", "stress")
    assert (s235.name, s235.E, s235.nu, s235.density, s235.yield_strength, s235.strength) == \
        (M.get("s235jr")["name"], 210000, 0.3, 7.85, 235, "yield")
    assert sim.material(M.get("s235jr")["name"]) == s235                      # by name as well as by id
    assert sim.material("Steel S235") is sim.MATERIALS["Steel S235"]          # the simulation's own still there
    abs_ = sim.material("print_abs", "stress")
    assert abs_.strength == "tensile" and abs_.yield_strength == M.value(M.get("print_abs"), "tensile")
    with pytest.raises(sim.SimulationError, match="no yield or tensile strength"):
        sim.material("1.2379", "stress")
    assert sim.material("1.2379", "heat").k > 0                               # (heat needs no strength)
    with pytest.raises(sim.SimulationError, match="no thermal conductivity"):
        sim.material("print_pla", "heat")
    with pytest.raises(sim.SimulationError, match="no Young's modulus"):
        sim.material("ptfe")
    with pytest.raises(sim.SimulationError, match="Unknown material"):
        sim.material("Cheese")
    names = sim.library_materials()
    assert M.get("s235jr")["name"] in names and M.get("ptfe")["name"] not in names


def test_a_library_material_runs_as_the_same_built_in_one():
    from freeshape import api as fs, kernel as K
    beam = fs.box(100, 10, 10)
    at = [K.face_info(f)["c"][0] for f in K.faces(beam)]
    fixed, loaded = [i for i, x in enumerate(at) if abs(x) < 1e-6], [i for i, x in enumerate(at) if abs(x - 100) < 1e-6]

    def tip(material):
        res = sim.run(beam, sim.Setup(material=material, supports=fixed, mesh_size=5,
                                      loads=[sim.Load(faces=loaded, force=(0, 0, -100))]))
        return res.max_displacement, res.safety_factor, res.material.name
    own, lib = tip("Steel S235"), tip("s235jr")
    assert lib[0] == pytest.approx(own[0]) and lib[1] == pytest.approx(own[1]) and lib[2] == M.get("s235jr")["name"]


def test_the_panel_uses_the_parts_own_material(monkeypatch):
    from test_nav import _window
    from test_simulation_ui import _set_up
    from freeshape.ui.simulation_ui import DEFAULT_MATERIAL, PART_MATERIAL
    monkeypatch.setenv("FREESHAPE_NO_SIM_WORKER", "1")
    app, w, vp = _window()
    try:
        panel, pid = _set_up(w)
        assert panel.material.currentText() == PART_MATERIAL
        assert DEFAULT_MATERIAL in panel.material_note.text() and "no material" in panel.material_note.text()
        assert panel._setup()[1].material == DEFAULT_MATERIAL
        assert panel.material.findText(M.get("en_aw_6082_t6")["name"]) >= 0          # the library's are listed
        w.doc.set_part_materials([pid], "en_aw_6082_t6")
        panel._refresh()
        assert M.shown_name(M.get("en_aw_6082_t6")) in panel.material_note.text()
        assert panel._setup()[1].material == M.get("en_aw_6082_t6")["name"]
        panel.run()
        assert panel.result is not None, panel.status.text()
        assert panel.result.material.E == M.value(M.get("en_aw_6082_t6"), "E")
        assert "yield" in panel.res_lines[0].text()
        w.doc.set_part_materials([pid], "ptfe")                    # (no Young's modulus in the library)
        panel._clear_result()
        panel._refresh()
        panel.run()
        assert "Young's modulus" in panel.status.text() and panel.result is None
        panel.material.setCurrentText("Steel S355")                # chosen here: the part's own doesn't matter
        assert panel._setup()[1].material == "Steel S355" and not panel.material_note.isVisible()
        assert w.doc.simulation["material"] == "Steel S355"
    finally:
        w.close_simulation()
        w.doc.dirty = False
        w.close()
