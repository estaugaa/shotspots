"""Push alerts by area from the moments engine (pipeline/momentpush.py): which moment a device gets, and when none."""
import datetime as dt
from pipeline import momentpush as mp

NOW = dt.datetime(2026, 12, 7, 20, 0, tzinfo=dt.timezone.utc)
GRADES = {"kinds": {"align": {"show": True, "hit_pct": 55, "graded": 470}, "aurora": {"show": False, "hit_pct": 30, "graded": 584}}}


def m(kind="align", h=18, spot="s1", chance=70):
    return {"kind": kind, "t": (NOW + dt.timedelta(hours=h)).isoformat().replace("+00:00", "Z"), "spot": spot,
            "title": "Sun rises behind X", "detail": "", "chance": chance, "ev": "r", "conf": "low"}


def pick(cands, near=("s1", "s2"), own="45_-123", skip=()):
    return mp.pick({}, [("45_-123", x) if isinstance(x, dict) else x for x in cands], mp.shown_kinds(GRADES), NOW, set(near), own, set(skip))


def test_only_kinds_the_grading_shows():
    assert mp.shown_kinds(GRADES) == {"align"}
    assert pick([m(kind="aurora", spot=None)]) is None


def test_lead_window():
    assert pick([m(h=3)]) is None and pick([m(h=40)]) is None
    assert pick([m(h=6)]) is not None and pick([m(h=36)]) is not None


def test_spot_must_be_within_reach_and_skyonly_needs_own_tile():
    assert pick([m(spot="far")]) is None
    assert pick([("44_-120", m(spot=None))]) is None
    assert pick([("45_-123", m(spot=None))]) is not None


def test_best_chance_wins_and_home_skip():
    b = pick([m(chance=40, spot="s1"), m(chance=80, spot="s2")])
    assert b[1]["spot"] == "s2"
    assert pick([m()], skip={"align"}) is None


def test_quiet_hours_wrap_midnight():
    assert mp.quiet(23, 22, 6) and mp.quiet(5, 22, 6) and not mp.quiet(12, 22, 6) and not mp.quiet(3, 5, 5)


def test_message_says_record_and_modeled():
    x = m()
    d = mp.message(x, NOW + dt.timedelta(hours=18), -8 * 3600, "Manson Mesa", GRADES["kinds"]["align"])
    assert "55%" in d["body"] and "Modeled" in d["body"] and "Manson Mesa" in d["body"] and "Dec" in d["body"]


def test_run_caps_and_opt_in(monkeypatch):
    monkeypatch.setattr(mp, "read_json", lambda p, d=None: GRADES)
    monkeypatch.setattr(mp, "utcnow", lambda: NOW)
    monkeypatch.setattr(mp, "tile_moments", lambda la, lo: [("45_-123", m(spot="s1", h=18)), ("45_-123", m(spot="s2", h=20))])
    import pipeline.gonow as g
    monkeypatch.setattr(g, "_candidates", lambda v: [{"id": "s1", "name": "A"}, {"id": "s2", "name": "B"}])
    sub = {"lat": 45.5, "lon": -122.5, "kinds": ["color", "moments"], "utc_offset": -8 * 3600}
    sent = {}
    st = {"quiet_start": 22, "quiet_end": 6}
    first = mp.run({"ep1": sub, "ep2": dict(sub, kinds=["color"])}, sent, st)
    assert [e for e, _ in first] == ["ep1"]           # ep2 did not opt in
    assert mp.run({"ep1": sub}, sent, st) == []         # one a day
    monkeypatch.setattr(mp, "utcnow", lambda: NOW + dt.timedelta(days=1))
    monkeypatch.setattr(mp, "tile_moments", lambda la, lo: [("45_-123", m(spot="s1", h=18)), ("45_-123", m(spot="s2", h=44))])
    second = mp.run({"ep1": sub}, sent, st)
    assert len(second) == 1 and second[0][1]["tag"].endswith(m(spot="s2", h=44)["t"])   # the sent one isn't repeated
