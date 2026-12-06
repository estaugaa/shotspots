"""Unified sky model (pipeline/unified.py): features, held-out fit against the formula, 2+ sources rule."""
import random
from pipeline import tuner, unified
from pipeline.camtruth import sky_q

CUR = {"canvasFloor": 0.32, "lowBroken": 0.85, "lowDeck": 0.4}


def synth(n_days, per_day, truth, seed):
    rnd = random.Random(seed); rows = []
    for d in range(n_days):
        day = f"2026-{10 + d // 28:02d}-{1 + d % 28:02d}"
        for _ in range(per_day):
            r = {"low": rnd.randint(0, 100), "mid": rnd.randint(0, 100), "high": rnd.randint(0, 100), "pop": rnd.choice([0, 0, 0, 70]),
                 "p_low": rnd.randint(0, 100), "p_mid": rnd.randint(0, 100), "prev": rnd.choice([0, 0, 0, 1.0]), "event": rnd.choice(["sunrise", "sunset"]),
                 "day": day, "region": rnd.choice("ab")}
            r["y"] = truth(r) + rnd.gauss(0, 10)
            rows.append(r)
    return rows


def formula(r):
    return sky_q(r["low"], r["mid"], r["high"], r["pop"], r["p_low"], r["p_mid"], CUR)


def other_world(r):
    """Colour driven by things the formula can't express: clearing after rain, a hard step at the sun gap."""
    return 40 * (r["prev"] >= 0.5 and r["pop"] < 60) + 30 * (max(r["p_low"], r["p_mid"] * 0.6) < 45) + 0.2 * r["mid"]


def test_features_bins_and_flags():
    f = unified.features({"low": 80, "mid": 20, "high": 90, "pop": 0, "p_low": None, "p_mid": None, "prev": 1.0, "event": "sunrise", "face": 30})
    assert {"low5", "cirrus", "clearing", "sunrise", "sun_facing", "gap_unknown", "deck_under_canvas"} <= set(f)
    assert "rain" not in f


def test_model_wins_where_the_formula_cannot_follow(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    src = {"webcams": synth(25, 30, other_world, 1), "photos": synth(25, 30, other_world, 2)}
    ev = unified.evaluate(src, CUR)
    assert set(ev["better_on"]) == {"webcams", "photos"}
    assert ev["model"]["clearing"] > 0.1 and ev["model"]["gap0"] > ev["model"]["gap4"]


def test_no_switch_when_the_formula_is_the_truth(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    ev = unified.evaluate({"webcams": synth(25, 30, formula, 3), "photos": synth(25, 30, formula, 4)}, CUR)
    assert len(ev["better_on"]) < 2


def test_thin_sources_are_not_judged():
    ev = unified.evaluate({"webcams": synth(8, 40, other_world, 5)}, CUR)
    assert ev["better_on"] == [] and "not enough" in ev["sources"]["webcams"]["note"]
