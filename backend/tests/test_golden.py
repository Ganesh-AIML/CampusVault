"""Golden set: the committed file is valid against the corpus sources, and the validator works."""

import pytest

from eval import build_golden as bg

OK = {
    "id": "g-001",
    "user": "faculty_mehta",
    "question": "What is the minimum attendance for the ESE?",
    "answerable": True,
    "kb": "global",
    "relevant": [{"doc": "academic-rules-2026", "section": "1", "grade": 2}],
    "reference_answer": "75% in each course.",
    "style": "paraphrase",
}


def test_validator_accepts_good_item():
    assert bg.validate([OK]) == []


@pytest.mark.parametrize(
    ("change", "expected"),
    [
        (
            {"relevant": [{"doc": "academic-rules-2026", "section": "99.9", "grade": 2}]},
            "no section",
        ),
        ({"relevant": [{"doc": "nope", "section": "1", "grade": 2}]}, "unknown doc"),
        ({"relevant": [{"doc": "academic-rules-2026", "section": "1", "grade": 1}]}, "grade-2"),
        ({"question": "Attendance — how much?"}, "dash"),
        ({"style": "follow_up"}, "needs history"),
        (
            {"relevant": [{"doc": "shah-leave-record-2026", "section": "1", "grade": 2}]},
            "cannot read",
        ),
        ({"answerable": False, "kb": "none"}, "no relevant sections"),
        (
            {"answerable": False, "kb": "private", "relevant": [], "style": "isolation"},
            "leak_doc",
        ),
    ],
)
def test_validator_catches(change, expected):
    errors = bg.validate([{**OK, **change}])
    assert any(expected in e for e in errors), errors


def test_committed_golden_is_valid():
    if not bg.GOLDEN.exists():
        pytest.skip("golden.jsonl not built yet")
    items = bg.load_jsonl(bg.GOLDEN)
    assert bg.validate(items) == []
    assert len({it["id"] for it in items}) == len(items)
