"""The material library: what parts are made of and the coatings on them, with each property's value and where it
comes from.

A library file is an object with a list of materials, a list of coatings and a list of the sources their values
come from:

    {"version": 1,
     "materials": [{"id": "s235jr", "name": "Structural steel S235JR", "group": "steel",
                    "designation": "S235JR / 1.0038", "standard": "EN 10025-2", "color": [0.55, 0.57, 0.6],
                    "properties": {"density": {"value": 7.85, "kind": "nominal", "condition": "...",
                                               "quote": "...", "source": "s2"},
                                   "yield": {"value": 235, "kind": "min", ...},
                                   "tensile": {"value": [360, 510], "kind": "range", ...},
                                   "melting": null, ...},
                    "more": {"G": {...}, ...}, "notes": "..."}],
     "coatings": [{"id": "hot_dip_galvanizing", "name": "Hot-dip galvanizing", "standard": "ISO 1461:2022",
                   "substrates": ["steel", "cast_iron"], "color": [0.62, 0.65, 0.67], "appearance": "...",
                   "properties": {"thickness": {...}, "density": {...}, "mass_per_area": null},
                   "classes": [{"designation": "steel > 6 mm", "properties": {"thickness": {...},
                                                                               "mass_per_area": {...}}}, ...]}],
     "sources": [{"id": "s2", "url": "https://...", "what": "EN 1993-1-1:2005 ..."}]}

A material's `properties` holds the ones FreeShape works with (PROPERTIES, in their units there); null where no
trustworthy value is known. Only `density` is needed: a part's mass comes from it. `more` holds any other property
its sources give, as they give it (a number, a range, or words such as "> 380 °C"). A property's `kind` (KINDS)
says what sort of number it is: a standard's nominal value or its minimum, a producer's typical value, a range
([lowest, highest]), or one derived from published ones (its `condition` says how). `quote` is what its source
says, `source` the id of the source in the file's list. A material may also have `aliases` (other names it is known
by), `name_translations` (its name in other languages, by the interface's language code, as in the profile
library) and `notes`.

A coating (a surface treatment with a published standard) says which groups of materials it is for (`substrates`),
its colour (null: the part keeps its own — a powder coat or a paint is the colour you choose) and its properties
(COATING_PROPERTIES: thickness, density, mass per area). Its `classes` are the grades its standard gives (Fe/Zn 8,
AA 15 …), each with its own properties where they differ. A coating's mass on a part is its area times its mass per
area: the class's, or the coating's, or else thickness × density (mass_per_area()).

The built-in library, assets/materials.json, was gathered from standards (EN 1993-1-1, EN 10025-2, EN 10088,
EN 485-2, EN 755-2, EN 338, ISO 1461, ISO 2081, ISO 7599 ...) and from producers' and industry bodies' data sheets;
plastics and printing materials have no standard values, so theirs are the producers' typical ones, and their
Poisson's ratios typical values from reference works. Your own library is a file of the same form, materials.json
in FreeShape's data folder (user_path()): a material or coating in it with the id of a built-in one takes its
place; any other is added after the built-in ones. The file is read again whenever it has changed.
"""
from __future__ import annotations

import json
import os

from .i18n import SOURCE, N_, language, tr

BUILTIN = os.path.join(os.path.dirname(__file__), "assets", "materials.json")

GROUPS = {"steel": N_("Steel"), "cast_iron": N_("Cast iron"), "stainless": N_("Stainless steel"),
          "aluminium": N_("Aluminium"), "magnesium": N_("Magnesium"), "copper": N_("Copper alloys"),
          "zinc": N_("Zinc alloys"), "nickel": N_("Nickel alloys"), "titanium": N_("Titanium"),
          "timber": N_("Timber"), "plastic": N_("Plastics"), "printing": N_("3D printing"),
          "other": N_("Other")}

# (key, name, unit): the properties FreeShape works with, in these units
PROPERTIES = [("density", N_("Density"), "g/cm³"),
              ("E", N_("Young's modulus"), "MPa"),
              ("nu", N_("Poisson's ratio"), ""),
              ("yield", N_("Yield strength"), "MPa"),
              ("tensile", N_("Tensile strength"), "MPa"),
              ("elongation", N_("Elongation at break"), "%"),
              ("k", N_("Thermal conductivity"), "W/(m·K)"),
              ("alpha", N_("Thermal expansion"), "10⁻⁶/K"),
              ("cp", N_("Specific heat"), "J/(kg·K)"),
              ("melting", N_("Melting point"), "°C")]
KEYS = [k for k, _, _ in PROPERTIES]

COATING_PROPERTIES = [("thickness", N_("Thickness"), "µm"),
                      ("density", N_("Density"), "g/cm³"),
                      ("mass_per_area", N_("Mass per area"), "g/m²")]
COATING_KEYS = [k for k, _, _ in COATING_PROPERTIES]

KINDS = {"nominal": N_("nominal"), "typical": N_("typical"), "min": N_("minimum"), "max": N_("maximum"),
         "range": N_("range"), "derived": N_("derived")}

_SIGNED = {"melting"}                                # (may be 0 or less; the others must be more than 0)
_LOWEST = {"yield", "tensile", "elongation"}         # (a range of these counts as its lowest: the safe side)
_EXTRA = ("print_orientation", "infill", "test_standard")


class LibraryError(ValueError):
    """A library file that can't be used; the message says what is wrong with it."""


def _is_number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and v == v and abs(v) != float("inf")


# --------------------------------------------------------------------------- reading a library
def _read_sources(raw):
    if raw is None:
        return {}
    if not isinstance(raw, list):
        raise LibraryError('"sources" must be a list')
    out = {}
    for s in raw:
        if not isinstance(s, dict) or not isinstance(s.get("id"), str) or not s["id"]:
            raise LibraryError("Each source needs an id")
        if s["id"] in out:
            raise LibraryError(f"The source id {s['id']!r} is used twice")
        out[s["id"]] = {"id": s["id"], "url": str(s.get("url") or ""), "what": str(s.get("what") or "")}
    return out


def read_property(where, key, raw, sources, core=None):
    """A property as FreeShape keeps it: {"value", "kind", and what of "condition", "quote", "source" it has} —
    the source as the source itself ({"id", "url", "what"}), so the material can move to another file — or None.
    A `core` property (one FreeShape works with) must be a number or a range, and more than 0 unless it may not be;
    any other may also be words."""
    core = (key in KEYS or key in COATING_KEYS) if core is None else core
    if raw is None:
        return None
    if _is_number(raw) or isinstance(raw, list):
        raw = {"value": raw}
    if not isinstance(raw, dict):
        raise LibraryError(f"{where}: {key} must be a number or an object with a value")
    v = raw.get("value")
    if v is None:
        return None
    kind = raw.get("kind") or ("range" if isinstance(v, list) else "typical")
    if kind not in KINDS:
        raise LibraryError(f"{where}: {key} has an unknown kind {kind!r} (one of {', '.join(KINDS)})")
    if isinstance(v, str) and not core:              # (a "more" property its source gives as words)
        nums = []
    elif isinstance(v, list):
        if len(v) != 2 or not all(_is_number(x) for x in v) or v[0] > v[1]:
            raise LibraryError(f"{where}: {key} must be a number or a range [lowest, highest]")
        nums = v
    elif _is_number(v):
        nums = [v]
    else:
        raise LibraryError(f"{where}: {key} must be a number or a range [lowest, highest]")
    if core and key not in _SIGNED and nums and min(nums) <= 0:
        raise LibraryError(f"{where}: {key} must be more than 0")
    if key == "nu" and core and max(nums) >= 0.5:
        raise LibraryError(f"{where}: Poisson's ratio must be less than 0.5")
    out = {"value": list(v) if isinstance(v, list) else v, "kind": kind}
    for f in ("condition", "quote"):
        if raw.get(f):
            out[f] = str(raw[f])
    src = raw.get("source")
    if isinstance(src, dict):
        out["source"] = {"id": str(src.get("id") or ""), "url": str(src.get("url") or ""),
                         "what": str(src.get("what") or "")}
    elif src:
        if src not in sources:
            raise LibraryError(f"{where}: {key} names a source {src!r} that isn't in the list of sources")
        out["source"] = dict(sources[src])
    return out


def _props(where, raw, keys, sources):
    """{key: property or None} for each of `keys`, from a "properties" object."""
    raw = raw or {}
    if not isinstance(raw, dict):
        raise LibraryError(f"{where}: properties must be an object")
    unknown = [k for k in raw if k not in keys]
    if unknown:
        raise LibraryError(f"{where}: unknown property {unknown[0]!r} (put it under \"more\")")
    return {k: read_property(where, k, raw.get(k), sources, core=True) for k in keys}


def _more(where, raw, sources):
    raw = raw or {}
    if not isinstance(raw, dict):
        raise LibraryError(f"{where}: more must be an object")
    return {k: p for k, p in ((k, read_property(where, k, v, sources, core=False)) for k, v in raw.items()) if p}


def _id_and_name(raw, what):
    if not isinstance(raw, dict):
        raise LibraryError(f"A {what} must be an object")
    xid = raw.get("id")
    if not isinstance(xid, str) or not xid.strip():
        raise LibraryError(f"A {what} needs an id")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise LibraryError(f"{xid}: a {what} needs a name")
    return xid, name


def _color(xid, raw, default):
    color = raw.get("color", default)
    if color is None and default is None:
        return None
    if not isinstance(color, list) or len(color) != 3 or not all(_is_number(c) and 0 <= c <= 1 for c in color):
        raise LibraryError(f"{xid}: color must be three numbers from 0 to 1")
    return [float(c) for c in color]


def _translations(xid, raw, out):
    names = raw.get("name_translations")
    if names:
        if not isinstance(names, dict) or not all(isinstance(v, str) for v in names.values()):
            raise LibraryError(f"{xid}: name_translations must map language codes to names")
        out["name_translations"] = dict(names)


def read_material(raw, sources=None):
    """A material as FreeShape keeps it, from its form in a library file; LibraryError if it can't be used."""
    sources = sources or {}
    mid, name = _id_and_name(raw, "material")
    group = raw.get("group") or "other"
    if group not in GROUPS:
        raise LibraryError(f"{mid}: unknown group {group!r} (one of {', '.join(GROUPS)})")
    props = _props(mid, raw.get("properties"), KEYS, sources)
    if props["density"] is None:
        raise LibraryError(f"{mid}: a material needs its density")
    out = {"id": mid, "name": name, "group": group, "designation": str(raw.get("designation") or ""),
           "standard": str(raw.get("standard") or ""), "aliases": [str(a) for a in raw.get("aliases") or []],
           "color": _color(mid, raw, [0.7, 0.7, 0.7]), "properties": props,
           "more": _more(mid, raw.get("more"), sources), "notes": str(raw.get("notes") or "")}
    _translations(mid, raw, out)
    for f in _EXTRA:
        if raw.get(f):
            out[f] = str(raw[f])
    return out


def read_coating(raw, sources=None):
    """A coating as FreeShape keeps it, from its form in a library file; LibraryError if it can't be used."""
    sources = sources or {}
    cid, name = _id_and_name(raw, "coating")
    subs = raw.get("substrates") or []
    if not isinstance(subs, list) or any(s not in GROUPS for s in subs):
        raise LibraryError(f"{cid}: substrates must be groups of materials (of {', '.join(GROUPS)})")
    classes = []
    for c in raw.get("classes") or []:
        if not isinstance(c, dict) or not isinstance(c.get("designation"), str) or not c["designation"].strip():
            raise LibraryError(f"{cid}: each class needs a designation")
        where = f"{cid} {c['designation']}"
        classes.append({"designation": c["designation"],
                        "properties": {k: p for k, p in _props(where, c.get("properties"), COATING_KEYS,
                                                               sources).items() if p},
                        "more": _more(where, c.get("more"), sources)})
    if len({c["designation"] for c in classes}) != len(classes):
        raise LibraryError(f"{cid}: a class designation is used twice")
    out = {"id": cid, "name": name, "standard": str(raw.get("standard") or ""), "substrates": list(subs),
           "color": _color(cid, raw, None), "appearance": str(raw.get("appearance") or ""),
           "properties": _props(cid, raw.get("properties"), COATING_KEYS, sources),
           "more": _more(cid, raw.get("more"), sources), "classes": classes,
           "notes": str(raw.get("notes") or "")}
    _translations(cid, raw, out)
    return out


def read_library(data):
    """{"materials": {id: material}, "coatings": {id: coating}} from a library file's content, in the file's
    order."""
    if not isinstance(data, dict) or not isinstance(data.get("materials", []), list) \
            or not isinstance(data.get("coatings", []), list) or not ("materials" in data or "coatings" in data):
        raise LibraryError('A material library is an object with a "materials" list and / or a "coatings" list')
    sources = _read_sources(data.get("sources"))
    out = {"materials": {}, "coatings": {}}
    for part, read in (("materials", read_material), ("coatings", read_coating)):
        for raw in data.get(part, []):
            x = read(raw, sources)
            if x["id"] in out[part]:
                raise LibraryError(f"The {part[:-1]} id {x['id']!r} is used twice")
            out[part][x["id"]] = x
    return out


def load_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise LibraryError(f"{os.path.basename(path)} can't be read: {e}") from None
    return read_library(data)


# --------------------------------------------------------------------------- writing a library
def _items(xs):
    return list(xs.values()) if isinstance(xs, dict) else list(xs or [])


def library_data(materials=(), coatings=()):
    """A library file's content for these materials and coatings ({id: …}, or lists of them): their sources
    gathered into the file's list."""
    sources, ids = [], {}

    def src(s):
        key = (s.get("url"), s.get("what"))
        if key not in ids:
            sid = s.get("id") or f"s{len(sources) + 1}"
            while sid in {x["id"] for x in sources}:
                sid += "'"
            ids[key] = sid
            sources.append({"id": sid, "url": s.get("url", ""), "what": s.get("what", "")})
        return ids[key]

    def prop(p):
        if p is None:
            return None
        out = {k: v for k, v in p.items() if k != "source"}
        if p.get("source"):
            out["source"] = src(p["source"])
        return out

    def props(ps):
        return {k: prop(p) for k, p in ps.items()}

    mats = []
    for m in _items(materials):
        d = {"id": m["id"], "name": m["name"]}
        if m.get("name_translations"):
            d["name_translations"] = dict(m["name_translations"])
        d.update(group=m["group"], designation=m["designation"], standard=m["standard"])
        if m["aliases"]:
            d["aliases"] = list(m["aliases"])
        d["color"] = list(m["color"])
        for f in _EXTRA:
            if m.get(f):
                d[f] = m[f]
        d["properties"] = props({k: m["properties"].get(k) for k in KEYS})
        if m["more"]:
            d["more"] = props(m["more"])
        if m["notes"]:
            d["notes"] = m["notes"]
        mats.append(d)
    coats = []
    for c in _items(coatings):
        d = {"id": c["id"], "name": c["name"]}
        if c.get("name_translations"):
            d["name_translations"] = dict(c["name_translations"])
        d.update(standard=c["standard"], substrates=list(c["substrates"]),
                 color=list(c["color"]) if c["color"] else None)
        if c["appearance"]:
            d["appearance"] = c["appearance"]
        d["properties"] = props({k: c["properties"].get(k) for k in COATING_KEYS})
        if c["more"]:
            d["more"] = props(c["more"])
        if c["classes"]:
            d["classes"] = [dict({"designation": k["designation"], "properties": props(k["properties"])},
                                 **({"more": props(k["more"])} if k["more"] else {})) for k in c["classes"]]
        if c["notes"]:
            d["notes"] = c["notes"]
        coats.append(d)
    out = {"version": 1, "materials": mats}
    if coats:
        out["coatings"] = coats
    out["sources"] = sources
    return out


def _entry_lines(x):
    """An entry of a library file: its head on a line, then a property (or a class) to a line."""
    head = {k: v for k, v in x.items() if k not in ("properties", "more", "classes", "notes")}
    out = ["  " + json.dumps(head, ensure_ascii=False)[:-1] + ","]
    parts = [p for p in ("properties", "more", "classes", "notes") if p in x]
    for part in parts:
        last = part == parts[-1]
        if part == "notes":
            out.append(f'   "notes": {json.dumps(x["notes"], ensure_ascii=False)}')
            continue
        if part == "classes":
            out.append('   "classes": [')
            out += ["    " + json.dumps(c, ensure_ascii=False) + ("," if j < len(x[part]) - 1 else "")
                    for j, c in enumerate(x[part])]
            out.append("   ]" + ("" if last else ","))
            continue
        out.append(f'   "{part}": {{')
        items = list(x[part].items())
        out += [f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" + ("," if j < len(items) - 1 else "")
                for j, (k, v) in enumerate(items)]
        out.append("   }" + ("" if last else ","))
    return out


def library_text(data):
    """A library file's content as it is written, so its tables read and compare well."""
    out = ["{", f' "version": {json.dumps(data["version"])},']
    for part in ("materials", "coatings"):
        if part not in data:
            continue
        out.append(f' "{part}": [')
        for i, x in enumerate(data[part]):
            out += _entry_lines(x) + ["  }" + ("," if i < len(data[part]) - 1 else "")]
        out.append(" ],")
    out.append(' "sources": [')
    out += ["  " + json.dumps(s, ensure_ascii=False) + ("," if j < len(data["sources"]) - 1 else "")
            for j, s in enumerate(data["sources"])]
    return "\n".join(out + [" ]", "}"]) + "\n"


def save_file(path, materials=(), coatings=()):
    """Write these materials and coatings as a library file. They are checked first: LibraryError if they
    wouldn't be read back."""
    data = library_data(materials, coatings)
    read_library(data)
    try:
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        tmp = path + ".part"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(library_text(data))
        os.replace(tmp, path)                           # (the file is never left half written)
    except OSError as e:
        raise LibraryError(f"{os.path.basename(path)} can't be written: {e}") from None


# --------------------------------------------------------------------------- the library in use
_EMPTY = {"materials": {}, "coatings": {}}
_builtin = None
_user = (None, _EMPTY, "")          # (what was read: (path, time changed, size); its library; what is wrong with it)


def builtin():
    """The library FreeShape comes with: {"materials": …, "coatings": …}."""
    global _builtin
    if _builtin is None:
        _builtin = load_file(BUILTIN)
    return _builtin


def user_path() -> str:
    """Where your own library is: $FREESHAPE_MATERIALS, or materials.json in FreeShape's data folder."""
    env = os.environ.get("FREESHAPE_MATERIALS")
    if env:
        return env
    base = None
    try:
        from PySide6.QtCore import QStandardPaths
        g = QStandardPaths.writableLocation(QStandardPaths.GenericDataLocation)
        base = os.path.join(g, "FreeShape") if g else None
    except Exception:
        pass
    return os.path.normpath(os.path.join(base or os.path.expanduser("~/.freeshape"), "materials.json"))


def _read_user():
    """Your own library, read again if the file has changed. A file that can't be used gives nothing, and
    user_error() says why."""
    global _user
    path = user_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _user[0]:
        lib, error = _EMPTY, ""
        if stamp[1] is not None:
            try:
                lib = load_file(path)
            except LibraryError as e:
                error = str(e)
        _user = (stamp, lib, error)
    return _user[1]


def user():
    """Your own library: {"materials": {id: material}, "coatings": {id: coating}}."""
    return _read_user()


def save_user(materials=(), coatings=()):
    """Make these your own library. With nothing in it the file is taken away: the built-in library alone."""
    global _user
    path = user_path()
    if _items(materials) or _items(coatings):
        save_file(path, materials, coatings)
    else:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            raise LibraryError(f"{os.path.basename(path)} can't be removed: {e}") from None
    _user = (None, _EMPTY, "")                          # (read it again, even if written within the clock's tick)


def user_error() -> str:
    """What is wrong with your own library's file ("" if nothing: it is used, or there isn't one)."""
    _read_user()
    return _user[2]


def _merged(part):
    own = _read_user()[part]
    base = builtin()[part]
    if not own:
        return base
    out = {xid: own.get(xid, x) for xid, x in base.items()}
    out.update({xid: x for xid, x in own.items() if xid not in out})
    return out


def materials():
    """{material id: material}: every material offered, in the order they are listed. The built-in ones, each
    replaced by yours of the same id if there is one, then the rest of yours."""
    return _merged("materials")


def coatings():
    """{coating id: coating}: every coating offered, as materials() for materials."""
    return _merged("coatings")


def get(mid):
    """The material of that id, or None."""
    return materials().get(mid)


def get_coating(cid):
    """The coating of that id, or None."""
    return coatings().get(cid)


def coatings_for(mat):
    """The coatings offered for a material: those for its group."""
    return {cid: c for cid, c in coatings().items() if mat["group"] in c["substrates"]}


def shown_name(x) -> str:
    """A material's or coating's name as it is listed, in the interface's language: from its name_translations, or
    for a built-in one without one, from the interface's translations."""
    code = language()
    if code != SOURCE:
        names = x.get("name_translations") or {}
        for c in (code, code.split("_")[0]):
            if names.get(c):
                return names[c]
    lib = builtin()["coatings" if "substrates" in x else "materials"]
    own = lib.get(x["id"])
    return tr(x["name"]) if own is not None and own["name"] == x["name"] else x["name"]


def _number(p, key):
    if p is None or isinstance(p["value"], str):
        return None
    v = p["value"]
    if isinstance(v, list):
        return v[0] if key in _LOWEST else (v[0] + v[1]) / 2
    return v


def value(mat, key):
    """The number a material's property is worked with, or None: a range's lowest for strengths and elongation
    (the safe side), its middle for anything else."""
    return _number(mat["properties"].get(key) if key in KEYS else mat["more"].get(key), key)


def density(mat) -> float:
    """g/cm³."""
    return value(mat, "density")


def coating_class(coat, designation):
    """The coating's class of that designation, or None."""
    return next((c for c in coat["classes"] if c["designation"] == designation), None)


def coating_value(coat, key, designation=None):
    """A coating's property, as the class `designation` has it if it does, else as the coating has it."""
    cls = coating_class(coat, designation) if designation else None
    p = (cls["properties"].get(key) if cls else None) or coat["properties"].get(key)
    return _number(p, key)


def mass_per_area(coat, designation=None):
    """g/m² of the coating (of its class `designation`): its mass per area, or thickness (µm) × density (g/cm³);
    None if neither is known — then it adds nothing to a part's mass."""
    cls = coating_class(coat, designation) if designation else None
    for props in ([cls["properties"]] if cls else []) + [coat["properties"]]:
        if props.get("mass_per_area"):
            return _number(props["mass_per_area"], "mass_per_area")
        if props.get("thickness"):
            t = _number(props["thickness"], "thickness")
            rho = coating_value(coat, "density", designation)
            return t * rho if rho else None
    return None


def part_mass(volume, area, mat, coat=None, designation=None):
    """(mass, coating's share) in grams of a part of `volume` mm³ and surface `area` mm² made of `mat`, with `coat`
    (of its class `designation`) all over it: volume × density, plus area × the coating's mass per area. (None,
    None) without a material or its density; the coating's share is 0 if it adds no known mass."""
    rho = density(mat) if mat else None
    if not rho:
        return None, None
    per_area = mass_per_area(coat, designation) if coat else None
    coating = area * 1e-6 * per_area if per_area else 0.0
    return volume * 1e-3 * rho + coating, coating


def chosen_text(chosen) -> str:
    """What a part is made of, on a line: "S235JR + Hot-dip galvanizing steel > 6 mm"; "" for nothing. `chosen` is
    {"material", "coating", "coating_class"} (ids, as Document.part_material gives them); an id the library doesn't
    have is shown as it is."""
    chosen = chosen or {}
    if not chosen.get("material") and not chosen.get("coating"):
        return ""
    mat = get(chosen["material"]) if chosen.get("material") else None
    out = shown_name(mat) if mat else (chosen.get("material") or "")
    if chosen.get("coating"):
        coat = get_coating(chosen["coating"])
        out = (out + " + " if out else "") + (shown_name(coat) if coat else chosen["coating"])
        if chosen.get("coating_class"):
            out += " " + chosen["coating_class"]
    return out


def chosen_mass(volume, area, chosen):
    """Grams of a part of `volume` mm³ and surface `area` mm² made of what `chosen` names (see chosen_text), the
    coating included; None if its material (or its density) isn't known."""
    chosen = chosen or {}
    mat = get(chosen["material"]) if chosen.get("material") else None
    coat = get_coating(chosen["coating"]) if chosen.get("coating") else None
    return part_mass(volume, area, mat, coat, chosen.get("coating_class"))[0]
