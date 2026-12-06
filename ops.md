# ShotSpots ops report, 2026-12-06 ~14:35 UTC

**Verdict: needs attention.** Data is fresh and the app matches app-verified, but the nightly check has failed a third night running and no GOES run has been created since 13:37Z.

## Problems (newest first)
1. **GOES run overdue again.** Latest "GOES fog now" is #1137, created 2026-12-06T13:37:03Z; the ~14:07Z run is not listed at 14:33Z (Outcome checks #32 did start 14:07:04Z). goes.json `at` 13:37:48Z = ~55 min old, at the 1 h limit. Same pattern as the 12-05 report; likely the Cloudflare cron lagging (cannot confirm). Next step: if goes.json is still 13:37Z soon, check the Cloudflare cron.
2. **Nightly check failed.** Run 83 (created 11:41:16Z, ended 12:04:15Z): job `check`, step `Expectations (pass/fail on real situations)` failed at 11:47:29Z. Runs 80, 81 failed at the same step, so this is the fourth failure in a row. No live user impact; an expectation no longer holds. Logs need sign-in, so I cannot say which one. Next step: read run 83 log; decide weather/data change vs scoring regression. Not fixed (scoring is off limits).
3. **Recovered errors (soft, data branch):**
   - leadgrade.json `ensemble: request` n=10, first "ReadTimeout ... ensemble-api.open-meteo.com ... read timeout=120" (was n=9 on 12-05; shadow-only feature).
   - fognat.json `fognat: predict batch` n=1, "HTTPError: HTTP 429" (was n=2).
   - commonsphotos.json `dump status` n=1, 404 on commonswiki/20261101/dumpstatus.json (old, at 2026-11-20).
   - staleness.json (13:39:17Z) note "soft: fognat; stale: imagerate"; imagerate.json `at` is 13:56:44Z now, so it has since refreshed.
4. **Cancelled run:** `job: deeproutes` #468 (created 10:10:39Z, cancelled 11:07:50Z), consistent with the self-chain replacement rule. #469 and later succeeded; #473 is in progress since 13:15:46Z (~80 min, not judged long).

## Checked and fine
- Freshness: manifest.json `gen` 14:08:01Z. Daily jobs ok:true: light 11:11Z, flow 11:12Z, sentinel 11:16Z, access 11:16Z, nps 11:16Z, snow 11:21Z, verify_obs 11:11Z, skill 01:54Z, fogprob 11:47Z, climonat 06:41Z, deeproutes 13:15Z. No status file has ok:false.
- Data branch: datasquash.json 09:42:31Z "data branch squashed (12192 files)"; origin/data has 23 commits, oldest "data snapshot 2026-12-06".
- Publish gate: `git diff origin/main origin/app-verified -- app` is empty; nothing unchecked.
- Workflows (100 runs since 12-05 12:00Z via API): no failures except Nightly check #83; no Pages deploy failures seen this window. No runs listed for weekly, monthly, trails, seed, tests, scoretest, app-publish. Nothing waiting.
- diag outputs are old (12-03, not refreshed): pytest.txt "73 passed"; scoretest.txt "6/6 match"; smoke.txt "SMOKE FAILED" on reload1 cls=0.1467 with HTTP 429s from api.open-meteo.com. Today's Smoke runs (#1341 etc.) all succeeded.
- Actions HTML pages return 403 from this sandbox; I used 4 API calls plus the data branch.

## Fix branches
None pushed.

## Forecast check
verify_obs.json `method`: 2 ("forecast made 1 day ahead"; window "airport reports within 45 min of sunrise or sunset, last 30 days"), gen 2026-12-06T11:11:30Z.
- Fog: hit rate 0.16 (41 hits, 223 misses, n=2783), false-alarm ratio 0.67 (85 false alarms).
- Low cloud: hit rate 0.58 (932 hits, 687 misses, n=2576), false-alarm ratio 0.27 (337). low_cloud_bias_pct -8.9 (n_bias 2576).
- Change since 12-05: fog hit rate 0.15 to 0.16; low-cloud hit rate 0.59 to 0.58; bias -7.5 to -8.9.
