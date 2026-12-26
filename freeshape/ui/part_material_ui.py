"""Material… (a part's right-click menu): what one part, or several, are made of and the coating on them, from the
material library. The material and coating are kept with the parts in the Part Studio (one undo step); Mass
properties, and what follows the material, take their numbers from them."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QPushButton,
                               QVBoxLayout)

from .. import kernel as K
from .. import materials as M
from ..i18n import tr
from . import theme


def _num(v, digits=3):
    return f"{v:.{digits}g}"


def summary(mat) -> str:
    """The material's main numbers, on a line: "7.85 g/cm³ · E 210000 MPa · yield ≥ 235 MPa"."""
    if mat is None:
        return ""
    out = []
    rho = M.density(mat)
    if rho:
        out.append(f"{_num(rho)} g/cm³")
    e = M.value(mat, "E")
    if e:
        out.append(tr("E {value} MPa").format(value=_num(e, 4)))
    p = mat["properties"].get("yield")
    y = M.value(mat, "yield")
    if y:
        out.append(tr("yield {value} MPa").format(value=("≥ " if p and p["kind"] == "min" else "") + _num(y, 4)))
    return " · ".join(out)


def mass_text(volume, area, mat, coat=None, designation=None) -> str:
    """"1.23 kg" (and the coating's share), or "" without a material or its density."""
    total, coating = M.part_mass(volume, area, mat, coat, designation)
    if total is None:
        return ""

    def g(x):
        return f"{_num(x / 1000, 4)} kg" if x >= 1000 else f"{_num(x, 4)} g"
    if coat is not None and coating:
        return tr("{mass} (the coating {coating})").format(mass=g(total), coating=g(coating))
    if coat is not None:
        return tr("{mass} (the coating's mass isn't known)").format(mass=g(total))
    return g(total)


class PartMaterialDialog(QDialog):
    """Choose the material and coating of `pids` in `doc`; OK gives them to the parts."""

    def __init__(self, parent, doc, pids, open_library=None):
        super().__init__(parent)
        self.doc, self.pids = doc, list(pids)
        self.setWindowTitle(tr("Material"))
        self.setMinimumWidth(460)
        parts = [doc.state.parts[p] for p in self.pids if p in doc.state.parts]
        now = [doc.part_material(p) for p in self.pids]
        same = (lambda k: now[0][k] if now and all(n[k] == now[0][k] for n in now) else None)
        lay = QVBoxLayout(self)
        head = QLabel(parts[0].name if len(parts) == 1 else tr("{n} parts").format(n=len(parts)))
        f = QFont(head.font())
        f.setBold(True)
        head.setFont(f)
        lay.addWidget(head)
        form = QFormLayout()
        self.c_material = QComboBox()
        self.c_material.setMaxVisibleItems(24)
        self.c_coating = QComboBox()
        self.c_class = QComboBox()
        self.c_class.setToolTip(tr("The coating's class in its standard: how thick it is, so its mass"))
        form.addRow(tr("Material"), self.c_material)
        self.l_about = QLabel("")
        self.l_about.setStyleSheet(f"color:{theme.TEXT_MUTED};")
        form.addRow("", self.l_about)
        form.addRow(tr("Coating"), self.c_coating)
        self.l_class = QLabel(tr("Class"))
        form.addRow(self.l_class, self.c_class)
        self.l_mass = QLabel("")
        self.l_mass_head = QLabel(tr("Mass"))
        form.addRow(self.l_mass_head, self.l_mass)
        lay.addLayout(form)
        self.x_color = QCheckBox(tr("Colour the parts as the material (or the coating)"))
        lay.addWidget(self.x_color)
        self.l_missing = QLabel("")
        self.l_missing.setWordWrap(True)
        self.l_missing.setStyleSheet(f"color:{theme.ERROR};")
        lay.addWidget(self.l_missing)
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        if open_library is not None:
            lib = QPushButton(tr("Material library…"))
            lib.clicked.connect(lambda: (open_library(), self._fill()))
            buttons.addButton(lib, QDialogButtonBox.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self._measures = None
        if len(parts) == 1:
            try:
                mp = K.mass_props(parts[0].shape)
                self._measures = (mp["volume"], mp["area"])
            except Exception:                              # (a part that can't be measured shows no mass)
                self._measures = None
        self.l_mass.setVisible(self._measures is not None)
        self.l_mass_head.setVisible(self._measures is not None)
        self._want = {"material": same("material"), "coating": same("coating"), "coating_class": same("coating_class")}
        missing = [x for x in {n["material"] for n in now} if x and M.get(x) is None] + \
                  [x for x in {n["coating"] for n in now} if x and M.get_coating(x) is None]
        if missing:
            self.l_missing.setText(tr("Not in your material library: {ids}. Choosing again replaces it.").format(
                ids=", ".join(sorted(missing))))
        self.c_material.currentIndexChanged.connect(lambda _i: self._material_changed())
        self.c_coating.currentIndexChanged.connect(lambda _i: self._coating_changed())
        self.c_class.currentIndexChanged.connect(lambda _i: self._show())
        self._fill()

    # ---- the lists
    def _fill(self):
        """Fill the material list from the library (again, after it was opened), keeping what is chosen."""
        want = self.material() if self.c_material.count() else self._want["material"]
        box = self.c_material
        box.blockSignals(True)
        box.clear()
        box.addItem(tr("None"), None)
        group = None
        for mid, mat in M.materials().items():
            if mat["group"] != group:
                group = mat["group"]
                box.addItem(tr(M.GROUPS.get(group, group)), "")
                head = box.model().item(box.count() - 1)
                head.setFlags(Qt.NoItemFlags)
                f = QFont(head.font())
                f.setBold(True)
                head.setFont(f)
            box.addItem("    " + M.shown_name(mat), mid)
        if want and M.get(want) is None:
            box.addItem(tr("{id} (not in your library)").format(id=want), want)
        box.setCurrentIndex(max(0, box.findData(want)) if want else 0)
        box.blockSignals(False)
        self._material_changed(keep=True)

    def _material_changed(self, keep=False):
        """The coatings for the material chosen (all of them without one)."""
        want = (self._want["coating"] if keep and not self.c_coating.count() else self.coating())
        mat = M.get(self.material()) if self.material() else None
        coats = M.coatings_for(mat) if mat else M.coatings()
        box = self.c_coating
        box.blockSignals(True)
        box.clear()
        box.addItem(tr("None"), None)
        for cid, c in coats.items():
            box.addItem(M.shown_name(c), cid)
        if want and box.findData(want) < 0:
            c = M.get_coating(want)
            box.addItem(tr("{name} (not meant for this material)").format(name=M.shown_name(c)) if c else
                        tr("{id} (not in your library)").format(id=want), want)
        box.setCurrentIndex(max(0, box.findData(want)) if want else 0)
        box.blockSignals(False)
        self._coating_changed(keep=keep)

    def _coating_changed(self, keep=False):
        """The classes of the coating chosen."""
        want = self._want["coating_class"] if keep and not self.c_class.count() else self.coating_class()
        coat = M.get_coating(self.coating()) if self.coating() else None
        classes = [c["designation"] for c in coat["classes"]] if coat else []
        box = self.c_class
        box.blockSignals(True)
        box.clear()
        box.addItem(tr("Not given"), None)
        for d in classes:
            box.addItem(d, d)
        box.setCurrentIndex(max(0, box.findData(want)) if want in classes else 0)
        box.blockSignals(False)
        self.c_class.setVisible(bool(classes))
        self.l_class.setVisible(bool(classes))
        self._show()

    def _show(self):
        mat = M.get(self.material()) if self.material() else None
        coat = M.get_coating(self.coating()) if self.coating() else None
        self.l_about.setText(summary(mat))
        self.l_about.setVisible(mat is not None)
        if self._measures is not None:
            text = mass_text(*self._measures, mat, coat, self.coating_class())
            self.l_mass.setText(text or tr("Choose a material"))
        self.x_color.setEnabled(self.color() is not None)

    # ---- what is chosen
    def material(self):
        return self.c_material.currentData() or None

    def coating(self):
        return self.c_coating.currentData() or None

    def coating_class(self):
        return (self.c_class.currentData() or None) if self.c_class.count() > 1 else None

    def color(self):
        """The colour the parts would take: the coating's if it has one, else the material's; None if neither."""
        coat = M.get_coating(self.coating()) if self.coating() else None
        if coat is not None and coat.get("color"):
            return tuple(coat["color"])
        mat = M.get(self.material()) if self.material() else None
        return tuple(mat["color"]) if mat is not None and mat.get("color") else None

    def apply(self):
        """Give the parts what is chosen (one undo step)."""
        self.doc.set_part_materials(self.pids, self.material(), self.coating(), self.coating_class(),
                                    color=self.color() if self.x_color.isChecked() else None)

    def accept(self):
        self.apply()
        super().accept()
