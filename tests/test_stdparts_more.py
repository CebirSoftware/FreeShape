"""More standard parts in the library: button head and set screws, more nuts, washers and pins, retaining rings,
keys and split pins, each from its standard's table, with the shapes they need."""
import os
import sys

import pytest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K, stdparts as SP  # noqa: E402

NEW = ["iso7380", "iso4026", "iso4027", "iso4029", "din975", "iso4035", "din985", "iso4161", "din1587", "din557",
       "iso7092", "iso7093", "din127", "iso2338", "iso8752", "din471", "din472", "din6885", "iso1234", "iso7045",
       "iso7046", "iso14580"]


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
    assert fams["din471"]["sizes"]["20"] == {"d1": 20.0, "s": 1.2, "d3": 18.5, "a": 4.0, "b": 2.6, "d5": 2.0}
    assert fams["din472"]["sizes"]["28"] == {"d1": 28.0, "s": 1.2, "d3": 30.1, "a": 4.8, "b": 2.9, "d5": 2.0}
    assert fams["din6885"]["sizes"]["8×7"] == {"b": 8.0, "h": 7.0}
    assert SP.lengths_for("din6885", "8×7")[0] == 18 and SP.lengths_for("din6885", "8×7")[-1] == 90
    assert fams["iso1234"]["sizes"]["4"] == {"d": 3.7, "a": 4.0, "b": 8.0, "c": 7.4}
    assert SP.lengths_for("iso1234", "4")[0] == 16 and SP.lengths_for("iso1234", "4")[-1] == 100
    assert fams["iso7045"]["sizes"]["M5"] == {"d": 5.0, "dk": 9.5, "k": 3.7, "rf": 8.0, "m": 4.9, "p": 2.4}
    assert fams["iso7046"]["sizes"]["M6"] == {"d": 6.0, "dk": 11.3, "k": 3.3, "m": 6.8, "p": 3.0}
    assert fams["iso14580"]["sizes"]["M8"] == {"d": 8.0, "dk": 13.0, "k": 5.8, "A": 7.95, "B": 5.55, "t": 2.66}
    assert SP.lengths_for("iso7046", "M5")[-1] == 50 and SP.lengths_for("iso7045", "M5")[-1] == 45


def test_the_new_parts_are_named_by_their_standard():
    assert SP.name(part("iso7380", "M5", 10)) == "ISO 7380 M5 × 10"
    assert SP.name(part("din127", "M8")) == "DIN 127 B M8"
    assert SP.name(part("iso2338", "6", 20)) == "ISO 2338 pin Ø6 × 20"
    assert SP.name(part("iso8752", "6", 20)) == "ISO 8752 spring pin Ø6 × 20"
    assert SP.name(part("din471", "20")) == "DIN 471 20 × 1.2"
    assert SP.name(part("din6885", "8×7", 40)) == "DIN 6885 A 8×7 × 40"
    assert SP.name(part("iso1234", "3.2", 20)) == "ISO 1234 3.2 × 20"
    assert SP.name(part("iso7046", "M4", 12)) == "ISO 7046-1 M4 × 12"


def test_screws_come_out_head_or_socket_first():
    for family in ("iso7380", "iso4026", "iso4027", "iso4029", "iso7045", "iso7046", "iso14580"):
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


def test_a_pan_head_has_a_crown_and_a_cross():
    v = part("iso7045", "M8", 20)["dims"]
    screw = SP.build(part("iso7045", "M8", 20))
    (x0, _, z0), (x1, _, z1) = K.bbox(screw)
    assert x1 - x0 == pytest.approx(v["dk"], abs=1e-3) and z0 == pytest.approx(-20, abs=1e-3) and z1 <= v["k"]
    assert inside(screw, v["dk"] / 2 - 0.2, 0, 0.2) and not inside(screw, v["dk"] / 2 - 0.2, 0, v["k"] - 0.2)
    assert not inside(screw, v["m"] / 4, 0, v["k"] - 0.8) and inside(screw, v["m"] / 4, v["m"] / 4, v["k"] - 0.8)
    assert not inside(screw, 0, 0, v["k"] - v["p"] + 0.1) and inside(screw, 0, 0, v["k"] - v["p"] - 0.1)


def test_a_countersunk_cross_head_has_its_top_on_z0_and_its_edge_flat():
    v = part("iso7046", "M6", 20)["dims"]
    screw = SP.build(part("iso7046", "M6", 20))
    (x0, _, z0), (x1, _, z1) = K.bbox(screw)
    assert x1 - x0 == pytest.approx(v["dk"], abs=1e-3)
    assert (z0, z1) == (pytest.approx(-20, abs=1e-3), pytest.approx(0, abs=1e-3))
    flat = v["k"] - (v["dk"] - v["d"]) / 2
    assert inside(screw, v["dk"] / 2 - 0.05, 0, -flat / 2)              # the flat edge
    assert not inside(screw, v["dk"] / 2 - 0.05, 0, -flat - 0.2)         # the cone below it
    assert not inside(screw, 0, 0, -v["p"] + 0.1) and inside(screw, 0, 0, -v["p"] - 0.1)


def test_a_cheese_head_has_a_hexalobular_socket():
    v = part("iso14580", "M8", 20)["dims"]
    screw = SP.build(part("iso14580", "M8", 20))
    top = v["k"] - 0.2
    assert not inside(screw, v["A"] / 2 - 0.1, 0, top) and inside(screw, v["A"] / 2 + 0.1, 0, top)   # a point
    r = v["B"] / 2 + 0.1                                                  # between two points: a lobe
    assert inside(screw, r * 0.866, r * 0.5, top) and not inside(screw, 0, 0, top)
    assert not inside(screw, 0, 0, v["k"] - v["t"] + 0.1) and inside(screw, 0, 0, v["k"] - v["t"] - 0.1)
    assert SP.lengths_for("iso14580", "M8") == [12, 14, 16, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80]


def test_a_retaining_ring_is_open_between_its_lugs():
    for family, outward in (("din471", True), ("din472", False)):
        v = part(family)["dims"]
        ring = SP.build(part(family))
        r = v["d3"] / 2
        mid = r + v["b"] / 2 if outward else r - v["b"] / 2
        assert inside(ring, 0, mid, v["s"] / 2) and not inside(ring, 0, -mid, v["s"] / 2), family   # the gap
        lug = r + v["a"] - 0.2 if outward else r - v["a"] + 0.2
        x = v["d5"] * 1.5
        y = -(lug * lug - x * x) ** 0.5
        assert inside(ring, x + v["d5"] / 2 + 0.2, y, v["s"] / 2) or inside(ring, x - v["d5"] / 2 - 0.2, y, v["s"] / 2)
        assert not inside(ring, 0, -(r + v["a"] / 2 if outward else r - v["a"] / 2), v["s"] / 2)
        (x0, _, z0), (x1, _, z1) = K.bbox(ring)
        assert z1 - z0 == pytest.approx(v["s"], abs=1e-3)
        assert x1 - x0 == pytest.approx(v["d3"] + 2 * v["b"] if outward else v["d3"], abs=1e-3), family


def test_a_key_has_round_ends():
    key = SP.build(part("din6885", "8×7", 40))
    (x0, y0, z0), (x1, y1, z1) = K.bbox(key)
    assert (x1 - x0, y1 - y0, z1 - z0) == (pytest.approx(40), pytest.approx(8), pytest.approx(7))
    assert not inside(key, 19.8, 3.8, 3.5) and inside(key, 19.8, 0, 3.5)
    assert K.volume(key) == pytest.approx((32 * 8 + 3.14159265 * 16) * 7, rel=1e-4)
    with pytest.raises(K.KernelError, match="longer"):
        SP.build(part("din6885", "8×7", 8))


def test_a_split_pin_has_an_eye_above_and_two_legs_below():
    v = part("iso1234", "4", 40)["dims"]
    pin = SP.build(part("iso1234", "4", 40))
    (x0, y0, z0), (x1, y1, z1) = K.bbox(pin)
    assert (z0, z1) == (pytest.approx(-40, abs=1e-3), pytest.approx(v["b"], abs=1e-3))
    assert x1 - x0 == pytest.approx(v["c"], abs=1e-3)
    assert not inside(pin, 0, 0, v["b"] / 2) and inside(pin, -v["d"] / 4, 0, -20) and not inside(pin, 0, 0, -20)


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
    ("din471", {"d3": 22}, "shaft"),
    ("din471", {"a": 2}, "lugs"),
    ("din472", {"d3": 20}, "bore"),
    ("din472", {"d5": 4}, "holes"),
    ("iso1234", {"c": 3}, "eye"),
    ("iso1234", {"b": 5}, "eye"),
    ("iso7045", {"m": 17}, "cross"),
    ("iso7045", {"rf": 4}, "crown"),
    ("iso7046", {"k": 2}, "cone"),
    ("iso14580", {"B": 9}, "lobes"),
    ("iso14580", {"t": 6}, "socket"),
])
def test_a_size_that_cant_be_drawn_says_why(family, dims, says):
    size = {"iso8752": "6", "din471": "20", "din472": "22", "iso1234": "4"}.get(family, "M8")
    with pytest.raises(K.KernelError, match=says):
        SP.check(part(family, size, **dims))
