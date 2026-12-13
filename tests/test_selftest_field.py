"""SELFTESTFLD-1213: the optional per-model `selftest` field must be machine-readable and validated.

`selftest` is the machine-readable twin of the "self-test ... judged <date>" clause the public notes
already carry (BEAMSELF-1212 §6.3 left only prose). It records why a model has no self-test result, so a
patrol scanner reads the exclusion without parsing prose. build.py validates it as an optional, model-level
object: {status in vocab 'selftest_status' (excluded/deferred/done), judged YYYY-MM-DD, reason non-empty}.

Run: python3 tests/test_selftest_field.py (stdlib only, exit 0 = pass). The test_selftest_field() wrapper
lets a bare `pytest tests/` collect it.

Red against the tree before SELFTESTFLD-1213 (build.py validate() had no `selftest` block, so every
malformed value below was accepted and the assertions failed); green after it judges missing/illegal red.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import build


def model(**over):
    m = {"id": "x-model", "name": "X Model", "maker": "acme", "context": "1M", "image_input": "no"}
    m.update(over)
    return m


def errs_for(m):
    """The self-test errors build.py raises for one model row (empty = accepted)."""
    return [e for e in build.validate([], [], [m]) if ".selftest" in e]


def test_valid_selftest_is_accepted():
    ok = model(selftest={"status": "excluded", "judged": "2026-12-10",
                         "reason": "every free route may train on prompts, so benchmark items are not sent"})
    assert errs_for(ok) == [], errs_for(ok)


def test_a_model_without_selftest_is_still_valid():
    # optional: the other ~135 models carry no selftest and must not be judged red by it
    assert errs_for(model()) == []


def test_missing_subfield_is_red():
    for miss in ("status", "judged", "reason"):
        st = {"status": "deferred", "judged": "2026-12-10", "reason": "awaiting a first-party source"}
        del st[miss]
        got = errs_for(model(selftest=st))
        assert f"missing field {miss!r}" in " ".join(got), (miss, got)


def test_status_outside_the_vocab_is_red():
    got = errs_for(model(selftest={"status": "maybe", "judged": "2026-12-10", "reason": "x"}))
    assert "is not in vocab selftest_status" in " ".join(got), got


def test_bad_judged_date_is_red():
    got = errs_for(model(selftest={"status": "done", "judged": "2026/12/10", "reason": "x"}))
    assert "judged must be a date" in " ".join(got), got


def test_blank_reason_is_red():
    got = errs_for(model(selftest={"status": "excluded", "judged": "2026-12-10", "reason": "   "}))
    assert "reason must say why" in " ".join(got), got


def test_selftest_must_be_an_object():
    got = errs_for(model(selftest="excluded"))
    assert "must be an object" in " ".join(got), got


def test_real_data_records_the_two_exclusions():
    # beam: may_train routes -> excluded; coding-kimi-k3: name-level identity only -> deferred.
    # The whole table must validate clean, so the shipped values are accepted by the same validator.
    lanes, events, models = build.load("lanes"), build.load("events"), build.load("models")
    assert build.validate(lanes, events, models) == [], build.validate(lanes, events, models)
    by = {m["id"]: m for m in models}
    assert by["beam"]["selftest"]["status"] == "excluded", by["beam"].get("selftest")
    assert by["coding-kimi-k3"]["selftest"]["status"] == "deferred", by["coding-kimi-k3"].get("selftest")
    for mid in ("beam", "coding-kimi-k3"):
        st = by[mid]["selftest"]
        assert st["judged"] == "2026-12-10" and st["reason"].strip(), (mid, st)


def main():
    for name in sorted(globals()):
        fn = globals()[name]
        if name.startswith("test_") and callable(fn) and name != "test_selftest_field":
            fn()
    print("ok: selftest field optional; missing/illegal judged red; beam excluded + kimi-k3 deferred, table clean")


def test_selftest_field():
    main()


if __name__ == "__main__":
    main()
