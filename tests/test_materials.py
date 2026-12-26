"""The material library: the built-in one, your own, and how properties are read and written back."""
import json

import pytest

from freeshape import materials as M


@pytest.fixture
def own(tmp_path, monkeypatch):
    path = tmp_path / "materials.json"
    monkeypatch.setenv("FREESHAPE_MATERIALS", str(path))
    M.save_user()
    yield path
    M.save_user()


def test_every_built_in_material_has_a_density_and_says_where_its_values_come_from():
    mats = M.builtin()["materials"]
    assert len(mats) >= 50
    for mid, m in mats.items():
        assert M.density(m) > 0, mid
        assert m["group"] in M.GROUPS, mid
        for key in M.KEYS:
            p = m["properties"][key]
            if p is not None:
                assert p["kind"] in M.KINDS, (mid, key)
                assert p.get("source") and p["source"]["url"].startswith("http"), (mid, key)


def test_the_simulation_can_have_its_numbers_for_every_metal():
    for mid, m in M.builtin()["materials"].items():
        if m["group"] in ("steel", "cast_iron", "stainless", "aluminium", "magnesium", "copper", "zinc", "nickel",
                          "titanium"):
            for key in ("E", "nu", "yield", "k"):
                if (mid, key) not in (("dx51d_z", "yield"),  # (EN 10346 sets no yield strength for DX51D)
                                      ("cusn12_c", "nu"),    # (no trustworthy source gives one for cast CuSn12)
                                      ("1.2379", "yield"), ("1.2842", "yield"),   # (hardened tool steels: their
                                      ("16mncr5", "yield")):                      # producers give hardness, and
                    assert M.value(m, key) is not None, (mid, key)                # annealed 16MnCr5 only Rm max


def test_the_alloys_added_later():
    groups = {g: [mid for mid, m in M.builtin()["materials"].items() if m["group"] == g]
              for g in ("nickel", "zinc", "magnesium")}
    assert groups == {"nickel": ["alloy_625", "alloy_718", "alloy_400", "alloy_c276", "alloy_600"],
                      "zinc": ["zamak3", "zamak5"], "magnesium": ["az31b_h24", "az91d"]}
    for mid in ("1.2379", "1.2842", "1.2344", "1.2312", "51crv4_qt", "16mncr5", "16mncr5_ch", "cual10ni5fe4",
                "cual10fe5ni5_c"):
        assert M.get(mid) is not None, mid
    assert M.get("1.2379")["properties"]["nu"]["kind"] == "typical"          # (EN 1993-1-1's, for steel)
    assert M.get("51crv4_qt")["properties"]["nu"]["kind"] == "typical"
    assert M.get("zamak3")["properties"]["melting"]["value"] == [381, 387]
    assert (M.value(M.get("alloy_625"), "nu"), M.value(M.get("az31b_h24"), "yield")) == (0.278, 200)
    assert M.get("16mncr5_ch")["properties"]["yield"]["kind"] == "min"
    assert "zinc" in M.get_coating("nickel_chromium")["substrates"]
    assert "nickel_chromium" in M.coatings_for(M.get("zamak5"))
    for gone in ("c75s", "dh"):                                               # (weak: left out for now)
        assert not any(gone in mid for mid in M.builtin()["materials"])


def test_a_few_values_as_their_standards_give_them():
    s235 = M.get("s235jr")
    assert (M.density(s235), M.value(s235, "E"), M.value(s235, "nu"), M.value(s235, "yield")) == (7.85, 210000,
                                                                                                    0.3, 235)
    assert s235["properties"]["yield"]["kind"] == "min"
    assert s235["properties"]["tensile"]["value"] == [360, 510]
    assert M.value(s235, "tensile") == 360                  # (a strength's range: its lowest, the safe side)
    assert s235["properties"]["k"]["kind"] == "derived"     # (worked out from EN 1993-1-2's formula at 20 °C)
    assert M.value(M.get("en_aw_6082_t6"), "E") == 70000
    assert M.get("1.4404")["standard"].startswith("EN 10088")


def test_poissons_ratio_comes_from_a_reference_where_the_producers_give_none():
    pa6 = M.get("pa6")["properties"]["nu"]
    assert pa6["value"] == 0.36 and pa6["kind"] == "typical" and "conditioned: 0.43" in pa6["condition"]
    abs_ = M.get("abs")["properties"]["nu"]
    assert abs_["value"] == 0.35 and "not measured on this material" in abs_["condition"]
    c24 = M.get("timber_c24")
    assert c24["properties"]["nu"]["kind"] == "derived" and c24["more"]["nu_LT"]["value"] == 0.467
    assert M.get("print_tpu95a")["properties"]["nu"] is None   # (an elastomer: a rigid plastic's value won't do)


def test_melting_has_its_place_even_where_no_value_is_known():
    for m in M.builtin()["materials"].values():
        assert "melting" in m["properties"]
    assert M.get("s235jr")["properties"]["melting"] is None
    assert M.get("cu_etp")["properties"]["melting"] is not None


def test_the_built_in_file_reads_back_as_it_is_written():
    b = M.builtin()
    data = M.library_data(b["materials"], b["coatings"])
    assert M.read_library(json.loads(M.library_text(data))) == b


def test_your_own_material_is_added_and_one_of_the_same_id_takes_the_built_in_ones_place(own):
    s235 = dict(M.get("s235jr"), name="My S235")
    mine = M.read_material({"id": "oak", "name": "Oak", "group": "timber",
                            "properties": {"density": {"value": 0.69, "kind": "typical",
                                                       "condition": "air dry"}}})
    M.save_user({"s235jr": s235, "oak": mine})
    assert M.coatings() == M.builtin()["coatings"]
    mats = M.materials()
    assert mats["s235jr"]["name"] == "My S235"
    assert list(mats)[-1] == "oak" and M.density(mats["oak"]) == 0.69
    assert M.value(mats["oak"], "E") is None
    saved = json.loads(own.read_text(encoding="utf-8"))
    assert {s["url"] for s in saved["sources"]} >= {M.get("s235jr")["properties"]["E"]["source"]["url"]}
    M.save_user()
    assert not own.exists() and M.get("s235jr")["name"] == "Structural steel S235JR"


def test_an_unreadable_own_file_is_said_and_the_built_in_library_stays(own):
    own.write_text('{"materials": [{"id": "x", "name": "X"}]}', encoding="utf-8")
    assert "needs its density" in M.user_error()
    assert M.materials() == M.builtin()["materials"]


@pytest.mark.parametrize("raw, says", [
    ({"id": "a", "name": "A", "properties": {}}, "needs its density"),
    ({"id": "a", "name": "A", "group": "glass", "properties": {"density": 2.5}}, "unknown group"),
    ({"id": "a", "name": "A", "properties": {"density": 2.5, "hardness": 3}}, "under \"more\""),
    ({"id": "a", "name": "A", "properties": {"density": -1}}, "more than 0"),
    ({"id": "a", "name": "A", "properties": {"density": 2, "nu": 0.6}}, "less than 0.5"),
    ({"id": "a", "name": "A", "properties": {"density": [3, 2]}}, "range"),
    ({"id": "a", "name": "A", "properties": {"density": {"value": 2, "kind": "guess"}}}, "unknown kind"),
    ({"id": "a", "name": "A", "properties": {"density": {"value": 2, "source": "s9"}}}, "isn't in the list"),
    ({"id": "a", "name": "A", "color": [2, 0, 0], "properties": {"density": 2}}, "color"),
])
def test_a_material_that_cant_be_used_says_why(raw, says):
    with pytest.raises(M.LibraryError, match=says):
        M.read_library({"materials": [raw]})


def test_a_material_with_plain_numbers_is_read():
    m = M.read_material({"id": "a", "name": "A", "properties": {"density": 2.5, "E": 70000, "tensile": [200, 300]}})
    assert m["properties"]["density"] == {"value": 2.5, "kind": "typical"}
    assert m["properties"]["tensile"]["kind"] == "range" and M.value(m, "tensile") == 200
    assert m["group"] == "other"


def test_coatings_say_their_standard_what_they_are_for_and_their_mass():
    coats = M.builtin()["coatings"]
    assert len(coats) >= 12
    for cid, c in coats.items():
        assert c["standard"] and c["substrates"], cid
        assert all(s in M.GROUPS for s in c["substrates"]), cid
    hdg = M.get_coating("hot_dip_galvanizing")
    assert hdg["standard"].startswith("ISO 1461") and M.coating_value(hdg, "density") == 7.2
    assert M.mass_per_area(hdg, "steel > 6 mm") == 610           # (the class's mean mass, as ISO 1461 gives it)
    zn = M.get_coating("zinc_plating")
    assert M.coating_value(zn, "thickness", "Fe/Zn 8") == 8
    assert M.mass_per_area(zn, "Fe/Zn 8") == pytest.approx(8 * 7.133)   # (thickness × density)
    assert M.mass_per_area(M.get_coating("passivation")) is None        # (adds nothing to the mass)
    assert M.get_coating("powder_coating_aluminium")["color"] is None   # (the colour is yours to choose)


def test_a_material_is_offered_the_coatings_for_its_group():
    al = set(M.coatings_for(M.get("en_aw_6082_t6")))
    assert {"anodizing", "hard_anodizing", "powder_coating_aluminium"} <= al
    assert "hot_dip_galvanizing" not in al
    assert "hot_dip_galvanizing" in M.coatings_for(M.get("s235jr"))
    assert M.coatings_for(M.get("abs")) == {}


def test_your_own_coating_is_added(own):
    mine = M.read_coating({"id": "cerakote", "name": "My ceramic coat", "standard": "works spec 12",
                           "substrates": ["steel", "aluminium"], "color": [0.2, 0.3, 0.2],
                           "properties": {"thickness": 25, "density": 1.9},
                           "classes": [{"designation": "thin", "properties": {"thickness": 12}}]})
    M.save_user(coatings={"cerakote": mine})
    assert list(M.coatings())[-1] == "cerakote" and M.materials() == M.builtin()["materials"]
    c = M.get_coating("cerakote")
    assert M.mass_per_area(c) == pytest.approx(47.5) and M.mass_per_area(c, "thin") == pytest.approx(22.8)


@pytest.mark.parametrize("raw, says", [
    ({"id": "c", "name": "C", "substrates": ["glass"]}, "substrates"),
    ({"id": "c", "name": "C", "properties": {"thickness": 0}}, "more than 0"),
    ({"id": "c", "name": "C", "classes": [{"designation": "a"}, {"designation": "a"}]}, "used twice"),
    ({"id": "c", "name": "C", "classes": [{"properties": {}}]}, "designation"),
])
def test_a_coating_that_cant_be_used_says_why(raw, says):
    with pytest.raises(M.LibraryError, match=says):
        M.read_library({"coatings": [raw]})
