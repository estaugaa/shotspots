# ShotSpots ops report, 2026-12-04 ~14:45 UTC

**Verdict: needs attention.** Data is fresh and tests are clean, but the 11:42Z nightly check failed at its Expectations step, one GOES run failed at the Pages deploy, and the fog model had a rate-limit soft error.

## Problems
1. **Nightly check run 79 failed** (created 11:42:31Z, ended 12:04:24Z). API step detail: job `check`, failed step `Expectations (pass/fail on real situations)`. Affects: nothing live directly; it means a real-situation expectation no longer holds. I cannot read the log (sign-in) so I cannot say which one. Next step: open run 79 log; check whether it is a data/weather change or a scoring regression. Not fixed.
2. **GOES fog now run 1060 failed** (11:37:04Z). `run` job succeeded; `publish / publish` failed at `Run actions/deploy-pages@v5`. Same deploy-pages failure as in the 12-03 report. The next 12 runs (1061 to 1063) succeeded, so data and site recovered. Next step: still recurring and not a one-liner; look at publish.yml deploy step.
3. **fognat soft error**: status/fognat.json at 03:50:51Z, ok:true, soft `fognat: predict batch` n=1, first "HTTPError: HTTP 429" (Open-Meteo rate limit). The 12-03 EmptyDataError is gone (fix on claude/fognat-fix is working). Shadow model only; no user impact.
4. **Open-Meteo 429 in the live app**: diag-smoke smoke.txt (commit 2026-12-03T18:14:36Z, older than 24 h) ends "SMOKE FAILED ... chromium reload1 load: jumps=0 cls=0.1467" and lists 5 HTTP 429s from api.open-meteo.com. Smoke workflow runs 1237 to 1245 today are all success, so this is a stale output; not re-checked.

## Checked and fine
- **Freshness**: goes.json `at` 13:37:56Z (about 55 min old at 14:33Z; the 14:07Z run was not yet in data at check time); manifest.json `gen` 14:15:51Z. Daily jobs all ok:true within 26 h: light 11:11Z, flow 11:13Z, sentinel 11:18Z, access 11:19Z, nps 11:19Z, snow 11:19Z, verify_obs 11:11Z, fogprob 04:10Z, climonat 06:41Z, deeproutes 13:28Z. skill.json 12-03T20:43Z (about 18 h).
- **Soft errors**: commonsphotos "commonsphotos: dump status" n=1, HTTPError 404 for commonswiki/20261101/dumpstatus.json (old, unchanged); fognat (above). No others.
- **Data branch**: datasquash.json 09:41:01Z ok; origin/data has 21 commits, first is "data snapshot 2026-12-04" at 09:41Z, latest 14:16Z.
- **Publish gate**: `git diff origin/app-verified origin/main -- app` is empty; nothing unchecked.
- **diag outputs** (committed 12-03 17:13 to 17:21Z, not refreshed since): pytest.txt "73 passed"; scoretest.txt "6/6 match".
- **Workflows** (latest 60 runs via API): GOES 1053 to 1063 success except 1060; scheduler 612 to 622, camtruth 608 to 618, smoke 1233 to 1245, HRRR 237/238, daily 39, squash 18, outcomes 30, imagerate 424, deepnat 423, photoweather 419 all success. job: deeproutes 425 in progress since 13:29Z (421 was cancelled at 11:26Z, as in the earlier chain). Nothing waiting over 30 min. weekly, monthly, trails, seed, regress other than run 79, tests, scoretest, app-publish: no run in the 60 listed, not judged.
- The Actions HTML pages and the live site gave no usable output from the sandbox, so I used 3 API calls and the data branch files.

## Fix branches
None pushed.

## Forecast check
verify_obs.json `method`: 2 ("forecast made 1 day ahead"; window "airport reports within 45 min of sunrise or sunset, last 30 days"), gen 2026-12-04T11:11:29Z.
- Fog: hit rate 0.13 (30 hits, 199 misses, n=2522), false-alarm ratio 0.70 (70 false alarms).
- Low cloud: hit rate 0.59 (848 hits, 583 misses, n=2329), false-alarm ratio 0.28 (326 false alarms). low_cloud_bias_pct -6.8 (n_bias 2329).
- Change since 12-03 report: bias -7.1 (n 2206) to -6.8 (n 2329). Other earlier figures were not recorded then.
