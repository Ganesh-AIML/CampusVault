"""The tool-call grader decides the 'tool-calling reliability' number, so it gets tests."""

from eval.bench_models import TOOL_CASES, classify_tool_response, make_chunks


def call(name, arguments):
    return [{"function": {"name": name, "arguments": arguments}}]


def test_valid_call():
    assert classify_tool_response("web_search", call("web_search", {"query": "aicte"})) == "valid"
    assert classify_tool_response("list_my_documents", call("list_my_documents", {})) == "valid"


def test_arguments_as_json_string_are_accepted():
    assert classify_tool_response("web_search", call("web_search", '{"query": "x"}')) == "valid"


def test_failures():
    assert classify_tool_response("web_search", []) == "no_call"
    assert classify_tool_response("web_search", call("summarize_document", {})) == "wrong_tool"
    assert classify_tool_response("web_search", call("web_search", {})) == "invalid_args"
    assert (
        classify_tool_response("web_search", call("web_search", {"query": "  "})) == "invalid_args"
    )
    assert classify_tool_response("web_search", call("web_search", {"query": 5})) == "invalid_args"
    assert classify_tool_response("web_search", call("web_search", "{not json")) == "invalid_args"
    extra = {"query": "x", "user_email": "a@b.c"}
    assert classify_tool_response("web_search", call("web_search", extra)) == "invalid_args"


def test_negative_cases():
    assert classify_tool_response(None, []) == "correct_no_call"
    assert classify_tool_response(None, call("web_search", {"query": "hi"})) == "unneeded_call"


def test_case_set_shape():
    positives = [c for c in TOOL_CASES if c[1]]
    assert len(positives) == 20
    assert len(TOOL_CASES) - len(positives) == 5


def test_chunks_are_about_300_tokens():
    chunks = make_chunks(4)
    assert len(chunks) == 4
    assert all(len(c.split()) == 225 for c in chunks)
