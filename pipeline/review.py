"""Weekly one-page review (roadmap 5.4): Eric's only review. Started by tools/scheduler.py every 7 days (job.yml job=review),
writes feed/review.json, shown in the app under Settings > Weekly review (app/review.js).

One line per truth source with this week's number next to last week's (data/review_hist.jsonl keeps the numbers),
what changed (docs/DECISIONS.md lines dated in the last 7 days; the weekly tuner's lines in data/tune/changelog.txt,
proposals and rollbacks included) and what is stale or failing (feed/staleness.json). Only numbers the files hold are reported;
a source with nothing new says so."""
import datetime as dt, json, re, subprocess
from . import common
from .common import soft_fail

DAYS = 7
MIN_LOGS = 10   # fewer outing logs than this aren't scored (one log gave Brier 0.0)


def _feed(name):
    return common.read_json(common.FEED / f"{name}.json", None)


def _jsonl(path):
    out = []
    try:
        for line in open(path):
            line = line.strip()
            if line:
                try:
                    out.append(json.loads(line))
                except Exception as e:
                    soft_fail(f"review: bad line in {path.name}", e)
    except FileNotFoundError:
        pass
    return out


def _pct(x):
    return "?" if x is None else f"{round(x * 100)}%"


def _when(s):
    try:
        return dt.datetime.fromisoformat(str(s).replace("Z", "+00:00"))
    except Exception:
        return None


def webcams():
    c = _feed("camtruth")
    if not c:
        return None
    sf = c.get("sun_facing") or {}
    return {"id": "webcams", "title": "Webcams at sunrise/sunset", "kind": "MEASURED",
            "value": c.get("spearman_default"), "unit": "Spearman, sky formula vs webcam colour",
            "n": c.get("n"), "extra": f"sun-facing cameras {sf.get('spearman')} (n={sf.get('n')})" if sf else None}


def rated_photos():
    r = _feed("imagerate")
    if not r:
        return None
    p, w = r.get("photos") or {}, r.get("webcams") or {}
    return {"id": "rated_photos", "title": "Rated sky photos (CLIP)", "kind": "MODELED",
            "value": p.get("spearman_formula_vivid"), "unit": "Spearman, sky formula vs 'vivid sky'",
            "n": p.get("n"), "extra": f"webcam frames {w.get('spearman_formula_vivid')} (n={w.get('sky_frames_with_forecast')})" if w else None}


def outcome_logs(now):
    rows = common.read_json(common.DATA / "outcomes.json", {}) or {}
    week = [o for o in rows.values() if (_when(o.get("t")) or dt.datetime.min.replace(tzinfo=dt.timezone.utc)) > now - dt.timedelta(days=DAYS)]
    rep = _feed("report") or {}
    ev = {k: v for k, v in (rep.get("events") or {}).items() if v}
    col = ev.get("color")
    return {"id": "outcomes", "title": "Your outing logs", "kind": "MEASURED",
            "value": len(week), "unit": f"logged this week ({len(rows)} in all)", "n": None,
            "extra": (f"colour forecast Brier {col['brier']} over {col['n']} logs" if col and col.get("n", 0) >= MIN_LOGS
                      else f"{col['n'] if col else 0} logs with colour; the forecast is scored from {MIN_LOGS}")}


def fog_lowcloud():
    v = _feed("verify_obs")
    if not v:
        return None
    e = v.get("events") or {}
    f, lo = e.get("fog") or {}, e.get("low") or {}
    fp = _feed("fogprob") or {}
    return {"id": "fog_lowcloud", "title": "Fog and low cloud vs airports (day ahead)", "kind": "MEASURED",
            "value": lo.get("hit_rate"), "unit": "low cloud: share of cloudy mornings/evenings forecast",
            "n": lo.get("n"),
            "extra": "; ".join(x for x in [
                f"low cloud right {_pct(lo.get('accuracy'))} of the time vs {_pct(lo.get('accuracy_if_always_usual'))} always guessing the usual" if lo else "",
                f"fog: {_pct(f.get('hit_rate'))} of {f.get('hit', 0) + f.get('miss', 0)} foggy mornings/evenings forecast, {_pct(f.get('false_alarm_ratio'))} of fog forecasts wrong" if f else "",
                fp.get("shadow") or ""] if x)}


def scoring_test(now):
    """Main's publish checks (app-publish.yml: tests + tools/scoretest.py) log one line per check to branch diag-publish
    (history.txt) with the last scoretest.txt. (diag-scoretest is branch pushes, overwritten by any branch.)"""
    try:
        subprocess.run(["git", "fetch", "-q", "--depth=1", "origin", "diag-publish"], check=True, capture_output=True, timeout=60)
        hist = subprocess.run(["git", "show", "FETCH_HEAD:history.txt"], capture_output=True, text=True, check=True).stdout
        txt = subprocess.run(["git", "show", "FETCH_HEAD:scoretest.txt"], capture_output=True, text=True, check=True).stdout
    except Exception as e:
        soft_fail("review: publish check history", e)
        return None
    return scoring_from(hist, txt, now)


def scoring_from(hist, txt, now):
    rows = []
    for line in hist.splitlines():
        p = line.split()
        if len(p) >= 3 and (_when(p[0]) or now) > now - dt.timedelta(days=DAYS):
            rows.append((p[0], p[1][:8], p[2], "RETRIED" in line))
    m = re.search(r"(\d+)/(\d+) match", txt)
    fails = [r for r in rows if r[2] != "success"]
    retried = [r for r in rows if r[3]]
    last = f"last: {m.group(1)}/{m.group(2)} places with the expected top picks" if m else "last result unreadable"
    return {"id": "scoretest", "title": "Publish checks (tests + scoring test)", "kind": "MEASURED",
            "value": f"{len(rows) - len(fails)}/{len(rows)}" if rows else None, "unit": "passed this week" if rows else "no app change this week",
            "n": len(rows), "extra": "; ".join(x for x in [last, f"failed: {', '.join(r[1] for r in fails)}" if fails else "",
                                                            f"passed only on retry: {', '.join(r[1] for r in retried)}" if retried else ""] if x)}


def expectations(now):
    rows = [r for r in _jsonl(common.DATA / "test_history.jsonl") if (_when(r.get("at")) or now) > now - dt.timedelta(days=DAYS)]
    if not rows:
        return {"id": "expectations", "title": "Nightly expectations", "kind": "MEASURED", "value": None, "unit": "no nightly run this week", "n": 0, "extra": None}
    last = rows[-1]
    fails = {}
    for r in rows:
        for f in r.get("failed") or []:
            fails[f] = fails.get(f, 0) + 1
    return {"id": "expectations", "title": "Nightly expectations", "kind": "MEASURED",
            "value": f"{last.get('passed')}/{last.get('total')}", "unit": "passed last night", "n": len(rows),
            "extra": "; ".join(f"{k} (failed {n} of {len(rows)} runs)" for k, n in sorted(fails.items(), key=lambda x: -x[1])[:4]) or "all passed every night"}


def changes(now):
    out = []
    cut = (now - dt.timedelta(days=DAYS)).date().isoformat()
    try:
        for line in open(common.ROOT / "docs" / "DECISIONS.md", encoding="utf-8"):
            m = re.match(r"- (\d{4}-\d\d-\d\d)\b\s*(.*)", line.strip())
            if m and m.group(1) >= cut:
                t = m.group(2)
                out.append({"date": m.group(1), "text": t if len(t) <= 400 else t[:400].rsplit(" ", 1)[0] + " …"})
    except FileNotFoundError as e:
        soft_fail("review: DECISIONS.md", e)
    tuner = []
    try:   # pipeline/tuner.py: one line a run, "<date> [shadow] no change | would change ...: why; ... [-> ROLLBACK]"
        for line in open(common.DATA / "tune" / "changelog.txt", encoding="utf-8"):
            line = line.strip()
            if line[:10] >= cut:
                tuner.append({"at": line[:10], "change": line[11:][:500], "rollback": "ROLLBACK" in line})
    except FileNotFoundError:
        pass
    return sorted(out, key=lambda x: x["date"], reverse=True), tuner


def run():
    now = common.utcnow()
    srcs = []
    for f in (webcams, rated_photos, lambda: outcome_logs(now), fog_lowcloud, lambda: scoring_test(now), lambda: expectations(now)):
        try:
            x = f()
            if x:
                srcs.append(x)
        except Exception as e:
            soft_fail("review: a source", e)
    hist_p = common.DATA / "review_hist.jsonl"
    hist = _jsonl(hist_p)
    prev = next((h for h in reversed(hist) if (_when(h.get("at")) or now) < now - dt.timedelta(days=5)), None)
    for s in srcs:
        s["prev"] = (prev or {}).get("values", {}).get(s["id"])
    decided, tuner = changes(now)
    st = _feed("staleness") or {}
    probs = st.get("problems", [])
    attention = [f"{p['job']}: {p['problem']} ({p.get('note', '')})" for p in probs]
    for s in srcs:
        if s["id"] == "expectations" and s.get("extra") and "failed" in s["extra"]:
            attention.append(f"Nightly expectations: {s['extra']}")
        if s["id"] == "scoretest" and s.get("value") and s["value"].split("/")[0] != s["value"].split("/")[1]:
            attention.append(f"Publish checks {s['value']} passed: {s.get('extra')}")
    out = {"gen": common.iso(now), "week_from": (now - dt.timedelta(days=DAYS)).date().isoformat(), "sources": srcs,
           "decisions": decided, "tuner": tuner or None,
           "tuner_note": None if tuner else "The weekly tuner (pipeline/tuner.py) logged no run this week: no weight changes or rollbacks.",
           "stale": probs, "attention": attention}
    common.write_json("review.json", out, compact=False)
    hist.append({"at": common.iso(now), "values": {s["id"]: s.get("value") for s in srcs}})
    hist_p.parent.mkdir(parents=True, exist_ok=True)
    with open(hist_p, "w") as f:
        for h in hist[-104:]:
            f.write(json.dumps(h) + "\n")
    return f"{len(srcs)} sources, {len(decided)} decisions this week, {len(probs)} stale/failing"
