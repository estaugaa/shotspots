"""Push alerts by area from the moments engine (roadmap 4.2): each subscriber with a location gets the week's moments
from the per-tile lists (pipeline/moments.py -> feed/moments/<lat>_<lon>.json) for the 3x3 one-degree tiles around them.

Only kinds that the moments grading shows (feed/moments/grades.json kinds[k].show: 15+ graded, 50%+ seen) are pushed;
on Dec 7 that is alignments (55%), not aurora (30%). A moment at a spot is sent only if the spot is within the device's
travel limit (gonow._candidates); one without a spot (meteor peak, Milky Way night) only from the device's own tile.
Sent 6-36 h ahead, outside quiet hours on the device's own clock, at most DAY_MAX per local day and WEEK_MAX per 7 days
per device, each moment once. Devices near home skip kinds the home rules already push (alignment, aurora).
Opt-in: the device's alert kinds must include "moments" (a checkbox in the app; on by default for new subscriptions).
"""
import datetime as dt, json, math
from .common import FEED, read_json, soft_fail, utcnow

DAY_MAX, WEEK_MAX = 1, 2
LEAD_MIN_H, LEAD_MAX_H = 6, 36
HOME_COVERED = {"align", "aurora"}   # alerts.py rules 'alignment' and 'aurora' already push these near home
ICON = {"align": "⛰", "aurora": "🌌", "meteors": "☄", "milkyway": "✨"}


def shown_kinds(grades):
    return {k for k, v in ((grades or {}).get("kinds") or {}).items() if v.get("show")}


def quiet(local_hour, qs, qe):
    return False if qs == qe else (local_hour >= qs or local_hour < qe) if qs > qe else (qs <= local_hour < qe)


def tile_moments(lat, lon):
    """[(tile, moment)] for the 3x3 tiles around a point, from the files on disk."""
    la, lo, out = math.floor(lat), math.floor(lon), []
    for a in (-1, 0, 1):
        for b in (-1, 0, 1):
            t = f"{la + a}_{lo + b}"
            j = read_json(FEED / "moments" / f"{t}.json", None)
            for m in (j or {}).get("moments", []):
                out.append((t, m))
    return out


def pick(sub, cands, kinds, now, near_ids, own_tile, skip):
    """The best moment to push to one device now, or None. cands: [(tile, moment)]."""
    best = None
    for t, m in cands:
        k = m.get("kind")
        if k not in kinds or k in skip:
            continue
        try:
            at = dt.datetime.fromisoformat(m["t"].replace("Z", "+00:00"))
        except Exception as e:
            soft_fail("momentpush: bad moment time", e)
            continue
        lead = (at - now).total_seconds() / 3600
        if not LEAD_MIN_H <= lead <= LEAD_MAX_H:
            continue
        if m.get("spot"):
            if m["spot"] not in near_ids:
                continue
        elif t != own_tile:
            continue
        r = (m.get("chance") if m.get("chance") is not None else 0, -lead)
        if best is None or r > best[0]:
            best = (r, m, at)
    return best


def message(m, at, off, spot_name, grade):
    local = at + dt.timedelta(seconds=off)
    when = f"{local:%a} {local.day} {local:%b}, {(local.hour - 1) % 12 + 1}:{local.minute:02d} {'am' if local.hour < 12 else 'pm'}"
    ch = f" Clear {m['chance']}% of {'mornings' if m.get('ev') == 'r' else 'evenings'} this week over 10 years." if m.get("chance") is not None else ""
    rec = f" This kind checked out {grade['hit_pct']}% of the time ({grade['graded']} checked)." if grade else ""
    where = f" {spot_name}." if spot_name else ""
    return {"title": f"{ICON.get(m['kind'], '')} {m['title']}".strip(), "body": f"{when}.{where}{ch}{rec} Modeled.".strip()}


def key_of(m):
    return f"m:{m.get('kind')}:{m.get('spot') or ''}:{m.get('t')}"


def run(subs, sent, st, home_eps=()):
    """subs: {endpoint: {...lat, lon, travel, limit, kinds, utc_offset}}; st: alert settings (quiet hours).
    Returns [(endpoint, message)] and records what was sent in sent['moments']."""
    grades = read_json(FEED / "moments" / "grades.json", None)
    kinds = shown_kinds(grades)
    if not kinds:
        return []
    from .alerts import h8
    from .gonow import _candidates
    now = utcnow()
    book = sent.setdefault("moments", {})
    msgs = []
    for ep, v in subs.items():
        if v.get("lat") is None or "moments" not in (v.get("kinds") or []):
            continue
        me = book.setdefault(h8(ep), {"keys": {}, "times": []})
        me["times"] = [x for x in me["times"] if x > (now - dt.timedelta(days=7)).isoformat()]
        me["keys"] = {x: t for x, t in me["keys"].items() if t > (now - dt.timedelta(days=14)).isoformat()}
        off = v.get("utc_offset") or -8 * 3600
        local = now + dt.timedelta(seconds=off)
        if quiet(local.hour, st.get("quiet_start", 22), st.get("quiet_end", 6)):
            continue
        today = sum(1 for x in me["times"] if (dt.datetime.fromisoformat(x) + dt.timedelta(seconds=off)).date() == local.date())
        if today >= DAY_MAX or len(me["times"]) >= WEEK_MAX:
            continue
        try:
            near = {s["id"]: s for s in _candidates(v)}
        except Exception as e:
            soft_fail("momentpush: spots near a device", e)
            continue
        cands = [(t, m) for t, m in tile_moments(v["lat"], v["lon"]) if key_of(m) not in me["keys"]]
        b = pick(v, cands, kinds, now, near, f"{math.floor(v['lat'])}_{math.floor(v['lon'])}", HOME_COVERED if ep in home_eps else set())
        if not b:
            continue
        _, m, at = b
        s = near.get(m.get("spot")) if m.get("spot") else None
        data = message(m, at, off, s and s.get("name"), (grades.get("kinds") or {}).get(m["kind"]))
        k = key_of(m)
        me["keys"][k] = now.isoformat(); me["times"].append(now.isoformat())
        msgs.append((ep, {**data, "tag": k, "url": f"./#spot={m['spot']}" if m.get("spot") else "./", "urgent": False}))
    return msgs
