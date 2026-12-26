"""Standard parts, made on the spot from ISO / DIN size tables — no downloads, works offline.

The size tables are data: a library of families, assets/stdparts.json, in the form of the profile library. A family
is one kind of part (its "shape": which of the drawings below makes it) with a table of sizes:

    {"id": "iso4017", "label": "Hex head screw — ISO 4017", "standard": "ISO 4017", "shape": "hex_head_screw",
     "color": [0.66, 0.68, 0.71], "dims": ["d", "s", "k"], "lengths": [3, 4, 5, ...],
     "sizes": [["M3", 3, 5.5, 2], ["M4", 4, 7, 2.8], ...]}

`dims` names the numbers each size gives, in the order its row gives them; they must be the ones its shape is
drawn from (SHAPES), in mm. A shape that has a length (screws, bolts, pins) needs `lengths`, the lengths offered:
for a size, those from 1.5 to 12 times its diameter, or those in its `length_ranges` entry ({size: [shortest,
longest]}) if it has one. A family may also have `name` — how a part of it is called, "{standard} {size} ×
{length}" if it has a length, else "{standard} {size}"; {label}, {size}, {length} and its dims can be used —
`default` (the size first offered) and `label_translations`, its name in other languages by the interface's
language code, as in the profile library.

Your own library is a file of the same form, stdparts.json in FreeShape's data folder (user_path()): a family in it
with the id of a built-in one takes its place, sizes and all; any other is added after the built-in ones. The file
is read again whenever it has changed. The Standard parts library window (ui/stdparts_library_ui.py) edits it, and
sizes go in and out of spreadsheets as CSV (sizes_csv(), read_sizes_csv()).

A part in an assembly is described by a small dict (its "source"). spec() makes it with a copy of what its size
is, so the assembly stays as it is when the library changes or is opened where the library isn't:
    {"kind": "std", "family": "iso4762", "size": "M5", "length": 16, "shape": "socket_head_screw",
     "dims": {"d": 5, "dk": 8.5, "k": 5, "s": 4, "t": 2.5}, "name": "ISO 4762 M5 × 16", "color": [...]}
and `build(spec)` makes its solid. One without the copy (made before there was one) is looked up in the library.

Threads are shown as plain cylinders at the nominal diameter, as most CAD libraries do; dimensions follow the
standards' nominal values. A bolt threaded only near its tip (ISO 4014) has its thread as a face of its own, so
where the thread ends shows.

Placement, so a mate on the obvious face just works:
* screws and bolts: axis along Z, the underside of the head on z = 0, head above, shank going down (-Z);
  set screws have no head: their socket end is on z = 0;
* nuts, washers, retaining rings, bearings, inserts: axis along Z, sitting on z = 0, going up;
* keys: lying along X, centred on the origin, sitting on z = 0;
* split pins: the eye above z = 0, the legs going down (-Z).

Some are drawn simpler than they are: a spring washer flat, with its split as wide as it is thick; a slotted
spring pin's slot as wide as its wall; a nylon insert nut's collar a plain cylinder as wide as the hexagon's
flats; a cone point at 90° (the standard's 120° for the shortest lengths isn't drawn); a cup point's cup a 120°
cone; a retaining ring as wide all round, its lugs as wide as two of their holes and that far apart; a split
pin's eye a loop of square wire, its legs as long as each other; a cross recess two slots m long and m / 4 wide,
narrowing to a point p deep (its penetration depth); a hexalobular socket a twelve-cornered star, A across its points and B across
the lobes between them. A set screw's socket is t2 deep, or t1 where t2 would leave too little of a short screw below it.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import string

from . import kernel as K
from .i18n import SOURCE, language, tr

BUILTIN = os.path.join(os.path.dirname(__file__), "assets", "stdparts.json")
DEFAULT_COLOR = (0.66, 0.68, 0.71)


class LibraryError(ValueError):
    """A library file that can't be used; the message says what is wrong with it."""


def _g(x):
    return "%g" % x


# --------------------------------------------------------------------------- shapes
def _dome(dk, k):
    """The radius of the sphere a button head's dome is part of: dk across, k high."""
    return (dk * dk / 4 + k * k) / (2 * k)


def _in_dome(v):
    """Does a cap nut's threaded hole, d across and t deep, stop inside its dome (a half sphere dk across on top)?"""
    r, c = v["dk"] / 2, v["h"] - v["dk"] / 2
    return v["t"] < v["h"] and (v["t"] <= c or r * r - (v["t"] - c) ** 2 > (v["d"] / 2) ** 2)


# a retaining ring: a ring b wide with two lugs a high, each with a hole d5
_CIRCLIP = [(lambda v: v["a"] > v["b"], "the lugs (a) must stand out of the ring (b)"),
            (lambda v: v["d5"] < v["a"] - v["b"] / 2, "the holes (d5) must fit in the lugs (a)")]


# a cross recess, m across and p deep
_CROSS = [(lambda v: v["dk"] > v["d"], "the head (dk) must be wider than the screw (d)"),
          (lambda v: v["m"] < v["dk"], "the cross (m) must fit in the head (dk)"),
          (lambda v: v["p"] < v["k"] + v["d"] / 2, "the cross (p) must be less deep than the head (k)")]


# a set screw's hexagon socket: t1 deep in the shortest lengths, t2 in the others
_SET = [(lambda v: v["s"] / math.sqrt(3) < v["d"] / 2, "the socket (s) must fit in the screw (d)"),
        (lambda v: v["t1"] <= v["t2"], "the socket of the shortest lengths (t1) can't be deeper than t2")]

# shape: (the dims it is drawn from, whether it has a length, [(what must hold, what to say if it doesn't)])
SHAPES = {
    "socket_head_screw": (("d", "dk", "k", "s", "t"), True, [
        (lambda v: v["dk"] > v["d"], "the head (dk) must be wider than the screw (d)"),
        (lambda v: v["s"] / math.cos(math.radians(30)) < v["dk"], "the socket (s) must fit in the head (dk)"),
        (lambda v: v["t"] < v["k"], "the socket (t) must be less deep than the head (k)")]),
    "countersunk_screw": (("d", "dk", "s", "t"), True, [
        (lambda v: v["dk"] > v["d"], "the head (dk) must be wider than the screw (d)"),
        (lambda v: v["s"] / math.cos(math.radians(30)) < v["dk"], "the socket (s) must fit in the head (dk)"),
        (lambda v: v["t"] < (v["dk"] - v["d"]) / 2, "the socket (t) must be less deep than the 90° head")]),
    "button_head_screw": (("d", "dk", "k", "s", "t"), True, [
        (lambda v: v["dk"] > v["d"], "the head (dk) must be wider than the screw (d)"),
        (lambda v: v["t"] < v["k"], "the socket (t) must be less deep than the head (k)"),
        (lambda v: v["s"] / math.sqrt(3) < math.sqrt(v["t"] * (2 * _dome(v["dk"], v["k"]) - v["t"])),
         "the socket (s) must fit in the head (dk, k)")]),
    "set_screw_flat": (("d", "s", "t1", "t2", "dp"), True, _SET + [
        (lambda v: v["dp"] < v["d"], "the flat point (dp) must be narrower than the screw (d)")]),
    "set_screw_cone": (("d", "s", "t1", "t2", "dt"), True, _SET + [
        (lambda v: v["dt"] < v["d"], "the cone's flat (dt) must be narrower than the screw (d)")]),
    "set_screw_cup": (("d", "s", "t1", "t2", "dz"), True, _SET + [
        (lambda v: v["dz"] < v["d"], "the cup (dz) must be narrower than the screw (d)")]),
    "pan_head_cross": (("d", "dk", "k", "rf", "m", "p"), True, _CROSS + [
        (lambda v: v["rf"] ** 2 - (v["rf"] - v["k"]) ** 2 >= v["dk"] ** 2 / 4, "the crown (rf) must cover the head (dk, k)")]),
    "countersunk_cross": (("d", "dk", "k", "m", "p"), True, _CROSS + [
        (lambda v: v["k"] >= (v["dk"] - v["d"]) / 2, "the head (k) must be as high as its 90° cone (dk − d) / 2")]),
    "cheese_head_torx": (("d", "dk", "k", "A", "B", "t"), True, [
        (lambda v: v["dk"] > v["d"], "the head (dk) must be wider than the screw (d)"),
        (lambda v: v["B"] < v["A"] < v["dk"], "the socket must be narrower across its lobes (B) than its points (A), and fit in the head (dk)"),
        (lambda v: v["t"] < v["k"], "the socket (t) must be less deep than the head (k)")]),
    "hex_head_screw": (("d", "s", "k"), True, [
        (lambda v: v["s"] > v["d"], "the head (s) must be wider than the screw (d)")]),
    "hex_head_bolt": (("d", "s", "k"), True, [
        (lambda v: v["s"] > v["d"], "the head (s) must be wider than the bolt (d)")]),
    "hex_nut": (("d", "s", "m"), False, [
        (lambda v: v["s"] > v["d"], "the nut (s) must be wider than its hole (d)")]),
    "nyloc_nut": (("d", "s", "m", "h"), False, [
        (lambda v: v["s"] > v["d"], "the nut (s) must be wider than its hole (d)"),
        (lambda v: v["h"] > v["m"], "the nut (h) must be higher than its hexagon (m)")]),
    "flange_nut": (("d", "s", "m", "dc", "c"), False, [
        (lambda v: v["s"] > v["d"], "the nut (s) must be wider than its hole (d)"),
        (lambda v: v["dc"] > v["s"] * 2 / math.sqrt(3), "the flange (dc) must be wider than the hexagon (s)"),
        (lambda v: v["c"] < v["m"], "the flange (c) must be thinner than the nut is high (m)")]),
    "cap_nut": (("d", "s", "m", "h", "dk", "t"), False, [
        (lambda v: v["s"] > v["d"], "the nut (s) must be wider than its hole (d)"),
        (lambda v: v["d"] < v["dk"] <= v["s"], "the dome (dk) must be wider than the hole (d) and no wider than s"),
        (lambda v: v["h"] - v["m"] >= v["dk"] / 2, "the dome (dk) must fit above the hexagon (h − m)"),
        (lambda v: _in_dome(v), "the thread (t) must stop inside the dome (h, dk)")]),
    "square_nut": (("d", "s", "m"), False, [
        (lambda v: v["s"] > v["d"], "the nut (s) must be wider than its hole (d)")]),
    "washer": (("d1", "d2", "h"), False, [
        (lambda v: v["d2"] > v["d1"], "the outside (d2) must be wider than the hole (d1)")]),
    "spring_washer": (("d1", "b", "s"), False, []),
    "circlip_external": (("d1", "s", "d3", "a", "b", "d5"), False, _CIRCLIP + [
        (lambda v: v["d3"] < v["d1"], "the ring (d3) must be narrower than the shaft (d1)")]),
    "circlip_internal": (("d1", "s", "d3", "a", "b", "d5"), False, _CIRCLIP + [
        (lambda v: v["d3"] > v["d1"], "the ring (d3) must be wider than the bore (d1)"),
        (lambda v: v["a"] < v["d3"] / 2, "the lugs (a) must leave the middle of the ring (d3) open")]),
    "parallel_key": (("b", "h"), True, []),
    "split_pin": (("d", "a", "b", "c"), True, [
        (lambda v: v["c"] > v["d"], "the eye (c) must be wider than the pin (d)"),
        (lambda v: v["b"] > (v["c"] + v["d"]) / 2, "the eye (b) must be longer than it is wide (c)")]),
    "pin": (("d",), True, []),
    "spring_pin": (("d", "d1", "s"), True, [
        (lambda v: v["d1"] >= v["d"], "the pin (d1) must be at least as wide as its size (d)"),
        (lambda v: v["d1"] > 2 * v["s"], "the wall (s) must leave a hole in the pin (d1)")]),
    "bearing": (("d", "D", "B"), False, [
        (lambda v: v["D"] > v["d"], "the outside (D) must be wider than the bore (d)")]),
    "insert": (("d", "D", "l"), False, [
        (lambda v: v["D"] > v["d"], "the outside (D) must be wider than the thread (d)")]),
}
SCREWS = ("socket_head_screw", "countersunk_screw", "button_head_screw", "pan_head_cross", "countersunk_cross",
          "cheese_head_torx", "hex_head_screw", "hex_head_bolt", "set_screw_flat", "set_screw_cone", "set_screw_cup")                # come out head (or socket) first


def has_length(shape) -> bool:
    return SHAPES[shape][1]


def size_problem(shape, values) -> str:
    """What is wrong with the numbers `values` ({dim: mm}) for a part of the shape ("" if nothing)."""
    if not all(values[k] > 0 for k in SHAPES[shape][0]):
        return "every size must be more than 0"
    return next((msg for ok, msg in SHAPES[shape][2] if not ok(values)), "")


# --------------------------------------------------------------------------- reading a library
def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _names(fid, raw):
    names = raw.get("label_translations") or {}
    if not isinstance(names, dict) or not all(isinstance(k, str) and k and isinstance(v, str) and v.strip()
                                              for k, v in names.items()):
        raise LibraryError(f"{fid}: label_translations must give a name for each language code")
    return {k: v.strip() for k, v in names.items()}


def _lengths(fid, raw, sizes):
    lengths = raw.get("lengths")
    if not isinstance(lengths, list) or not lengths or not all(_is_number(L) and L > 0 for L in lengths):
        raise LibraryError(f"{fid}: lengths must be a list of lengths in mm")
    ranges = raw.get("length_ranges") or {}
    if not isinstance(ranges, dict):
        raise LibraryError(f"{fid}: length_ranges must give [shortest, longest] for a size")
    out = {}
    for size, rng in ranges.items():
        if size not in sizes:
            raise LibraryError(f"{fid}: length_ranges has a size {size!r} the family hasn't got")
        if not (isinstance(rng, list) and len(rng) == 2 and all(_is_number(L) for L in rng) and 0 < rng[0] <= rng[1]):
            raise LibraryError(f"{fid} {size}: its length range must be [shortest, longest]")
        if not any(rng[0] <= L <= rng[1] for L in lengths):
            raise LibraryError(f"{fid} {size}: none of the lengths is in its range")
        out[size] = (float(rng[0]), float(rng[1]))
    return sorted(float(L) for L in set(lengths)), out


def read_family(raw):
    """A family as the rest of FreeShape uses it, from its form in a library file: {id, label, standard, shape,
    name, color, default, dims: (names), sizes: {name: {dim: value}}, lengths: [..] or None, length_ranges:
    {size: (shortest, longest)}}, and label_translations if it has any."""
    if not isinstance(raw, dict):
        raise LibraryError("A family must be an object")
    fid = raw.get("id")
    if not isinstance(fid, str) or not fid:
        raise LibraryError("A family needs an id")
    shape = raw.get("shape")
    if shape not in SHAPES:
        raise LibraryError(f"{fid}: unknown shape {shape!r}; it must be one of {', '.join(SHAPES)}")
    need = SHAPES[shape][0]
    dims = raw.get("dims")
    if not isinstance(dims, list) or sorted(dims) != sorted(need):
        raise LibraryError(f"{fid}: dims must be {', '.join(need)} (in any order): what a {shape} is drawn from")
    sizes = {}
    for row in raw.get("sizes") or []:
        if not isinstance(row, list) or len(row) != len(dims) + 1 or not isinstance(row[0], str) or not row[0]:
            raise LibraryError(f"{fid}: a size is its name and {len(dims)} numbers ({', '.join(dims)}): {row!r}")
        if not all(_is_number(v) for v in row[1:]):
            raise LibraryError(f"{fid} {row[0]}: its sizes must be numbers")
        if row[0] in sizes:
            raise LibraryError(f"{fid}: the size name {row[0]!r} is used twice")
        values = {k: float(v) for k, v in zip(dims, row[1:])}
        broken = size_problem(shape, values)
        if broken:
            raise LibraryError(f"{fid} {row[0]}: {broken}")
        sizes[row[0]] = values
    if not sizes:
        raise LibraryError(f"{fid}: a family needs at least one size")
    lengths, ranges = _lengths(fid, raw, sizes) if has_length(shape) else (None, {})
    color = raw.get("color", list(DEFAULT_COLOR))
    if not (isinstance(color, list) and len(color) == 3 and all(_is_number(c) and 0 <= c <= 1 for c in color)):
        raise LibraryError(f"{fid}: color must be [red, green, blue], each from 0 to 1")
    standard = str(raw.get("standard") or "")
    template = raw.get("name") or ("{standard} {size} × {length}" if has_length(shape) else "{standard} {size}")
    if not isinstance(template, str):
        raise LibraryError(f"{fid}: name must be text")
    first = next(iter(sizes))
    try:
        _name(template, dict(label=str(raw.get("label") or fid), standard=standard), first, sizes[first],
              lengths[0] if lengths else None)
    except (KeyError, IndexError, ValueError):
        known = ", ".join("{%s}" % k for k in ("label", "standard", "size") + (("length",) if lengths else ())
                          + tuple(dims))
        raise LibraryError(f"{fid}: name can use {known}: {template!r}") from None
    default = raw.get("default")
    out = dict(id=fid, label=str(raw.get("label") or fid), standard=standard, shape=shape, name=template,
               color=tuple(float(c) for c in color), default=default if default in sizes else first,
               dims=tuple(dims), sizes=sizes, lengths=lengths, length_ranges=ranges)
    names = _names(fid, raw)
    if names:
        out["label_translations"] = names
    return out


def read_library(data):
    """{family id: family} from a library file's content, in the file's order."""
    if not isinstance(data, dict) or not isinstance(data.get("families"), list):
        raise LibraryError('A standard parts library is an object with a "families" list')
    out = {}
    for raw in data["families"]:
        fam = read_family(raw)
        if fam["id"] in out:
            raise LibraryError(f"The family id {fam['id']!r} is used twice")
        out[fam["id"]] = fam
    return out


def load_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise LibraryError(f"{os.path.basename(path)} can't be read: {e}") from None
    return read_library(data)


# --------------------------------------------------------------------------- writing a library
def _number(v):
    return int(v) if float(v).is_integer() else float(v)


def family_data(fam):
    """A family in its form in a library file (what read_family() reads)."""
    out = dict(id=fam["id"], label=fam["label"])
    if fam.get("label_translations"):
        out["label_translations"] = dict(fam["label_translations"])
    out.update(standard=fam["standard"], shape=fam["shape"])
    if fam["name"] != ("{standard} {size} × {length}" if fam["lengths"] is not None else "{standard} {size}"):
        out["name"] = fam["name"]
    out.update(color=[_number(c) for c in fam["color"]], default=fam["default"], dims=list(fam["dims"]))
    if fam["lengths"] is not None:
        out["lengths"] = [_number(L) for L in fam["lengths"]]
    if fam["length_ranges"]:
        out["length_ranges"] = {k: [_number(a), _number(b)] for k, (a, b) in fam["length_ranges"].items()}
    out["sizes"] = [[name] + [_number(values[k]) for k in fam["dims"]] for name, values in fam["sizes"].items()]
    return out


def library_data(fams):
    """A library file's content for the families `fams` ({id: family}, or a list of them)."""
    fams = list(fams.values()) if isinstance(fams, dict) else list(fams)
    return {"version": 1, "families": [family_data(f) for f in fams]}


def library_text(data):
    """A library file's content as it is written: a family's head on a line, then a size to a line, so the tables
    read and compare well."""
    out = ["{", f' "version": {json.dumps(data["version"])},', ' "families": [']
    for i, fam in enumerate(data["families"]):
        head = {k: v for k, v in fam.items() if k != "sizes"}
        out.append("  " + json.dumps(head, ensure_ascii=False)[:-1] + ', "sizes": [')
        out += ["   " + json.dumps(row, ensure_ascii=False) + ("," if j < len(fam["sizes"]) - 1 else "")
                for j, row in enumerate(fam["sizes"])]
        out.append("  ]}" + ("," if i < len(data["families"]) - 1 else ""))
    return "\n".join(out + [" ]", "}"]) + "\n"


def save_file(path, fams):
    """Write the families `fams` as a library file. They are checked first: LibraryError if they wouldn't be read
    back."""
    data = library_data(fams)
    read_library(data)
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(library_text(data))
        os.replace(tmp, path)                           # (the file is never left half written)
    except OSError as e:
        raise LibraryError(f"{os.path.basename(path)} can't be written: {e}") from None


RANGE = ("shortest", "longest")                # (a size table's columns for its length range)


def sizes_csv(fam) -> str:
    """A family's size table as CSV: the headings (name, its dims and, for parts with a length, shortest and
    longest), then a row for each size. A size without a length range has those two cells empty."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    lengths = fam["lengths"] is not None
    w.writerow(["name"] + list(fam["dims"]) + (list(RANGE) if lengths else []))
    for name, values in fam["sizes"].items():
        rng = fam["length_ranges"].get(name)
        w.writerow([name] + ["%g" % values[k] for k in fam["dims"]]
                   + ((["%g" % x for x in rng] if rng else ["", ""]) if lengths else []))
    return out.getvalue()


def read_sizes_csv(text, dims, lengths=False):
    """The rows of a size table in CSV, as text cells: [name, a cell for each of `dims` in their order] and, with
    `lengths`, the shortest and longest length ("" where the file hasn't got them). The first row names the columns:
    the size's name first, then the dims (and shortest and longest, which may be left out) in any order. Columns may
    be separated by commas, semicolons or tabs. LibraryError if the columns aren't these."""
    lines = [ln for ln in text.lstrip("\ufeff").splitlines() if ln.strip(" ;,\t")]
    if not lines:
        raise LibraryError("The file has no size table")
    sep = max(";\t,", key=lines[0].count)
    table = [[c.strip() for c in row] for row in csv.reader(lines, delimiter=sep)]
    cols = table[0][1:]
    while cols and not cols[-1]:
        cols.pop()
    known = list(dims) + (list(RANGE) if lengths else [])
    lower = {d.lower(): d for d in known}
    cols = [lower.get(c.lower(), c) for c in cols]          # (a spreadsheet may have changed the capitals)
    wrong = [c for c in cols if c not in known] or [c for c in cols if cols.count(c) > 1]
    missing = [d for d in dims if d not in cols]
    if wrong or missing:
        raise LibraryError(f"The first row must name the columns: {', '.join(['name'] + known)}"
                           + (f" (it has {wrong[0]!r})" if wrong else f" (it has no {missing[0]})"))
    rows = []
    for row in table[1:]:
        row = row + [""] * (len(cols) + 1 - len(row))
        if any(row[len(cols) + 1:]):
            raise LibraryError(f"A row has more cells than the first row names: {sep.join(row)}")
        rows.append([row[0]] + [row[1 + cols.index(c)] if c in cols else "" for c in known])
    return rows


# --------------------------------------------------------------------------- the library in use
_builtin = None
_user = (None, {}, "")              # (what was read: (path, time changed, size); its families; what is wrong with it)


def builtin():
    """The library FreeShape comes with."""
    global _builtin
    if _builtin is None:
        _builtin = load_file(BUILTIN)
    return _builtin


def user_path() -> str:
    """Where your own library is: $FREESHAPE_STDPARTS, or stdparts.json in FreeShape's data folder."""
    env = os.environ.get("FREESHAPE_STDPARTS")
    if env:
        return env
    base = None
    try:
        from PySide6.QtCore import QStandardPaths
        g = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        base = os.path.join(g, "FreeShape") if g else None
    except Exception:
        pass
    return os.path.normpath(os.path.join(base or os.path.expanduser("~/.freeshape"), "stdparts.json"))


def _read_user():
    """Your own library's families, read again if the file has changed. A file that can't be used gives none, and
    user_error() says why."""
    global _user
    path = user_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _user[0]:
        fams, error = {}, ""
        if stamp[1] is not None:
            try:
                fams = load_file(path)
            except LibraryError as e:
                error = str(e)
        _user = (stamp, fams, error)
    return _user[1]


def user():
    """{family id: family}: the families of your own library."""
    return _read_user()


def save_user(fams):
    """Make `fams` your own library. With no families the file is taken away: the built-in library alone."""
    global _user
    path = user_path()
    if fams:
        save_file(path, fams)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            raise LibraryError(f"{os.path.basename(path)} can't be removed: {e}") from None
    _user = (None, {}, "")                              # (read it again, even if written within the clock's tick)


def user_error() -> str:
    """What is wrong with your own library's file ("" if nothing: it is used, or there isn't one)."""
    _read_user()
    return _user[2]


def families():
    """{family id: family}: every family offered, in the order they are listed. The built-in ones, each replaced by
    yours of the same id if there is one, then the rest of yours."""
    own = _read_user()
    if not own:
        return builtin()
    out = {fid: own.get(fid, fam) for fid, fam in builtin().items()}
    out.update({fid: fam for fid, fam in own.items() if fid not in out})
    return out


def shown_label(fam) -> str:
    """The family's name as it is listed, in the interface's language: from its label_translations, or for a
    built-in family without one, from the interface's translations. One of yours (or a built-in one you renamed)
    without a name for the language is shown as it is written."""
    code = language()
    if code != SOURCE:
        names = fam.get("label_translations") or {}
        for c in (code, code.split("_")[0]):
            if names.get(c):
                return names[c]
    own = builtin().get(fam["id"])
    return tr(fam["label"]) if own is not None and own["label"] == fam["label"] else fam["label"]


def lengths_for(family, size):
    """The lengths offered for a part of this family and size: those in its length range if it has one, else those
    from 1.5 to 12 times its diameter (at least up to 20); None for parts without a length."""
    return offered_lengths(families()[family], size)


def offered_lengths(fam, size):
    """lengths_for() of a family that may not be in the library (one being changed in the library window)."""
    lens = fam["lengths"]
    if lens is None:
        return None
    if size in fam["length_ranges"]:
        lo, hi = fam["length_ranges"][size]
        return [L for L in lens if lo <= L <= hi]
    d = fam["sizes"][size]["d"]
    ok = [L for L in lens if 1.5 * d <= L <= max(12 * d, 20)]
    return ok or lens


def _name(template, fam, size, values, length):
    fields = {k: _g(v) for k, v in values.items()}
    fields.update(label=fam["label"], standard=fam["standard"], size=size)
    if length is not None:
        fields["length"] = _g(length)
    return string.Formatter().vformat(template, (), fields).strip()


def spec(family, size, length=None):
    """The source of a part of the library's family and size: what an assembly keeps, with a copy of its size."""
    fam = families().get(family)
    if fam is None:
        raise K.KernelError(f"The standard parts library has no family “{family}”")
    return family_spec(fam, size, length)


def family_spec(fam, size, length=None):
    """spec() of a family that may not be in the library (one being changed in the library window)."""
    if size not in fam["sizes"]:
        raise K.KernelError(f"{fam['label']} has no size {size}")
    if has_length(fam["shape"]) and not length:
        raise K.KernelError("Choose a length")
    values = fam["sizes"][size]
    out = {"kind": "std", "family": fam["id"], "size": size}
    if has_length(fam["shape"]):
        out["length"] = float(length)
    out.update(shape=fam["shape"], dims={k: _number(v) for k, v in values.items()},
               name=_name(fam["name"], fam, size, values, out.get("length")), color=list(fam["color"]))
    return out


def _full(spec_):
    """The spec with its copy of the size: its own if it has one, else the library's."""
    if spec_.get("shape") in SHAPES and isinstance(spec_.get("dims"), dict):
        return spec_
    return {**spec(spec_.get("family"), spec_.get("size"), spec_.get("length")), **spec_}


def name(spec_):
    return _full(spec_)["name"]


def color(spec_):
    return tuple(_full(spec_).get("color") or DEFAULT_COLOR)


def is_screw(spec_) -> bool:
    """Is it a screw or bolt (one that comes out of its hole head first in an exploded view)?"""
    try:
        return _full(spec_)["shape"] in SCREWS
    except K.KernelError:
        return False


def check(spec_):
    full = _full(spec_)
    shape, dims = full["shape"], full["dims"]
    if set(dims) != set(SHAPES[shape][0]) or not all(_is_number(v) for v in dims.values()):
        raise K.KernelError(f"A {shape} needs the sizes {', '.join(SHAPES[shape][0])}")
    broken = size_problem(shape, dims)
    if broken:
        raise K.KernelError(f"{full.get('name') or shape}: {broken}")
    if has_length(shape) and not (_is_number(full.get("length")) and full["length"] > 0):
        raise K.KernelError("Choose a length")
    return full


def thread_length(d, length):
    """How far an ISO 4014 bolt of diameter d is threaded from its tip (the standard's reference length b)."""
    return 2 * d + (6 if length <= 125 else 12 if length <= 200 else 25)


# --------------------------------------------------------------------------- solids
def _prism(pts, z0, h):
    """A straight prism from a polygon in XY, from z0 up h."""
    from OCP.BRepBuilderAPI import BRepBuilderAPI_MakePolygon, BRepBuilderAPI_MakeFace
    from OCP.BRepPrimAPI import BRepPrimAPI_MakePrism
    from OCP.gp import gp_Pnt, gp_Vec
    poly = BRepBuilderAPI_MakePolygon()
    for x, y in pts:
        poly.Add(gp_Pnt(float(x), float(y), float(z0)))
    poly.Close()
    face = BRepBuilderAPI_MakeFace(poly.Wire(), True).Face()
    return BRepPrimAPI_MakePrism(face, gp_Vec(0, 0, float(h))).Shape()


def _hex_prism(af, h, z0=0.0, turn=0.0):
    """A hexagon prism, `af` across the flats, from z0 up h."""
    r = af / math.sqrt(3)                               # corner radius
    pts = [(r * math.cos(math.radians(60 * i + turn)), r * math.sin(math.radians(60 * i + turn)))
           for i in range(6)]
    return _prism(pts, z0, h)


def _cross(m, p, top):
    """A cross recess: two slots m / 4 wide, m long at `top` and coming to a point p below it."""
    w = m / 4
    slots = K.fuse(_box(-m / 2, -w / 2, top - p, m / 2, w / 2, top + 1),
                   _box(-w / 2, -m / 2, top - p, w / 2, m / 2, top + 1))
    return K.common(slots, K.fuse(_cone(0, m / 2, top - p, p), K.cylinder((0, 0, top - 0.001), (0, 0, 1), m / 2, 1)))


def _star_prism(A, B, h, z0=0.0):
    """A hexalobular socket, simplified: a six-pointed star A across its points and B across between them."""
    pts = [((A if i % 2 == 0 else B) / 2 * math.cos(math.radians(30 * i)),
            (A if i % 2 == 0 else B) / 2 * math.sin(math.radians(30 * i))) for i in range(12)]
    return _prism(pts, z0, h)


def _glued(a, b):
    """a and b fused, their faces left as they are: K.fuse would make the bolt's shank and its thread, the same
    diameter, one face, and the line where the thread ends would be gone."""
    from OCP.BRepAlgoAPI import BRepAlgoAPI_Fuse
    op = BRepAlgoAPI_Fuse(a, b)
    if not op.IsDone():
        raise K.KernelError("Boolean operation failed")
    return op.Shape()


def _cone(r0, r1, z0, h):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeCone
    from OCP.gp import gp_Ax2, gp_Pnt, gp_Dir
    return BRepPrimAPI_MakeCone(gp_Ax2(gp_Pnt(0, 0, z0), gp_Dir(0, 0, 1)), r0, r1, h).Shape()


def _sphere(z, r):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeSphere
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeSphere(gp_Pnt(0, 0, z), r).Shape()


def _box(x0, y0, z0, x1, y1, z1):
    from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox
    from OCP.gp import gp_Pnt
    return BRepPrimAPI_MakeBox(gp_Pnt(x0, y0, z0), gp_Pnt(x1, y1, z1)).Shape()


def _set_screw(v, L, point, point_len):
    """A set screw: its socket end on z = 0, its point (a solid from z = -L up point_len) at the bottom."""
    d, Z = v["d"], (0, 0, 1)
    t = v["t2"] if v["t2"] + point_len < L else v["t1"]
    if t + point_len >= L:
        raise K.KernelError(f"A {_g(L)} mm long screw is too short for its socket and point")
    body = K.fuse(K.cylinder((0, 0, point_len - L), Z, d / 2, L - point_len), point)
    return K.cut(body, _hex_prism(v["s"], t + 0.01, -t))


def _circlip(v, outward):
    """A retaining ring: the ring b wide on the d3 circle (outside it for a shaft's, inside for a bore's), its
    open end at -Y between two lugs a high, each with a hole d5."""
    r, b, a, s, d5 = v["d3"] / 2, v["b"], v["a"], v["s"], v["d5"]
    Z = (0, 0, 1)

    def annulus(r0, r1):
        return K.cut(K.cylinder((0, 0, 0), Z, r1, s), K.cylinder((0, 0, -1), Z, r0, s + 2))

    ring, lugs = (annulus(r, r + b), annulus(r, r + a)) if outward else (annulus(r - b, r), annulus(r - a, r))
    gap, w = d5, 2 * d5
    lug_box = K.fuse(_box(-gap / 2 - w, -r - a - 1, -1, -gap / 2, 0, s + 1),
                     _box(gap / 2, -r - a - 1, -1, gap / 2 + w, 0, s + 1))
    solid = K.fuse(ring, K.common(lugs, lug_box))
    solid = K.cut(solid, _box(-gap / 2, -r - a - 1, -1, gap / 2, 0, s + 1))
    rc = r + a / 2 + b / 4 if outward else r - a / 2 - b / 4      # the holes: in the lugs, clear of the ring
    for x in (-gap / 2 - w / 2, gap / 2 + w / 2):
        solid = K.cut(solid, K.cylinder((x, -math.sqrt(max(rc * rc - x * x, 0)), -1), Z, d5 / 2, s + 2))
    return solid


_CACHE: dict = {}


def build(spec_):
    """The solid for a standard part spec (cached)."""
    full = check(spec_)
    shape, v = full["shape"], {k: float(x) for k, x in full["dims"].items()}
    L = float(full.get("length") or 0)
    key = (shape, tuple(sorted(v.items())), L)
    if key in _CACHE:
        return _CACHE[key]
    Z = (0, 0, 1)
    if shape == "socket_head_screw":
        d, dk, k, s, t = v["d"], v["dk"], v["k"], v["s"], v["t"]
        solid = K.fuse(K.cylinder((0, 0, 0), Z, dk / 2, k), K.cylinder((0, 0, -L), Z, d / 2, L))
        solid = K.cut(solid, _hex_prism(s, t + 0.01, k - t))
    elif shape == "countersunk_screw":
        d, dk, s, t = v["d"], v["dk"], v["s"], v["t"]
        k = (dk - d) / 2                                # 90° head
        head = _cone(d / 2, dk / 2, -k, k)
        solid = K.fuse(head, K.cylinder((0, 0, -L), Z, d / 2, L - k))
        solid = K.cut(solid, _hex_prism(s, t + 0.01, -t))
        # countersunk screws sit with the top of the head on z = 0 (flush in the part)
    elif shape == "pan_head_cross":
        d, dk, k, rf = v["d"], v["dk"], v["k"], v["rf"]
        head = K.common(_sphere(k - rf, rf), K.cylinder((0, 0, 0), Z, dk / 2, k))
        solid = K.fuse(head, K.cylinder((0, 0, -L), Z, d / 2, L))
        solid = K.cut(solid, _cross(v["m"], v["p"], k))
    elif shape == "countersunk_cross":
        d, dk, k = v["d"], v["dk"], v["k"]
        c = (dk - d) / 2                                 # the 90° cone; above it the head's edge is flat
        head = _cone(d / 2, dk / 2, -k, c)
        if k - c > 1e-9:
            head = K.fuse(head, K.cylinder((0, 0, -k + c - 0.001), Z, dk / 2, k - c + 0.001))
        solid = K.fuse(head, K.cylinder((0, 0, -L), Z, d / 2, L - k + 0.001))
        solid = K.cut(solid, _cross(v["m"], v["p"], 0))
        # like the other countersunk screws: the top of the head on z = 0, the length overall
    elif shape == "cheese_head_torx":
        d, dk, k = v["d"], v["dk"], v["k"]
        solid = K.fuse(K.cylinder((0, 0, 0), Z, dk / 2, k), K.cylinder((0, 0, -L), Z, d / 2, L))
        solid = K.cut(solid, _star_prism(v["A"], v["B"], v["t"] + 0.01, k - v["t"]))
    elif shape == "button_head_screw":
        d, dk, k, s, t = v["d"], v["dk"], v["k"], v["s"], v["t"]
        R = _dome(dk, k)
        head = K.common(_sphere(k - R, R), K.cylinder((0, 0, 0), Z, dk / 2, k))
        solid = K.fuse(head, K.cylinder((0, 0, -L), Z, d / 2, L))
        solid = K.cut(solid, _hex_prism(s, t + 0.01, k - t))
    elif shape == "set_screw_flat":
        c = (v["d"] - v["dp"]) / 2                       # 45° down to the flat
        solid = _set_screw(v, L, _cone(v["dp"] / 2, v["d"] / 2, -L, c), c)
    elif shape == "set_screw_cone":
        c = (v["d"] - v["dt"]) / 2                       # 90° cone
        solid = _set_screw(v, L, _cone(v["dt"] / 2, v["d"] / 2, -L, c), c)
    elif shape == "set_screw_cup":
        c = (v["d"] - v["dz"]) / 2                       # 45° down to the cup's rim, the cup a 120° cone in it
        rz = v["dz"] / 2
        cup = K.cut(_cone(rz, v["d"] / 2, -L, c), _cone(rz, 0, -L - 0.001, rz / math.tan(math.radians(60)) + 0.001))
        solid = _set_screw(v, L, cup, c)
    elif shape == "hex_head_screw":
        solid = K.fuse(_hex_prism(v["s"], v["k"]), K.cylinder((0, 0, -L), Z, v["d"] / 2, L))
    elif shape == "hex_head_bolt":
        d = v["d"]
        b = thread_length(d, L)
        if b >= L:                                      # (threaded all the way: no shank to show)
            solid = K.fuse(_hex_prism(v["s"], v["k"]), K.cylinder((0, 0, -L), Z, d / 2, L))
        else:
            head = K.fuse(_hex_prism(v["s"], v["k"]), K.cylinder((0, 0, b - L), Z, d / 2, L - b))
            solid = _glued(head, K.cylinder((0, 0, -L), Z, d / 2, b))
    elif shape == "hex_nut":
        solid = K.cut(_hex_prism(v["s"], v["m"]), K.cylinder((0, 0, -1), Z, v["d"] / 2, v["m"] + 2))
    elif shape == "nyloc_nut":
        d, s, m, h = v["d"], v["s"], v["m"], v["h"]
        body = K.fuse(_hex_prism(s, m), K.cylinder((0, 0, 0), Z, s / 2, h))
        solid = K.cut(body, K.cylinder((0, 0, -1), Z, d / 2, h + 2))
    elif shape == "flange_nut":
        d, s, m, dc, c = v["d"], v["s"], v["m"], v["dc"], v["c"]
        body = K.fuse(K.cylinder((0, 0, 0), Z, dc / 2, c), _hex_prism(s, m))
        solid = K.cut(body, K.cylinder((0, 0, -1), Z, d / 2, m + 2))
    elif shape == "cap_nut":
        d, s, m, h, dk, t = v["d"], v["s"], v["m"], v["h"], v["dk"], v["t"]
        c = h - dk / 2                                   # the dome's centre
        dome = K.common(_sphere(c, dk / 2), K.cylinder((0, 0, c), Z, dk / 2, dk / 2))
        body = K.fuse(_hex_prism(s, m), dome)
        if c - m > 1e-9:
            body = K.fuse(body, K.cylinder((0, 0, m - 0.001), Z, dk / 2, c - m + 0.002))
        solid = K.cut(body, K.cylinder((0, 0, -1), Z, d / 2, t + 1))
    elif shape == "square_nut":
        d, s, m = v["d"], v["s"], v["m"]
        solid = K.cut(_box(-s / 2, -s / 2, 0, s / 2, s / 2, m), K.cylinder((0, 0, -1), Z, d / 2, m + 2))
    elif shape == "spring_washer":
        d1, b, s = v["d1"], v["b"], v["s"]
        ring = K.cut(K.cylinder((0, 0, 0), Z, d1 / 2 + b, s), K.cylinder((0, 0, -1), Z, d1 / 2, s + 2))
        solid = K.cut(ring, _box(0, -s / 2, -1, d1 / 2 + b + 1, s / 2, s + 1))
    elif shape in ("circlip_external", "circlip_internal"):
        solid = _circlip(v, shape == "circlip_external")
    elif shape == "parallel_key":
        b, h = v["b"], v["h"]
        if L <= b:
            raise K.KernelError(f"A key {_g(b)} mm wide must be longer than {_g(b)} mm")
        solid = _box(-L / 2 + b / 2, -b / 2, 0, L / 2 - b / 2, b / 2, h)
        for x in (-L / 2 + b / 2, L / 2 - b / 2):                 # form A: round ends
            solid = K.fuse(solid, K.cylinder((x, 0, 0), Z, b / 2, h))
    elif shape == "split_pin":
        d, b, c = v["d"], v["b"], v["c"]
        Y = (0, 1, 0)
        zc = b - c / 2                                   # the centre of the eye's round end

        def stadium(w, z0, grow):
            return K.fuse(_box(-w / 2, -d / 2 - grow, z0, w / 2, d / 2 + grow, zc),
                          K.cylinder((0, -d / 2 - grow, zc), Y, w / 2, d + 2 * grow))

        eye = K.cut(stadium(c, 0, 0), stadium(c - d, d / 2, 1))
        legs = K.cylinder((0, 0, -L), (0, 0, 1), d / 2, L + 0.001)
        legs = K.cut(legs, _box(-d / 20, -d, -L - 1, d / 20, d, 0))     # the two half-round legs
        solid = K.fuse(eye, legs)
    elif shape == "spring_pin":
        d1, s = v["d1"], v["s"]
        tube = K.cut(K.cylinder((0, 0, 0), Z, d1 / 2, L), K.cylinder((0, 0, -1), Z, d1 / 2 - s, L + 2))
        solid = K.cut(tube, _box(0, -s / 2, -1, d1 / 2 + 1, s / 2, L + 1))
    elif shape == "washer":
        d1, d2, h = v["d1"], v["d2"], v["h"]
        solid = K.cut(K.cylinder((0, 0, 0), Z, d2 / 2, h), K.cylinder((0, 0, -1), Z, d1 / 2, h + 2))
    elif shape == "pin":
        solid = K.cylinder((0, 0, 0), Z, v["d"] / 2, L)
    elif shape == "bearing":
        d, D, B = v["d"], v["D"], v["B"]
        ring = K.cut(K.cylinder((0, 0, 0), Z, D / 2, B), K.cylinder((0, 0, -1), Z, d / 2, B + 2))
        # the shields between the rings, set in a little on both sides, so it reads as a bearing
        rin, rout = d / 2 + (D - d) * 0.2, D / 2 - (D - d) * 0.16
        dep = min(0.3, B * 0.05)
        for z0 in (-1.0, B - dep):
            groove = K.cut(K.cylinder((0, 0, z0), Z, rout, dep + 1), K.cylinder((0, 0, z0 - 1), Z, rin, dep + 3))
            ring = K.cut(ring, groove)
        solid = ring
    elif shape == "insert":
        d, od, ln = v["d"], v["D"], v["l"]
        body = K.cylinder((0, 0, 0), Z, od / 2, ln)
        for z0 in (ln * 0.25, ln * 0.6):                # knurl bands
            band = K.cut(K.cylinder((0, 0, z0), Z, od / 2 + 1, ln * 0.12),
                         K.cylinder((0, 0, z0 - 1), Z, od / 2 - 0.25, ln * 0.12 + 2))
            body = K.cut(body, band)
        solid = K.cut(body, K.cylinder((0, 0, -1), Z, d / 2, ln + 2))
    else:
        raise K.KernelError(f"Unknown standard part shape “{shape}”")
    if len(_CACHE) > 200:
        _CACHE.clear()
    _CACHE[key] = solid
    return solid
