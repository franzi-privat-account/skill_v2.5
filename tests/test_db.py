import pytest

from goae.core import db

V_OLD, V_NEW = "OLD", "NEW"


# --- Abfragen -----------------------------------------------------------------------------

def test_list_versions_is_distinct_and_sorted(make_db):
    make_db("B", [("1", "x", 1.0, "K")])
    make_db("A", [("1", "x", 1.0, "K"), ("2", "y", 2.0, "K")])
    assert db.list_versions() == ["A", "B"]


def test_get_chunk_hit_and_miss(make_db):
    make_db(V_OLD, [("5", "Beratung", 4.66, "Kap1")])
    row = db.get_chunk(V_OLD, "5")
    assert row["raw_text"] == "Beratung"
    assert row["fee_value"] == pytest.approx(4.66)
    assert db.get_chunk(V_OLD, "999") is None
    assert db.get_chunk("OTHER", "5") is None


def test_list_codes_sorted_numerically_not_alphabetically(make_db):
    make_db(V_OLD, [("100", "a", 1.0, "K"), ("9", "b", 1.0, "K"), ("10", "c", 1.0, "K")])
    assert db.list_codes(V_OLD) == ["9", "10", "100"]


def test_list_codes_by_chapter_excludes_code_and_respects_limit(make_db):
    make_db(V_OLD, [(str(i), "t", 1.0, "KapA") for i in range(1, 6)] + [("99", "t", 1.0, "KapB")])
    rows = db.list_codes_by_chapter(V_OLD, "KapA", exclude_code="3", limit=3)
    assert [r["code"] for r in rows] == ["1", "2", "4"]
    assert all(r["chapter"] == "KapA" for r in rows)


def test_get_review_items_only_unresolved(make_db):
    make_db(V_OLD, [])
    conn = db.get_connection()
    conn.execute("INSERT INTO goae_chunks_review(version, code, raw_text, reason, resolved) VALUES (?,?,?,?,?)",
                 (V_OLD, "1", "t", "unklar", 0))
    conn.execute("INSERT INTO goae_chunks_review(version, code, raw_text, reason, resolved) VALUES (?,?,?,?,?)",
                 (V_OLD, "2", "t", "erledigt", 1))
    conn.commit()
    conn.close()
    assert [r["code"] for r in db.get_review_items(V_OLD)] == ["1"]
    assert [r["code"] for r in db.get_review_items()] == ["1"]


# --- Volltextsuche -------------------------------------------------------------------------

@pytest.mark.parametrize("raw, expected", [
    ("Ultraschall", '"Ultraschall"'),
    ("Gebühr", '"Gebühr"'),
    ("a-b.c:d", '"a" "b" "c" "d"'),
    ("", '""'),
    ("!!! ???", '""'),
    ('foo" OR "bar', '"foo" "OR" "bar"'),   # FTS5-Operatoren werden zu normalen Suchwoertern
])
def test_fts5_safe_query(raw, expected):
    assert db._fts5_safe_query(raw) == expected


def test_search_fulltext_finds_matches_with_snippet(make_db):
    make_db(V_NEW, [("410", "Sonographie des Abdomens, Ultraschall", 20.0, "Kap"),
                    ("1", "Beratung", 5.0, "Kap")])
    hits = db.search_fulltext(V_NEW, "Ultraschall")
    assert [h["code"] for h in hits] == ["410"]
    assert "[Ultraschall]" in hits[0]["snippet"]


@pytest.mark.parametrize("query", ["Ultraschall.", "tele-medizin", 'a"b', "x:y", "(", ""])
def test_search_fulltext_never_raises_on_special_characters(make_db, query):
    make_db(V_NEW, [("1", "Ultraschall", 1.0, "K")])
    db.search_fulltext(V_NEW, query)  # darf keinen FTS5-Syntaxfehler werfen


def test_search_fulltext_is_scoped_to_version_and_limit(make_db):
    make_db(V_OLD, [("1", "Beratung", 1.0, "K")])
    make_db(V_NEW, [(str(i), "Beratung", 1.0, "K") for i in range(1, 6)])
    assert len(db.search_fulltext(V_OLD, "Beratung")) == 1
    assert len(db.search_fulltext(V_NEW, "Beratung", limit=2)) == 2


# --- Versionsvergleich -----------------------------------------------------------------------

def test_compare_versions_classifies_removed_added_changed_unchanged(make_db):
    make_db(V_OLD, [
        ("1", "Beratung", 10.0, "K"),            # bleibt gleich (nur Whitespace anders)
        ("2", "Untersuchung", 5.0, "K"),         # Gebuehr aendert sich
        ("3", "Wird gestrichen", 1.0, "K"),      # nur alt
        ("4", "Alter Text", 8.0, "K"),           # Text aendert sich
    ])
    make_db(V_NEW, [
        ("1", "Beratung  ", 10.0, "K"),
        ("2", "Untersuchung", 11.5, "K"),
        ("4", "Neuer Text", 8.0, "K"),
        ("5", "Neu eingefuehrt", 3.0, "K"),      # nur neu
    ])
    result = db.compare_versions(V_OLD, V_NEW)
    assert result["removed"] == ["3"]
    assert result["added"] == ["5"]
    assert result["unchanged_count"] == 1
    assert (result["total_old"], result["total_new"]) == (4, 4)
    changed = {c["code"]: c for c in result["changed"]}
    assert set(changed) == {"2", "4"}
    assert changed["2"]["fee_changed"] is True and changed["2"]["text_changed"] is False
    assert changed["4"]["text_changed"] is True and changed["4"]["fee_changed"] is False


def test_compare_versions_whitespace_only_difference_is_not_a_change(make_db):
    make_db(V_OLD, [("1", "Eine   Leistung\n mit Umbruch", 1.0, "K")])
    make_db(V_NEW, [("1", "Eine Leistung mit Umbruch", 1.0, "K")])
    result = db.compare_versions(V_OLD, V_NEW)
    assert result["changed"] == [] and result["unchanged_count"] == 1


def test_compare_versions_implied_factor_shift_and_notable_flag(make_db):
    # alt x 2,3 vs. neu: 10,00 -> 40,00 ergibt 40 / 23 = 1,74 (auffaellig); 5,00 -> 11,50 ergibt 1,0 (nicht auffaellig)
    make_db(V_OLD, [("5", "t", 10.0, "K"), ("6", "t", 5.0, "K"), ("7", "t", None, "K")])
    make_db(V_NEW, [("5", "t", 40.0, "K"), ("6", "t", 11.5, "K"), ("7", "t", 9.0, "K")])
    changed = {c["code"]: c for c in db.compare_versions(V_OLD, V_NEW)["changed"]}
    assert changed["5"]["implied_factor_shift"] == pytest.approx(1.74)
    assert changed["5"]["notable_shift"] is True
    assert changed["6"]["implied_factor_shift"] == pytest.approx(1.0)
    assert changed["6"]["notable_shift"] is False
    assert changed["7"]["implied_factor_shift"] is None      # Alt-Gebuehr fehlt -> keine Aussage
    assert changed["7"]["notable_shift"] is False


def test_compare_versions_orders_codes_by_length_then_alphabetically(make_db):
    make_db(V_OLD, [("10", "a", 1.0, "K"), ("9", "a", 1.0, "K"), ("100", "a", 1.0, "K")])
    make_db(V_NEW, [])
    assert db.compare_versions(V_OLD, V_NEW)["removed"] == ["9", "10", "100"]


# --- Schreiben --------------------------------------------------------------------------------

def test_update_chunk_updates_text_and_keeps_fts_in_sync(make_db):
    make_db(V_NEW, [("1", "alter Wortlaut Telemedizin", 5.0, "K")])
    db.update_chunk(V_NEW, "1", "neuer Wortlaut Videosprechstunde")
    assert db.get_chunk(V_NEW, "1")["raw_text"] == "neuer Wortlaut Videosprechstunde"
    assert [h["code"] for h in db.search_fulltext(V_NEW, "Videosprechstunde")] == ["1"]
    assert db.search_fulltext(V_NEW, "Telemedizin") == []      # alter Text nicht mehr auffindbar


def test_update_chunk_for_unknown_code_does_not_create_a_chunk(make_db):
    make_db(V_NEW, [("1", "Beratung", 5.0, "K")])
    db.update_chunk(V_NEW, "404", "Phantom")
    assert db.get_chunk(V_NEW, "404") is None
    assert db.search_fulltext(V_NEW, "Phantom") == []
