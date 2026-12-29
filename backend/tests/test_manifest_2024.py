"""2024 scenario manifest + the DesInventar coverage flag."""

from __future__ import annotations

from app.etl import seed_manifest as m


def test_2024_registered() -> None:
    assert "2024-jun-sw-monsoon-floods" in m.all_slugs()


def test_2024_districts_derived_spatially() -> None:
    man = m.get_manifest("2024-jun-sw-monsoon-floods")
    # Seven districts with ≥ 1 km² flooded (extent ∩ adm2), derived offline.
    assert set(man.district_pcodes) == {"LK32", "LK13", "LK12", "LK31", "LK33", "LK91", "LK11"}
    assert len(man.district_pcodes) == len(man.district_names)


def test_2024_flood_extent_is_fetchable_unosat_layer() -> None:
    fe = m.get_manifest("2024-jun-sw-monsoon-floods").flood_extent
    assert fe.hdx_dataset == "unosat-live-web-map-floods-in-sri-lanka"
    assert fe.hdx_name_contains == "FL20240603LKA_SHP"
    # The deliberately-chosen FLOOD layer (not Water/Analysis extent).
    assert fe.hdx_shp_member.endswith("FloodExtent_SouthWest_SriLanka.shp")
    assert "Sentinel-1" in fe.source_name


def test_2024_has_no_desinventar_outcomes() -> None:
    assert m.get_manifest("2024-jun-sw-monsoon-floods").has_desinventar_outcomes is False


def test_pre_2019_scenarios_have_outcomes() -> None:
    assert m.get_manifest("2017-sw-monsoon-kalu-ganga").has_desinventar_outcomes is True
    assert m.get_manifest("2016-may-kelani-floods").has_desinventar_outcomes is True


def test_per_scenario_provenance_keys_are_distinct() -> None:
    keys = [man.discharge_source_key for man in m.SCENARIOS.values()]
    assert len(keys) == len(set(keys)), "discharge source keys must not collide across scenarios"
