"""Ensemble chance of colour (pipeline/ensemble.py): member rules, path points, and the gate that keeps it out of scores
until it beats the app's own sky score at webcams."""
import datetime as dt, random
from pipeline import archive, ensemble


def test_dest_and_member_rules():
    la, lo = ensemble.dest(45.0, -122.0, 90, 111.2)
    assert abs(la - 45.0) < 0.1 and abs(lo - (-122.0 + 1 / 0.707)) < 0.05
    cam = {"low": [0, 0, 70, 0], "mid": [40, 5, 40, 40], "high": [0, 0, 0, 0]}
    near = {"low": [10, 10, 10, 50], "mid": [0] * 4, "high": [0] * 4}
    far = {"low": [0, 0, 0, 0], "mid": [20, 20, 20, 20], "high": [0] * 4}
    m = ensemble.member_chance(cam, near, far)
    # members: 1 gap+canvas -> colour; 2 gap, no canvas; 3 gap, low deck overhead; 4 blocked
    assert m["n"] == 4 and m["p_gap"] == 0.75 and m["p_colour"] == 0.25


def test_grade_use_only_when_better_than_the_app(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    rnd = random.Random(2); now = dt.datetime(2026, 12, 30, tzinfo=dt.timezone.utc)
    rows, truth, preds = [], {}, []
    for d in range(14):
        for c in range(30):
            t = dt.datetime(2026, 12, 1 + d, 16, tzinfo=dt.timezone.utc); warm = rnd.random() * 40
            rows.append({"date": t.date().isoformat(), "cam": f"c{c}", "kind": "sunrise", "hour": t.strftime("%Y-%m-%dT%H"), "made": "x", "lead": 1,
                         "n": 51, "p_gap": 0.5, "p_colour": round(warm / 40 + rnd.gauss(0, 0.1), 3), "canvas": 30, "block": 20})
            truth.setdefault((f"c{c}", "sunrise"), []).append((t, 50, warm))
            preds.append({"cam": f"c{c}", "kind": "sunrise", "peak": t.isoformat(), "start": (t - dt.timedelta(minutes=30)).isoformat(), "sk": {"q": rnd.random() * 100}})
    archive.append("ensfc", ensemble.FIELDS, rows, lambda r: r["date"], lambda r: (r["cam"], r["hour"], str(r["lead"])))
    archive.append_jsonl("predcams", [{"at": "2026-11-30T02:00:00Z", "rows": preds}], "2026-11")
    out = ensemble.grade(truth, "2026-11-01", now)
    a = out["all"]
    assert a["n"] == 420 and a["rho_rel_both_ens"] > 0.8 and abs(a["rho_rel_both_app"]) < 0.2 and out["use"]
    out2 = ensemble.grade({k: v[:5] for k, v in truth.items()}, "2026-11-01", now)
    assert not out2["use"]   # 5 days, 150 events: not enough
