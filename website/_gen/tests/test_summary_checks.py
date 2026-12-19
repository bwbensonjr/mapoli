import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from summary_checks import count_sentences, validate_summary  # noqa: E402

FACT = {
    "district": "Third Suffolk",
    "officeholder": {
        "display": "Aaron M. Michlewitz (D-Boston)",
        "last_name": "Michlewitz",
        "first_won": 2009,
        "new_in_2026": False,
    },
    "prior_officeholder": None,
    "latest_election": {"date": "2026-11-03", "candidates": [{"percent": 100}]},
    "pvi": {"latest": "D+29"},
    "demographics": {"population": 37819, "area_sq_mi": 1.36, "college_degree_pct": 51},
}

CHANGED = {
    "district": "Eighteenth Essex",
    "officeholder": {
        "display": "Connor A. Murray (D-Andover)",
        "last_name": "Murray",
        "first_won": 2026,
        "new_in_2026": True,
    },
    "prior_officeholder": {"display": "Tram T. Nguyen (D-Andover)", "last_name": "Nguyen"},
    "latest_election": {"date": "2026-11-03", "candidates": [{"percent": 62}, {"percent": 38}]},
    "demographics": {"population": 47457},
}

GOOD = (
    "The Third Suffolk State Representative District covers parts of downtown "
    "Boston and has been represented by Aaron M. Michlewitz (D-Boston) since 2009."
)


def test_good_summary_has_no_flags():
    assert validate_summary(GOOD, FACT) == []


def test_missing_summary():
    assert validate_summary("  ", FACT) == ["missing summary"]


def test_length_limit():
    flags = validate_summary(GOOD + " " + "x" * 500, FACT)
    assert any(f.startswith("too long") for f in flags)


def test_sentence_count_ignores_initials_and_abbreviations():
    assert count_sentences("Aaron M. Michlewitz (D-Boston) holds the U.S. seat. It is small.") == 2
    assert count_sentences("John R. Cronin, Jr. won in 2026.") == 1
    assert count_sentences("It covers 1.36 square miles.") == 1


def test_too_many_sentences():
    text = GOOD + " It is small. It is dense."
    assert any("sentences" in f for f in validate_summary(text, FACT))


def test_line_break_and_markup():
    assert "contains a line break" in validate_summary(GOOD.replace(" and ", "\nand "), FACT)
    assert "contains markdown emphasis or code" in validate_summary("**" + GOOD + "**", FACT)
    assert "contains heading" in validate_summary("# " + GOOD, FACT)
    assert "contains HTML tag" in validate_summary("<p>" + GOOD + "</p>", FACT)
    assert "contains markdown link" in validate_summary(GOOD + " [map](x.html)", FACT)


def test_wrapped_in_quotes():
    assert "wrapped in quotes" in validate_summary('"' + GOOD + '"', FACT)


def test_officeholder_name_required():
    text = GOOD.replace("Aaron M. Michlewitz", "Someone Else")
    assert any("does not name officeholder" in f for f in validate_summary(text, FACT))


def test_prior_officeholder_mention_flagged():
    text = (
        "Connor A. Murray (D-Andover) won the Eighteenth Essex seat in November 2026, "
        "succeeding Tram T. Nguyen."
    )
    flags = validate_summary(text, CHANGED)
    assert any("mentions prior officeholder 'Nguyen'" in f for f in flags)


SAME_SURNAME = {
    "district": "Worcester and Middlesex",
    "officeholder": {
        "display": "John R. Cronin, Jr. (D-Fitchburg)",
        "last_name": "Cronin",
        "first_won": 2026,
        "new_in_2026": True,
    },
    "prior_officeholder": {"display": "John J. Cronin (D-Fitchburg)", "last_name": "Cronin"},
    "latest_election": {"date": "2026-11-03", "candidates": [{"percent": 80}]},
}


def test_prior_with_same_surname_matched_by_full_name():
    ok = "John R. Cronin, Jr. (D-Fitchburg) won the seat in November 2026 with 80% of the vote."
    assert not any("prior" in f for f in validate_summary(ok, SAME_SURNAME))
    bad = ok + " He succeeds John J. Cronin."
    assert any("mentions prior officeholder 'John J. Cronin'" in f
               for f in validate_summary(bad, SAME_SURNAME))


def test_small_decimals_accept_one_place_rounding():
    ok = GOOD.replace("since 2009", "since 2009, in 1.4 square miles")
    assert not any("numbers" in f for f in validate_summary(ok, FACT))
    bad = GOOD.replace("since 2009", "since 2009, in 1.5 square miles")
    assert any("1.5" in f for f in validate_summary(bad, FACT))


def test_numbers_must_come_from_fact_sheet():
    ok = GOOD.replace("since 2009", "since 2009 and won 100% in 2026")
    assert not any("numbers not in fact sheet" in f for f in validate_summary(ok, FACT))
    bad = GOOD.replace("since 2009", "since 2011")
    assert "numbers not in fact sheet: 2011" in validate_summary(bad, FACT)


def test_rounded_numbers_are_accepted():
    text = GOOD.replace("since 2009", "since 2009, with about 38,000 residents")
    assert not any("numbers not in fact sheet" in f for f in validate_summary(text, FACT))
    far = GOOD.replace("since 2009", "since 2009, with about 45,000 residents")
    assert any("45000" in f for f in validate_summary(far, FACT))


def test_percent_within_one_point():
    text = (
        "Connor A. Murray (D-Andover) won the Eighteenth Essex seat in November 2026 "
        "with 63% of the vote."
    )
    assert not any("numbers" in f for f in validate_summary(text, CHANGED))
    worse = text.replace("63%", "70%")
    assert any("70%" in f for f in validate_summary(worse, CHANGED))


def test_changed_seat_always_flagged():
    text = "Connor A. Murray (D-Andover) won the Eighteenth Essex seat in November 2026."
    assert "seat changed hands in 2026: read in full" in validate_summary(text, CHANGED)
