# ShotSpots ops report, 2026-12-19 14:35 UTC

**Verdict: needs attention.** Data is fresh and no status file has `ok:false`. The nightly check has now failed 6 of the last 7 runs, and the GOES feed again goes quiet at about the 55 min mark.

## Problems (newest first)
1. **GOES feed at the edge.** `goes.json` `at` 2026-12-19T13:37:48Z (~55 min old at 14:33Z). Newest GOES run #1616 was created 13:37:03Z (success). No 14:07Z run exists, though 14:37Z may still arrive. Gaps in the last 24 h (no run created at 11:07, 09:07 and 06:07Z). Same pattern as Dec 15-18, probably a missed Cloudflare dispatch. Effect: the app's fog-now/low-cloud map goes stale past 1 h. Next step: check the Cloudflare cron.
2. **Nightly check failing.** Runs #109 (Dec 19 11:40Z), #108 (Dec 18 16:51Z), #107, #106, #105, #104 failed; only #103 (Dec 16 11:42Z) passed. API step for #109: job `check`, step "Expectations (pass/fail on real situations)". `diag-out` is dated 2026-11-23, so no readable cause. Next step: run diag.yml with tools/expect.py, or read the #109 log.
3. **Pages deploy failures.** GOES #1588 (20:07Z) and #1589 (20:37Z) on Dec 18 and job momsat #842 (19:12Z) failed at step `publish / publish: Run actions/deploy-pages@v5`. GOES #1588 also shows failed steps "Run actions/checkout@v7", "Save feed and data" and "Commit config and inbox changes (main)". Later GOES runs succeeded, so it looks cleared. job wildscore #841 (18:41Z) failed too, step not read; a later wildscore status has at 2026-12-18T21:18:33Z `ok:true`.
4. **Two runs queued since Dec 7.** Scheduler #739 and Smoke test #1397, both created 2026-12-07T19:12:33Z, status queued. `scheduler.yml` has `concurrency: group: scheduler`; `smoke.yml` has no `concurrency:` block. Newer runs of both succeed (scheduler #1175, smoke #1963), so I cannot name a holder. Probably orphans; next step: cancel them.
5. **Recovered errors (`soft`), data branch:**
   - `leadgrade.json` (2026-12-19T02:48:11Z): "leadgrade: forecast request" n=8, first "ReadTimeout ... api.open-meteo.com (read timeout=90)"; "ensemble: request" n=15 (new vs last report's list).
   - `moments.json` (2026-12-18T17:28:57Z): "moments: cloud forecast" n=20, "winter: summit snow forecast" n=8, first ReadTimeout (60 s).
   - `momsat.json` (2026-12-18T19:17:00Z): "birds: grading" n=22, "HTTPError: HTTP 429" (was 12).
   - `wildscore.json` (2026-12-18T21:18:33Z): "wildscore: recent-week hotspot" n=4, HTTP 429.
   - `commonsphotos.json` (2026-11-20): dump status n=1, 404 on `commonswiki/20261101/dumpstatus.json`. Old.

## Checked and fine
- Freshness: `manifest.json` gen 2026-12-19T14:08:14Z. light 11:20Z, flow 11:22Z, sentinel 11:27Z, access 11:28Z, nps 11:28Z, snow 11:28Z, verify_obs 11:20Z, skill 2026-12-18T23:51Z, fogprob 09:05Z, climonat 06:42Z, deeproutes 12:46Z: all `ok:true`, within 26 h.
- Data branch: `datasquash.json` 09:40:34Z "data branch squashed (16219 files)"; 22 commits: snapshot 64371e01 plus 21 job commits.
- Runs (last 100 + queued/failed lists): conditions/HRRR #355-358, daily #56, scheduler #1175, smoke #1963, camtruth #1171, outcomes #47, squash #33, jobs imagerate #862, deepnat #860, fognat #851, fogprob #850, leadgrade #848, climonat #854 succeeded. job deeproutes #861 in progress since 12:47Z (usual chained). Cancelled: deeproutes #858 and scheduled #838 (queue replacement; later runs succeeded). weekly, monthly, seed, trails, tests, scoretest: none in the latest 100 runs, not checked.
- Publish gate: `origin/main` and `origin/app-verified` both 2ebbaa41, nothing unchecked.
- Diag outputs are from Dec 13 and not rerun: diag-tests "119 passed", diag-scoretest "6/6 match", diag-smoke "chromium errors:" empty.
- Not checked: live site and workflow HTML pages (blocked from sandbox); job logs.

## Fix branches
None. Items 1-4 need a log or a decision, not a one-line fix.

## Forecast check
`verify_obs.json` `method`: 2 ("forecast made 1 day ahead"), gen 2026-12-19T11:20:17Z, last 30 days.
- Fog: hit rate 0.20 (58 hits, 228 misses), false-alarm ratio 0.66 (112 false alarms), n=3359.
- Low cloud: hit rate 0.58 (1172 hits, 846 misses), false-alarm ratio 0.24 (368 false alarms), n=3132; low_cloud_bias_pct -10.8 (n_bias 3132).
- Change since Dec 18: fog 0.19 to 0.20, FAR 0.66 unchanged; low cloud 0.58 and 0.24 unchanged, bias -11.2 to -10.8.
