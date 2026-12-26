"""The Simulation panel. Stress: hold faces fixed, put a force or a pressure on others, choose a material, run — and
see the stress or deflection on the part, coloured, with the deformation exaggerated. Heat: put watts into faces, hold
others at a temperature or insulate them, choose how the rest is cooled — and see the temperatures.

The setup is kept in the document (doc.simulation) with face references as features keep them, so it's still there
when the file is opened again and follows the model through edits. The run happens in a separate process
(freeshape.sim_worker) so the window stays responsive and it can be cancelled.
"""
from __future__ import annotations

import json
import os
import shutil
import sys
import tempfile

import numpy as np
from PySide6.QtCore import QObject, QProcess, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPen
from PySide6.QtWidgets import (QButtonGroup, QCheckBox, QComboBox, QFrame, QGraphicsDropShadowEffect, QHBoxLayout,
                               QLabel, QLineEdit, QPushButton, QSizePolicy, QToolButton, QVBoxLayout, QWidget)

from .. import features as F
from .. import kernel as K
from .. import materials as MATS
from .. import simulation as SIM
from ..i18n import N_, tr
from . import theme
from .dialogs import SelectionField, _ResizableFrame, item_geometry, pick_to_item
from .icons import dialog_button, icon
from .numparse import parse_number
from .valuebox import select_on_click

# The lists' entries are kept in the document's setup by these English keys (each list item's data); what's shown
# is the key translated.
PART_MATERIAL = N_("Part's material")      # (the part's own from the material library, else DEFAULT_MATERIAL)
DEFAULT_MATERIAL = "Steel S235"
# elements along the part's diagonal (about)
MESH = {N_("Coarse", "a mesh"): 15.0, N_("Medium", "a mesh"): 25.0, N_("Fine", "a mesh"): 40.0}
# each box's picks in its own colour, so fixed and loaded faces can be told apart at a glance
BOX_COLORS = {"fixed": (0.18, 0.62, 0.30), "force": (0.85, 0.22, 0.18), "pressure": (0.55, 0.30, 0.85),
              "heat": (0.90, 0.36, 0.10), "temp": (0.15, 0.45, 0.85), "insulated": (0.45, 0.47, 0.52)}
KIND_FIELDS = {"stress": ("fixed", "force", "pressure"), "heat": ("heat", "temp", "insulated")}
# convection coefficient, W/(m²·K), for the usual ways a part is cooled (rough, as such figures are)
COOLING = {N_("Still air"): 8.0, N_("Slow fan"): 25.0, N_("Strong fan"): 60.0, N_("Water"): 600.0}
# emissivity: how well a surface radiates heat
FINISHES = {N_("Anodised or painted"): 0.85, N_("Bare metal"): 0.10, N_("Polished metal"): 0.04,
            N_("Plastic", "a surface finish"): 0.90, N_("No radiation"): 0.0}
DIRECTIONS = {N_("Down (−Z)"): (0, 0, -1), N_("Up (+Z)"): (0, 0, 1), "+X": (1, 0, 0), "−X": (-1, 0, 0),
              "+Y": (0, 1, 0), "−Y": (0, -1, 0), N_("Into the faces"): None}
# blue → cyan → green → yellow → red, as stress plots usually are
_STOPS = np.array([[0.13, 0.30, 0.85], [0.10, 0.75, 0.90], [0.20, 0.80, 0.30], [0.98, 0.85, 0.15],
                   [0.88, 0.16, 0.12]], np.float32)


def colormap(t) -> np.ndarray:
    """Colours (n, 3) for values t in 0..1."""
    t = np.clip(np.asarray(t, np.float32), 0.0, 1.0) * (len(_STOPS) - 1)
    i = np.minimum(t.astype(int), len(_STOPS) - 2)
    f = (t - i)[:, None]
    return (_STOPS[i] * (1 - f) + _STOPS[i + 1] * f).astype(np.float32)


def result_view(res: SIM.Result, values, scale):
    """The viewport's sim_view for a result: the part's surface moved by scale × the displacement, each face shaded
    on its own (its own vertex normals, so edges stay crisp), coloured by `values` (one per mesh vertex)."""
    lo, hi = float(values.min()), float(values.max())
    t = (values - lo) / (hi - lo) if hi > lo else np.zeros_like(values)
    disp = getattr(res, "displacement", None)                  # (a heat result has none)
    pos = (res.nodes + scale * disp if disp is not None else res.nodes).astype(np.float32)
    col = colormap(t)
    verts, normals, colors, tris = [], [], [], []
    base = 0
    for f in np.unique(res.surface_face):
        tf = res.surface[res.surface_face == f]
        used, local = np.unique(tf, return_inverse=True)
        local = local.reshape(-1, 3)
        p = pos[used]
        tn = np.cross(p[local[:, 1]] - p[local[:, 0]], p[local[:, 2]] - p[local[:, 0]])
        vn = np.zeros_like(p)
        for k in range(3):
            np.add.at(vn, local[:, k], tn)
        vn /= np.maximum(np.linalg.norm(vn, axis=1, keepdims=True), 1e-12)
        verts.append(p)
        normals.append(vn)
        colors.append(col[used])
        tris.append(local + base)
        base += len(used)
    # the part's edges: where triangles of two different faces meet
    e = np.sort(np.concatenate([res.surface[:, [0, 1]], res.surface[:, [1, 2]], res.surface[:, [2, 0]]]), axis=1)
    ef = np.concatenate([res.surface_face] * 3)
    order = np.lexsort((e[:, 1], e[:, 0]))
    e, ef = e[order], ef[order]
    same = np.all(e[1:] == e[:-1], axis=1) & (ef[1:] != ef[:-1])
    seg = e[1:][same]
    edges = np.stack([pos[seg[:, 0]], pos[seg[:, 1]]], axis=1).astype(np.float32) if len(seg) else None
    return {"verts": np.ascontiguousarray(np.vstack(verts), np.float32),
            "normals": np.ascontiguousarray(np.vstack(normals), np.float32),
            "colors": np.ascontiguousarray(np.vstack(colors), np.float32),
            "tris": np.ascontiguousarray(np.vstack(tris), np.uint32),
            "edges": None if edges is None else np.ascontiguousarray(edges)}


def auto_scale(res: SIM.Result) -> float:
    """How much to exaggerate the deformation so it can be seen: the largest movement drawn as 5 % of the part's
    size (never less than true scale)."""
    size = float(np.linalg.norm(res.nodes.max(0) - res.nodes.min(0)))
    d = res.max_displacement
    return max(1.0, 0.05 * size / d) if d > 0 else 1.0


def _nice(x):
    return f"{x:.3g}" if abs(x) >= 1e-3 or x == 0 else f"{x:.2e}"


def _fill(box: QComboBox, keys):
    """Each key listed in the interface's language, the key itself the item's data (what's saved)."""
    for k in keys:
        box.addItem(tr(k), str(k))


def _choose(box: QComboBox, key) -> bool:
    """Select the item whose data is `key`; False if there's none."""
    i = box.findData(key) if isinstance(key, str) and key else -1
    if i >= 0:
        box.setCurrentIndex(i)
    return i >= 0


# ---------------------------------------------------------------------- the background run
class SimRunner(QObject):
    """Runs one simulation in freeshape.sim_worker. finished(result or None, error text) when it ends."""
    progress = Signal(str)
    finished = Signal(object, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.proc = None
        self.job = None
        self._buf = ""

    def start(self, shape, setup: SIM.Setup):
        from OCP.BRepTools import BRepTools
        self.job = tempfile.mkdtemp(prefix="freeshape_sim_")
        BRepTools.Write_s(shape, os.path.join(self.job, "part.brep"))
        with open(os.path.join(self.job, "setup.json"), "w", encoding="utf-8") as fh:
            json.dump(SIM.heat_setup_to_dict(setup) if isinstance(setup, SIM.HeatSetup) else SIM.setup_to_dict(setup), fh)
        if os.environ.get("FREESHAPE_NO_SIM_WORKER"):           # tests: run here, now
            from .. import sim_worker
            sim_worker.run(self.job)
            self._done()
            return
        from .progress import ROOT
        self.proc = QProcess(self)
        self.proc.setWorkingDirectory(ROOT)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        if sys.platform == "win32":
            try:
                def no_window(args):
                    args.flags |= 0x08000000                    # CREATE_NO_WINDOW
                self.proc.setCreateProcessArgumentsModifier(no_window)
            except Exception:
                pass
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._done)
        if getattr(sys, "frozen", False):
            self.proc.start(sys.executable, ["--sim-worker", self.job])
        else:
            self.proc.start(sys.executable, ["-m", "freeshape.sim_worker", self.job])

    def _read(self):
        if self.proc is None:
            return
        self._buf += bytes(self.proc.readAllStandardOutput()).decode(errors="ignore")
        *lines, self._buf = self._buf.split("\n")
        for ln in lines:
            if ln.startswith("@@FS ") and ln[5:].strip() != "DONE":
                self.progress.emit(ln[5:].strip())

    def _done(self, *_):
        job, self.job = self.job, None
        if job is None:
            return
        res, err = None, ""
        try:
            path = os.path.join(job, "result.npz")
            if os.path.exists(path):
                res = SIM.load_any_result(path)
            else:
                try:
                    with open(os.path.join(job, "error.txt"), encoding="utf-8") as fh:
                        err = SIM.shown(fh.read().strip())          # (the worker writes it in English)
                except OSError:
                    err = tr("The simulation stopped without a result")
        except Exception as e:
            err = tr("Couldn't read the results: {error}").format(error=e)
        finally:
            shutil.rmtree(job, ignore_errors=True)
            self.proc = None
        self.finished.emit(res, err)

    def cancel(self):
        if self.proc is not None:
            try:
                self.proc.finished.disconnect(self._done)
            except Exception:
                pass
            self.proc.kill()
            self.proc.waitForFinished(2000)
            self.proc = None
        if self.job:
            shutil.rmtree(self.job, ignore_errors=True)
            self.job = None

    @property
    def running(self):
        return self.job is not None


# ---------------------------------------------------------------------- the panel
class SimulationPanel(_ResizableFrame):
    closed = Signal()

    def __init__(self, main):
        super().__init__(main.viewport)
        self.setObjectName("featureDialog")
        self._init_resizable(300)
        self.main = main
        self.doc = main.doc
        self.kind = "stress"
        self.result = None
        self.result_part = None
        self.fields: dict[str, SelectionField] = {}
        self.active_field = None
        self.runner = SimRunner(self)
        self.runner.progress.connect(self._progress)
        self.runner.finished.connect(self._finished)
        sh = QGraphicsDropShadowEffect(self)
        sh.setBlurRadius(18)
        sh.setOffset(0, 3)
        sh.setColor(QColor(0, 0, 0, 60))
        self.setGraphicsEffect(sh)
        self._build()
        self._load_setup()
        main.viewport.overlay_colors = dict(BOX_COLORS)
        self._show_kind()
        self.move(12, 12)
        self.show()
        self._refresh()

    # ---- building
    def _build(self):
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)
        head = QHBoxLayout()
        ic = QLabel()
        ic.setPixmap(icon("simulation").pixmap(20, 20))
        head.addWidget(ic)
        title = QLabel(tr("Simulation"))
        title.setStyleSheet("font-weight: 700;")
        head.addWidget(title, 1)
        done = dialog_button(QToolButton(), "ok")
        done.setToolTip(tr("Close (the setup is kept with the document)"))
        done.clicked.connect(self.closed.emit)
        head.addWidget(done)
        lay.addLayout(head)
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setStyleSheet("color:#e3e6ea;")
        lay.addWidget(line)

        seg = QHBoxLayout()
        seg.setSpacing(0)
        self.kind_group = QButtonGroup(self)
        self.kind_btns = {}
        for key, label, tip in (("stress", tr("Stress"), tr("Stress and deflection under forces and pressures")),
                                ("heat", tr("Heat"),
                                 tr("Temperatures with heat going in and the part cooled (a heatsink)"))):
            b = QToolButton()
            b.setObjectName("segment")
            b.setText(label)
            b.setToolTip(tip)
            b.setCheckable(True)
            b.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            self.kind_group.addButton(b)
            self.kind_btns[key] = b
            seg.addWidget(b, 1)
            b.clicked.connect(lambda _=False, k=key: self.set_kind(k))
        lay.addLayout(seg)

        # each item's data is the material's name as the simulation takes it (and the setup keeps)
        self.material = QComboBox()
        self.material.addItem(tr(PART_MATERIAL), PART_MATERIAL)
        for name in SIM.MATERIALS:                           # (designations: shown as they are)
            self.material.addItem(name, name)
        lib = {n: m for n, m in SIM.library_materials().items() if n not in SIM.MATERIALS}
        if lib:
            self.material.insertSeparator(self.material.count())
            for name, m in lib.items():                      # (the material library's, Material library window)
                self.material.addItem(MATS.shown_name(m), name)
        self.material.setToolTip(tr("The part's material: its stiffness and yield strength (stress), its "
                                    "conductivity (heat). The part's own is the one given it with right-click ▸ "
                                    "Material…"))
        lay.addLayout(self._row(tr("Material"), self.material))
        self.material_note = QLabel()
        self.material_note.setObjectName("muted")
        self.material_note.setWordWrap(True)
        lay.addWidget(self.material_note)

        # stress
        self.stress_box = QWidget()
        sl = QVBoxLayout(self.stress_box)
        sl.setContentsMargins(0, 0, 0, 0)
        sl.setSpacing(6)
        self._field(sl, "fixed", tr("Fixed faces — held in place"))
        self._field(sl, "force", tr("Force on faces"))
        self.force = select_on_click(QLineEdit())
        self.force.setPlaceholderText(tr("newtons"))
        self.force.setToolTip(tr("The total force, newtons, shared over the faces"))
        self.direction = QComboBox()
        _fill(self.direction, DIRECTIONS)
        self.direction.setToolTip(tr("Which way the force pushes (Into the faces: square to each face)"))
        r = QHBoxLayout()
        r.addWidget(self.force, 1)
        r.addWidget(QLabel("N"))
        r.addWidget(self.direction, 2)
        sl.addLayout(r)
        self._field(sl, "pressure", tr("Pressure on faces"))
        self.pressure = select_on_click(QLineEdit())
        self.pressure.setPlaceholderText("0")
        self.pressure.setToolTip(tr("Pressure pushing into the faces, MPa (1 MPa = 1 N/mm² = 10 bar)"))
        sl.addLayout(self._row(tr("Pressure"), self.pressure, "MPa"))
        lay.addWidget(self.stress_box)

        # heat
        self.heat_box = QWidget()
        hl = QVBoxLayout(self.heat_box)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(6)
        self._field(hl, "heat", tr("Heat in — faces the heat enters"))
        self.power = select_on_click(QLineEdit())
        self.power.setPlaceholderText(tr("watts"))
        self.power.setToolTip(tr("The heat going in, watts, shared over the faces (a chip's power, say)"))
        hl.addLayout(self._row(tr("Power"), self.power, "W"))
        self._field(hl, "temp", tr("Held at a temperature (a cold plate)"))
        self.temp = select_on_click(QLineEdit())
        self.temp.setPlaceholderText("°C")
        hl.addLayout(self._row(tr(N_("At", "held at a temperature")), self.temp, "°C"))
        self._field(hl, "insulated", tr("Insulated faces — no heat crosses them"))
        self.cooling = QComboBox()
        _fill(self.cooling, COOLING)
        self.cooling.setToolTip(tr("How the other faces are cooled: it sets the convection coefficient beside it"))
        self.h = select_on_click(QLineEdit(f"{COOLING['Still air']:g}"))
        self.h.setToolTip(tr("Convection coefficient, W/(m²·K): about 5–10 in still air, 20–100 with a fan, "
                             "hundreds or more in water"))
        r = QHBoxLayout()
        lab = QLabel(tr("Cooling"))
        lab.setMinimumWidth(62)
        r.addWidget(lab)
        r.addWidget(self.cooling, 3)
        r.addWidget(self.h, 1)
        r.addWidget(QLabel("W/m²K"))
        hl.addLayout(r)
        self.finish = QComboBox()
        _fill(self.finish, FINISHES)
        self.finish.setToolTip(tr("How well the surface radiates heat: anodised or painted well, bare shiny metal "
                                  "hardly at all"))
        hl.addLayout(self._row(tr(N_("Finish", "a surface finish")), self.finish))
        self.ambient = select_on_click(QLineEdit("25"))
        self.ambient.setToolTip(tr("The air and surroundings, °C"))
        hl.addLayout(self._row(tr("Air"), self.ambient, "°C"))
        lay.addWidget(self.heat_box)

        self.mesh = QComboBox()
        _fill(self.mesh, MESH)
        _choose(self.mesh, "Medium")
        self.mesh.setToolTip(tr("Finer is more accurate (especially round small fillets and holes) and slower"))
        lay.addLayout(self._row(tr("Mesh"), self.mesh))

        self.run_btn = QPushButton(tr("Run"))
        self.run_btn.setCursor(Qt.PointingHandCursor)
        self.run_btn.setStyleSheet("QPushButton { background: #1f6fd1; color: white; border: none; border-radius: 4px; "
                                   "padding: 5px 10px; font-weight: 600; } "
                                   "QPushButton:disabled { background: #a9c7ec; }")
        self.run_btn.clicked.connect(self.run)
        lay.addWidget(self.run_btn)
        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {theme.TEXT_MUTED};")
        lay.addWidget(self.status)

        self.results = QWidget()
        rl = QVBoxLayout(self.results)
        rl.setContentsMargins(0, 4, 0, 0)
        rl.setSpacing(4)
        self.res_lines = [QLabel() for _ in range(3)]
        for w in self.res_lines:
            w.setTextFormat(Qt.RichText)
            rl.addWidget(w)
        self.show_what = QComboBox()
        self.show_what.addItems([tr("Stress (von Mises)"), tr("Deflection")])      # (by index: 0 is stress)
        self.show_what.currentIndexChanged.connect(self._show_result)
        self.show_row = QWidget()
        sr = self._row(tr("Show"), self.show_what)
        sr.setContentsMargins(0, 0, 0, 0)
        self.show_row.setLayout(sr)
        rl.addWidget(self.show_row)
        self.key = ColorKey()
        rl.addWidget(self.key)
        self.exaggerate = QCheckBox(tr("Exaggerate the deformation"))
        self.exaggerate.setChecked(True)
        self.exaggerate.toggled.connect(self._show_result)
        rl.addWidget(self.exaggerate)
        self.results.hide()
        lay.addWidget(self.results)

        for w in (self.material, self.direction, self.mesh, self.finish):
            w.currentIndexChanged.connect(self._changed)
        self.cooling.currentIndexChanged.connect(self._cooling_chosen)
        for w in (self.force, self.pressure, self.power, self.temp, self.h, self.ambient):
            w.textEdited.connect(self._changed)

    def _row(self, label, widget, unit=None):
        r = QHBoxLayout()
        lab = QLabel(label)
        lab.setMinimumWidth(62)
        r.addWidget(lab)
        r.addWidget(widget, 1)
        if unit:
            r.addWidget(QLabel(unit))
        return r

    def _field(self, lay, key, label):
        """A box of picked faces; label: its title, translated."""
        r, g, b = (int(255 * c) for c in BOX_COLORS[key])
        title = f"<span style='color:rgb({r},{g},{b})'>■</span>&nbsp;{label}"
        f = SelectionField(key, title, {"face"}, multi=True)
        f.title.setTextFormat(Qt.RichText)
        f.activated.connect(self.activate)
        f.changed.connect(self._changed)
        self.fields[key] = f
        lay.addWidget(f)

    def _cooling_chosen(self, *_):
        self.h.setText(f"{COOLING[self.cooling.currentData()]:g}")
        self._changed()

    # ---- stress or heat
    def set_kind(self, kind):
        if kind == self.kind and self.kind_btns[kind].isChecked():
            return
        self.kind = kind
        self._clear_result()
        self._show_kind()
        self._store_setup()
        self._refresh()

    def _show_kind(self):
        self.kind_btns[self.kind].setChecked(True)
        self.stress_box.setVisible(self.kind == "stress")
        self.heat_box.setVisible(self.kind == "heat")
        self.activate(self.fields[KIND_FIELDS[self.kind][0]])

    def _kind_fields(self):
        return [self.fields[k] for k in KIND_FIELDS[self.kind]]

    # ---- the setup, kept in the document
    def _load_setup(self):
        s = self.doc.simulation or {}
        boxes = (self.material, self.direction, self.mesh, self.force, self.pressure, self.power, self.temp,
                 self.cooling, self.h, self.finish, self.ambient)
        for w in boxes:
            w.blockSignals(True)
        self.kind = "heat" if s.get("kind") == "heat" else "stress"
        # (each list's entries are found by their keys, the item data: what's shown is in the interface's language)
        if not _choose(self.material, s.get("material")):
            self.material.setCurrentIndex(0)                 # the part's own
        _choose(self.mesh, s.get("mesh"))
        fo = s.get("force") or {}
        _choose(self.direction, fo.get("direction"))
        self.force.setText(str(fo.get("value", "")) if fo.get("value") not in (None, "") else "")
        pr = s.get("pressure") or {}
        self.pressure.setText(str(pr.get("value", "")) if pr.get("value") not in (None, "") else "")
        he = s.get("heat") or {}
        self.power.setText(str(he.get("power", "")))
        self.temp.setText(str(he.get("temp", "")))
        _choose(self.cooling, he.get("cooling"))
        if he.get("h") not in (None, ""):
            self.h.setText(str(he["h"]))
        _choose(self.finish, he.get("finish"))
        if he.get("ambient") not in (None, ""):
            self.ambient.setText(str(he["ambient"]))
        for w in boxes:
            w.blockSignals(False)
        self.fields["fixed"].items = [("face", r) for r in s.get("fixed", [])]
        self.fields["force"].items = [("face", r) for r in fo.get("faces", [])]
        self.fields["pressure"].items = [("face", r) for r in pr.get("faces", [])]
        for key, k2 in (("heat", "heat_faces"), ("temp", "temp_faces"), ("insulated", "insulated")):
            self.fields[key].items = [("face", r) for r in he.get(k2, [])]

    def _store_setup(self):
        refs = {k: [r for _k, r in f.items] for k, f in self.fields.items()}
        new = {"kind": self.kind, "material": self.material.currentData(), "mesh": self.mesh.currentData(),
               "fixed": refs["fixed"],
               "force": {"faces": refs["force"], "value": self.force.text().strip(),
                         "direction": self.direction.currentData()},
               "pressure": {"faces": refs["pressure"], "value": self.pressure.text().strip()},
               "heat": {"heat_faces": refs["heat"], "power": self.power.text().strip(),
                        "temp_faces": refs["temp"], "temp": self.temp.text().strip(), "insulated": refs["insulated"],
                        "cooling": self.cooling.currentData(), "h": self.h.text().strip(),
                        "finish": self.finish.currentData(), "ambient": self.ambient.text().strip()}}
        if new != self.doc.simulation:
            self.doc.simulation = new
            self.doc.dirty = True
            m = self.main
            m.doc_label.setText(self.doc.name + "  •")           # unsaved, as for any other change
            m._refresh_tab_title(self.doc)

    def _changed(self, *_):
        self._store_setup()
        self._clear_result()
        self._refresh()

    # ---- picking faces
    def activate(self, field):
        if self.active_field is not None:
            self.active_field.set_active(False)
        self.active_field = field
        field.set_active(True)
        self.main.viewport.select_filter = {"face"}
        if self.result is not None:                  # back to the setup to pick
            self._clear_result()
        self._refresh()

    def handle_pick(self, pick):
        if pick.kind == "overlay":                   # a click on a highlighted face: take it out of its box
            key, i = pick.key
            fld = self.fields.get(key)
            if fld is not None and i < len(fld.items):
                fld.remove_at(i)
            return
        fld = self.active_field
        if fld is None:
            return
        item = pick_to_item(self.main.viewport, pick, {"face"})
        if item is not None and item[0] == "face":
            fld.toggle(item)

    def clear_active(self):
        pass

    # ---- showing the setup
    def _refresh(self):
        state = self.doc.state
        overlays = []
        for fld in self._kind_fields():
            gone = set()
            for i, item in enumerate(fld.items):
                g = item_geometry(state, item)
                if g is None:
                    gone.add(i)
                elif self.result is None:
                    overlays.append(((fld.key, i), g))
            fld.refresh(self.doc, gone)
        vp = self.main.viewport
        vp.overlays = overlays
        self.material_note.setText(self._material(self._part_id())[1])
        self.material_note.setVisible(bool(self.material_note.text()))
        problem = self._problem()
        self.run_btn.setEnabled(problem is None and not self.runner.running)
        if not self.runner.running and self.result is None:
            self.status.setText(problem or tr("Ready to run"))
        self.adjustSize()
        vp.update()

    def _problem(self):
        """Why it can't run yet, or None."""
        num = self._number
        if self.kind == "stress":
            if not self.fields["fixed"].items:
                return tr("Pick the faces held fixed (where the part is bolted, glued or clamped)")
            force, pres = num(self.force.text()), num(self.pressure.text())
            if self.fields["force"].items and force is None:
                return tr("The force isn't a number")
            if self.fields["pressure"].items and pres is None:
                return tr("The pressure isn't a number")
            if not ((self.fields["force"].items and force) or (self.fields["pressure"].items and pres)):
                return tr("Pick faces for a force (and type how many newtons) or for a pressure")
        else:
            power, temp = num(self.power.text()), num(self.temp.text())
            if self.fields["heat"].items and power is None:
                return tr("The power isn't a number")
            if self.fields["temp"].items and (temp is None or not self.temp.text().strip()):
                return tr("Type the temperature the faces are held at")
            if not ((self.fields["heat"].items and power) or self.fields["temp"].items):
                return tr("Pick the faces the heat goes into (and type how many watts), or faces held at a "
                          "temperature")
            if num(self.h.text()) is None:
                return tr("The cooling coefficient isn't a number")
            if num(self.ambient.text()) is None:
                return tr("The air temperature isn't a number")
        parts = set()
        for fld in self._kind_fields():
            for _k, ref in fld.items:
                try:
                    parts.add(F.resolve(self.doc.state, ref, "face")[0])
                except K.KernelError:
                    return tr("A picked face can't be found on the model any more (red): take it out and pick "
                              "again")
        if len(parts) > 1:
            return tr("Simulation works on one part at a time: pick faces of the same part")
        return None

    @staticmethod
    def _number(text):
        text = (text or "").strip()
        if not text:
            return 0.0
        try:
            v = parse_number(text)
        except Exception:
            v = None
        return float(v) if v is not None else None

    # ---- the material
    def _part_id(self):
        """The part simulated: the one the faces picked are on, or the only part there is; None if unknown."""
        state = self.doc.state
        for fld in self._kind_fields():
            for _k, ref in fld.items:
                try:
                    return F.resolve(state, ref, "face")[0]
                except Exception:
                    continue
        return next(iter(state.parts)) if len(state.parts) == 1 else None

    def _material(self, part_id):
        """(the material's name as the simulation takes it, a note on where it comes from or ""). "Part's material"
        is the part's own from the material library (right-click ▸ Material…), or Steel S235 without one."""
        name = self.material.currentData()
        if name != PART_MATERIAL:
            return name, ""
        if part_id is None:
            return DEFAULT_MATERIAL, tr("The picked part's own material ({default} if it has none)").format(
                default=DEFAULT_MATERIAL)
        chosen = self.doc.part_material(part_id).get("material") if hasattr(self.doc, "part_material") else None
        if not chosen:
            return DEFAULT_MATERIAL, tr("The part has no material (right-click it ▸ Material…): {default} is "
                                        "used").format(default=DEFAULT_MATERIAL)
        mat = MATS.get(chosen)
        if mat is None:
            return DEFAULT_MATERIAL, tr("The part's material {material} isn't in your material library: {default} "
                                        "is used").format(material=chosen, default=DEFAULT_MATERIAL)
        return mat["name"], tr("{material}, the part's material").format(material=MATS.shown_name(mat))

    # ---- running
    def _setup(self):
        """(part shape, SIM.Setup or SIM.HeatSetup, part id); raises KernelError with a message for the user."""
        state = self.doc.state
        picks = {}
        part_id = None
        for fld in self._kind_fields():
            faces = []
            for _k, ref in fld.items:
                pid, face = F.resolve(state, ref, "face")
                if part_id is None:
                    part_id = pid
                elif pid != part_id:
                    raise K.KernelError(tr("Simulation works on one part at a time: pick faces of the same part"))
                faces.append(face)
            picks[fld.key] = faces
        part = state.parts.get(part_id)
        if part is None:
            raise K.KernelError(tr("Pick faces of a part"))
        all_faces = K.faces(part.shape)

        def index(face):
            for i, f in enumerate(all_faces):
                if f.IsSame(face):
                    return i
            raise K.KernelError(tr("A picked face isn't on the part any more — pick it again"))
        material = self._material(part_id)[0]
        try:
            SIM.material(material, self.kind)
        except SIM.SimulationError as e:
            raise K.KernelError(SIM.shown(str(e))) from None
        lo, hi = K.bbox(part.shape)
        size = float(np.linalg.norm(np.asarray(hi) - np.asarray(lo))) / MESH[self.mesh.currentData()]
        num = self._number
        if self.kind == "heat":
            setup = SIM.HeatSetup(material=material,
                                  heat_faces=[index(f) for f in picks["heat"]], power=num(self.power.text()) or 0.0,
                                  fixed_faces=[index(f) for f in picks["temp"]],
                                  fixed_temp=num(self.temp.text()) or 0.0,
                                  insulated=[index(f) for f in picks["insulated"]], h=num(self.h.text()) or 0.0,
                                  emissivity=FINISHES[self.finish.currentData()],
                                  ambient=num(self.ambient.text()) or 0.0, mesh_size=size)
            return part.shape, setup, part_id
        loads = []
        force = num(self.force.text()) or 0.0
        if picks["force"] and force:
            d = DIRECTIONS[self.direction.currentData()]
            faces = [index(f) for f in picks["force"]]
            if d is None:
                loads.append(SIM.Load(faces=faces, normal_force=force))
            else:
                loads.append(SIM.Load(faces=faces, force=tuple(force * np.asarray(d, float))))
        pres = num(self.pressure.text()) or 0.0
        if picks["pressure"] and pres:
            loads.append(SIM.Load(faces=[index(f) for f in picks["pressure"]], pressure=pres))
        setup = SIM.Setup(material=material, supports=[index(f) for f in picks["fixed"]],
                          loads=loads, mesh_size=size)
        return part.shape, setup, part_id

    def run(self):
        if self.runner.running:
            self.runner.cancel()
            self._set_running(False)
            self.status.setText(tr("Cancelled"))
            return
        try:
            shape, setup, pid = self._setup()
        except K.KernelError as e:
            self.status.setText(f"⚠ {e}")
            return
        self._clear_result()
        self._pending_part = pid
        self._set_running(True)
        self.status.setText(tr("Starting…"))
        self.runner.start(shape, setup)

    def _set_running(self, on):
        self.run_btn.setText(tr("Cancel") if on else tr("Run"))
        self.run_btn.setEnabled(True)
        for w in (self.material, self.mesh, self.stress_box, self.heat_box, *self.kind_btns.values()):
            w.setEnabled(not on)

    def _progress(self, text):
        self.status.setText(SIM.shown(text) + "…")              # (the worker says it in English)

    def _finished(self, res, err):
        self._set_running(False)
        if res is None:
            self._refresh()
            self.status.setText(f"⚠ {err}")              # (after the refresh, which would say "Ready to run")
            return
        self.result = res
        self.result_part = self._pending_part
        self.status.setText(tr("{nodes} nodes, {elements} elements").format(nodes=f"{len(res.nodes):,}",
                                                                              elements=f"{len(res.tets):,}"))
        self._show_result()

    # ---- showing the result
    def _clear_result(self):
        if self.result is None:
            return
        self.result = None
        self.result_part = None
        self.results.hide()
        vp = self.main.viewport
        vp.sim_view = None
        vp.set_hover_none()
        self.main._show_state(self.doc.state)

    def hidden_parts(self):
        """Parts the results stand in for (not drawn while they're shown)."""
        return {self.result_part} if self.result is not None and self.result_part else set()

    def _show_result(self, *_):
        res = self.result
        if res is None:
            return
        muted = theme.TEXT_MUTED
        heat = isinstance(res, SIM.HeatResult)
        self.show_row.setVisible(not heat)
        self.exaggerate.setVisible(not heat)
        # (each line one sentence to translate; the values, in bold, and the markup put in after)
        def bold(text, color=None):
            return f"<b style='color:{color}'>{text}</b>" if color else f"<b>{text}</b>"

        def aside(text, color=muted):
            return f" <span style='color:{color}'>{text}</span>"
        if heat:
            values, scale, unit = res.temperature, 0.0, "°C"
            hot = res.max_temperature
            self.res_lines[0].setText(tr("Hottest {value}").format(value=bold(f"{hot:.1f} °C")) + aside(
                tr("(air {temperature} °C)").format(temperature=f"{res.ambient:g}")))
            self.res_lines[1].setText(
                tr("Heated faces {value} on average").format(value=bold(f"{res.heat_face_temp:.1f} °C"))
                if res.power > 0 else tr("Coolest {value}").format(value=bold(f"{res.min_temperature:.1f} °C")))
            r = res.thermal_resistance
            self.res_lines[2].setText(
                tr("Thermal resistance {value}").format(value=bold(f"{r:.2f} °C/W")) + aside(tr("(to the air)"))
                if r is not None else tr("Heat given off {value}").format(value=bold(f"{res.cooled:.3g} W")))
        else:
            stress = self.show_what.currentIndex() == 0
            values = res.von_mises if stress else np.linalg.norm(res.displacement, axis=1)
            unit = "MPa" if stress else "mm"
            scale = auto_scale(res) if self.exaggerate.isChecked() else 1.0
            self.exaggerate.setText(tr("Exaggerate the deformation (×{scale})").format(scale=f"{scale:.3g}")
                                    if scale > 1 else tr("Exaggerate the deformation"))
            sf = res.safety_factor
            col = theme.ERROR if sf < 1 else "#e8891c" if sf < 1.5 else theme.OK_GREEN
            strength = f"{res.material.yield_strength:g}"
            self.res_lines[0].setText(tr("Max stress {value}").format(value=bold(f"{_nice(res.max_von_mises)} MPa"))
                                      + aside(tr("(yield {strength})").format(strength=strength)
                                              if res.material.strength == "yield" else
                                              tr("(tensile {strength})").format(strength=strength)))
            self.res_lines[1].setText(tr("Max deflection {value}").format(
                value=bold(f"{_nice(res.max_displacement)} mm")))
            verdict = tr("yields — too weak") if sf < 1 else tr(N_("low", "a safety factor")) if sf < 1.5 else \
                tr(N_("OK", "a safety factor"))
            self.res_lines[2].setText(tr("Safety factor {value}").format(value=bold(f"{sf:.2f}", col))
                                      + aside(verdict, col))
        self.results.show()
        vp = self.main.viewport
        vp.overlays = []
        vp.set_hover_none()                          # a face hovered before the run belongs to the part now hidden
        vp.sim_view = result_view(res, values, scale)
        self.key.set_range(float(values.min()), float(values.max()), unit)
        self.main._show_state(self.doc.state)
        self.adjustSize()
        vp.update()

    # ---- the model changed (an edit, undo) while the panel is open
    def model_changed(self):
        self.doc = self.main.doc
        self._clear_result()
        self._refresh()

    def shutdown(self):
        self.runner.cancel()
        vp = self.main.viewport
        vp.sim_view = None
        vp.overlays = []
        vp.overlay_colors = {}


class ColorKey(QWidget):
    """The colour scale for the results, in the panel (drawn over the 3D view it covered the part)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.lo, self.hi, self.unit = 0.0, 1.0, ""
        self.setMinimumHeight(40)

    def set_range(self, lo, hi, unit):
        self.lo, self.hi, self.unit = lo, hi, unit
        self.update()

    def paintEvent(self, e):
        from PySide6.QtGui import QPainter
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        w = self.width()
        bar = QRectF(1, 2, w - 2, 14)
        g = QLinearGradient(bar.left(), 0, bar.right(), 0)
        for k, c in enumerate(_STOPS):
            g.setColorAt(k / (len(_STOPS) - 1), QColor.fromRgbF(*map(float, c)))
        p.setPen(QPen(QColor(theme.TEXT_MUTED), 0.8))
        p.setBrush(g)
        p.drawRoundedRect(bar, 3, 3)
        f = QFont()
        f.setPixelSize(11)
        p.setFont(f)
        p.setPen(QColor(theme.TEXT))
        for k, align in ((0, Qt.AlignLeft), (2, Qt.AlignHCenter), (4, Qt.AlignRight)):
            v = self.lo + (self.hi - self.lo) * k / 4
            if abs(v) < 1e-3 * max(abs(self.hi), abs(self.lo), 1e-30):
                v = 0.0                                  # (9.36e-04 next to 4.82 is 0)
            p.drawText(QRectF(0, 18, w, 18), align | Qt.AlignVCenter, f"{_nice(v)} {self.unit}")
        p.end()
