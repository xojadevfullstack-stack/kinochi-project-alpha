"""RED/GREEN tests for MCU 2025-2026, Dune, and Winter Vibe canonical matching."""

from app.core.franchise_canon import CANON_FRANCHISES, find_canon_match


def test_find_canon_match_resolves_mcu_2025_2026_dune_and_winter_vibe():
    mcu_tb = find_canon_match(986056, "Momaqaldiroqlar")
    assert mcu_tb is not None and mcu_tb[0] == "mcu"

    mcu_sm = find_canon_match(969681, "O'rgimchak odam: Mutlaqo yangi kun")
    assert mcu_sm is not None and mcu_sm[0] == "mcu"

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
    assert doomsday is not None and doomsday[0] == "mcu"

    holiday = find_canon_match(774752, "Galaktika qo'riqchilari: Bayram maxsus soni")
    assert holiday is not None and holiday[0] == "mcu"

    for tmdb_id, title in [
        (557, "O'rgimchak odam"),
        (1930, "Yangi O'rgimchak odam"),
        (324857, "O'rgimchak odam: Olamlar aro"),
        (335983, "Venom"),
        (36647, "Bleyd"),
        (263115, "Logan"),
        (566525, "Shang-Chi va O'nta Uzuk afsonasi"),
        (524434, "Abadiylar"),
    ]:
        match = find_canon_match(tmdb_id, title)
        assert match is not None and match[0] == "mcu" and match[1]["tmdb_id"] == tmdb_id


def test_mcu_story_event_chronological_and_release_orders():
    items = CANON_FRANCHISES["mcu"]["items"]
    c_orders = [i["chronological_order"] for i in items]
    r_orders = [i["release_order"] for i in items]
    assert sorted(c_orders) == list(range(1, len(items) + 1))
    assert sorted(r_orders) == list(range(1, len(items) + 1))

    by_id = {i["tmdb_id"]: i["chronological_order"] for i in items}
    assert by_id[557] < by_id[558] < by_id[559] < by_id[634649]
    assert by_id[1930] < by_id[102382] < by_id[634649]
    assert by_id[335983] < by_id[634649] < by_id[569094]
    assert by_id[324857] < by_id[634649] < by_id[526896]
    assert by_id[315635] < by_id[299534] < by_id[566525] < by_id[429617] < by_id[524434] < by_id[634649]
    assert by_id[616037] < by_id[774752] < by_id[447365]
    assert by_id[36647] < by_id[533535]
    assert by_id[9480] < by_id[9947] < by_id[533535]
    assert by_id[263115] < by_id[533535]
    assert by_id[7220] < by_id[13056]
    assert by_id[1250] < by_id[71676]
    assert by_id[533535] < by_id[986056] < by_id[617126] < by_id[969681] < by_id[1003596]
    assert by_id[1003596] == len(items)
