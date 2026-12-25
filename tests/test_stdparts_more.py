"""More standard parts in the library: button head and set screws, more nuts, washers and pins, each from its
standard's table, with the shapes they need."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K, stdparts as SP  # noqa: E402

NEW = ["iso7380", "iso4026", "iso4027", "iso4029", "din975", "iso4035", "din985", "iso4161", "din1587", "din557",
       "iso7092", "iso7093", "din127", "iso2338", "iso8752"]


def part(family, size=None, length=None, **dims):
    """A spec of `family` (its default size, its first length), with what `dims` changes in its size."""
    fam = SP.families()[family]
    size = size or fam["default"]
    if length is None and fam["lengths"] is not None:
        length = SP.lengths_for(family, size)[0]
    sp = SP.spec(family, size, length)
    sp["dims"].update(dims)
    return sp


def inside(solid, *pt):
    return K._point_in(solid, pt)


@pytest.mark.parametrize("family", NEW)
def test_each_size_of_each_new_family_is_one_solid(family):
    fam = SP.families()[family]
    for size in fam["sizes"]:
        lengths = SP.lengths_for(family, size) if fam["lengths"] is not None else [None]
        for length in {lengths[0], lengths[-1]}:
            solid = SP.build(SP.spec(family, size, length))
            assert K.is_valid(solid) and len(K.solids(solid)) == 1 and K.volume(solid) > 0, (size, length)


def test_the_sizes_are_the_standards():
    fams = SP.families()
    assert fams["din127"]["sizes"]["M8"] == {"d1": 8.1, "b": 3.0, "s": 2.0}               # DIN 127:1987 B
    assert fams["din127"]["sizes"]["M20"] == {"d1": 20.2, "b": 6.0, "s": 4.0}
    assert fams["iso4026"]["sizes"]["M8"]["dp"] == 5.5
    assert fams["iso4027"]["sizes"]["M10"]["dt"] == 2.5
    assert fams["iso4029"]["sizes"]["M6"]["dz"] == 3.0
    assert {k: fams["iso4029"]["sizes"]["M12"][k] for k in ("s", "t1", "t2")} == {"s": 6.0, "t1": 4.8, "t2": 8.0}
    assert fams["iso4032"]["sizes"]["M8"]["m"] > fams["iso4035"]["sizes"]["M8"]["m"]      # a thin nut


def test_the_new_parts_are_named_by_their_standard():
    assert SP.name(part("iso7380", "M5", 10)) == "ISO 7380 M5 × 10"
    assert SP.name(part("din127", "M8")) == "DIN 127 B M8"
    assert SP.name(part("iso2338", "6", 20)) == "ISO 2338 pin Ø6 × 20"
    assert SP.name(part("iso8752", "6", 20)) == "ISO 8752 spring pin Ø6 × 20"


def test_screws_come_out_head_or_socket_first():
    for family in ("iso7380", "iso4026", "iso4027", "iso4029"):
        assert SP.is_screw(part(family)), family
    for family in ("din985", "din127", "iso2338", "din975"):
        assert not SP.is_screw(part(family)), family


def test_a_button_head_is_a_dome_on_the_screw():
    sp = part("iso7380", "M8", 20)
    v = sp["dims"]
    solid = SP.build(sp)
    (x0, y0, z0), (x1, y1, z1) = K.bbox(solid)
    assert x1 - x0 == pytest.approx(v["dk"], abs=1e-3) and z0 == pytest.approx(-20, abs=1e-3)
    assert z1 < v["k"]                                          # the socket takes the top of the dome
    assert inside(solid, v["dk"] / 2 - 0.3, 0, 0.1)             # the rim of the head
    assert not inside(solid, v["dk"] / 2 - 0.3, 0, v["k"] - 0.1)   # the dome falls away to its rim
    assert not inside(solid, 0, 0, v["k"] - v["t"] + 0.1)       # the socket


def test_a_set_screw_has_its_socket_on_top_and_its_point_below():
    for family, point in (("iso4026", "dp"), ("iso4027", "dt"), ("iso4029", "dz")):
        sp = part(family, "M8", 20)
        v = sp["dims"]
        solid = SP.build(sp)
        (x0, _, z0), (x1, _, z1) = K.bbox(solid)
        assert (z0, z1) == (pytest.approx(-20, abs=1e-3), pytest.approx(0, abs=1e-3)), family
        assert x1 - x0 == pytest.approx(8, abs=1e-3)
        assert not inside(solid, 0, 0, -v["t2"] + 0.1) and inside(solid, 0, 0, -v["t2"] - 0.1), family
        assert not inside(solid, v[point] / 2 + 0.1, 0, -19.95), family     # the point is narrower
    cup = SP.build(part("iso4029", "M8", 20))
    assert not inside(cup, 0, 0, -19.9)                         # the cup
    assert inside(cup, SP.families()["iso4029"]["sizes"]["M8"]["dz"] / 2 - 0.2, 0, -19.5)   # its rim


def test_a_short_set_screw_has_the_shallower_socket():
    long_, short = part("iso4026", "M8", 20), part("iso4026", "M8", 6)
    assert K.volume(SP.build(long_)) == pytest.approx(K.volume(SP.build(part("iso4026", "M8", 20, t1=1))))
    assert K.volume(SP.build(short)) == pytest.approx(K.volume(SP.build(part("iso4026", "M8", 6, t2=5.5))))
    with pytest.raises(K.KernelError, match="too short"):
        SP.build(part("iso4027", "M8", 4, t1=3.5, t2=3.5))


def test_the_nuts_have_their_collar_flange_or_dome():
    v = part("din985", "M8")["dims"]
    nyloc = SP.build(part("din985", "M8"))
    assert K.bbox(nyloc)[1][2] == pytest.approx(v["h"], abs=1e-3)
    assert inside(nyloc, v["s"] / 2 - 0.2, 0, v["h"] - 0.2) and not inside(nyloc, v["s"] / 2 + 0.2, 0, v["h"] - 0.2)

    v = part("iso4161", "M8")["dims"]
    flange = SP.build(part("iso4161", "M8"))
    assert K.bbox(flange)[1][0] - K.bbox(flange)[0][0] == pytest.approx(v["dc"], abs=1e-3)
    assert K.bbox(flange)[1][2] == pytest.approx(v["m"], abs=1e-3)

    v = part("din1587", "M8")["dims"]
    cap = SP.build(part("din1587", "M8"))
    assert K.bbox(cap)[1][2] == pytest.approx(v["h"], abs=1e-3)
    assert not inside(cap, 0, 0, v["t"] - 0.1) and inside(cap, 0, 0, v["t"] + 0.1)   # a blind hole, closed on top

    v = part("din557", "M8")["dims"]
    square = SP.build(part("din557", "M8"))
    assert K.volume(square) == pytest.approx(v["s"] ** 2 * v["m"] - 3.14159265 * (v["d"] / 2) ** 2 * v["m"], rel=1e-3)


def test_split_washers_and_pins_are_split():
    v = part("din127", "M8")["dims"]
    washer = SP.build(part("din127", "M8"))
    r = v["d1"] / 2 + v["b"] / 2
    assert inside(washer, -r, 0, v["s"] / 2) and not inside(washer, r, 0, v["s"] / 2)
    v = part("iso8752", "6", 20)["dims"]
    pin = SP.build(part("iso8752", "6", 20))
    r = v["d1"] / 2 - v["s"] / 2
    assert inside(pin, -r, 0, 10) and not inside(pin, r, 0, 10) and not inside(pin, 0, 0, 10)


@pytest.mark.parametrize("family, dims, says", [
    ("iso7380", {"dk": 4}, "head"),
    ("iso7380", {"s": 12}, "socket"),
    ("iso4026", {"dp": 9}, "flat point"),
    ("iso4027", {"t1": 6}, "shortest lengths"),
    ("iso4029", {"s": 7}, "socket"),
    ("din985", {"h": 5}, "hexagon"),
    ("iso4161", {"dc": 12}, "flange"),
    ("din1587", {"dk": 14}, "dome"),
    ("din1587", {"t": 15}, "thread"),
    ("iso8752", {"s": 4}, "wall"),
])
def test_a_size_that_cant_be_drawn_says_why(family, dims, says):
    with pytest.raises(K.KernelError, match=says):
        SP.check(part(family, "M8" if family != "iso8752" else "6", **dims))
