"""The Standard parts library window (the Insert panel's Library…, or the assembly toolbar): the families of
screws, nuts, washers, pins … the Insert panel offers and their size tables, to look through and to change.

A family is one kind of part (its shape: how it is drawn) with a table of sizes, a column for each number the shape
is drawn from, and for parts with a length the lengths offered. A new family starts as a copy of one here
(Duplicate); every family can be edited. A built-in one that you change, and any family you add, goes to your own
library file (stdparts.user_path()) when you Save; a built-in family left as it is stays out of the file, so it
follows FreeShape. Families and size tables come in from, and go out to, library files (JSON) and spreadsheets
(CSV). Parts already in an assembly keep the size they were inserted with."""
from __future__ import annotations

import math
import os
import re

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QColorDialog, QComboBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QMenu, QMessageBox, QPushButton, QVBoxLayout, QWidget)

from .. import kernel as K
from .. import stdparts as SP
from ..i18n import N_, tr
from . import theme
from .profile_library_ui import SizeTable

LENGTH_HELP = N_("The lengths offered for a part of this family (mm). A size's own range — the Shortest and Longest "
               "columns — narrows them; a size without one gets those from 1.5 to 12 times its d.")


def _text(v):
    return str(int(v)) if float(v).is_integer() else repr(float(v))


KINDS = {"socket_head_screw": N_("Socket head screw"), "countersunk_screw": N_("Countersunk screw"),
         "button_head_screw": N_("Button head screw"), "pan_head_cross": N_("Pan head screw, cross recess"),
         "countersunk_cross": N_("Countersunk screw, cross recess"),
         "cheese_head_torx": N_("Cheese head screw, hexalobular socket"), "set_screw_flat": N_("Set screw, flat point"),
         "set_screw_cone": N_("Set screw, cone point"), "set_screw_cup": N_("Set screw, cup point"),
         "hex_head_screw": N_("Hex head screw"), "hex_head_bolt": N_("Hex head bolt"),
         "hex_nut": N_("Hex nut"), "nyloc_nut": N_("Nylon insert lock nut"),
         "flange_nut": N_("Hex flange nut"), "cap_nut": N_("Cap nut"), "square_nut": N_("Square nut"),
         "washer": N_("Washer"), "spring_washer": N_("Spring lock washer"),
         "circlip_external": N_("Retaining ring for shafts"), "circlip_internal": N_("Retaining ring for bores"),
         "parallel_key": N_("Parallel key"), "split_pin": N_("Split pin"), "pin": N_("Pin"),
         "spring_pin": N_("Slotted spring pin"), "bearing": N_("Ball bearing"), "insert": N_("Threaded insert")}


def kind_label(shape) -> str:
    """How a shape is named in the window: "socket_head_screw" → "Socket head screw"."""
    return tr(KINDS[shape]) if shape in KINDS else shape.replace("_", " ").capitalize()


def default_template(lengths) -> str:
    """How a part is named when its family doesn't say (a name made from it, so never translated)."""
    return "{standard} {size} × {length}" if lengths else "{standard} {size}"


def working(fam):
    """A family as the window edits it: its texts as typed, its size table as rows of cells ([name, a cell for each
    of its `dims`, and for parts with a length the shortest and longest of its range, empty if it has none]) and its
    lengths as a line of text (None for parts without a length). The family's label_translations are kept as they
    are while its name is (`label_was`), and dropped if it changes."""
    lengths = fam["lengths"] is not None
    rows = []
    for name, v in fam["sizes"].items():
        rng = fam["length_ranges"].get(name)
        rows.append([name] + [_text(v[c]) for c in fam["dims"]]
                    + (([_text(x) for x in rng] if rng else ["", ""]) if lengths else []))
    return dict(id=fam["id"], label=fam["label"], standard=fam["standard"], shape=fam["shape"],
                template="" if fam["name"] == default_template(lengths) else fam["name"], color=tuple(fam["color"]),
                default=fam["default"], builtin=fam["id"] in SP.builtin(), dims=list(fam["dims"]),
                label_was=fam["label"], label_translations=dict(fam.get("label_translations") or {}),
                lengths=", ".join(_text(L) for L in fam["lengths"]) if lengths else None, rows=rows)


def _number(size, col, cell):
    if not cell:
        raise SP.LibraryError(tr("{size}: {name} is missing").format(size=size, name=col))
    try:
        v = float(cell.replace(",", "."))
        if not math.isfinite(v):
            raise ValueError
    except ValueError:
        raise SP.LibraryError(tr("{size}: {name} must be a number, not {cell}").format(size=size, name=col,
                                                                                   cell=repr(cell))) from None
    return int(v) if v.is_integer() else v


def read_lengths(text):
    """The lengths typed in the Lengths box (separated by commas, semicolons or spaces)."""
    out = []
    for cell in filter(None, re.split(r"[,;\s]+", text.strip())):
        try:
            v = float(cell)
            if not (math.isfinite(v) and v > 0):
                raise ValueError
        except ValueError:
            raise SP.LibraryError(tr("Lengths: {cell} isn't a length in mm").format(cell=repr(cell))) from None
        out.append(int(v) if v.is_integer() else v)
    if not out:
        raise SP.LibraryError(tr("Lengths: give the lengths offered, in mm"))
    return out


def raw_family(w):
    """A working copy in its form in a library file. LibraryError (saying what is wrong) if a cell isn't a number."""
    n, lengths = len(w["dims"]), w["lengths"] is not None
    raw = dict(id=w["id"].strip(), label=w["label"].strip(), standard=w["standard"].strip(), shape=w["shape"],
               color=[round(c, 4) for c in w["color"]], default=w["default"], dims=list(w["dims"]))
    if w["template"].strip():
        raw["name"] = w["template"].strip()
    if w.get("label_translations") and w["label"].strip() == w.get("label_was"):
        raw["label_translations"] = w["label_translations"]
    sizes, ranges = [], {}
    for row in w["rows"]:
        row = list(row) + [""] * (n + 3 - len(row))
        name = row[0].strip()
        if not name:
            raise SP.LibraryError(tr("A size needs a name"))
        sizes.append([name] + [_number(name, c, cell.strip()) for c, cell in zip(w["dims"], row[1:n + 1])])
        lo, hi = (cell.strip() for cell in row[n + 1:n + 3])
        if lengths and (lo or hi):
            if not (lo and hi):
                raise SP.LibraryError(tr("{size}: give both the shortest and the longest length, or "
                                         "neither").format(size=name))
            ranges[name] = [_number(name, "shortest", lo), _number(name, "longest", hi)]
    if lengths:
        raw["lengths"] = read_lengths(w["lengths"])
        if ranges:
            raw["length_ranges"] = ranges
    raw["sizes"] = sizes
    return raw


def family(w):
    """The family a working copy stands for. LibraryError (saying what is wrong) if it can't be one yet."""
    try:
        return SP.read_family(raw_family(w))
    except SP.LibraryError as e:
        text, fid = str(e), w["id"].strip()
        if fid and (text.startswith(fid + " ") or text.startswith(fid + ":")):
            text = text[len(fid):].lstrip(" :")          # (read_family's messages start with the id)
        raise SP.LibraryError(f"{w['label'].strip() or fid}: {text}") from None


def preview_length(fam, size):
    """The length a part of the size is shown with: the one the Insert panel offers first."""
    lens = SP.offered_lengths(fam, size)
    return lens[min(len(lens) - 1, 3)] if lens else None


def unbuilt(fam) -> str:
    """Why a size of the family can't be made into a part ("" if every one can), at the shortest length offered
    (where a part runs out of room first)."""
    for size in fam["sizes"]:
        lens = SP.offered_lengths(fam, size)
        try:
            SP.build(SP.family_spec(fam, size, lens[0] if lens else None))
        except Exception as e:                          # (the drawing's own words: "too short for its socket")
            return f"{fam['label']}: {size}: {e}"
    return ""


class PartPicture(QWidget):
    """The part of the size being looked at, drawn from above at an angle; or why it can't be made. (The Insert
    panel shows the part about to be inserted with one too.)"""
    MARGIN = 12
    # looking from the front right, above: the screen's x and y, and the way to the eye
    EX = np.array([1.0, 1.0, 0.0]) / math.sqrt(2)
    EY = np.array([-1.0, 1.0, 2.0]) / math.sqrt(6)
    EYE = np.array([1.0, -1.0, 1.0]) / math.sqrt(3)
    LIGHT = np.array([0.4, -0.7, 1.0]) / np.linalg.norm([0.4, -0.7, 1.0])

    def __init__(self, width=170, height=170):
        super().__init__()
        self.tris, self.message = [], ""                # [(screen points (3, 2), shade 0..1)], far ones first
        self.color = QColor(theme.ACCENT)
        self.setFixedSize(width, height)

    def show_part(self, spec):
        """spec: the part as stdparts.family_spec() gives it, or None when the row isn't a size yet."""
        self.tris, self.message = [], ""
        if spec is not None:
            try:
                mesh = K.tessellate(SP.build(spec))
                self.color = QColor.fromRgbF(*spec["color"])
                self._project(mesh)
            except Exception as e:
                self.message = str(e)
        self.setToolTip(self.message)
        self.update()

    def _project(self, mesh):
        v = np.asarray(mesh.verts, float)
        t = np.asarray(mesh.tris, np.int64).reshape(-1, 3)
        if not len(t):
            return
        n = np.asarray(mesh.normals, float)[t].mean(axis=1)
        n /= np.maximum(np.linalg.norm(n, axis=1), 1e-12)[:, None]
        front = n @ self.EYE > -1e-6                    # (the back of a closed solid is hidden by its front)
        t, n = t[front], n[front]
        p = v[t]                                        # (m, 3, 3)
        depth = (p @ self.EYE).mean(axis=1)
        screen = np.stack([p @ self.EX, p @ self.EY], axis=-1)
        shade = 0.35 + 0.65 * np.clip(n @ self.LIGHT, 0, 1)
        order = np.argsort(depth)
        self.tris = [(screen[i], shade[i]) for i in order]

    def paintEvent(self, _e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(theme.BORDER), 1))
        p.setBrush(QColor(theme.PANEL_ALT))
        p.drawRoundedRect(QRectF(0.5, 0.5, self.width() - 1, self.height() - 1), 4, 4)
        if not self.tris:
            p.setPen(QColor(theme.ERROR if self.message else theme.TEXT_MUTED))
            p.drawText(self.rect().adjusted(8, 8, -8, -8), Qt.AlignCenter | Qt.TextWordWrap,
                       self.message or tr("No size to show"))
            return
        pts = np.vstack([s for s, _ in self.tris])
        lo, hi = pts.min(axis=0), pts.max(axis=0)
        span = np.maximum(hi - lo, 1e-9)
        k = min((self.width() - 2 * self.MARGIN) / span[0], (self.height() - 2 * self.MARGIN) / span[1])
        mid, cx, cy = (lo + hi) / 2, self.width() / 2, self.height() / 2
        r, g, b = self.color.redF(), self.color.greenF(), self.color.blueF()
        for s, shade in self.tris:
            c = QColor.fromRgbF(min(1.0, r * shade), min(1.0, g * shade), min(1.0, b * shade))
            p.setPen(QPen(c, 0.6))
            p.setBrush(c)
            p.drawPolygon(QPolygonF([QPointF(cx + (x - mid[0]) * k, cy - (y - mid[1]) * k) for x, y in s]))


class StdPartsLibrary(QDialog):
    """The Standard parts library window. It stays open while you work; nothing is written until Save."""

    def __init__(self, main):
        super().__init__(main, Qt.Tool)
        self.main = main
        self.setWindowTitle(tr("Standard parts library"))
        self.resize(940, 640)
        self._filling = False
        self._said = ""                                    # what the last action has to say (shown until the next)
        self.fams = []                                     # the working copies, in the order of the list
        lay = QVBoxLayout(self)
        body = QHBoxLayout()
        lay.addLayout(body, 1)

        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumWidth(250)
        self.list.currentRowChanged.connect(lambda _r: self._show())
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_copy = QPushButton(tr("Duplicate"))
        self.b_copy.setToolTip(tr("A family of your own that starts as a copy of this one: the same kind of part, with "
                                  "a size table of its own."))
        self.b_copy.clicked.connect(lambda: self.duplicate())
        row.addWidget(self.b_copy)
        self.b_delete = QPushButton(tr("Delete"))
        self.b_delete.clicked.connect(lambda: self.delete())
        row.addWidget(self.b_delete)
        left.addLayout(row)
        body.addLayout(left)

        right = QVBoxLayout()
        top = QHBoxLayout()
        form = QFormLayout()
        self.e_label, self.e_standard, self.e_id = QLineEdit(), QLineEdit(), QLineEdit()
        self.e_template, self.e_lengths = QLineEdit(), QLineEdit()
        self.e_label.setToolTip(tr("The family's name in the Insert panel's Type list"))
        self.e_standard.setToolTip(tr("The standard the sizes are from; it goes in the part's name"))
        self.e_id.setToolTip(tr("What assemblies and scripts know the family by. Parts already inserted keep the "
                                "size they were inserted with."))
        self.e_template.setToolTip(tr("How a part is named: {standard}, {size}, {length}, {label} and the size "
                                      "table's columns can be used.\nEmpty: \"{standard} {size} × {length}\", or "
                                      "\"{standard} {size}\" for parts without a length."))
        self.e_lengths.setToolTip(tr(LENGTH_HELP))
        self.l_shape = QLabel("")
        self.b_color = QPushButton("")
        self.b_color.setToolTip(tr("The colour of the parts of this family"))
        self.b_color.setFixedWidth(60)
        self.b_color.clicked.connect(lambda: self.choose_color())
        self.c_default = QComboBox()
        self.c_default.setToolTip(tr("The size the Insert panel offers first for this family"))
        form.addRow(tr("Name"), self.e_label)
        form.addRow(tr("Standard"), self.e_standard)
        form.addRow(tr("Id"), self.e_id)
        form.addRow(tr("Kind"), self.l_shape)
        form.addRow(tr("Part name"), self.e_template)
        self.l_lengths = QLabel(tr("Lengths"))
        form.addRow(self.l_lengths, self.e_lengths)
        form.addRow(tr("Colour"), self.b_color)
        form.addRow(tr("Default size"), self.c_default)
        for e in (self.e_label, self.e_standard, self.e_id, self.e_template, self.e_lengths):
            e.textEdited.connect(lambda _t: self._edited())
        self.c_default.activated.connect(lambda _i: self._edited(default=True))
        top.addLayout(form, 1)
        self.picture = PartPicture()
        top.addWidget(self.picture)
        right.addLayout(top)
        self.table = SizeTable()
        self.table.setToolTip(tr("A size to a row: its name and the numbers its kind of part is drawn from (mm). "
                                 "Paste rows copied from a spreadsheet with Ctrl+V."))
        self.table.edited.connect(self._edited)
        self.table.currentCellChanged.connect(lambda *_a: self._picture())
        right.addWidget(self.table, 1)
        self.legend = QLabel("")
        self.legend.setWordWrap(True)
        self.legend.setStyleSheet(f"color:{theme.TEXT_MUTED};")
        right.addWidget(self.legend)
        row = QHBoxLayout()
        self.b_add = QPushButton(tr("Add size"))
        self.b_add.clicked.connect(lambda: self.add_size())
        row.addWidget(self.b_add)
        self.b_remove = QPushButton(tr("Remove size"))
        self.b_remove.setToolTip(tr("Take out the rows selected"))
        self.b_remove.clicked.connect(lambda: self.remove_sizes())
        row.addWidget(self.b_remove)
        row.addStretch(1)
        right.addLayout(row)
        body.addLayout(right, 1)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.b_import = QPushButton(tr("Import"))
        menu = QMenu(self.b_import)
        menu.addAction(tr("Families from a library file (JSON)…"), lambda: self.import_library())
        menu.addAction(tr("This family's sizes from a spreadsheet (CSV)…"), lambda: self.import_sizes())
        self.b_import.setMenu(menu)
        row.addWidget(self.b_import)
        self.b_export = QPushButton(tr("Export"))
        menu = QMenu(self.b_export)
        menu.addAction(tr("This family's sizes for a spreadsheet (CSV)…"), lambda: self.export_sizes())
        menu.addAction(tr("This family as a library file (JSON)…"), lambda: self.export_family())
        menu.addAction(tr("Your library as a library file (JSON)…"), lambda: self.export_library())
        self.b_export.setMenu(menu)
        row.addWidget(self.b_export)
        row.addStretch(1)
        self.b_save = QPushButton(tr("Save"))
        self.b_save.setToolTip(tr("Write your library; the Insert panel offers it straight away"))
        self.b_save.clicked.connect(lambda: self.save())
        row.addWidget(self.b_save)
        close = QPushButton(tr("Close"))
        close.clicked.connect(self.close)
        row.addWidget(close)
        lay.addLayout(row)
        self.reload()

    # ---- the working copies
    def reload(self):
        """Start again from the library as it is on disk."""
        self.fams = [working(f) for f in SP.families().values()]
        self._fill_list(0)

    def current(self):
        r = self.list.currentRow()
        return self.fams[r] if 0 <= r < len(self.fams) else None

    def changed(self, w):
        """Whether a built-in family's working copy differs from the built-in one."""
        try:
            return family(w) != SP.builtin().get(w["id"])
        except SP.LibraryError:
            return True

    def own(self, build=False):
        """The families Save would write: the ones you added, and the built-in ones you changed. LibraryError if
        one of the working copies can't be a family yet — with `build`, also if a size of one of them can't be made
        into a part."""
        out = {}
        for w in self.fams:
            fam = family(w)
            if fam["id"] in out or (not w["builtin"] and fam["id"] in SP.builtin()):
                raise SP.LibraryError(f"The family id {fam['id']!r} is used twice")
            out[fam["id"]] = fam
        own = [fam for w, fam in zip(self.fams, out.values()) if not w["builtin"] or fam != SP.builtin()[fam["id"]]]
        why = next(filter(None, (unbuilt(fam) for fam in own)), "") if build else ""
        if why:
            raise SP.LibraryError(why)
        return own

    def error(self):
        try:
            self.own()
        except SP.LibraryError as e:
            return str(e)
        return ""

    def unsaved(self):
        """Whether the working copies differ from your library as it was read."""
        try:
            own = {f["id"]: f for f in self.own()}
        except SP.LibraryError:
            return True
        return own != SP.user()

    def dirty(self):
        """Whether Save would change your library file (a file that can't be used is replaced)."""
        return bool(SP.user_error()) or self.unsaved()

    # ---- showing
    def _title(self, w):
        tag = tr("yours") if not w["builtin"] else tr("changed") if self.changed(w) else ""
        return (w["label"].strip() or w["id"]) + (f"  —  {tag}" if tag else "")

    def _fill_list(self, row=None):
        row = self.list.currentRow() if row is None else row
        self._filling = True
        try:
            self.list.clear()
            self.list.addItems([self._title(w) for w in self.fams])
            self.list.setCurrentRow(max(0, min(row, len(self.fams) - 1)))
        finally:
            self._filling = False
        self._show()

    def _show(self):
        """Put the family chosen in the list into the boxes and the table."""
        w = self.current()
        if self._filling or w is None:
            return
        self._filling = True
        try:
            lengths = w["lengths"] is not None
            self.e_label.setText(w["label"])
            self.e_standard.setText(w["standard"])
            self.e_id.setText(w["id"])
            self.e_id.setReadOnly(w["builtin"])
            self.e_id.setEnabled(not w["builtin"])
            self.e_template.setText(w["template"])
            self.e_template.setPlaceholderText(default_template(lengths))
            self.l_shape.setText(kind_label(w["shape"]))
            self.e_lengths.setText(w["lengths"] or "")
            self.e_lengths.setVisible(lengths)
            self.l_lengths.setVisible(lengths)
            self._show_color(w)
            cols = [tr("Name")] + w["dims"] + ([tr("Shortest"), tr("Longest")] if lengths else [])
            self.table.setColumnCount(len(cols))
            self.table.setHorizontalHeaderLabels(cols)
            if lengths:
                for c in (len(cols) - 2, len(cols) - 1):
                    self.table.horizontalHeaderItem(c).setToolTip(
                        tr("The size's length range: only the lengths from the shortest to the longest are offered. "
                           "Empty: from 1.5 to 12 times d."))
            self.table.fill(w["rows"])
            self.table.setCurrentCell(-1, -1)
            self.legend.setText(tr("The columns are what the part is drawn from, in mm, as the standard names them: "
                                   "{names}.").format(names=", ".join(w["dims"]))
                                + (" " + tr("Shortest and longest: the size's length range (empty: from 1.5 to 12 "
                                            "times d).") if lengths else ""))
        finally:
            self._filling = False
        self._refresh()

    def _show_color(self, w):
        c = QColor.fromRgbF(*w["color"])
        self.b_color.setStyleSheet(f"background:{c.name()}; border:1px solid {theme.BORDER}; border-radius:3px;")

    def _refresh(self):
        """What follows from the working copies: the default size's list, the picture, the buttons and the note."""
        w = self.current()
        if w is None:
            return
        self._filling = True
        try:
            names = [r[0] for r in w["rows"] if r[0]]
            self.c_default.clear()
            self.c_default.addItems(names)
            if w["default"] not in names:
                w["default"] = names[0] if names else ""
            self.c_default.setCurrentIndex(names.index(w["default"]) if names else -1)
            item = self.list.currentItem()
            if item is not None:
                item.setText(self._title(w))
        finally:
            self._filling = False
        self.b_delete.setText(tr("Restore") if w["builtin"] else tr("Delete"))
        self.b_delete.setToolTip(tr("Put the built-in family back as FreeShape has it") if w["builtin"] else
                                 tr("Take this family out of your library"))
        self.b_delete.setEnabled(not w["builtin"] or self.changed(w))
        self._picture()
        error, lost = self.error(), SP.user_error()
        self.b_save.setEnabled(not error and self.dirty())
        if error:
            text = error
        elif lost:
            text = tr("Your library file can't be used ({why}). Saving here starts a new one; the old file is "
                      "kept as {name}.bak.").format(why=lost, name=os.path.basename(SP.user_path()))
        else:
            text = self._said or (tr("Changes not saved yet.") if self.unsaved()
                                  else tr("Your library: {path}").format(path=SP.user_path()))
        self.note.setText(text)
        self.note.setStyleSheet(f"color:{theme.ERROR if error or lost else theme.TEXT_MUTED};")

    def _picture(self):
        """Show the part of the row you are on (the default size if none), at the length offered first."""
        w = self.current()
        if w is None or self._filling:
            return
        r = self.table.currentRow()
        if not 0 <= r < len(w["rows"]):
            r = next((i for i, row in enumerate(w["rows"]) if row[0] == w["default"]), 0)
        spec = None
        if r < len(w["rows"]):
            try:
                fam = SP.read_family(dict(raw_family(dict(w, rows=[w["rows"][r]])), id="preview", default=None))
                size = next(iter(fam["sizes"]))
                spec = SP.family_spec(fam, size, preview_length(fam, size))
            except (SP.LibraryError, K.KernelError):
                pass
        self.picture.show_part(spec)

    # ---- editing
    def _edited(self, default=False):
        """Something was typed (default: the default size was chosen): take the boxes and the table into the
        working copy."""
        w = self.current()
        if self._filling or w is None:
            return
        w["label"], w["standard"], w["template"] = self.e_label.text(), self.e_standard.text(), self.e_template.text()
        if not w["builtin"]:
            w["id"] = self.e_id.text()
        if w["lengths"] is not None:
            w["lengths"] = self.e_lengths.text()
        w["rows"] = self.table.rows()
        if default:
            w["default"] = self.c_default.currentText()
        self._said = ""
        self._refresh()

    def choose_color(self, color=None):
        """Give the family shown another colour (`color`: a QColor, else one is asked for)."""
        w = self.current()
        if w is None:
            return
        if color is None:
            color = QColorDialog.getColor(QColor.fromRgbF(*w["color"]), self, tr("Colour of the parts"))
        if not color.isValid():
            return
        w["color"] = (round(color.redF(), 3), round(color.greenF(), 3), round(color.blueF(), 3))
        self._show_color(w)
        self._said = ""
        self._refresh()

    def _free_id(self, base):
        taken = {w["id"] for w in self.fams} | set(SP.builtin())
        return next(c for c in [base] + [f"{base}_{i}" for i in range(2, 1000)] if c not in taken)

    def _add(self, w):
        self.fams.append(w)
        self._said = ""
        self._fill_list(len(self.fams) - 1)
        return w

    def duplicate(self):
        """A family of your own that starts as a copy of the one shown."""
        w = self.current()
        if w is None:
            return None
        return self._add(dict(w, id=self._free_id(w["id"]), label=w["label"].strip() + " copy", builtin=False,
                              rows=[list(r) for r in w["rows"]]))

    def delete(self):
        """Take your family out; a built-in one goes back to what FreeShape has."""
        w, r = self.current(), self.list.currentRow()
        if w is None:
            return
        if w["builtin"]:
            self.fams[r] = working(SP.builtin()[w["id"]])
        else:
            del self.fams[r]
        self._said = ""
        self._fill_list(r)

    def add_size(self):
        w = self.current()
        if w is None:
            return
        w["rows"] = self.table.rows() + [[""] * self.table.columnCount()]
        self.table.fill(w["rows"])
        self.table.setCurrentCell(len(w["rows"]) - 1, 0)
        self.table.editItem(self.table.item(len(w["rows"]) - 1, 0))
        self._said = ""
        self._refresh()

    def remove_sizes(self):
        w = self.current()
        gone = {i.row() for i in self.table.selectedIndexes()} or {self.table.currentRow()}
        if w is None or not gone - {-1}:
            return
        w["rows"] = [row for r, row in enumerate(self.table.rows()) if r not in gone]
        self.table.fill(w["rows"])
        self.table.setCurrentCell(-1, -1)
        self._said = ""
        self._refresh()

    # ---- saving
    def save(self):
        """Write your library. False (and the note says why) if it can't be written."""
        try:
            own = self.own(build=True)
            path = SP.user_path()
            if SP.user_error() and os.path.exists(path):
                os.replace(path, path + ".bak")            # (a file that couldn't be read is kept, not written over)
            SP.save_user(own)
        except (SP.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return False
        self.fams = [working(f) for f in SP.families().values()]
        self._said = tr("Saved.")
        self._fill_list()
        self._follow()
        return True

    def _follow(self):
        """Let an open Insert panel offer the library as it is now."""
        panel = getattr(getattr(self.main, "asm", None), "insert_panel", None)
        if panel is not None and hasattr(panel, "refresh_std"):
            panel.refresh_std()

    def _say(self, text, error=False):
        self._said = "" if error else text
        self._refresh()
        if error:
            self.note.setText(text)
            self.note.setStyleSheet(f"color:{theme.ERROR};")

    def ask_unsaved(self):
        """"save", "discard" or "cancel": what to do with changes not saved when the window is closed."""
        box = QMessageBox(QMessageBox.Question, tr("Standard parts library"),
                          tr("Save the changes to your standard parts library?"),
                          QMessageBox.Save | QMessageBox.Discard | QMessageBox.Cancel, self)
        return {QMessageBox.Save: "save", QMessageBox.Discard: "discard"}.get(box.exec(), "cancel")

    def closeEvent(self, e):
        if self.unsaved():
            answer = self.ask_unsaved()
            if answer == "cancel" or (answer == "save" and not self.save()):
                e.ignore()
                return
        super().closeEvent(e)

    # ---- in and out
    def _open(self, path, title, filt):
        if path is None:
            from . import filedlg
            path, _ = filedlg.getOpenFileName(self, title, "", filt)
        return path

    def _save_as(self, path, title, name, filt):
        if path is None:
            from . import filedlg
            path, _ = filedlg.getSaveFileName(self, title, name, filt)
        if path and not os.path.splitext(path)[1]:
            path += os.path.splitext(name)[1]
        return path

    def import_library(self, path=None):
        """Take the families of a library file: one with the id of a family here takes its place."""
        path = self._open(path, tr("Import a standard parts library"), tr("Standard parts library (*.json)"))
        if not path:
            return False
        try:
            fams = SP.load_file(path)
        except SP.LibraryError as e:
            self._say(str(e), error=True)
            return False
        at = {w["id"]: i for i, w in enumerate(self.fams)}
        row = None
        for fam in fams.values():
            w = working(fam)
            if fam["id"] in at:
                self.fams[at[fam["id"]]] = w
            else:
                at[fam["id"]] = len(self.fams)
                self.fams.append(w)
            row = at[fam["id"]] if row is None else row
        new = len([f for f in fams if f not in SP.families()])
        self._said = tr("{n} families from {file}: {new} new, {old} in place of the ones here. Not saved "
                        "yet.").format(n=len(fams), file=os.path.basename(path), new=new, old=len(fams) - new)
        self._fill_list(row)
        return True

    def import_sizes(self, path=None):
        """Make a CSV file's size table the size table of the family shown."""
        w = self.current()
        path = self._open(path, tr("Import a size table"), tr("Size table (*.csv *.txt)")) if w is not None else None
        if not path:
            return False
        try:
            with open(path, "rb") as fh:
                raw = fh.read()
            try:
                text = raw.decode("utf-8-sig")
            except UnicodeDecodeError:
                text = raw.decode("latin-1")
            rows = SP.read_sizes_csv(text, w["dims"], lengths=w["lengths"] is not None)
        except OSError as e:
            self._say(tr("{file} can't be read: {why}").format(file=os.path.basename(path), why=e), error=True)
            return False
        except SP.LibraryError as e:
            self._say(f"{os.path.basename(path)}: {e}", error=True)
            return False
        w["rows"] = rows
        self._said = tr("{n} sizes from {file}. Not saved yet.").format(n=len(rows), file=os.path.basename(path))
        self._show()
        return True

    def _write(self, path, write):
        try:
            write(path)
        except (SP.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return None
        self._say(tr("Written: {path}").format(path=path))
        return path

    def export_sizes(self, path=None):
        """The size table of the family shown, as CSV."""
        try:
            fam = family(self.current())
        except SP.LibraryError as e:
            self._say(str(e), error=True)
            return None
        path = self._save_as(path, tr("Export the size table"), fam["id"] + ".csv", tr("Size table (*.csv)"))
        if not path:
            return None

        def write(p):
            with open(p, "w", encoding="utf-8", newline="") as fh:
                fh.write(SP.sizes_csv(fam))
        return self._write(path, write)

    def export_family(self, path=None):
        """The family shown, as a library file of its own."""
        try:
            fam = family(self.current())
        except SP.LibraryError as e:
            self._say(str(e), error=True)
            return None
        path = self._save_as(path, tr("Export the family"), fam["id"] + ".json", tr("Standard parts library (*.json)"))
        return self._write(path, lambda p: SP.save_file(p, [fam])) if path else None

    def export_library(self, path=None):
        """Your families (as Save would write them), as a library file."""
        try:
            own = self.own()
        except SP.LibraryError as e:
            self._say(str(e), error=True)
            return None
        if not own:
            self._say(tr("Your library has no families of its own yet."), error=True)
            return None
        path = self._save_as(path, tr("Export your standard parts library"), "stdparts.json",
                             tr("Standard parts library (*.json)"))
        return self._write(path, lambda p: SP.save_file(p, own)) if path else None
