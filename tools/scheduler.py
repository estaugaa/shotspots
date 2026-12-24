"""Start daily jobs that are due. GitHub's own cron drops and delays runs (Nov 17: the 3:23 AM nightly check never
ran; job.yml's three daily schedules fired once a day, hours late), while "GOES fog now" runs every ~30 minutes, so
this runs after it and dispatches whatever is due and hasn't run since its due time. Each job's last run is read from
its own record on the data branch (feed/status, data/test_history.jsonl)."""
import json, os, subprocess, datetime as dt
NOW = dt.datetime.now(dt.timezone.utc)
# name, due hour (UTC), how to tell when it last ran, how to start it
JOBS = [
    ("historical HRRR layers", 15, ("status", "hrrrhist"), ["job.yml", "-f", "job=hrrrhist"]),   # training set #2: chains itself until done
    ("historical GOES cloud tops", 17, ("status", "goeshist"), ["job.yml", "-f", "job=goeshist"]),   # training set #3: chains itself until done
    ("historical forecasts", 14, ("status", "histfc"), ["job.yml", "-f", "job=histfc"]),   # training set #1: ~110 airports a day until all are in, then a no-op
    ("nightly check", 11, ("history", "data/test_history.jsonl"), ["regress.yml"]),
    ("fog chance", 3, ("status", "fogprob"), ["job.yml", "-f", "job=fogprob"]),
    ("walking routes", 10, ("status", "deeproutes"), ["job.yml", "-f", "job=deeproutes"]),
    ("forecast check", 20, ("status", "skill"), ["job.yml", "-f", "job=skill"]),
    ("lead-time grading", 2, ("status", "leadgrade"), ["job.yml", "-f", "job=leadgrade"]),   # 6 PM PT: forecasts 1-3 days ahead, saved and graded
    ("fog model (national)", 3, ("status", "fognat"), ["job.yml", "-f", "job=fognat"]),   # evening predictions after 03 UTC; builds training data within the Open-Meteo budget, chaining on time-outs
    ("sky climatology", 6, ("status", "climonat"), ["job.yml", "-f", "job=climonat"]),   # chains itself until every station is done; then weekly re-check
    ("data squash", 9, ("status", "datasquash"), ["data-squash.yml"]),   # keeps the data branch at ~1 commit a day
    ("photo weather", 8, ("status", "photoweather"), ["job.yml", "-f", "job=photoweather"]),   # daily until every busy cell has its weather (~35 a day)
    ("image rating", 13, ("status", "imagerate"), ["job.yml", "-f", "job=imagerate"]),   # ~3,000 golden-hour photos a day, after photo weather
    ("commons photos", 7, ("status", "commonsphotos"), ["job.yml", "-f", "job=commonsphotos"]),   # bulk validation history; chains itself
    ("terrain horizons", 12, ("status", "deepnat"), ["job.yml", "-f", "job=deepnat"]),   # horizons for starter spots with photo evidence; chains itself, then only new spots
    ("moments", 16, ("status", "moments"), ["job.yml", "-f", "job=moments"]),   # the week's moments per tile + grading (roadmap 4.1)
    ("moments satellite truth", 19, ("status", "momsat"), ["job.yml", "-f", "job=momsat"]),   # GOES cloud at past moments with no airport near, then regrades; chains itself
    ("starter clean", 14, ("status", "seedclean"), ["job.yml", "-f", "job=seedclean"]),
    ("boat-only spots", 15, ("status", "boatonly"), ["job.yml", "-f", "job=boatonly"]),   # roadmap 7.10: islands with no road
    ("night cloud calibration", 17, ("status", "nightcal"), ["job.yml", "-f", "job=nightcal"]),   # monthly: night clear-sky curve vs airports (roadmap 3.3)
    ("wildlife backtest", 18, ("status", "wildscore"), ["job.yml", "-f", "job=wildscore"]),   # roadmap 3.3: grows the eBird backtest to ~150 hotspots (chains), then the daily recent-week feed
    ("weekly tuner", 15, ("status", "tuner"), ["job.yml", "-f", "job=tuner"]),   # sky weights vs webcam/photo truth, held out by day (shadow)   # current rules on the starter tiles (control towers, borrowed fame); newly seeded states too
]
EVERY_DAYS = {"night cloud calibration": 30, "commons photos": 30, "starter clean": 30, "weekly tuner": 7}   # jobs not run daily: due again this many days after their last run
def last_run(kind, ref):
    try:
        if kind == "history":
            line = open(ref).read().strip().splitlines()[-1]; return dt.datetime.fromisoformat(json.loads(line)["at"])
        return dt.datetime.fromisoformat(json.load(open(f"feed/status/{ref}.json"))["at"].replace("Z", "+00:00"))
    except Exception:
        return None
def last_ok(ref):
    try:
        return bool(json.load(open(f"feed/status/{ref}.json")).get("ok"))
    except Exception:
        return False
for name, hour, (kind, ref), cmd in JOBS:
    due = NOW.replace(hour=hour, minute=0, second=0, microsecond=0)
    if due > NOW: due -= dt.timedelta(days=1)
    last = last_run(kind, ref)
    if last is not None and name in EVERY_DAYS and last_ok(ref) and NOW - last < dt.timedelta(days=EVERY_DAYS[name]):
        print(f"{name}: ran {last:%m-%d %H:%M}Z, every {EVERY_DAYS[name]} days"); continue
    if last is None or last < due:
        # skip if a run for this job has already been started since it fell due (job.yml runs are named "job: <name>")
        title = "job: " + cmd[-1].split("=")[1] if cmd[0] == "job.yml" else None
        runs = json.loads(subprocess.run(["gh", "run", "list", "-w", cmd[0], "--json", "displayTitle,createdAt,status", "-L", "30"], capture_output=True, text=True).stdout or "[]")
        started = [r for r in runs if (title is None or r["displayTitle"] == title) and dt.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) > due]
        if started: print(f"{name}: due, already started {started[0]['createdAt']} ({started[0]['status']})"); continue
        print(f"{name}: due since {due:%m-%d %H:%M}Z, last ran {last}; starting"); subprocess.run(["gh", "workflow", "run", *cmd], check=False)
    else:
        print(f"{name}: ran {last:%m-%d %H:%M}Z, next due {(due + dt.timedelta(days=1)):%m-%d %H:%M}Z")

# Staleness monitor (pipeline/staleness.py, written by the GOES run just before this): re-start one stale job a pass
# whose workflow this script doesn't already own, unless that workflow has a run started in the last 12 h (queued,
# running or finished), so a job that is slow rather than dropped isn't piled up. Failing jobs are only flagged.
def restart_stale():
    try:
        probs = json.load(open("feed/staleness.json")).get("problems", [])
    except Exception as e:
        print(f"staleness: no list ({type(e).__name__})"); return
    seen = set()
    for p in probs:
        cmd = p.get("rerun")
        if p.get("problem") != "stale" or not cmd or cmd[0] in seen:
            if p.get("problem") != "stale" or not cmd: print(f"staleness: {p['job']} {p['problem']}: {p.get('note', '')} (flagged)")
            continue
        seen.add(cmd[0])
        runs = json.loads(subprocess.run(["gh", "run", "list", "-w", cmd[0], "--json", "createdAt,status", "-L", "10"], capture_output=True, text=True).stdout or "[]")
        recent = [r for r in runs if NOW - dt.datetime.fromisoformat(r["createdAt"].replace("Z", "+00:00")) < dt.timedelta(hours=12)]
        if recent:
            print(f"staleness: {p['job']} stale ({p['note']}); {cmd[0]} already started {recent[0]['createdAt']} ({recent[0]['status']})"); continue
        print(f"staleness: {p['job']} stale ({p['note']}); starting {' '.join(cmd)}"); subprocess.run(["gh", "workflow", "run", *cmd], check=False)
        return   # one a pass: the shared queue holds a single waiting run
restart_stale()
