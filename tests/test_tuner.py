"""Weekly tuner (pipeline/tuner.py): weights read from the app, held-out fit, decision and forward check."""
import random
from pipeline import tuner
from pipeline.camtruth import sky_q

CUR = {"canvasFloor": 0.32, "lowBroken": 0.85, "lowDeck": 0.4}
TRUE = {"canvasFloor": 0.6, "lowBroken": 0.5, "lowDeck": 0.2}


def synth(n_days, per_day, prm, noise, seed, start=0):
    rnd = random.Random(seed); rows = []
    for d in range(n_days):
        day = f"2026-{10 + (start + d) // 28:02d}-{1 + (start + d) % 28:02d}"
        for _ in range(per_day):
            r = {"low": rnd.choice([0, 20, 50, 80, 95]), "mid": rnd.randint(0, 100), "high": rnd.randint(0, 100), "pop": rnd.choice([0, 0, 0, 70]),
                 "p_low": rnd.randint(0, 100), "p_mid": rnd.randint(0, 100), "day": day, "region": rnd.choice("ab")}
            r["y"] = sky_q(r["low"], r["mid"], r["high"], r["pop"], r["p_low"], r["p_mid"], prm) + rnd.gauss(0, noise)
            rows.append(r)
    return rows


def test_weights_read_from_app_match_camtruth_defaults():
    assert tuner.current_weights() == CUR   # app/app.js TUNE_DEFAULT; camtruth and imagerate use the same DEF


def test_recovers_true_weights_and_is_better_on_two_sources(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    src = {"webcams": synth(25, 30, TRUE, 8, 1), "photos": synth(25, 30, TRUE, 8, 2)}
    ev = tuner.evaluate(src, CUR)
    assert ev["candidate"] == TRUE
    assert set(ev["better_on"]) == {"webcams", "photos"}
    prop, why = tuner.decide(ev, CUR)
    assert prop == TRUE and "webcams" in why


def test_no_change_when_current_is_true(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    src = {"webcams": synth(25, 30, CUR, 8, 3), "photos": synth(25, 30, CUR, 8, 4)}
    prop, why = tuner.decide(tuner.evaluate(src, CUR), CUR)
    assert prop is None


def test_one_source_is_not_enough(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    src = {"webcams": synth(25, 30, TRUE, 8, 5), "photos": synth(5, 30, TRUE, 8, 6)}   # photos: too few days
    ev = tuner.evaluate(src, CUR)
    assert "not enough" in ev["sources"]["photos"]["note"]
    prop, why = tuner.decide(ev, CUR)
    assert prop is None and "needs 2+" in why


def test_thin_data_proposes_nothing():
    ev = tuner.evaluate({"webcams": synth(7, 50, TRUE, 8, 7)}, CUR)
    assert ev["candidate"] is None and tuner.decide(ev, CUR)[0] is None


def test_forward_check_judges_only_new_days():
    old = synth(10, 30, CUR, 8, 8); new = synth(6, 30, TRUE, 8, 9, start=20)
    prev = {"at": old[-1]["day"] + "T15:00:00Z", "proposal": TRUE}
    fwd = tuner.forward_check(prev, {"webcams": old + new}, CUR)
    assert fwd["sources"]["webcams"]["n"] == len(new) and fwd["verdict"] == "better"
    assert tuner.forward_check(None, {"webcams": new}, CUR) is None
