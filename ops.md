# ShotSpots ops report, 2027-01-01 ~14:35Z

**Verdict: needs attention** (GOES cadence gap again; recovered-error counts stay high; nothing user-visible broken that I could see).

## Problems (newest first)
1. **GOES run gap, repeat of yesterday.** Latest GOES run #2095 created 13:37:03Z (finished 13:41:56Z). No run at ~14:07Z by 14:33Z (the 14:07:03Z slot shows "Outcome checks #62"). goes.json `at` 13:38:00Z = ~55 min old, just under the 1 h limit. Affects: fog-now data goes stale if the next run does not start soon. Next: if goes.json passes 14:40Z, check the Cloudflare cron dispatch.
2. **Recovered errors (data branch `soft`)**, all upstream limits: moments.json (at 2026-12-31T17:34:37Z, ~21 h) "moments: cloud forecast" n=14 (ReadTimeout api.open-meteo.com), "winter: summit snow forecast" n=10, "birds: history" n=56, "birds: grading" n=29 (HTTP 429). momsat.json "birds: grading" n=25 (429). wildscore.json "wildscore: recent-week hotspot" n=2 (429). leadgrade.json (at 02:51:04Z) "leadgrade: forecast request" n=9, "ensemble: request" n=19 (ReadTimeout). No new modules vs Dec 31; counts flat or lower.
3. phenology.json `ok:false`, note "HTTPError: HTTP 503", at 2026-12-28T15:46:15Z (~95 h ago); not rerun since. Not a daily job; check after its next run.
4. Stale diag outputs: diag-tests (pushed 2026-12-28T00:08Z) shows "1 failed, 118 passed" (tests/test_place_caches.py::test_place_droppers_registered); diag-scoretest (Dec 28 00:39Z) and diag-smoke (Dec 28 01:43Z, "errors:" empty) are 4 days old. main has had no commit since 9ce07b3f (Dec 27), so tests.yml has not rerun; the Dec 28 failure may still stand. Next: rerun tests.yml or look at that test.

## Checked, fine
- Workflows (API, newest 100 runs, back to 02:10Z): no failed runs. Nightly check #139, Daily #71, HRRR #462, Data squash #46, Outcome checks #62, camtruth #1650, scheduler #1654, smoke #2588 all success. job: deeproutes #1303 in progress since 13:28:37Z (~1 h; earlier runs took ~2 h); #1298 cancelled at 11:25:42Z as #1300 started (self-chain). conditions, weekly, monthly, trails, seed, scoretest, app-publish were not in the window, so not checked. No run seen waiting; queue groups not read.
- Freshness (14:33Z): manifest.json gen 14:13:55Z; light 11:47Z, flow 11:48Z, sentinel 11:53Z, access 11:57Z, nps 11:57Z, snow 11:57Z, verify_obs 11:47Z, skill 01:39Z, fogprob 11:12Z, climonat 06:43Z, deeproutes 13:28Z; all ok:true, within 26 h.
- Data branch: datasquash.json at 09:41:03Z; origin/data has 23 commits, newest at 14:14:18Z, snapshot "data snapshot 2027-01-01" is the base.
- Publish gate: `git diff origin/app-verified origin/main -- app` is empty (main and app-verified both 9ce07b3f / ef445a5c scoring capture, no unchecked commit).

## Fix branches
None. No clear mechanical breakage.

## Forecast check
verify_obs.json `method`: 2 ("forecast made 1 day ahead"; window "airport reports within 45 min of sunrise or sunset, last 30 days"; gen 2027-01-01T11:47:10Z).
- Fog: hit rate 0.22 (53 hit, 187 miss), false-alarm ratio 0.64 (96 false alarms), n=2945.
- Low cloud: hit rate 0.57 (939 hit, 720 miss), false-alarm ratio 0.25 (318), n=2738; low_cloud_bias_pct -10.4 (n_bias 2738).
- Change since the Dec 31 report: fog hit 0.22 to 0.22, FAR 0.64 to 0.64; low cloud hit 0.58 to 0.57, FAR 0.26 to 0.25, bias -9.3 to -10.4.
