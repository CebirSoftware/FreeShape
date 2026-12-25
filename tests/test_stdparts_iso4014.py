"""ISO 4014 hex head bolts: the head of ISO 4017, threaded only near the tip, each size in the standard's lengths."""
import os
import sys

import numpy as np
import pytest
from OCP.BRepPrimAPI import BRepPrimAPI_MakeBox

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from freeshape import kernel as K, assembly as A, stdparts as SP  # noqa: E402
from freeshape.features import Part  # noqa: E402


def test_each_size_offers_the_lengths_of_the_standard():
    assert SP.lengths_for("iso4014", "M3") == [20, 25, 30]
    assert SP.lengths_for("iso4014", "M8") == [40, 45, 50, 55, 60, 65, 70, 80]
    assert SP.lengths_for("iso4014", "M20")[0] == 80 and SP.lengths_for("iso4014", "M20")[-1] == 200
    fam = SP.families()["iso4014"]
    for size, (lo, hi) in fam["length_ranges"].items():
        lens = SP.lengths_for("iso4014", size)
        assert lens and lens[0] == lo and lens[-1] == hi, size
        assert all(L > SP.thread_length(fam["sizes"][size]["d"], L) for L in lens), size     # always some shank
    assert set(fam["length_ranges"]) == set(fam["sizes"])


def test_the_thread_length_follows_the_standard():
    assert SP.thread_length(8, 50) == 22                 # 2d + 6 up to 125
    assert SP.thread_length(16, 125) == 38
    assert SP.thread_length(16, 140) == 44               # 2d + 12 up to 200
    assert SP.thread_length(20, 200) == 52
    assert SP.thread_length(20, 220) == 65               # 2d + 25 beyond


@pytest.mark.parametrize("size, L", [("M3", 20), ("M8", 60), ("M16", 140), ("M20", 200)])
def test_the_bolt_is_one_solid_with_the_thread_end_showing(size, L):
    spec = {"kind": "std", "family": "iso4014", "size": size, "length": L}
    shp = SP.build(spec)
    assert K.is_valid(shp) and len(K.solids(shp)) == 1
    d = float(size[1:])
    head = SP.families()["iso4017"]["sizes"][size]
    s, k = head["s"], head["k"]
    assert SP.families()["iso4014"]["sizes"][size] == head                   # the head of ISO 4017
    lo, hi = K.bbox(shp)
    assert abs(lo[2] + L) < 1e-6 and abs(hi[2] - k) < 1e-6                # the head's underside on z = 0
    assert abs((hi[1] - lo[1]) - s) < 1e-6                                 # across the flats
    # the same volume as the fully threaded ISO 4017 of that size and length: only the faces differ
    if L in SP.families()["iso4017"]["lengths"]:
        whole = SP.build({"kind": "std", "family": "iso4017", "size": size, "length": L})
        assert abs(K.volume(shp) - K.volume(whole)) < 1e-6 * K.volume(whole)
    # the shank and the thread are faces of their own, meeting where the thread ends
    b = SP.thread_length(d, L)
    spans = sorted((round(z0, 6), round(z1, 6)) for f in K.faces(shp)
                   for (_p, _a, r, z0, z1, _hole) in [_frame(f)] if r is not None and abs(r - d / 2) < 1e-6)
    assert spans == [(-L, b - L), (b - L, 0.0)]
    assert SP.name(spec) == f"ISO 4014 {size} × {L}"


def _frame(face):
    try:
        p, a, r, z0, z1, hole = K.cylinder_face_frame(face)
    except K.KernelError:
        return (None,) * 6
    z = sorted((float(p[2] + a[2] * z0), float(p[2] + a[2] * z1)))
    return p, a, r, z[0], z[1], hole


def test_the_bolt_comes_out_of_its_hole_head_first_in_an_exploded_view():
    """Most of a long bolt hangs below the plate it goes through; it still slides out along its axis, upwards."""
    def T(x, y, z):
        M = np.eye(4)
        M[:3, 3] = (x, y, z)
        return M
    plate = K.cut(BRepPrimAPI_MakeBox(60, 40, 8).Shape(), K.cylinder((30, 20, -1), (0, 0, 1), 3.2, 10))
    a = A.AssemblyDoc()
    a.resolver = lambda src: Part("x", "Plate", plate, (0.6, 0.7, 0.8), None)
    p = a.insert({"kind": "studio", "uid": "u", "part": "plate"}, T(0, 0, 0), checkpoint=False)
    s = a.insert({"kind": "std", "family": "iso4014", "size": "M3", "length": 30}, T(30, 20, 8), checkpoint=False)
    assert a.auto_explode() == 1
    plate_hi = K.bbox(K.located(a.parts[p].shape, a.display_T(p, exploded=True)))[1]
    lo, _hi = K.bbox(K.located(a.parts[s].shape, a.display_T(s, exploded=True)))
    assert lo[2] > plate_hi[2]
