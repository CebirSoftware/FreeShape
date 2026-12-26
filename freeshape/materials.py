"""The material library: what parts are made of, with each property's value and where it comes from.

A library file is an object with a list of materials and a list of the sources their values come from:

    {"version": 1,
     "materials": [{"id": "s235jr", "name": "Structural steel S235JR", "group": "steel",
                    "designation": "S235JR / 1.0038", "standard": "EN 10025-2", "color": [0.55, 0.57, 0.6],
                    "properties": {"density": {"value": 7.85, "kind": "nominal", "condition": "...",
                                               "quote": "...", "source": "s2"},
                                   "yield": {"value": 235, "kind": "min", ...},
                                   "tensile": {"value": [360, 510], "kind": "range", ...},
                                   "melting": null, ...},
                    "more": {"G": {...}, ...}, "notes": "..."}],
     "sources": [{"id": "s2", "url": "https://...", "what": "EN 1993-1-1:2005 ..."}]}

`properties` holds the ones FreeShape works with (PROPERTIES, in their units there); null where no trustworthy
value is known. Only `density` is needed: a part's mass comes from it. `more` holds any other property its sources
give, as they give it (a number, a range, or words such as "> 380 °C"). A property's `kind` (KINDS) says what sort of number it is: a standard's nominal value or
its minimum, a producer's typical value, a range ([lowest, highest]), or one derived from published ones (its
`condition` says how). `quote` is what its source says, `source` the id of the source in the file's list.

A material may also have `aliases` (other names it is known by), `name_translations` (its name in other languages,
by the interface's language code, as in the profile library) and `notes`.

The built-in library, assets/materials.json, was gathered from standards (EN 1993-1-1, EN 10025-2, EN 10088,
EN 485-2, EN 755-2, EN 338 ...) and from producers' and industry bodies' data sheets; plastics and printing
materials have no standard values, so theirs are the producers' typical ones, and their Poisson's ratios typical
values from reference works. Your own library is a file of the same form, materials.json in FreeShape's data
folder (user_path()): a material in it with the id of a built-in one takes its place; any other is added after the
built-in ones. The file is read again whenever it has changed.
"""
from __future__ import annotations

import json
import os

from .i18n import SOURCE, N_, language, tr

BUILTIN = os.path.join(os.path.dirname(__file__), "assets", "materials.json")

GROUPS = {"steel": N_("Steel"), "cast_iron": N_("Cast iron"), "stainless": N_("Stainless steel"),
          "aluminium": N_("Aluminium"), "copper": N_("Copper alloys"), "titanium": N_("Titanium"),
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

KINDS = {"nominal": N_("nominal"), "typical": N_("typical"), "min": N_("minimum"), "max": N_("maximum"),
         "range": N_("range"), "derived": N_("derived")}

# what may be 0 or less (everything else must be more than 0)
_SIGNED = {"melting"}
_LOWEST = {"yield", "tensile", "elongation"}         # (a range of these counts as its lowest: the safe side)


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


def read_property(where, key, raw, sources):
    """A property as FreeShape keeps it: {"value", "kind", and what of "condition", "quote", "source" it has} —
    the source as the source itself ({"id", "url", "what"}), so the material can move to another file — or None."""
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
    if isinstance(v, str) and key not in KEYS:              # (a "more" property its source gives as words)
        nums = []
    elif isinstance(v, list):
        if len(v) != 2 or not all(_is_number(x) for x in v) or v[0] > v[1]:
            raise LibraryError(f"{where}: {key} must be a number or a range [lowest, highest]")
        nums = v
    elif _is_number(v):
        nums = [v]
    else:
        raise LibraryError(f"{where}: {key} must be a number or a range [lowest, highest]")
    if key in KEYS and key not in _SIGNED and nums and min(nums) <= 0:
        raise LibraryError(f"{where}: {key} must be more than 0")
    if key == "nu" and max(nums) >= 0.5:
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


def read_material(raw, sources=None):
    """A material as FreeShape keeps it, from its form in a library file; LibraryError if it can't be used."""
    sources = sources or {}
    if not isinstance(raw, dict):
        raise LibraryError("A material must be an object")
    mid = raw.get("id")
    if not isinstance(mid, str) or not mid.strip():
        raise LibraryError("A material needs an id")
    name = raw.get("name")
    if not isinstance(name, str) or not name.strip():
        raise LibraryError(f"{mid}: a material needs a name")
    group = raw.get("group") or "other"
    if group not in GROUPS:
        raise LibraryError(f"{mid}: unknown group {group!r} (one of {', '.join(GROUPS)})")
    color = raw.get("color", [0.7, 0.7, 0.7])
    if (not isinstance(color, list) or len(color) != 3 or not all(_is_number(c) and 0 <= c <= 1 for c in color)):
        raise LibraryError(f"{mid}: color must be three numbers from 0 to 1")
    props_raw = raw.get("properties") or {}
    if not isinstance(props_raw, dict):
        raise LibraryError(f"{mid}: properties must be an object")
    unknown = [k for k in props_raw if k not in KEYS]
    if unknown:
        raise LibraryError(f"{mid}: unknown property {unknown[0]!r} (put it under \"more\")")
    props = {k: read_property(mid, k, props_raw.get(k), sources) for k in KEYS}
    if props["density"] is None:
        raise LibraryError(f"{mid}: a material needs its density")
    more_raw = raw.get("more") or {}
    if not isinstance(more_raw, dict):
        raise LibraryError(f"{mid}: more must be an object")
    more = {k: p for k, p in ((k, read_property(mid, k, v, sources)) for k, v in more_raw.items()) if p}
    out = {"id": mid, "name": name, "group": group, "designation": str(raw.get("designation") or ""),
           "standard": str(raw.get("standard") or ""), "aliases": [str(a) for a in raw.get("aliases") or []],
           "color": [float(c) for c in color], "properties": props, "more": more,
           "notes": str(raw.get("notes") or "")}
    names = raw.get("name_translations")
    if names:
        if not isinstance(names, dict) or not all(isinstance(v, str) for v in names.values()):
            raise LibraryError(f"{mid}: name_translations must map language codes to names")
        out["name_translations"] = dict(names)
    for f in ("print_orientation", "infill", "test_standard"):
        if raw.get(f):
            out[f] = str(raw[f])
    return out


def read_library(data):
    """{material id: material} from a library file's content, in the file's order."""
    if not isinstance(data, dict) or not isinstance(data.get("materials"), list):
        raise LibraryError('A material library is an object with a "materials" list')
    sources = _read_sources(data.get("sources"))
    out = {}
    for raw in data["materials"]:
        mat = read_material(raw, sources)
        if mat["id"] in out:
            raise LibraryError(f"The material id {mat['id']!r} is used twice")
        out[mat["id"]] = mat
    return out


def load_file(path):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, ValueError) as e:
        raise LibraryError(f"{os.path.basename(path)} can't be read: {e}") from None
    return read_library(data)


# --------------------------------------------------------------------------- writing a library
def library_data(mats):
    """A library file's content for the materials `mats` ({id: material}, or a list of them): their sources
    gathered into the file's list."""
    mats = list(mats.values()) if isinstance(mats, dict) else list(mats)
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

    out = []
    for m in mats:
        d = {"id": m["id"], "name": m["name"]}
        if m.get("name_translations"):
            d["name_translations"] = dict(m["name_translations"])
        d.update(group=m["group"], designation=m["designation"], standard=m["standard"])
        if m["aliases"]:
            d["aliases"] = list(m["aliases"])
        d["color"] = list(m["color"])
        for f in ("print_orientation", "infill", "test_standard"):
            if m.get(f):
                d[f] = m[f]
        d["properties"] = {k: prop(m["properties"].get(k)) for k in KEYS}
        if m["more"]:
            d["more"] = {k: prop(p) for k, p in m["more"].items()}
        if m["notes"]:
            d["notes"] = m["notes"]
        out.append(d)
    return {"version": 1, "materials": out, "sources": sources}


def library_text(data):
    """A library file's content as it is written: a material's head on a line, then a property to a line."""
    out = ["{", f' "version": {json.dumps(data["version"])},', ' "materials": [']
    for i, m in enumerate(data["materials"]):
        head = {k: v for k, v in m.items() if k not in ("properties", "more", "notes")}
        out.append("  " + json.dumps(head, ensure_ascii=False)[:-1] + ",")
        parts = [p for p in ("properties", "more") if p in m]
        for part in parts:
            out.append(f'   "{part}": {{')
            items = list(m[part].items())
            out += [f"    {json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" + ("," if j < len(items) - 1 else "")
                    for j, (k, v) in enumerate(items)]
            out.append("   }" + ("," if part != parts[-1] or "notes" in m else ""))
        if "notes" in m:
            out.append(f'   "notes": {json.dumps(m["notes"], ensure_ascii=False)}')
        out.append("  }" + ("," if i < len(data["materials"]) - 1 else ""))
    out += [" ],", ' "sources": [']
    out += ["  " + json.dumps(s, ensure_ascii=False) + ("," if j < len(data["sources"]) - 1 else "")
            for j, s in enumerate(data["sources"])]
    return "\n".join(out + [" ]", "}"]) + "\n"


def save_file(path, mats):
    """Write the materials `mats` as a library file. They are checked first: LibraryError if they wouldn't be read
    back."""
    data = library_data(mats)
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
_builtin = None
_user = (None, {}, "")              # (what was read: (path, time changed, size); its materials; what is wrong with it)


def builtin():
    """The library FreeShape comes with."""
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
    """Your own library's materials, read again if the file has changed. A file that can't be used gives none, and
    user_error() says why."""
    global _user
    path = user_path()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _user[0]:
        mats, error = {}, ""
        if stamp[1] is not None:
            try:
                mats = load_file(path)
            except LibraryError as e:
                error = str(e)
        _user = (stamp, mats, error)
    return _user[1]


def user():
    """{material id: material}: the materials of your own library."""
    return _read_user()


def save_user(mats):
    """Make `mats` your own library. With no materials the file is taken away: the built-in library alone."""
    global _user
    path = user_path()
    if mats:
        save_file(path, mats)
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


def materials():
    """{material id: material}: every material offered, in the order they are listed. The built-in ones, each
    replaced by yours of the same id if there is one, then the rest of yours."""
    own = _read_user()
    if not own:
        return builtin()
    out = {mid: own.get(mid, mat) for mid, mat in builtin().items()}
    out.update({mid: mat for mid, mat in own.items() if mid not in out})
    return out


def get(mid):
    """The material of that id, or None."""
    return materials().get(mid)


def shown_name(mat) -> str:
    """The material's name as it is listed, in the interface's language: from its name_translations, or for a
    built-in material without one, from the interface's translations."""
    code = language()
    if code != SOURCE:
        names = mat.get("name_translations") or {}
        for c in (code, code.split("_")[0]):
            if names.get(c):
                return names[c]
    own = builtin().get(mat["id"])
    return tr(mat["name"]) if own is not None and own["name"] == mat["name"] else mat["name"]


def value(mat, key):
    """The number a property is worked with, or None: a range's lowest for strengths and elongation (the safe
    side), its middle for anything else."""
    p = mat["properties"].get(key) if key in KEYS else mat["more"].get(key)
    if p is None:
        return None
    v = p["value"]
    if isinstance(v, list):
        return v[0] if key in _LOWEST else (v[0] + v[1]) / 2
    return v


def density(mat) -> float:
    """g/cm³."""
    return value(mat, "density")
