"""Staleness monitor (pipeline/staleness.py) and weekly review (pipeline/review.py)."""
import datetime as dt, json, sys
sys.path.insert(0, ".")
from pipeline import common, staleness, review

NOW = dt.datetime(2026, 11, 30, 18, 0, tzinfo=dt.timezone.utc)
ago = lambda h: (NOW - dt.timedelta(hours=h)).strftime("%Y-%m-%dT%H:%M:%SZ")


def test_stale_failing_and_repeating_soft_errors():
    hist = {}
    st = {"goes": {"ok": True, "at": ago(0.5)},
          "hrrr": {"ok": True, "at": ago(9)},                      # conditions every 3 h: 8 h allowed
          "skill": {"ok": False, "at": ago(2), "note": "HTTPError 503"},
          "deepnat": {"ok": True, "at": ago(500)},                  # on demand: no age rule
          "obs": {"ok": True, "at": ago(0.5), "soft": {"metar: bad row": {"n": 2, "first": "ValueError"}}}}
    probs = staleness.check(st, hist, NOW)
    kinds = {(p["job"], p["problem"]) for p in probs}
    assert kinds == {("hrrr", "stale"), ("skill", "failing")}
    assert next(p for p in probs if p["job"] == "hrrr")["rerun"] == ["conditions.yml"]
    assert next(p for p in probs if p["job"] == "skill")["rerun"] is None   # failures are flagged, not re-run
    # the same skipped error on 3 runs in a row is flagged; the same run seen twice counts once
    for h in (0.4, 0.4, 0.3, 0.2):
        st["obs"]["at"] = ago(h)
        probs = staleness.check(st, hist, NOW)
    assert hist["obs"]["soft"]["metar: bad row"] == 4   # first check + 3 newer runs (one repeated time counted once)
    assert ("obs", "soft") in {(p["job"], p["problem"]) for p in probs}
    st["obs"] = {"ok": True, "at": ago(0.1)}                         # a clean run resets the count
    assert ("obs", "soft") not in {(p["job"], p["problem"]) for p in staleness.check(st, hist, NOW)}


def test_soft_count_needs_new_runs(tmp_path):
    hist = {}
    st = {"obs": {"ok": True, "at": ago(0.5), "soft": {"x": {"n": 1}}}}
    for _ in range(5):   # the monitor runs every 30 min; one job run must count once
        staleness.check(st, hist, NOW)
    assert hist["obs"]["soft"]["x"] == 1


def test_every_expected_status_is_written_by_a_job():
    src = open("pipeline/__main__.py", encoding="utf-8").read() + open("pipeline/common.py", encoding="utf-8").read()
    for name in staleness.EXPECT:
        if name in ("camtruth", "datasquash"):   # written by its own workflow / tool
            continue
        assert f'"{name}"' in src, f"{name} has an age rule but no job writes that status"


def test_review_writes_one_page(tmp_path, monkeypatch):
    for k, v in (("FEED", tmp_path / "feed"), ("DATA", tmp_path / "data"), ("ROOT", tmp_path)):
        monkeypatch.setattr(common, k, v)
    monkeypatch.setattr(common, "utcnow", lambda: NOW)
    hist = f"{ago(24 * 9)} aaaaaaaaaa failure first try\n{ago(30)} bbbbbbbbbb failure first try\n{ago(2)} cccccccccc success RETRIED after unstable\n"
    monkeypatch.setattr(review, "scoring_test", lambda now: review.scoring_from(hist, "6/6 match.", now))
    (tmp_path / "feed").mkdir(); (tmp_path / "data").mkdir(); (tmp_path / "docs").mkdir()
    (tmp_path / "feed" / "camtruth.json").write_text(json.dumps({"n": 10, "spearman_default": 0.18, "sun_facing": {"n": 4, "spearman": 0.26}}))
    (tmp_path / "feed" / "staleness.json").write_text(json.dumps({"problems": [{"job": "hrrr", "problem": "stale", "note": "last ran 9 h ago"}]}))
    (tmp_path / "data" / "outcomes.json").write_text(json.dumps({"a": {"t": ago(30)}, "b": {"t": ago(24 * 20)}}))
    (tmp_path / "data" / "test_history.jsonl").write_text(json.dumps({"at": ago(5), "passed": 17, "total": 18, "failed": ["Acadia"]}) + "\n")
    (tmp_path / "data" / "review_hist.jsonl").write_text(json.dumps({"at": ago(24 * 7), "values": {"webcams": 0.12}}) + "\n")
    (tmp_path / "data" / "tune").mkdir()
    (tmp_path / "data" / "tune" / "changelog.txt").write_text("2026-11-16 shadow no change: old\n2026-11-30 shadow no change: photos only\n")
    (tmp_path / "docs" / "DECISIONS.md").write_text("- 2026-11-28 New thing.\n- 2026-11-01 Old thing.\n", encoding="utf-8")
    assert common.run_module("review", review.run, "MEASURED")
    r = json.loads((tmp_path / "feed" / "review.json").read_text())
    by = {s["id"]: s for s in r["sources"]}
    assert by["webcams"]["value"] == 0.18 and by["webcams"]["prev"] == 0.12
    assert by["outcomes"]["value"] == 1 and "2 in all" in by["outcomes"]["unit"]
    assert [d["date"] for d in r["decisions"]] == ["2026-11-28"]
    assert any("hrrr" in a for a in r["attention"]) and any("Publish checks 1/2" in a and "bbbbbbbb" in a and "cccccccc" in a for a in r["attention"]) and any("Acadia" in a for a in r["attention"])
    assert r["tuner"] == [{"at": "2026-11-30", "change": "shadow no change: photos only", "rollback": False}]
    assert len((tmp_path / "data" / "review_hist.jsonl").read_text().splitlines()) == 2
