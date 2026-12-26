"""The material library in the nesting window (its materials, the parts' own by default) and in the Part weights
plugin (each part in its own material, all of them in common ones)."""
import importlib.util
import os
import sys
from types import SimpleNamespace

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import pytest  # noqa: E402
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox  # noqa: E402

from freeshape import materials as M  # noqa: E402
from freeshape.features import Part  # noqa: E402


@pytest.fixture(autouse=True)
def own_library(tmp_path, monkeypatch):
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(tmp_path / "materials.json"))


def _doc(made):
    """A stand-in Part Studio: two 20 × 20 × 10 boxes, their materials from `made` {pid: material id}."""
    parts = {pid: Part(pid, f"Box {pid}", BRepPrimAPI_MakeBox(20, 20, 10).Shape()) for pid in ("a", "b")}
    return SimpleNamespace(state=SimpleNamespace(sheet={}, parts=parts), name="t",
                           part_material=lambda pid: {"material": made.get(pid), "coating": None,
                                                      "coating_class": None})


def test_the_nesting_window_takes_the_parts_material():
    from PySide6.QtWidgets import QApplication
    QApplication.instance() or QApplication([])
    from freeshape.ui.nest_ui import NestDialog
    d = NestDialog(None, _doc({"a": "en_aw_5754_h22", "b": "en_aw_5754_h22"}))
    texts = [d.mat.itemText(i) for i in range(d.mat.count())]
    assert any(M.shown_name(M.get("1.4301")) in t for t in texts)
    assert not any(M.shown_name(M.get("print_pla")) in t for t in texts)          # (no filament sheets)
    assert M.shown_name(M.get("s235jr")) in d.mat.currentText()                   # no parts yet: steel
    d._rows = [("a", "Box a", 2.0, None), ("b", "Box b", 2.0, None)]
    d._pick_material()
    assert M.shown_name(M.get("en_aw_5754_h22")) in d.mat.currentText() and d.mat.currentData() == 2.66
    d.doc = _doc({"a": "en_aw_5754_h22", "b": "1.4301"})                         # two materials: steel
    d._pick_material()
    assert M.shown_name(M.get("s235jr")) in d.mat.currentText() and d.mat.currentData() == 7.85


def _part_weights():
    path = os.path.join(os.path.dirname(__file__), "..", "freeshape", "plugin_examples", "part_weights.py")
    spec = importlib.util.spec_from_file_location("part_weights_test", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    commands = {}
    api = SimpleNamespace(info=lambda **kw: None, geom=None, add_command=lambda name, fn: commands.update({name: fn}))
    mod.register(api)
    return commands["Part weights…"]


def test_part_weights_in_the_parts_own_and_common_materials():
    run = _part_weights()
    said = []
    doc = _doc({"a": "s235jr"})
    run(SimpleNamespace(state=doc.state, doc=doc, selected_parts=lambda: [],
                        message=lambda text, title=None: said.append(text)))
    text = said[0]
    assert "31.4 g" in text and M.chosen_text({"material": "s235jr"}) in text      # 4 cm³ of S235JR
    assert "in their own materials" in text and "1 without a material left out" in text
    assert M.shown_name(M.get("print_pla")) in text and "9.9 g" in text           # 8 cm³ of PLA, 1.24 g/cm³
