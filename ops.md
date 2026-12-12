# ShotSpots ops report, 2026-12-12 ~14:40 UTC

**Verdict: needs attention.** Data is fresh and the app gate is clean. The Nightly check has now failed 8 runs in a row, and Pages deploys still fail now and then.

## Problems (newest first)
1. **Nightly check still failing at "Expectations (pass/fail on real situations)"**: regress.yml #88-#95 all `failure`; latest #95 (created 11:40:32Z), step ran 11:43:09Z-11:47:06Z. It touches scoring expectations, so I did not touch it. diag-scoretest (pushed 2026-12-11T17:52Z) says "6/6 match"; diag-tests (12-11 17:58Z) "114 passed". Next: someone with a sign-in reads the #95 log; this is the 5th report with it open.
2. **Pages deploy fails intermittently** at step "Run actions/deploy-pages@v5" (publish / publish): job: wildscore #625 (step 17:12:04Z Dec 11), GOES fog now #1325 (21:15:56Z Dec 11). Both within the last 24 h; the later runs (GOES #1349 and after) succeeded. Effect: the live site can lag until the next good publish. Next: add a retry on deploy-pages if it continues.
3. **Stale queued runs:** Scheduler (daily jobs) #739 and Smoke test (live app) #1397 are still `queued`, created 2026-12-07T19:12:33Z (5 days). scheduler.yml group is `scheduler`; smoke.yml has no concurrency block. Newer Scheduler runs (#900, #917) succeed, so these look orphaned rather than blocking. Next: cancel them by hand.
4. **Cancellations:** job: deeproutes #648 (10:11:03Z-10:48:00Z), job: scheduled #641 (03:44:37Z-04:31:38Z), GOES fog now #1349 (07:37:03Z). Likely queue replacement; I did not check why. job: deeproutes #652 in_progress since 12:50:13Z (about 1 h 50 m, normal).
5. **Recovered errors (`soft`, data branch):** leadgrade "leadgrade: forecast request" n=10 and "ensemble: request" n=18 (ReadTimeout, open-meteo); fognat "predict batch" n=1 (HTTP 429, new); wildscore "recent-week hotspot" n=6 (HTTP 429, new); histfc "station" n=1 (ReadTimeout previous-runs-api); commonsphotos "dump status" n=1 (404 on commonswiki/20261101/dumpstatus.json, old, 2026-11-20). snow soft from Dec 11 is gone.
6. **Smoke output (diag-smoke, 12-11 18:44Z):** chromium errors list HTTP 429 from the forms worker `/om` (28 answered 429, "forwarder answered 1, failed 55"). The page still loaded (jumps=0, scripts all loaded). Live smoke runs: 23 success in this window. Open-Meteo is rate limiting the shared runner IP and the forwarder.

## Checked and fine
- Freshness: goes.json `at` 2026-12-12T13:37:51Z; manifest.json `gen` 2026-12-12T14:07:53Z. Daily jobs ok:true within 26 h: light 11:11:39Z, flow 11:13:04Z, sentinel 11:19:35Z, access 11:23:25Z, nps 11:23:28Z, snow 11:23:41Z, verify_obs 11:11:35Z, skill 10:56:13Z, fogprob 03:42:31Z, climonat 06:42:00Z, deeproutes 12:49:59Z. No status file has ok:false.
- Data branch: datasquash.json at 09:40:27Z; root commit "data snapshot 2026-12-12" 09:40:28Z, 23 commits on the branch in total.
- Publish gate: `git diff origin/main origin/app-verified -- app` is empty; both at c5b25d04.
- Run counts since Dec 12 ~02:40Z (100 runs, page 1): 16 GOES success, 17 camtruth success, 23 smoke success, 4 HRRR success. The workflow HTML pages gave 403, so everything came from the API; the API listing covers only the newest 100 runs.

## Fix branches
None pushed.

## Forecast check
verify_obs.json `method`: 2 ("forecast made 1 day ahead"; window "airport reports within 45 min of sunrise or sunset, last 30 days"), gen 2026-12-12T11:11:35Z.
- Fog: hit rate 0.17 (50 hits, 244 misses), false-alarm ratio 0.69 (110 false alarms), n=3252.
- Low cloud: hit rate 0.57 (1105 hits, 821 misses), false-alarm ratio 0.25 (375 false alarms), n=3015; low_cloud_bias_pct -10.3 (n_bias 3015).
- Change since the Dec 11 report: fog hit rate 0.16 to 0.17, false alarms 0.69 to 0.69; low-cloud hit rate 0.56 to 0.57, false alarms 0.25 to 0.25; bias -11.4 to -10.3.
