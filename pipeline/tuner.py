"""Weekly tuner (ROADMAP 5.1), SHADOW mode: refit the sky formula's weights on rolling truth and report what it would do.

Weights: canvasFloor, lowBroken, lowDeck (TUNE in app/app.js, read from there; camtruth.sky_q is the same formula).
They are the only TUNE weights the truth below can judge: the others (quality, distance, sun height, facing) need
spot-level outcomes, which the one-tap outing ratings will give once there are enough of them.

Truth sources (each a list of frames/photos with the forecast cloud at that moment and a measured outcome):
  webcams   road + ridge cameras, warm-pixel colour minus that camera's own median (data/archive/camtruth, last 60 days,
            current colour measure, frames showing sky, frozen feeds dropped: as camtruth.fit)
  camvivid  the same thumbnails rated by the image model: share of 'vivid colourful sky' (data/imagerate/webcams.csv.gz)
  photos    Commons golden-hour sky photos rated by the image model, with ERA5 cloud for that cell and hour
            (data/imagerate/rated.csv.gz + data/photoweather/wx), all years
  colour    rated Commons sky photos near a forecast airport (data/hist/colour, pipeline/colourhist.py) with HRRR's
            day-ahead low/mid/high (12 UTC run the day before): the setting the app forecasts in. No rain or sun-gap input
            in that set. vivid_sky ranks, it isn't odds (people post their best skies)
  outcomes  one-tap outing ratings (data/outcomes.json): they carry the app's score, not the cloud inputs, so they are
            counted and tracked here (current model vs colour seen) but can't refit the weights yet

webcams and camvivid are two measures of the same frames, and photos and colour largely the same photos with other cloud
inputs, so '2+ sources' means both independent truth families (FAMILY: cameras and photos), each with a member better
held out and none worse.

Held out by day: every day goes to one of 5 folds by a hash of its date (the same day is held out in every source at once).
For each fold the grid point with the best mean Spearman over the sources on the other days is applied to that fold's
days; the pooled held-out Spearman is compared with the current weights' on the same rows. Better = the 5th percentile of
the gain over 300 bootstrap resamples of whole days is above 0. A source needs 20+ days and 100+ rows to count.
Webcams are also held out by region (camera network) and reported.

Decision: a change is proposed only if the full-data best differs from the current weights AND it is better on 2+
truth families. In shadow mode nothing is published: the proposal, one changelog line, and next week's forward check (did last
week's proposal beat the current weights on the days since? if a published change does worse there, it is rolled back)
go to feed/tune.json, data/tune/log.jsonl and data/tune/changelog.txt.
Leaving shadow mode needs: the app reading feed/weights.json, and the workflow re-running the scoring test (#1
unchanged) and tools/expect.py with the new weights before writing it.

    python -m pipeline tuner
"""
import csv, datetime as dt, gzip, hashlib, json, random, re
from statistics import median
from .common import soft_fail, utcnow, iso, write_json, read_json, DATA, FEED, ROOT
from .camtruth import sky_q, _spearman, MV

SHADOW = True
KEYS = ("canvasFloor", "lowBroken", "lowDeck")
GRID = {"canvasFloor": (0.2, 0.32, 0.45, 0.6), "lowBroken": (0.5, 0.7, 0.85, 1.0), "lowDeck": (0.2, 0.3, 0.4, 0.6)}
FOLDS, BOOT, MIN_DAYS, MIN_ROWS, WEBCAM_DAYS = 5, 300, 20, 100, 60
FAMILY = {"webcams": "cameras", "camvivid": "cameras", "photos": "photos", "colour": "photos"}
SKY_MIN = 0.5   # as imagerate: at least half the image model's answer is a sky prompt
D = DATA / "tune"; LOG = D / "log.jsonl"; CHANGES = D / "changelog.txt"


def current_weights():
    """TUNE_DEFAULT from app/app.js (one source of truth), then a published feed/weights.json on top."""
    src = (ROOT / "app" / "app.js").read_text(encoding="utf-8")
    block = re.search(r"const TUNE_DEFAULT = \{(.*?)\};", src, re.S).group(1)
    w = {k: float(re.search(rf"\b{k}:\s*([0-9.]+)", block).group(1)) for k in KEYS}
    pub = read_json(FEED / "weights.json") or {}
    w.update({k: float(v) for k, v in (pub.get("params") or {}).items() if k in KEYS})
    return w


def _num(x):
    try:
        return float(x) if x not in (None, "") else None
    except ValueError:
        return None


def _q(r, prm):
    return sky_q(r["low"], r["mid"], r["high"], r["pop"], r["p_low"], r["p_mid"], prm)


# ---------- truth sources: rows {low, mid, high, pop, p_low, p_mid, y, day, region} ----------

def load_webcams(today):
    from . import archive
    rows, seen = [], {}
    for r in archive.read("camtruth", str(today - dt.timedelta(days=WEBCAM_DAYS)), "date"):
        if r.get("mv") != str(MV): continue
        v = {k: _num(r.get(k)) for k in ("low", "mid", "high", "pop", "p_low", "p_mid", "sky_warm", "sky_blue", "sky_grey")}
        if None in (v["low"], v["mid"], v["high"], v["sky_warm"]) or (v["sky_blue"] or 0) + (v["sky_grey"] or 0) < 25: continue
        v.update(cam=r["cam"], h=r.get("h"), day=r["date"], region=r.get("src") or "?", face=_num(r.get("face")), event=r.get("event"), min=_num(r.get("min")))
        rows.append(v); seen[(v["cam"], v["h"])] = seen.get((v["cam"], v["h"]), 0) + 1
    rows = [v for v in rows if seen[(v["cam"], v["h"])] == 1]   # a frame seen twice is a frozen or dead feed
    per = {}
    for v in rows: per.setdefault(v["cam"], []).append(v["sky_warm"])
    return [dict(v, y=v["sky_warm"] - median(per[v["cam"]])) for v in rows if len(per[v["cam"]]) >= 3]


def load_camvivid(today):
    from . import archive
    try:
        rated = list(csv.DictReader(gzip.open(DATA / "imagerate" / "webcams.csv.gz", "rt", encoding="utf-8")))
    except Exception as e:
        soft_fail("tuner: webcam ratings", e); return []
    arc = {}
    for a in archive.read("camtruth", str(today - dt.timedelta(days=WEBCAM_DAYS)), "date"):
        if a.get("mv") == str(MV): arc[(a["date"], re.sub(r"[^A-Za-z0-9]", "", a["cam"]), a["event"])] = a
    rows = []
    for r in rated:
        try:
            skyp = sum(float(r[k]) for k in ("vivid", "plain", "dull", "fog"))
        except (KeyError, TypeError, ValueError):
            continue
        a = arc.get((r["date"], r["cam"], r["event"]))
        if not a or skyp < SKY_MIN: continue
        v = {k: _num(a.get(k)) for k in ("low", "mid", "high", "pop", "p_low", "p_mid")}
        if None in (v["low"], v["mid"], v["high"]): continue
        rows.append(dict(v, y=float(r["vivid"]) / skyp, day=r["date"], region=a.get("src") or "?", face=_num(a.get("face")), event=r["event"], min=_num(r.get("min"))))
    return rows


def load_photos():
    from . import photoweather
    try:
        rated = list(csv.DictReader(gzip.open(DATA / "imagerate" / "rated.csv.gz", "rt", encoding="utf-8")))
    except Exception as e:
        soft_fail("tuner: photo ratings", e); return []
    wx, rows = {}, []
    for r in rated:
        if r.get("plain") in (None, ""): continue
        skyp = sum(float(r[k]) for k in ("vivid", "plain", "dull", "fog"))
        if skyp < SKY_MIN and "s" not in (r.get("words") or ""): continue
        if r["cell"] not in wx: wx[r["cell"]] = photoweather._read(photoweather.WX / f"{r['cell']}.json.gz", {})
        w = (wx[r["cell"]].get(r["date"]) or {}).get(r["event"])
        if not w or any(x is None for x in w[:4]): continue
        low, mid, high, prc, snow, code, prev = w
        rain = prc >= 0.2 or code in (61, 63, 65, 80, 81, 82, 95)
        rows.append({"low": low, "mid": mid, "high": high, "pop": 100 if rain else 0, "p_low": None, "p_mid": None,
                     "y": float(r["vivid"]) / max(skyp, 1e-6), "day": r["date"], "region": r["cell"],
                     "event": {"r": "sunrise", "s": "sunset"}.get(r["event"], r["event"]), "prev": prev, "snow": snow})
    return rows


def load_colour(kind="h"):
    """Rated sky photos near forecast airports with HRRR day-ahead ('h') or GOES-measured ('g') low/mid/high."""
    try:
        rated = list(csv.DictReader(gzip.open(DATA / "hist" / "colour" / "colour.csv.gz", "rt", encoding="utf-8")))
    except FileNotFoundError:
        return []
    except Exception as e:
        soft_fail("tuner: colour set", e); return []
    rows = []
    for r in rated:
        v = {k: _num(r.get(f"{kind}_{k}")) for k in ("low", "mid", "high")}; y = _num(r.get("vivid_sky"))
        if None in v.values() or y is None: continue
        rows.append(dict(v, pop=0, p_low=None, p_mid=None, y=y, day=r["date"], region=r["sid"], event=r["event"]))
    return rows


def families(ev):
    """Truth families the fit is better on: one member better (gain 5th pct > 0) and no judged member losing (gain < 0)."""
    s = ev.get("sources", {}); fam = {}
    for k, v in s.items():
        if v.get("gain") is not None: fam.setdefault(FAMILY.get(k, k), []).append(k)
    return sorted(f for f, ks in fam.items() if any(k in ev["better_on"] for k in ks) and all(s[k]["gain"] >= 0 for k in ks))


def outcomes_tracking():
    """Current model vs colour seen on one-tap outing ratings (no refit: they carry the score, not the cloud inputs)."""
    o = read_json(DATA / "outcomes.json") or {}
    rank = {"none": 0, "some": 1, "great": 2}
    pts = []
    for v in o.values():
        try:
            sc = (json.loads(v["pred"]) if isinstance(v.get("pred"), str) else v.get("pred") or {}).get("score")
        except Exception:
            sc = None
        if sc is not None and v.get("color") in rank: pts.append((float(sc), rank[v["color"]]))
    return {"n": len(o), "n_with_score": len(pts), "spearman_score_colour": _spearman(*map(list, zip(*pts))) if len(pts) >= 30 else None}


# ---------- held-out evaluation ----------

def fold_of(day):
    return int(hashlib.sha1(day.encode()).hexdigest(), 16) % FOLDS


def grid():
    return [dict(zip(KEYS, (a, b, c))) for a in GRID[KEYS[0]] for b in GRID[KEYS[1]] for c in GRID[KEYS[2]]]


def _sp(rows, prm):
    return _spearman([_q(r, prm) for r in rows], [r["y"] for r in rows]) if len(rows) >= 3 else None


def best_on(sources, keep):
    """Grid point with the best mean Spearman over the sources (rows filtered by keep(row)); ties keep the earlier point."""
    best, bs = None, -9
    kept = [[r for r in rows if keep(r)] for rows in sources.values()]
    for prm in grid():
        s = [_sp(rows, prm) for rows in kept]
        s = [x for x in s if x is not None]
        if s and sum(s) / len(s) > bs: best, bs = prm, sum(s) / len(s)
    return best


def _boot_gain(rows, qa, qb, seed):
    """5th percentile of spearman(qa) - spearman(qb) over bootstrap resamples of whole days."""
    by = {}
    for i, r in enumerate(rows): by.setdefault(r["day"], []).append(i)
    days = sorted(by); rnd = random.Random(seed); g = []
    for _ in range(BOOT):
        idx = [i for d in (rnd.choice(days) for _ in days) for i in by[d]]
        a = _spearman([qa[i] for i in idx], [rows[i]["y"] for i in idx]); b = _spearman([qb[i] for i in idx], [rows[i]["y"] for i in idx])
        if a is not None and b is not None: g.append(a - b)
    g.sort()
    return round(g[int(0.05 * len(g))], 3) if g else None


def evaluate(sources, cur):
    """Held-out comparison of the fitted weights vs cur, per source. sources: {name: rows}."""
    usable = {k: v for k, v in sources.items() if len({r["day"] for r in v}) >= MIN_DAYS and len(v) >= MIN_ROWS}
    out = {"sources": {}}
    for k, v in sources.items():
        out["sources"][k] = {"n": len(v), "days": len({r["day"] for r in v})}
        if k not in usable: out["sources"][k]["note"] = f"not enough yet (needs {MIN_DAYS}+ days and {MIN_ROWS}+ rows)"
    if not usable:
        out["candidate"] = None; out["better_on"] = []; return out
    fold_best = {f: best_on(usable, lambda r, f=f: fold_of(r["day"]) != f) for f in range(FOLDS)}
    out["fold_params"] = fold_best
    better = []
    for k, rows in usable.items():
        qa = [_q(r, fold_best[fold_of(r["day"])] or cur) for r in rows]; qb = [_q(r, cur) for r in rows]
        y = [r["y"] for r in rows]
        a, b = _spearman(qa, y), _spearman(qb, y)
        lo = _boot_gain(rows, qa, qb, seed=k)
        out["sources"][k].update(heldout=a, current=b, gain=round(a - b, 3) if a is not None and b is not None else None, gain_p05=lo)
        if lo is not None and lo > 0: better.append(k)
    out["better_on"] = better
    out["candidate"] = best_on(usable, lambda r: True)
    if "webcams" in usable:   # region hold-out: fit on the other camera networks, test on this one
        reg = {}
        for name in sorted({r["region"] for r in usable["webcams"]}):
            test = [r for r in usable["webcams"] if r["region"] == name]
            if len(test) < MIN_ROWS: continue
            p = best_on({"webcams": usable["webcams"]}, lambda r, name=name: r["region"] != name)
            reg[name] = {"n": len(test), "fitted": _sp(test, p), "current": _sp(test, cur), "params": p}
        out["webcam_regions"] = reg
    return out


def forward_check(prev, sources, cur):
    """Last run's proposal vs the current weights on the days since that run (truly new data)."""
    if not prev or not prev.get("proposal"): return None
    since, p = prev["at"][:10], prev["proposal"]
    res, worse, better = {}, 0, 0
    for k, rows in sources.items():
        new = [r for r in rows if r["day"] > since]
        if len({r["day"] for r in new}) < 3 or len(new) < 30: continue
        a, b = _sp(new, p), _sp(new, cur)
        if a is None or b is None: continue
        res[k] = {"n": len(new), "proposal": a, "current": b}; better += a > b; worse += a < b
    return {"since": since, "proposal": p, "sources": res, "verdict": "better" if better > worse else "worse" if worse > better else "no data" if not res else "even"}


def decide(ev, cur):
    cand = ev.get("candidate")
    if not cand: return None, "not enough truth yet"
    if all(abs(cand[k] - cur[k]) < 1e-9 for k in KEYS): return None, "current weights are still the best fit"
    fam = families(ev)
    if len(fam) < 2: return None, f"best fit {cand} better held-out on {', '.join(ev['better_on']) or 'no source'} ({len(fam)} truth famil{'y' if len(fam) == 1 else 'ies'}); needs cameras and photos"
    return cand, f"better held-out on {', '.join(ev['better_on'])}"


def _fmt(cur, p):
    return ", ".join(f"{k} {cur[k]:g}->{p[k]:g}" for k in KEYS if abs(cur[k] - p[k]) > 1e-9)


def run():
    today = utcnow().date(); cur = current_weights()
    sources = {"webcams": load_webcams(today), "camvivid": load_camvivid(today), "photos": load_photos(), "colour": load_colour()}
    ev = evaluate(sources, cur)
    proposal, why = decide(ev, cur)
    prev = None
    try:
        prev = json.loads(LOG.read_text(encoding="utf-8").strip().splitlines()[-1])
    except Exception:
        pass
    fwd = forward_check(prev, sources, cur)
    rollback = bool(fwd and fwd["verdict"] == "worse" and (read_json(FEED / "weights.json") or {}).get("params") == (prev or {}).get("proposal"))
    rec = {"at": iso(utcnow()), "shadow": SHADOW, "current": cur, "proposal": proposal, "why": why, "forward": fwd,
           "rollback": rollback, "outcomes": outcomes_tracking(), **ev}
    D.mkdir(parents=True, exist_ok=True)
    with open(LOG, "a", encoding="utf-8") as f: f.write(json.dumps(rec, separators=(",", ":")) + "\n")
    s = ev["sources"]
    line = (f"{today} {'shadow ' if SHADOW else ''}" + (f"would change {_fmt(cur, proposal)}" if proposal else "no change") + f": {why}; "
            + "; ".join(f"{k} {v.get('heldout', '-')} vs {v.get('current', '-')} ({v['days']} days)" for k, v in s.items())
            + (f"; last proposal on new days: {fwd['verdict']}" if fwd else "") + (" -> ROLLBACK" if rollback else ""))
    with open(CHANGES, "a", encoding="utf-8") as f: f.write(line + "\n")
    if not SHADOW:
        raise NotImplementedError("publishing feed/weights.json needs the app reader and the scoring-test gate (see docstring)")
    write_json("tune.json", rec, compact=False)
    return line
