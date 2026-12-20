"""RED/GREEN tests for MCU 2025-2026, Dune, and Winter Vibe canonical matching."""

from app.core.franchise_canon import find_canon_match


def test_find_canon_match_resolves_mcu_2025_2026_dune_and_winter_vibe():
    mcu_tb = find_canon_match(986056, "Momaqaldiroqlar")
    assert mcu_tb is not None and mcu_tb[0] == "mcu" and mcu_tb[1]["chronological_order"] == 33

    mcu_sm = find_canon_match(969681, "O'rgimchak odam: Mutlaqo yangi kun")
    assert mcu_sm is not None and mcu_sm[0] == "mcu" and mcu_sm[1]["chronological_order"] == 35

    dune2 = find_canon_match(693134, "Dyuna 2")
    assert dune2 is not None and dune2[0] == "dune" and dune2[1]["chronological_order"] == 2

    winter_ha = find_canon_match(771, "Uyda yolg'iz 1")
    assert winter_ha is not None and winter_ha[0] == "winter-vibe"

    winter_red = find_canon_match(845781, "Qizil topshiriq")
    assert winter_red is not None and winter_red[0] == "winter-vibe"

    winter_frozen = find_canon_match(None, "Muzyurak 1")
    assert winter_frozen is not None and winter_frozen[0] == "winter-vibe" and winter_frozen[1]["tmdb_id"] == 109445


def test_find_canon_match_resolves_doomsday_and_marvel_multiverse():
    doomsday = find_canon_match(1003596, "Qasoskorlar: Qiyomat kuni")
    assert doomsday is not None and doomsday[0] == "mcu" and doomsday[1]["chronological_order"] == 36

    holiday = find_canon_match(774752, "Galaktika qo'riqchilari: Bayram maxsus soni")
    assert holiday is not None and holiday[0] == "mcu"

    for tmdb_id, title in [
        (557, "O'rgimchak odam"),
        (1930, "Yangi O'rgimchak odam"),
        (324857, "O'rgimchak odam: Olamlar aro"),
        (335983, "Venom"),
        (36647, "Bleyd"),
        (263115, "Logan"),
    ]:
        match = find_canon_match(tmdb_id, title)
        assert match is not None and match[0] == "mcu" and match[1]["tmdb_id"] == tmdb_id
