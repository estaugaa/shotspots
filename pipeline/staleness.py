"""Staleness monitor (roadmap 5.3). Runs at the end of every GOES job (~30 min) over feed/status/*.json and writes
feed/staleness.json: every job whose status is older than its schedule allows, not ok, or carries the same skipped
error (soft_fail) on 3+ runs in a row. tools/scheduler.py, which runs right after, re-starts stale jobs it may start
(at most one a pass, never twice in 12 h); failing jobs are only flagged, since a failure usually needs a code fix.
The list shows in Settings (feed status) and in the weekly review."""
import datetime as dt, json
from . import common

H = 1
D = 24
# status name -> (largest normal age in hours, workflow + inputs that writes it, or None when tools/scheduler.py owns it).
# Ages leave room for one dropped run: the shared "pipeline" queue keeps only one waiting run, so a missed cycle is normal.
G, C, DY, W, M = ["goes.yml"], ["conditions.yml"], ["daily.yml"], ["weekly.yml"], ["monthly.yml"]
EXPECT = {
    # every ~30 min (Cloudflare cron -> goes.yml)
    "goes": (2 * H, G), "obs": (2 * H, G), "nwsfog": (2 * H, G), "alerts": (2 * H, G), "reports": (2 * H, G),
    "camtruth": (3 * H, None),   # runs after each GOES run (workflow_run)
    # every 3 h
    "hrrr": (8 * H, C), "fogabove": (8 * H, C), "birds": (8 * H, C), "weekend": (8 * H, C), "research_sync": (8 * H, C),
    # daily
    **{k: (36 * H, DY) for k in ["verify_obs", "terrain", "light", "spotphotos", "sounding", "flow", "sentinel", "access", "nps", "fish", "snow"]},
    "verify_outcomes": (36 * H, ["outcomes.yml"]),
    # weekly (Mondays 13 UTC) and monthly (1st, 15 UTC)
    **{k: (8 * D + 12 * H, W) for k in ["planner", "climatology", "phenology", "wildlife", "darksky", "darkgrid", "originality", "photostats", "photos"]},
    "verify_positions": (33 * D, M),
    # started by tools/scheduler.py when due
    **{k: (36 * H, None) for k in ["skill", "fogprob", "fcsnap_eve", "datasquash", "photoweather", "imagerate", "deeproutes"]},
    "climonat": (8 * D + 12 * H, None), "tuner": (8 * D + 12 * H, None), "review": (8 * D + 12 * H, None), "commonsphotos": (33 * D, None), "seedclean": (33 * D, None),
}
SOFT_RUNS = 3   # the same skipped error on this many runs in a row is flagged


def _age_h(at, now):
    try:
        return (now - dt.datetime.fromisoformat(at.replace("Z", "+00:00"))).total_seconds() / 3600
    except Exception:
        return None


def check(st, hist, now):
    """st: {name: status}, hist: {name: {"at", "soft": {key: runs in a row}}} (updated in place). Returns the problem list."""
    out = []
    for name, s in sorted(st.items()):
        if name == "staleness":
            continue
        h = hist.setdefault(name, {"at": None, "soft": {}})
        if s.get("at") != h["at"]:   # a new run of this job: carry the run-in-a-row counts forward
            soft = s.get("soft") or {}
            h["soft"] = {k: h["soft"].get(k, 0) + 1 for k in soft}
            h["at"] = s.get("at")
        age = _age_h(s.get("at", ""), now)
        exp = EXPECT.get(name)
        if exp and age is not None and age > exp[0]:
            out.append({"job": name, "problem": "stale", "age_h": round(age, 1), "max_h": exp[0], "rerun": exp[1],
                        "note": f"last ran {age:.0f} h ago (expected within {exp[0]} h)"})
        if not s.get("ok", False):
            out.append({"job": name, "problem": "failing", "age_h": None if age is None else round(age, 1), "rerun": None, "note": str(s.get("note", ""))[:200]})
        for k, n in h["soft"].items():
            if n >= SOFT_RUNS:
                first = ((s.get("soft") or {}).get(k) or {}).get("first")
                out.append({"job": name, "problem": "soft", "runs": n, "rerun": None, "note": f"{k}: {first or 'skipped'} ({n} runs in a row)"})
    return out


def run():
    now = common.utcnow()
    hist_p = common.DATA / "staleness_hist.json"
    hist = common.read_json(hist_p, {}) or {}
    probs = check(common.all_status(), hist, now)
    hist_p.parent.mkdir(parents=True, exist_ok=True)
    json.dump(hist, open(hist_p, "w"))
    common.write_json("staleness.json", {"gen": common.iso(now), "problems": probs})
    if not probs:
        return "all jobs on schedule, ok, no repeating skipped errors"
    by = {}
    for p in probs:
        by.setdefault(p["problem"], []).append(p["job"])
    return "; ".join(f"{k}: {', '.join(v)}" for k, v in by.items())
