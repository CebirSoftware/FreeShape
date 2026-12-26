"""The Material library window: the materials parts can be made of and the coatings they can have, each property
with what sort of value it is and where it comes from, to look through and to change.

A material shows its properties (density, Young's modulus, … melting point) in a table: the value (a range as
"360 – 510"), its kind (nominal, minimum, typical, range, derived), the condition it holds for and its source; the
source's own words are in the row's tip. A coating shows its thickness, density and mass per area the same way,
the groups of materials it is for, and its standard's classes. A new material or coating starts as a copy of one
here (Duplicate); every one can be edited. A changed value loses the quote that went with the old one. A built-in
one that you change, and any you add, goes to your own library file (materials.user_path()) when you Save; one left
as it is stays out of the file, so it follows FreeShape."""
from __future__ import annotations

import os
import re

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QFont
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QColorDialog, QComboBox, QDialog, QFormLayout,
                               QGridLayout, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
                               QListWidgetItem, QMenu, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import materials as M
from ..i18n import tr
from . import theme

_RANGE = re.compile(r"^\s*(-?[\d.,]+)\s*(?:–|—|\.\.|\s-\s|to)\s*(-?[\d.,]+)\s*$")
VALUE, KIND, CONDITION, SOURCE = range(1, 5)           # (the property table's columns after the property's name)


def _num(v):
    return str(int(v)) if float(v).is_integer() else repr(float(v))


def value_text(p) -> str:
    """A property's value as it is typed: "7.85", "360 – 510", or its words."""
    if p is None:
        return ""
    v = p["value"]
    if isinstance(v, list):
        return f"{_num(v[0])} – {_num(v[1])}"
    return v if isinstance(v, str) else _num(v)


def read_value(text):
    """A typed value: None (empty), a number, or [lowest, highest]. ValueError if it is neither."""
    text = text.strip()
    if not text:
        return None
    m = _RANGE.match(text)
    if m:
        return [float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))]
    return float(text.replace(",", "."))


def _row(p):
    """A property as a row of text cells: [value, kind, condition, source URL]."""
    if p is None:
        return ["", "", "", ""]
    return [value_text(p), p["kind"], p.get("condition", ""), (p.get("source") or {}).get("url", "")]


def _prop(where, key, row, old):
    """A property from a row of text cells, keeping the old one's quote while its value is the same and its source
    while its URL is. LibraryError if the value can't be read."""
    try:
        v = read_value(row[0])
    except ValueError:
        raise M.LibraryError(tr("{where}: {what} must be a number, or a range such as 360 – 510").format(
            where=where, what=key)) from None
    if v is None:
        return None
    raw = {"value": [_int(x) for x in v] if isinstance(v, list) else _int(v),
           "kind": row[1] or ("range" if isinstance(v, list) else "typical")}
    if row[2].strip():
        raw["condition"] = row[2].strip()
    url = row[3].strip()
    if old is not None:
        if old.get("quote") and row[0].strip() == value_text(old):
            raw["quote"] = old["quote"]
        if url and old.get("source") and old["source"]["url"] == url:
            raw["source"] = dict(old["source"])
    if url and "source" not in raw:
        raw["source"] = {"id": "", "url": url, "what": ""}
    return raw


def _int(x):
    return int(x) if float(x).is_integer() else x


# --------------------------------------------------------------------------- working copies
def working(x, builtin=None):
    """A material or coating as the window edits it: its boxes as text and its tables as rows of text cells."""
    coat = "substrates" in x
    lib = M.builtin()["coatings" if coat else "materials"]
    keys = M.COATING_KEYS if coat else M.KEYS
    w = {"coating": coat, "builtin": (x["id"] in lib) if builtin is None else builtin, "orig": x,
         "id": x["id"], "name": x["name"], "standard": x["standard"], "color": x["color"], "notes": x["notes"],
         "rows": [_row(x["properties"].get(k)) for k in keys]}
    if coat:
        w.update(substrates=list(x["substrates"]), appearance=x["appearance"],
                 classes=[[c["designation"]] + [value_text(c["properties"].get(k)) for k in M.COATING_KEYS]
                          for c in x["classes"]])
    else:
        w.update(group=x["group"], designation=x["designation"], aliases="; ".join(x["aliases"]))
    return w


def item(w):
    """The material or coating a working copy stands for. LibraryError if it can't be one yet."""
    old = w["orig"]
    where = w["name"].strip() or w["id"]
    keys = M.COATING_KEYS if w["coating"] else M.KEYS
    props = {k: _prop(where, k, row, old["properties"].get(k)) for k, row in zip(keys, w["rows"])}
    raw = {"id": w["id"].strip(), "name": w["name"].strip(), "standard": w["standard"].strip(),
           "color": list(w["color"]) if w["color"] else None, "properties": props, "more": old["more"],
           "notes": w["notes"]}
    if old.get("name_translations") and old["name"] == raw["name"]:
        raw["name_translations"] = old["name_translations"]
    if w["coating"]:
        olds = {c["designation"]: c for c in old["classes"]}
        classes = []
        for row in w["classes"]:
            if not any(c.strip() for c in row):
                continue
            o = olds.get(row[0].strip())
            cprops = {}
            for k, cell in zip(M.COATING_KEYS, row[1:]):
                op = o["properties"].get(k) if o else None
                if op is not None and cell.strip() != value_text(op):
                    op = None                              # (a class value typed anew: its source no longer holds)
                p = _prop(f"{where} {row[0]}", k, _row(op) if op else [cell, "", "", ""], op)
                if p:
                    cprops[k] = p
            classes.append({"designation": row[0].strip(), "properties": cprops, "more": o["more"] if o else {}})
        raw.update(substrates=w["substrates"], appearance=w["appearance"].strip(), classes=classes)
        return M.read_coating(raw)
    raw.update(group=w["group"], designation=w["designation"].strip(),
               aliases=[a.strip() for a in w["aliases"].split(";") if a.strip()])
    for f in ("print_orientation", "infill", "test_standard"):
        if old.get(f):
            raw[f] = old[f]
    return M.read_material(raw)


# --------------------------------------------------------------------------- the tables
class PropertyTable(QTableWidget):
    """A property to a row: its name and unit, then the value, its kind, the condition and the source URL."""

    def __init__(self, on_edit):
        super().__init__(0, 5)
        self.on_edit = on_edit
        self.setHorizontalHeaderLabels([tr("Property"), tr("Value"), tr("Kind"), tr("Condition"), tr("Source")])
        self.verticalHeader().setVisible(False)
        h = self.horizontalHeader()
        h.setSectionResizeMode(0, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(VALUE, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(KIND, QHeaderView.ResizeToContents)
        h.setSectionResizeMode(CONDITION, QHeaderView.Stretch)
        h.setSectionResizeMode(SOURCE, QHeaderView.Interactive)
        self.horizontalHeaderItem(KIND).setToolTip(tr("What sort of value it is: a standard's nominal value or its "
                                                      "minimum, a producer's typical value, a range, or one derived "
                                                      "from published values"))
        self.setSelectionBehavior(QAbstractItemView.SelectItems)
        self.itemChanged.connect(lambda _i: self.on_edit())

    def fill(self, names, rows, tips):
        self.blockSignals(True)
        try:
            self.setRowCount(len(rows))
            for r, (name, row, tip) in enumerate(zip(names, rows, tips)):
                head = QTableWidgetItem(name)
                head.setFlags(Qt.ItemIsEnabled)
                self.setItem(r, 0, head)
                for c, cell in ((VALUE, row[0]), (CONDITION, row[2]), (SOURCE, row[3])):
                    it = QTableWidgetItem(cell)
                    it.setToolTip(tip)
                    self.setItem(r, c, it)
                box = QComboBox()
                box.addItem("", "")
                for k, label in M.KINDS.items():
                    box.addItem(tr(label), k)
                box.setCurrentIndex(max(0, box.findData(row[1])))
                box.currentIndexChanged.connect(lambda _i: self.on_edit())
                self.setCellWidget(r, KIND, box)
        finally:
            self.blockSignals(False)

    def rows(self):
        out = []
        for r in range(self.rowCount()):
            cell = (lambda c: self.item(r, c).text().strip() if self.item(r, c) else "")
            box = self.cellWidget(r, KIND)
            out.append([cell(VALUE), box.currentData() if box else "", cell(CONDITION), cell(SOURCE)])
        return out


def _tip(p) -> str:
    """A property's source and its own words, for the row's tip."""
    if p is None:
        return ""
    out = []
    if p.get("quote"):
        out.append(tr("Source says: {quote}").format(quote=p["quote"]))
    s = p.get("source")
    if s:
        out.append(s.get("what") or "")
        out.append(s.get("url") or "")
    return "\n".join(t for t in out if t)


# --------------------------------------------------------------------------- the window
class MaterialsLibrary(QDialog):
    """The Material library window. It stays open while you work; nothing is written until Save."""

    def __init__(self, main):
        super().__init__(main, Qt.Tool)
        self.main = main
        self.setWindowTitle(tr("Material library"))
        self.resize(1080, 700)
        self._filling = False
        self._said = ""
        self.items = {"materials": [], "coatings": []}     # the working copies, in the order of the list
        self.part = "materials"
        lay = QVBoxLayout(self)
        body = QHBoxLayout()
        lay.addLayout(body, 1)

        left = QVBoxLayout()
        self.c_part = QComboBox()
        self.c_part.addItem(tr("Materials"), "materials")
        self.c_part.addItem(tr("Coatings"), "coatings")
        self.c_part.currentIndexChanged.connect(lambda _i: self.show_part(self.c_part.currentData()))
        left.addWidget(self.c_part)
        self.e_find = QLineEdit()
        self.e_find.setPlaceholderText(tr("Find"))
        self.e_find.textChanged.connect(lambda _t: self._fill_list())
        left.addWidget(self.e_find)
        self.list = QListWidget()
        self.list.setMinimumWidth(270)
        self.list.currentRowChanged.connect(lambda _r: self._show())
        left.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.b_copy = QPushButton(tr("Duplicate"))
        self.b_copy.setToolTip(tr("One of your own that starts as a copy of this one"))
        self.b_copy.clicked.connect(lambda: self.duplicate())
        row.addWidget(self.b_copy)
        self.b_delete = QPushButton(tr("Delete"))
        self.b_delete.clicked.connect(lambda: self.delete())
        row.addWidget(self.b_delete)
        left.addLayout(row)
        body.addLayout(left)

        right = QVBoxLayout()
        form = QFormLayout()
        self.e_name, self.e_id, self.e_standard = QLineEdit(), QLineEdit(), QLineEdit()
        self.e_designation, self.e_aliases = QLineEdit(), QLineEdit()
        self.e_id.setToolTip(tr("What parts and scripts know it by"))
        self.e_designation.setToolTip(tr("Its designation in the standard, and its material number"))
        self.e_aliases.setToolTip(tr("Other names it is known by, separated by semicolons"))
        self.c_group = QComboBox()
        for k, label in M.GROUPS.items():
            self.c_group.addItem(tr(label), k)
        self.c_group.activated.connect(lambda _i: self._edited())
        self.b_color = QPushButton("")
        self.b_color.setFixedWidth(60)
        self.b_color.setToolTip(tr("How parts of it look"))
        self.b_color.clicked.connect(lambda: self.choose_color())
        self.x_color = QCheckBox(tr("the part keeps its own"))
        self.x_color.setToolTip(tr("A coating whose colour is chosen for each part, such as a powder coat or a "
                                   "paint"))
        self.x_color.toggled.connect(lambda on: self.set_own_color(on))
        color = QHBoxLayout()
        color.addWidget(self.b_color)
        color.addWidget(self.x_color)
        color.addStretch(1)
        self.e_appearance = QLineEdit()
        form.addRow(tr("Name"), self.e_name)
        form.addRow(tr("Id"), self.e_id)
        self.l_group = QLabel(tr("Group"))
        form.addRow(self.l_group, self.c_group)
        self.l_designation = QLabel(tr("Designation"))
        form.addRow(self.l_designation, self.e_designation)
        form.addRow(tr("Standard"), self.e_standard)
        self.l_aliases = QLabel(tr("Also known as"))
        form.addRow(self.l_aliases, self.e_aliases)
        form.addRow(tr("Colour"), color)
        self.l_appearance = QLabel(tr("Appearance"))
        form.addRow(self.l_appearance, self.e_appearance)
        for e in (self.e_name, self.e_id, self.e_standard, self.e_designation, self.e_aliases, self.e_appearance):
            e.textEdited.connect(lambda _t: self._edited())
        right.addLayout(form)

        self.subs_box = QWidget()
        grid = QGridLayout(self.subs_box)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.addWidget(QLabel(tr("For")), 0, 0)
        self.x_subs = {}
        for i, (k, label) in enumerate(M.GROUPS.items()):
            x = QCheckBox(tr(label))
            x.toggled.connect(lambda _on: self._edited())
            self.x_subs[k] = x
            grid.addWidget(x, i // 5, 1 + i % 5)
        right.addWidget(self.subs_box)

        self.table = PropertyTable(self._edited)
        right.addWidget(self.table, 2)
        self.l_classes = QLabel(tr("Classes the standard gives (each with its own values where they differ)"))
        right.addWidget(self.l_classes)
        self.classes = QTableWidget(0, 1 + len(M.COATING_PROPERTIES))
        self.classes.setHorizontalHeaderLabels([tr("Class")] + [f"{tr(n)} ({u})" for _, n, u in
                                                                M.COATING_PROPERTIES])
        self.classes.verticalHeader().setVisible(False)
        self.classes.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.classes.itemChanged.connect(lambda _i: self._edited())
        right.addWidget(self.classes, 1)
        row = QHBoxLayout()
        self.b_add_class = QPushButton(tr("Add class"))
        self.b_add_class.clicked.connect(lambda: self.add_class())
        row.addWidget(self.b_add_class)
        self.b_remove_class = QPushButton(tr("Remove class"))
        self.b_remove_class.clicked.connect(lambda: self.remove_classes())
        row.addWidget(self.b_remove_class)
        row.addStretch(1)
        right.addLayout(row)
        self.more = QLabel("")
        self.more.setWordWrap(True)
        self.more.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.more.setStyleSheet(f"color:{theme.TEXT_MUTED};")
        right.addWidget(self.more)
        self.e_notes = QPlainTextEdit()
        self.e_notes.setPlaceholderText(tr("Notes"))
        self.e_notes.setMaximumHeight(70)
        self.e_notes.textChanged.connect(lambda: self._edited())
        right.addWidget(self.e_notes)
        body.addLayout(right, 1)

        self.note = QLabel("")
        self.note.setWordWrap(True)
        lay.addWidget(self.note)
        row = QHBoxLayout()
        self.b_import = QPushButton(tr("Import"))
        self.b_import.setToolTip(tr("Materials and coatings from a library file (JSON)"))
        self.b_import.clicked.connect(lambda: self.import_library())
        row.addWidget(self.b_import)
        self.b_export = QPushButton(tr("Export"))
        menu = QMenu(self.b_export)
        menu.addAction(tr("This one as a library file (JSON)…"), lambda: self.export_one())
        menu.addAction(tr("Your library as a library file (JSON)…"), lambda: self.export_library())
        self.b_export.setMenu(menu)
        row.addWidget(self.b_export)
        row.addStretch(1)
        self.b_save = QPushButton(tr("Save"))
        self.b_save.setToolTip(tr("Write your library"))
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
        self.items = {"materials": [working(x) for x in M.materials().values()],
                      "coatings": [working(x) for x in M.coatings().values()]}
        self._fill_list(0)

    def show_part(self, part):
        """Show the materials ("materials") or the coatings ("coatings")."""
        self.part = part
        self.c_part.blockSignals(True)
        self.c_part.setCurrentIndex(self.c_part.findData(part))
        self.c_part.blockSignals(False)
        self._fill_list(0)

    def _shown(self):
        """The working copies in the list, as (index in self.items[part], working copy), found ones only."""
        find = self.e_find.text().strip().lower()
        ws = list(enumerate(self.items[self.part]))
        if find:
            ws = [(i, w) for i, w in ws if find in " ".join([w["name"], w["id"], w["standard"],
                                                               w.get("designation", ""),
                                                               w.get("aliases", "")]).lower()]
        if self.part == "materials":
            order = list(M.GROUPS)
            ws.sort(key=lambda iw: (order.index(iw[1]["group"]) if iw[1]["group"] in order else len(order), iw[0]))
        return ws

    def current(self):
        it = self.list.currentItem()
        i = it.data(Qt.UserRole) if it is not None else None
        return self.items[self.part][i] if i is not None and 0 <= i < len(self.items[self.part]) else None

    def changed(self, w):
        """Whether a built-in one's working copy differs from the built-in one."""
        try:
            return item(w) != M.builtin()[self.part_of(w)].get(w["id"])
        except M.LibraryError:
            return True

    @staticmethod
    def part_of(w):
        return "coatings" if w["coating"] else "materials"

    def own(self):
        """{"materials": [...], "coatings": [...]}: what Save would write — the ones you added and the built-in ones
        you changed. LibraryError if one of the working copies can't be one yet."""
        out = {}
        for part, ws in self.items.items():
            done = {}
            for w in ws:
                x = item(w)
                if x["id"] in done or (not w["builtin"] and x["id"] in M.builtin()[part]):
                    raise M.LibraryError(tr("The id {id} is used twice").format(id=x["id"]))
                done[x["id"]] = (w, x)
            out[part] = [x for w, x in done.values() if not w["builtin"] or x != M.builtin()[part][x["id"]]]
        return out

    def error(self):
        try:
            self.own()
        except M.LibraryError as e:
            return str(e)
        return ""

    def unsaved(self):
        """Whether the working copies differ from your library as it was read."""
        try:
            own = self.own()
        except M.LibraryError:
            return True
        user = M.user()
        return any({x["id"]: x for x in own[p]} != user[p] for p in ("materials", "coatings"))

    def dirty(self):
        """Whether Save would change your library file (a file that can't be used is replaced)."""
        return bool(M.user_error()) or self.unsaved()

    # ---- showing
    def _title(self, w):
        tag = tr("yours") if not w["builtin"] else tr("changed") if self.changed(w) else ""
        return (w["name"].strip() or w["id"]) + (f"  —  {tag}" if tag else "")

    def _fill_list(self, row=None, keep=None):
        keep = keep if keep is not None else self.current()
        self._filling = True
        try:
            self.list.clear()
            group = None
            items = self.items[self.part]
            for i, w in self._shown():
                if self.part == "materials" and w["group"] != group:
                    group = w["group"]
                    head = QListWidgetItem(tr(M.GROUPS.get(group, group)))
                    head.setFlags(Qt.NoItemFlags)
                    f = QFont(head.font())
                    f.setBold(True)
                    head.setFont(f)
                    self.list.addItem(head)
                it = QListWidgetItem(("    " if self.part == "materials" else "") + self._title(w))
                it.setData(Qt.UserRole, i)
                self.list.addItem(it)
            rows = [r for r in range(self.list.count()) if self.list.item(r).data(Qt.UserRole) is not None]
            at = [r for r in rows if keep is not None and items[self.list.item(r).data(Qt.UserRole)] is keep]
            pick = at[0] if at else rows[max(0, min(row or 0, len(rows) - 1))] if rows else -1
            self.list.setCurrentRow(pick)
        finally:
            self._filling = False
        self._show()

    def _show(self):
        """Put the material or coating chosen in the list into the boxes and the tables."""
        w = self.current()
        if self._filling:
            return
        coat = self.part == "coatings"
        for widget in (self.l_group, self.c_group, self.l_designation, self.e_designation, self.l_aliases,
                       self.e_aliases):
            widget.setVisible(not coat)
        for widget in (self.l_appearance, self.e_appearance, self.subs_box, self.l_classes, self.classes,
                       self.b_add_class, self.b_remove_class, self.x_color):
            widget.setVisible(coat)
        if w is None:
            self._refresh()
            return
        self._filling = True
        try:
            x = w["orig"]
            self.e_name.setText(w["name"])
            self.e_id.setText(w["id"])
            self.e_id.setReadOnly(w["builtin"])
            self.e_id.setEnabled(not w["builtin"])
            self.e_standard.setText(w["standard"])
            self.e_notes.setPlainText(w["notes"])
            props = M.COATING_PROPERTIES if coat else M.PROPERTIES
            names = [f"{tr(n)}" + (f" ({u})" if u else "") for _, n, u in props]
            self.table.fill(names, w["rows"], [_tip(x["properties"].get(k)) for k, _, _ in props])
            if coat:
                self.e_appearance.setText(w["appearance"])
                for k, box in self.x_subs.items():
                    box.setChecked(k in w["substrates"])
                self.x_color.setChecked(w["color"] is None)
                self.classes.blockSignals(True)
                self.classes.setRowCount(len(w["classes"]))
                for r, row in enumerate(w["classes"]):
                    for c, cell in enumerate(row):
                        self.classes.setItem(r, c, QTableWidgetItem(cell))
                self.classes.blockSignals(False)
            else:
                self.c_group.setCurrentIndex(max(0, self.c_group.findData(w["group"])))
                self.e_designation.setText(w["designation"])
                self.e_aliases.setText(w["aliases"])
            self._show_color(w)
            more = x["more"]
            self.more.setText(tr("Also from its sources: {list}").format(
                list="; ".join(f"{k} {value_text(p)}" for k, p in more.items())) if more else "")
        finally:
            self._filling = False
        self._refresh()

    def _show_color(self, w):
        if w["color"] is None:
            self.b_color.setStyleSheet("")
            self.b_color.setEnabled(False)
            return
        self.b_color.setEnabled(True)
        c = QColor.fromRgbF(*w["color"])
        self.b_color.setStyleSheet(f"background:{c.name()}; border:1px solid {theme.BORDER}; border-radius:3px;")

    def _refresh(self):
        """What follows from the working copies: the list's text, the buttons and the note."""
        w = self.current()
        if w is not None:
            it = self.list.currentItem()
            if it is not None:
                it.setText(("    " if self.part == "materials" else "") + self._title(w))
            self.b_delete.setText(tr("Restore") if w["builtin"] else tr("Delete"))
            self.b_delete.setToolTip(tr("Put the built-in one back as FreeShape has it") if w["builtin"] else
                                     tr("Take this one out of your library"))
            self.b_delete.setEnabled(not w["builtin"] or self.changed(w))
        self.b_copy.setEnabled(w is not None)
        error, lost = self.error(), M.user_error()
        self.b_save.setEnabled(not error and self.dirty())
        if error:
            text = error
        elif lost:
            text = tr("Your library file can't be used ({why}). Saving here starts a new one; the old file is "
                      "kept as {name}.bak.").format(why=lost, name=os.path.basename(M.user_path()))
        else:
            text = self._said or (tr("Changes not saved yet.") if self.unsaved()
                                  else tr("Your library: {path}").format(path=M.user_path()))
        self.note.setText(text)
        self.note.setStyleSheet(f"color:{theme.ERROR if error or lost else theme.TEXT_MUTED};")

    # ---- editing
    def _edited(self):
        """Something was typed or chosen: take the boxes and the tables into the working copy."""
        w = self.current()
        if self._filling or w is None:
            return
        w["name"], w["standard"] = self.e_name.text(), self.e_standard.text()
        w["notes"] = self.e_notes.toPlainText()
        if not w["builtin"]:
            w["id"] = self.e_id.text()
        w["rows"] = self.table.rows()
        if w["coating"]:
            w["appearance"] = self.e_appearance.text()
            w["substrates"] = [k for k, box in self.x_subs.items() if box.isChecked()]
            w["classes"] = [[(self.classes.item(r, c).text() if self.classes.item(r, c) else "").strip()
                             for c in range(self.classes.columnCount())] for r in range(self.classes.rowCount())]
        else:
            group = self.c_group.currentData()
            moved = group != w["group"]
            w["group"], w["designation"], w["aliases"] = group, self.e_designation.text(), self.e_aliases.text()
            if moved:
                self._said = ""
                self._fill_list(keep=w)
                return
        self._said = ""
        self._refresh()

    def choose_color(self, color=None):
        """Give the one shown another colour (`color`: a QColor, else one is asked for)."""
        w = self.current()
        if w is None or w["color"] is None:
            return
        if color is None:
            color = QColorDialog.getColor(QColor.fromRgbF(*w["color"]), self, tr("Colour"))
        if not color.isValid():
            return
        w["color"] = [round(color.redF(), 3), round(color.greenF(), 3), round(color.blueF(), 3)]
        self._show_color(w)
        self._said = ""
        self._refresh()

    def set_own_color(self, on):
        """A coating that leaves the part its own colour (on), or has one of its own."""
        w = self.current()
        if self._filling or w is None or not w["coating"]:
            return
        w["color"] = None if on else list((w["orig"]["color"] or [0.7, 0.7, 0.7]))
        self._show_color(w)
        self._said = ""
        self._refresh()

    def _free_id(self, base):
        taken = {w["id"] for w in self.items[self.part]} | set(M.builtin()[self.part])
        return next(c for c in [base] + [f"{base}_{i}" for i in range(2, 1000)] if c not in taken)

    def duplicate(self):
        """One of your own that starts as a copy of the one shown."""
        w = self.current()
        if w is None:
            return None
        new = dict(w, id=self._free_id(w["id"]), name=w["name"].strip() + " copy", builtin=False,
                   rows=[list(r) for r in w["rows"]])
        if w["coating"]:
            new.update(classes=[list(r) for r in w["classes"]], substrates=list(w["substrates"]))
        self.items[self.part].append(new)
        self._said = ""
        self.e_find.blockSignals(True)
        self.e_find.clear()
        self.e_find.blockSignals(False)
        self._fill_list(keep=new)
        return new

    def delete(self):
        """Take yours out; a built-in one goes back to what FreeShape has."""
        w = self.current()
        if w is None:
            return
        ws = self.items[self.part]
        i = next(k for k, x in enumerate(ws) if x is w)
        if w["builtin"]:
            ws[i] = working(M.builtin()[self.part][w["id"]])
            keep = ws[i]
        else:
            del ws[i]
            keep = ws[min(i, len(ws) - 1)] if ws else None
        self._said = ""
        self._fill_list(keep=keep)

    def add_class(self):
        w = self.current()
        if w is None or not w["coating"]:
            return
        w["classes"].append([""] * self.classes.columnCount())
        self._show()
        self.classes.setCurrentCell(len(w["classes"]) - 1, 0)

    def remove_classes(self):
        w = self.current()
        gone = {i.row() for i in self.classes.selectedIndexes()} or {self.classes.currentRow()}
        if w is None or not w["coating"] or not gone - {-1}:
            return
        w["classes"] = [row for r, row in enumerate(w["classes"]) if r not in gone]
        self._show()

    # ---- saving
    def save(self):
        """Write your library. False (and the note says why) if it can't be written."""
        try:
            own = self.own()
            path = M.user_path()
            if M.user_error() and os.path.exists(path):
                os.replace(path, path + ".bak")            # (a file that couldn't be read is kept, not written over)
            M.save_user(own["materials"], own["coatings"])
        except (M.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return False
        keep = self.current()
        keep_id = keep["id"] if keep else None
        self.items = {"materials": [working(x) for x in M.materials().values()],
                      "coatings": [working(x) for x in M.coatings().values()]}
        self._said = tr("Saved.")
        self._fill_list(keep=next((w for w in self.items[self.part] if w["id"] == keep_id), None))
        return True

    def _say(self, text, error=False):
        self._said = "" if error else text
        self._refresh()
        if error:
            self.note.setText(text)
            self.note.setStyleSheet(f"color:{theme.ERROR};")

    def ask_unsaved(self):
        """"save", "discard" or "cancel": what to do with changes not saved when the window is closed."""
        box = QMessageBox(QMessageBox.Question, tr("Material library"),
                          tr("Save the changes to your material library?"),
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
    def import_library(self, path=None):
        """Take the materials and coatings of a library file: one with the id of one here takes its place."""
        if path is None:
            from . import filedlg
            path, _ = filedlg.getOpenFileName(self, tr("Import a material library"), "",
                                              tr("Material library (*.json)"))
        if not path:
            return False
        try:
            lib = M.load_file(path)
        except M.LibraryError as e:
            name = os.path.basename(path)
            self._say(str(e) if name in str(e) else f"{name}: {e}", error=True)
            return False
        counts = []
        first = None
        for part in ("materials", "coatings"):
            ws = self.items[part]
            at = {w["id"]: i for i, w in enumerate(ws)}
            for x in lib[part].values():
                w = working(x, builtin=x["id"] in M.builtin()[part])
                if x["id"] in at:
                    ws[at[x["id"]]] = w
                else:
                    at[x["id"]] = len(ws)
                    ws.append(w)
                first = first or (part, w)
            counts.append(len(lib[part]))
        self._said = tr("{m} materials and {c} coatings from {file}. Not saved yet.").format(
            m=counts[0], c=counts[1], file=os.path.basename(path))
        if first:
            self.part = first[0]
            self.c_part.blockSignals(True)
            self.c_part.setCurrentIndex(self.c_part.findData(self.part))
            self.c_part.blockSignals(False)
        self._fill_list(keep=first[1] if first else None)
        return True

    def _save_as(self, path, title, name):
        if path is None:
            from . import filedlg
            path, _ = filedlg.getSaveFileName(self, title, name, tr("Material library (*.json)"))
        if path and not os.path.splitext(path)[1]:
            path += ".json"
        return path

    def _write(self, path, mats, coats):
        try:
            M.save_file(path, mats, coats)
        except (M.LibraryError, OSError) as e:
            self._say(str(e), error=True)
            return None
        self._say(tr("Written: {path}").format(path=path))
        return path

    def export_one(self, path=None):
        """The material or coating shown, as a library file of its own."""
        w = self.current()
        try:
            x = item(w) if w is not None else None
        except M.LibraryError as e:
            self._say(str(e), error=True)
            return None
        if x is None:
            return None
        path = self._save_as(path, tr("Export"), x["id"] + ".json")
        if not path:
            return None
        return self._write(path, [] if w["coating"] else [x], [x] if w["coating"] else [])

    def export_library(self, path=None):
        """Your materials and coatings (as Save would write them), as a library file."""
        try:
            own = self.own()
        except M.LibraryError as e:
            self._say(str(e), error=True)
            return None
        if not own["materials"] and not own["coatings"]:
            self._say(tr("Your library has nothing of its own yet."), error=True)
            return None
        path = self._save_as(path, tr("Export your material library"), "materials.json")
        return self._write(path, own["materials"], own["coatings"]) if path else None
