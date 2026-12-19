import csv
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace as NS

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import generate_summaries as gs  # noqa: E402

# --- Batch result handling -------------------------------------------------


def _msg(stop_reason="end_turn", texts=("A summary.",), stop_details=None):
    content = [NS(type="thinking", thinking="")] + [NS(type="text", text=t) for t in texts]
    return NS(stop_reason=stop_reason, content=content, stop_details=stop_details)


def _item(result):
    return NS(custom_id="state-rep__third-suffolk", result=result)


def test_succeeded_result_returns_text():
    item = _item(NS(type="succeeded", message=_msg()))
    assert gs.parse_batch_result(item) == ("A summary.", None)


def test_refusal_is_a_failure_with_category():
    item = _item(NS(type="succeeded", message=_msg("refusal", (), NS(category="bio"))))
    text, err = gs.parse_batch_result(item)
    assert text is None and err == "stop_reason refusal (bio)"


def test_max_tokens_is_a_failure():
    item = _item(NS(type="succeeded", message=_msg("max_tokens")))
    assert gs.parse_batch_result(item) == (None, "stop_reason max_tokens")


def test_errored_and_expired_results():
    errored = _item(NS(type="errored", error=NS(error=NS(type="overloaded_error"))))
    assert gs.parse_batch_result(errored) == (None, "batch result overloaded_error")
    assert gs.parse_batch_result(_item(NS(type="expired"))) == (None, "batch result expired")


def test_empty_text_is_a_failure():
    item = _item(NS(type="succeeded", message=_msg(texts=("  ",))))
    assert gs.parse_batch_result(item) == (None, "no text in response")


# --- Direct requests (Bedrock) ---------------------------------------------

FACTS = [{"custom_id": f"us-house__d{i}", "office": "U.S. House", "district": f"D{i}"}
         for i in range(6)]


def _status_error(code):
    import anthropic
    import httpx2

    response = httpx2.Response(code, request=httpx2.Request("POST", "https://example.invalid"))
    cls = {403: anthropic.PermissionDeniedError, 429: anthropic.RateLimitError}[code]
    return cls("error message", response=response, body=None)


class FakeClient:
    """Stands in for AnthropicBedrockMantle; `outcomes` maps a district's
    fact-sheet marker to a message or an exception."""

    def __init__(self, outcomes=None):
        self.outcomes = outcomes or {}
        self.calls = []
        self.messages = self

    def create(self, **params):
        self.calls.append(params)
        content = params["messages"][0]["content"]
        for marker, outcome in self.outcomes.items():
            if f'"{marker}"' in content:
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
        return _msg()


def test_direct_requests_use_bedrock_model_and_same_prompt():
    client = FakeClient()
    results = gs.run_direct(FACTS, client, gs.BEDROCK_MODEL, workers=2)
    assert results == {f["custom_id"]: ("A summary.", None) for f in FACTS}
    assert len(client.calls) == len(FACTS)
    params = client.calls[0]
    assert params["model"] == "us.anthropic.claude-opus-5-5"
    assert params["system"] == gs.SYSTEM_PROMPT
    assert params["output_config"] == {"effort": gs.EFFORT}


def test_direct_request_failures_are_reported_per_district():
    client = FakeClient({
        "us-house__d1": _msg("refusal", (), NS(category="cyber")),
        "us-house__d2": _status_error(429),
    })
    results = gs.run_direct(FACTS, client, gs.BEDROCK_MODEL, workers=1)
    assert results["us-house__d1"] == (None, "stop_reason refusal (cyber)")
    assert results["us-house__d2"][0] is None
    assert results["us-house__d2"][1].startswith("HTTP 429 RateLimitError")
    assert sum(1 for text, _ in results.values() if text) == len(FACTS) - 2


def test_direct_requests_stop_after_permission_error():
    client = FakeClient({"us-house__d0": _status_error(403)})
    results = gs.run_direct(FACTS, client, gs.BEDROCK_MODEL, workers=1)
    assert results["us-house__d0"][1].startswith("HTTP 403 PermissionDeniedError")
    assert len(client.calls) == 1
    skipped = [err for text, err in results.values() if err and "skipped" in err]
    assert len(skipped) == len(FACTS) - 1


def test_direct_requests_stop_after_credential_error():
    client = FakeClient({"us-house__d0": RuntimeError("Token has expired")})
    results = gs.run_direct(FACTS, client, gs.BEDROCK_MODEL, workers=1)
    assert results["us-house__d0"] == (None, "RuntimeError: Token has expired")
    assert len(client.calls) == 1


def test_custom_id_and_only_forms():
    assert gs.custom_id("State Senate", "Berkshire, Hampden, Franklin and Hampshire") == (
        "state-senate__berkshire-hampden-franklin-and-hampshire"
    )
    assert gs.parse_only(["state-rep/third-suffolk", "us-house__sixth"]) == {
        "state-rep__third-suffolk",
        "us-house__sixth",
    }


# --- Append to district_summaries.csv --------------------------------------

EXISTING = [
    {"office": "State Representative", "district": "Third Suffolk",
     "effective_date": "2023-01-04", "summary": "Old text, with a comma."},
    {"office": "U.S. House", "district": "Sixth",
     "effective_date": "2023-01-04", "summary": "Old text."},
]

NEW = [
    {"office": "State Representative", "district": "Third Suffolk",
     "effective_date": "2026-12-18", "summary": "New text, with a comma."},
    {"office": "U.S. House", "district": "Sixth",
     "effective_date": "2026-12-18", "summary": "New text."},
]


def _validation(rows, flagged="", resolved=""):
    return [{"custom_id": "", "office": r["office"], "district": r["district"],
             "flagged": flagged, "flags": "x" if flagged else "", "resolved": resolved,
             "summary": r["summary"]} for r in rows]


@pytest.fixture
def target(tmp_path):
    path = tmp_path / "district_summaries.csv"
    with open(path, "w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=gs.SUMMARY_FIELDS, quoting=csv.QUOTE_NONNUMERIC)
        w.writeheader()
        w.writerows(EXISTING)
    return path


def _read(path):
    with open(path, newline="") as fh:
        return list(csv.DictReader(fh))


def test_append_adds_rows_and_keeps_existing(target):
    gs.check_ready_to_append(NEW, _validation(NEW), expected_count=2)
    assert gs.append_rows(target, NEW) == 2
    rows = _read(target)
    assert rows[:2] == EXISTING
    assert rows[2:] == NEW


def test_append_refuses_unresolved_flags():
    with pytest.raises(gs.AppendError, match="unresolved"):
        gs.check_ready_to_append(NEW, _validation(NEW, flagged="yes"))
    gs.check_ready_to_append(NEW, _validation(NEW, flagged="yes", resolved="yes"))


def test_append_refuses_stale_validation():
    stale = _validation(NEW)
    stale[0]["summary"] = "Text before the reviewer's edit."
    with pytest.raises(gs.AppendError, match="out of date"):
        gs.check_ready_to_append(NEW, stale)


def test_append_refuses_wrong_count_and_duplicates():
    with pytest.raises(gs.AppendError, match="expected 217"):
        gs.check_ready_to_append(NEW, _validation(NEW), expected_count=217)
    with pytest.raises(gs.AppendError, match="duplicate"):
        gs.check_ready_to_append(NEW + NEW[:1], _validation(NEW))


def test_append_refuses_duplicate_effective_date(target):
    gs.append_rows(target, NEW)
    before = target.read_text()
    with pytest.raises(gs.AppendError, match="already has a row"):
        gs.append_rows(target, NEW)
    assert target.read_text() == before


def test_append_refuses_unknown_district(target):
    bad = [dict(NEW[0], district="3rd Suffolk")]
    with pytest.raises(gs.AppendError, match="unknown district key"):
        gs.append_rows(target, bad)


def test_append_against_copy_of_real_file(tmp_path):
    real = Path(__file__).resolve().parents[4] / "ma-election-db/data/district_summaries.csv"
    if not real.exists():
        pytest.skip("sibling ma-election-db checkout not present")
    copy = tmp_path / "district_summaries.csv"
    shutil.copy(real, copy)
    existing = _read(copy)
    new = [dict(r, effective_date="2099-01-01", summary="Test text.")
           for r in existing if r["effective_date"] == "2023-01-04"]
    gs.append_rows(copy, new)
    rows = _read(copy)
    assert rows[: len(existing)] == existing
    assert len(rows) == len(existing) + len(new)
