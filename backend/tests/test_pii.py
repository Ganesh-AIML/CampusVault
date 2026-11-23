"""PII scrubber: the only text that leaves the machine is a scrubbed, user-approved query."""

import pytest

from app.agent.pii import names_in_text, only_placeholders, scrub


@pytest.mark.parametrize(
    ("query", "must_not_contain", "expected_fragment"),
    [
        ("mail anita.mehta@tcet.example about NAAC", "anita.mehta@", "[email]"),
        ("call 9876543210 for the form", "9876543210", "[phone]"),
        ("call +91 98765 43210 today", "98765", "[phone]"),
        ("landline 022-28461234", "28461234", "[phone]"),
        ("reach me on Ext. 2317", "2317", "[phone]"),
        ("aadhaar 1234 5678 9012 update", "5678", "[id]"),
        ("PAN ABCDE1234F income tax", "ABCDE1234F", "[id]"),
        ("result of 25AIML-A14 in DS", "25AIML-A14", "[id]"),
        ("receipt 20261104552 refund", "20261104552", "[id]"),
        ("is Prof. Anita Mehta on leave", "Mehta", "[name]"),
        ("Dr. Rao NAAC criterion 2 guidelines", "Rao", "[name]"),
    ],
)
def test_scrubs_identifiers(query, must_not_contain, expected_fragment):
    out = scrub(query)
    assert must_not_contain not in out and expected_fragment in out


def test_scrubs_names_from_private_documents():
    private = "Jay Parmar (25AIML-A14) missed ISE-1. Prof. Varun Saxena adjusted two lectures."
    names = names_in_text(private)
    assert {"Jay Parmar", "Parmar", "Varun Saxena", "Saxena"} <= names
    out = scrub("re-test rules for jay parmar absent due to fever", names)
    assert "parmar" not in out.lower() and "re-test rules" in out


def test_keeps_the_useful_part_of_the_query():
    assert scrub("UGC regulations 2026 for deemed universities") == (
        "UGC regulations 2026 for deemed universities"
    )
    assert scrub("GATE 2027 exam date") == "GATE 2027 exam date"  # years are not ids


def test_only_placeholders():
    assert only_placeholders("[name] [phone]")
    assert not only_placeholders("[name] leave rules UGC")
