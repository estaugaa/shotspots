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
    assert prop is None and "needs cameras and photos" in why


def test_thin_data_proposes_nothing():
    ev = tuner.evaluate({"webcams": synth(7, 50, TRUE, 8, 7)}, CUR)
    assert ev["candidate"] is None and tuner.decide(ev, CUR)[0] is None


def test_forward_check_judges_only_new_days():
    old = synth(10, 30, CUR, 8, 8); new = synth(6, 30, TRUE, 8, 9, start=20)
    prev = {"at": old[-1]["day"] + "T15:00:00Z", "proposal": TRUE}
    fwd = tuner.forward_check(prev, {"webcams": old + new}, CUR)
    assert fwd["sources"]["webcams"]["n"] == len(new) and fwd["verdict"] == "better"
    assert tuner.forward_check(None, {"webcams": new}, CUR) is None


def test_two_photo_sources_are_one_truth_family(monkeypatch):
    monkeypatch.setattr(tuner, "BOOT", 60)
    src = {"photos": synth(25, 30, TRUE, 8, 9), "colour": synth(25, 30, TRUE, 8, 10)}   # same photos, other cloud inputs
    ev = tuner.evaluate(src, CUR)
    assert set(ev["better_on"]) == {"photos", "colour"}
    prop, why = tuner.decide(ev, CUR)
    assert prop is None and "1 truth family" in why


def test_colour_set_reads_hrrr_or_goes(tmp_path, monkeypatch):
    import gzip
    d = tmp_path / "hist" / "colour"; d.mkdir(parents=True)
    with gzip.open(d / "colour.csv.gz", "wt", encoding="utf-8") as f:
        f.write("date,event,sid,vivid_sky,h_low,h_mid,h_high,g_low,g_mid,g_high\n"
                "2025-06-01,sunset,PDX,0.4,10,50,0,5,60,20\n2025-06-02,sunrise,PDX,0.2,,,,1,2,3\n")
    monkeypatch.setattr(tuner, "DATA", tmp_path)
    h, g = tuner.load_colour("h"), tuner.load_colour("g")
    assert len(h) == 1 and h[0]["mid"] == 50 and h[0]["p_low"] is None and h[0]["day"] == "2025-06-01"
    assert len(g) == 2 and g[1]["high"] == 3


def test_a_family_with_a_losing_member_does_not_count():
    ev = {"better_on": ["webcams", "photos"], "sources": {"webcams": {"gain": 0.1}, "photos": {"gain": 0.08}, "colour": {"gain": -0.09},
                                                         "camvivid": {"n": 5}}}
    assert tuner.families(ev) == ["cameras"]
