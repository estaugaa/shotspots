# ShotSpots ops report 2026-12-25 (14:33Z)

**Verdict: all well.** No failures; a few low-level notes below. The site's data is fresh.

## Needs a look (minor)
1. **job: imagerate #1088** is in_progress since 13:12:17Z (about 80 min at check). I have no usual runtime for this job (only one run in the list), so I can't say it's overlong. Next step: check it ends. deeproutes runs ~123-127 min each, so long jobs here are normal.
2. **job: deeproutes #1084** completed `cancelled` (started 10:11:03Z, ran ~107 min). The runs before and after it (#1083, #1086) succeeded, so this looks like the chain being replaced in the queue, not a failure. I did not read the logs.
3. **Recovered errors (`soft`, data branch):**
   - `moments.json` (Dec 24 17:29Z): "moments: cloud forecast" n=24 and "winter: summit snow forecast" n=7 (open-meteo ReadTimeout); "birds: history" n=26 and "birds: grading" n=22 (HTTP 429). Counts are up from Dec 23 (22 and 17).
   - `momsat.json` (Dec 24 19:17Z): "birds: grading" n=17, HTTP 429.
   - `wildscore.json` (Dec 24 21:16Z): "wildscore: recent-week hotspot" n=3, HTTP 429.
   - Nothing new today: the Dec 24 modules `boatonly`, `leadgrade` and `fognat` no longer show `soft`. Open-Meteo timeouts and eBird 429s dominate.

## Checked and fine
- Freshness: `goes.json` at 2026-12-25T13:37:46Z; `manifest.json` gen 14:07:55Z. Daily jobs: light 11:11Z, flow 11:12Z, sentinel 11:20Z, access 11:24Z, nps 11:24Z, snow 11:24Z, verify_obs 11:11Z, skill 00:52Z, fogprob 10:33Z, climonat 06:43Z, deeproutes 14:01Z. No `ok:false` in any feed/status file.
- Last ~11 h of runs (100 most recent, from 03:37Z): GOES 17/17, Scheduler 17/17, Webcam truth 17/17, Smoke 21/21, HRRR 3/3, Daily #63, Outcomes #54, Nightly check #123, Data squash #39, deepnat #1087, climonat #1078, fognat #1070, fogprob #1069 all success. No run waiting in a queue.
- Data squash: `datasquash.json` 09:40:58Z "data branch squashed (16301 files)"; origin/data has 23 commits, the first being "data snapshot 2026-12-25" at 09:40:59Z, then the day's job commits.
- Publish gate: `git diff origin/app-verified origin/main -- app` is empty. Nothing unchecked.
- diag-tests `pytest.txt` "119 passed" (commit 98b04df, Dec 24 21:29Z). diag-smoke (Dec 24 22:16Z, commit 915adfa, success): "webkit errors:" empty. "chromium errors:" lists four HTTP 429s from the forms worker `/om` (Open-Meteo, shared runner IP); no script errors. diag-scoretest (Dec 24 21:45Z) ends "expected.json updated (6 cases)", so it was a capture run, not a match check. Its log notes one ensemble-api request with no fixture (404).
- Not checked: weekly, monthly, trails, seed, regress and scoretest runs. The workflow pages returned HTTP 403, and the API list covers only the last ~11 h. That window had no run of any of them, so I can't say whether they ran or whether any is stuck. The live site was not tested; I used the data branch.

## Fix branches
None. Nothing mechanical to fix.

## Forecast check
`verify_obs.json` `method`: 2 ("forecast made 1 day ahead"; window: airport reports within 45 min of sunrise or sunset, last 30 days), gen 2026-12-25T11:11:36Z.
- Fog: hit rate 0.24 (63 hits, 200 misses), false-alarm ratio 0.62 (104 false alarms), n=3237.
- Low cloud: hit rate 0.60 (1170 hits, 782 misses), false-alarm ratio 0.23 (357 false alarms), n=3012; low_cloud_bias_pct -9.5 (n_bias 3012).
- Change since the Dec 24 report (gen Dec 24 11:15Z): fog hit rate 0.22 to 0.24, false-alarm ratio 0.65 to 0.62; low cloud hit rate 0.58 to 0.60, false-alarm ratio 0.24 to 0.23; bias -10.2 to -9.5.
