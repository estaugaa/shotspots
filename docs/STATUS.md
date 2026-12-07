# Status (update at the end of every work session)

## Running
- 2026-12-07 Blend + calibration + low-deck chance (pipeline/mos.py in job=leadgrade; Eric approved Dec 7): per region and lead day, a GFS/ECMWF (later ICON, GEM) blend of low cloud, median-bin calibrated, and a logistic low-deck chance, each on only where held-out days beat the default (blend 1+ point MAE, deck 0.01+ Brier, 400+ events, 7+ days), applied 3-23 h ahead for day 1. On from the first run after merge: east and west day 1 (east MAE 18.5 -> 14.7, west 24.1 -> 19.1; deck Brier 0.11/0.15 vs 0.18/0.25). Days 2-3 wait for 7 days. ICON/GEM captured from Dec 8; they enter the blend at 200+ events. Experiment: diag.yml script=mosexp.py -> diag-mosexp.
- 2026-12-06 Model picks: east ECMWF should switch on by itself ~Dec 7 (day 1) and ~Dec 8-9 (days 2-3), applied 9-72 h ahead only; check feed/leadgrade.json `pick` and run `python tools/pickab.py east` after. Webcam grades now ridge cameras only (`ridge` rows; negative rho = good).
- 2026-12-06 Roadmap 6.4: eBird rare birds now come from feed/ebird/ tiles (pipeline/ebirdtiles.py, conditions job); off until the EBIRD_KEY secret exists. Users are never asked for a key.
- 2026-12-06 Roadmap 6.2 measuring: imagerate.json gains vivid_by_score (webcam frames and rated sky photos, chance of vivid colour per 20-point score band, ready at 100+ frames). Read it after a week of runs; then map the displayed score to it. No displayed number changed yet.
- 2026-12-06 Terrain horizons for every starter view spot (deepnat, scheduler daily, chains itself): ~27,200 more cards (about 2-3 weeks at the 1.5 pace). Then re-measure one-part picks (tools: depth measure in docs/TESTING).
- 2026-12-06 Calibration (5.2): mid cloud is report-only (airports see only its lower half; it had switched on Dec 6 and erased real mid cloud in the east for one night). Ensemble requests now 10 points at a time (Dec 6 run: 10 timeouts, 43 min). Ensemble colour graded n=23 over 2 days: too early.
- 2026-12-03 Fog model job (fognat) failed Dec 2-3: a station with no labelled dawns (PAGB, Alaska) had left an empty rows file and the fit crashed on it, so fognat.json wasn't rewritten. Fixed on claude/fognat-fix: empty files are skipped and removed, each region fits on its own (one failure no longer stops the rest), network errors retry up to 3 runs. Replayed on the data branch's files: all 11 regions fit.
- 2026-12-03 Ensemble chance of colour (ROADMAP 2.1): job=leadgrade also reads the ECMWF 51-member ensemble at 60 webcams and toward the sun, nightly, and grades the chance against webcam warm sky next to the app's own sky score (feed/leadgrade.json `ens`). The app shows 'Chance of colour' under the selected window (MODELED, display only); it enters scores only once `ens.use` is true (~Dec 15 at the earliest).
- 2026-12-03 Lead-time grading note: best_match, gfs_hrrr and gfs_seamless grade identically 1-2 days ahead (Open-Meteo uses HRRR for the first 48 h in the US), so it is HRRR vs ECMWF there; ECMWF leads on most (e.g. east low cloud 2 days: 17.0 vs 31.2). First pick possible after 7 graded days (~Dec 9).
- 2026-12-01 Event rules checked against their own truth (roadmap 3.2): rainbow lift 1.8 on 447 Commons rainbows, fresh snow 83% caught / 69% confirmed by SNODAS, aurora too few photos to test. Reasons labelled with the skill; scores unchanged. Re-run event-check.yml after changing a rule.
- 2026-12-01 Night cloud calibration (job.yml job=nightcal; scheduler monthly): measured clear-night curve from ~88 airports; feed/nightcal.json says whether it beat the old rule held-out (live) and the app uses it only then. First run builds ~88 stations (~45 Open-Meteo calls each).
- 2026-11-30 Satellite nowcast (with every GOES run): goes_grid.json now has high cloud (h9), motion vectors (mv) and the airport grade (skill by lead; advect flag). data/nowcast/ keeps 4 h of grids and the running score. The app moves the grid only once advect turns true (needs >= 2,000 reports per lead, ~1-2 days).
- 2026-11-30 Calibration that switches itself (ROADMAP 5.2): job=leadgrade fits low-cloud calibration per model, region and lead day (median bins, MAE gate: settled Dec 7), held out by day, on/off nightly (feed/leadgrade.json `cal`). Mid cloud report-only.
- 2026-11-30 Unified sky model, SHADOW (pipeline/unified.py; runs in the weekly tuner job, also job=unified): fitted step curves vs the formula, held out by day; feed/unified.json, data/unified/log.jsonl. First run: photos 0.29 vs 0.191 held out; webcams 10 days. Switch needs 2+ sources (webcams ~Dec 10), then an app reader for the table and the scoring-test gate.
- 2026-12-01 Moments engine (job.yml job=moments; scheduler daily 16 UTC, ~seconds per tile): feed/moments/<tile>.json and grades.json; first grades a day after the first run. Check: feed/status/moments.json, then grades.json after a week.
- 2026-11-30 Moments this week (app/moments.js, roadmap 4.2): 7-day timeline under the list on Now, one moment per kind per day, confidence high/medium/low by lead time and model agreement, MODELED. Branch checks: loadprofile-branch.yml (load profile --local + tools/momprobe.py) -> diag-loadprofile-branch.
- 2026-11-30 Lead-time grading (job.yml job=leadgrade; scheduler daily 02 UTC): forecasts for the next 72 h of sunrises/sunsets from best_match, HRRR, ECMWF and GFS at ~600 airports and ~600 webcams -> data/archive/leadfc; graded against airport reports (low/mid cloud, visibility, rain; skill.py now archives o_vis/o_wet) and webcam colour -> feed/leadgrade.json. Model picks need 200+ paired events over 7+ days: none before ~Dec 10; app/modelpick.js does nothing until then.
- 2026-11-30 National dawn fog model (job.yml job=fognat; scheduler daily 03 UTC): builds ~20 airports per region within the Open-Meteo budget (~100 a day, so ~2-3 days), fits each region on held-out dawns, then predicts every airport nightly in shadow beside the visibility rule. feed/fognat.json has each region's skill and status; the app uses a region only when it is live (none yet; earliest a few weeks of shadow dawns).
- 2026-11-30 Picks show how sure the forecast is (sure / fair / unsure, ESTIMATED marked "est"); the spot page says what it rests on (app/sure.js, roadmap 6.1). Check the load profile after it publishes.
- 2026-11-30 Terrain horizons for every starter spot with photo evidence (job.yml job=deepnat; scheduler daily at 12 UTC, chains itself): ~9,650 new cards, then only new spots. feed/light/ tiles written by the light job; the app falls back to light.json until they exist.
- 2026-11-30 Weekly tuner (job.yml job=tuner; scheduler, every 7 days at 15 UTC), SHADOW: refits the sky weights on webcams + rated photos held out by day; feed/tune.json, data/tune/log.jsonl, data/tune/changelog.txt (one line a week). Nothing is published. Leave shadow once webcams have 20+ days (about Dec 10) and 2+ forward checks agree; that needs the app to read feed/weights.json and the workflow to gate it on the scoring test (#1 unchanged) and tools/expect.py.
- 2026-11-23 Starter clean (job.yml job=seedclean; scheduler, every 30 days): drops control towers and amusement-park ride towers from the live tiles and removes fame borrowed from another Wikidata item (measured: 19 + 13 dropped, 785 lose fame). First run after merge; check data/seedclean.json, then the Denver and Hood River expectations. (Nov 16 weak spots: Denver's Stapleton tower; Hood River's hatchery had already left the top 20 under v2.)
- 2026-11-23 Spot photographers (job.yml job=spotphotos, ~20 min, rerun when a new Commons dump is extracted): feed/spotphotos.json drives spot quality and the photo-timing layer.
- 2026-11-20 Commons photo history (job.yml job=commonsphotos; scheduler, every 30 days, chains itself): streams the Commons dumps and writes data/archive/commons/photos_<dump>.csv.gz (US photos: place, capture time, EV, name words) for the validation set. Done Nov 20: 3.08 M photos.
- 2026-11-20 Photo history vs weather (job.yml job=photoweather; scheduler daily): first run re-extracts the photos with uploader numbers (~90 min), then fetches ERA5 weather for ~35 of the busiest cells a day and writes feed/photoweather.json (sky formula vs share of photographers out at sunrise/sunset). Read it after a few days, then decide weight changes.
- 2026-11-20 Image rating (job.yml job=imagerate; scheduler daily 13 UTC): CLIP + LAION aesthetic scores for ~3,000 golden-hour Commons photos a day and the webcam thumbnails -> feed/imagerate.json. Needs the v3 photo file (page ids), which the Nov 21 photo-weather run extracts; first real ratings Nov 21. First run Nov 21 OK (2,999 rated). Nov 21: sky photos only; check whether formula vs vivid rises above the 0.05 of all photos. Nov 23: webcam set grown (ALERTCalifornia sun-facing ridge cameras, numbers only; every road frame thumbnailed and rated). Check camtruth.json sun_facing and imagerate.json webcams.spearman_formula_vivid after ~a week, then fit the cloud-canvas curve on photos + webcams (held-out days).
- 2026-11-23 National sunrise/sunset sky climatology done (job.yml job=climonat): 2,478 airport stations in 51 states/territories, 10 years of IEM reports; now re-checks station lists weekly (scheduler). Output feed/climo/ (1° tiles + index.json). Spot pages show "Clear at sunset this time of year" (MEASURED) wherever a station is within 80 km; the shot list and alignment alerts use it at sunrise/sunset.
- 2026-11-24 Seasonal planner live on the spot page (app/season.js): 52-week strip of clear sky at sunrise and sunset from the nearest airport (80 km, 10 years, ±1 week pooled, weeks under 20 days blank), 3 clearest weeks outlined, fog row (shaded by share of foggy mornings, 25%+ outlined) for waterfalls and above-the-fog viewpoints. MEASURED; not a scoring layer. Check: season-check.yml on branch pushes (or diag.yml tools/seasonprobe.py) -> branch diag-seasonprobe.
- 2026-11-18 feed/ and data/ live only on the `data` branch (squashed daily; first squash 00:43 UTC). main is code and docs.
  Local copies of feed/ and data/ from before the move are stale; see README for viewing the data branch.
- 2026-11-17 Long-term archives (data/archive/, kept indefinitely) replace the 30-120 day history files; each writer moves its old file in on
  its first run. Prediction log nightly (tools/scoretest.py --live), plus the sky model at ~540 webcams from the Dec 1 nightly check (predcams).
  Evaluate with diag.yml tools/predeval.py; first low-cloud weight fit once ~2 weeks of webcam points have accrued.
- 2026-11-17 Cards show data depth (4 dots: terrain, facing, photo record, routed drive) and the spot page says what is measured vs estimated; fog/low-cloud reasons carry the measured day-ahead record (app/depth.js).
- App publishing is gated: every publish takes app/ from `app-verified`, which only moves when app-publish's checks pass (or scoretest update on main).
- National research (job.yml job=deepnat): terrain/facing for the top 15 spots in each of 1,038 tiles, ~8 min a tile, self-chaining (several days). Walking routes added separately (job=deeproutes, daily 2:40 AM PT, chains). Progress: feed/status/deepnat.json.
- Forecast check (job=skill) daily 12:20 PM PT; feed/calib.json fills over the first week (needs ~200 pairs per region and model before anything is applied).
- Deep research done for 300 starter spots in 10 test regions (terrain horizons, sun times, cards); walking routes fill in
  over the next trails runs (242 left). Next: widen REGIONS in pipeline/deepspots.py nationally.
- Fog chance model in shadow mode (job.yml nightly 7:15 PM PT) until about 2026-12-07; then decide whether to show it.
- Nightly check (regress + expectations) 3:23 AM PT; smoke test every 30 min.

## Waiting on Eric
- Add the EBIRD_KEY secret (free key from https://ebird.org/api/keygen): the national rare-bird feed (roadmap 6.4) switches on by itself the next conditions run.
- Hidden gems review (list near Washougal): mark each gem / dud / unknown.
- Optional: an NPS_API_KEY secret (the NPS feed runs on DEMO_KEY).

## Next
- Fog lead time (FOG_LEAD_H, now 18 h): the evening snapshot (data/fc_archive_eve.json) has 5 verifiable mornings (from Nov 20); re-run tools/fogrule.py about Dec 4 (2 weeks) and set FOG_LEAD_H from its ~12 h-ahead result.
- Fog chance model (job=fogprob) in shadow until about Dec 7, then decide whether to show it. Nov 24: 178 dawns, Brier 0.114 vs climatology 0.140 (19% better).
- Low-cloud calibration: settled Dec 7 (Eric): median bins gated on MAE (the mean bins of Nov 24 suited squared error and made MAE worse). See the Dec 7 Running line.
- Fog: rule changed Nov 19 (visibility only, scored up to 18 h ahead). Re-run tools/fogrule.py in ~2 weeks: the evening snapshot (data/fc_archive_eve.json) then shows how fog does ~12 h ahead, which decides FOG_LEAD_H. Low-cloud calibration turns itself on when the forecast check shows skill (~Nov 24); fog model out of shadow (~Dec 7).
- 2026-11-30 Staleness monitor + weekly review (after merge): feed/staleness.json every GOES run (Settings, by the problem-report button); feed/review.json first written Monday Dec 7 (or job.yml job=review). Check the first review reads right.
- 2026-11-30 Quick outing rating live after publish (app/rateout.js): one card after each sunrise/sunset for spots opened or saved that day; ratings reach data/outcomes.json through the normal outcome form. Check after a few outings that rows with notes 'quick rating' arrive with pred.when='open'.
- Check nowcast against outing logs (verify_outcomes) as more come in; Eric's first log (Nov 16, Steamboat Landing): partly cloudy, no colour; forecast said 97% low cloud, KPDX said few low/broken mid.
- Spot research (weekly Sunday 1:23 AM scheduled task) still uses the old Netlify app address in its prompt; harmless but update when convenient.
- Widen deep research nationally once the test regions improve.
- Webcam truth: colour measure v2 checked Nov 25 (sound; defaults beat the grid, relative Spearman 0.135); weights fit ~Dec 8.
- Tune the v2 weights against outcomes (ratings from the app's outcome button, or daily sunset-photo counts); tools/predeval.py is the start (predictions vs webcam and airport truth).
  Nov 24 check: not enough yet, weights unchanged. Webcams (colour measure v2): 1,370 frames from 579 cameras but only 7
  sunrise/sunset events (Nov 21 sunrise to Nov 24 sunset). Frames on one evening share the weather, so they count as one
  test, not hundreds. The in-sample best (canvasFloor 0.6, lowBroken 0.5, lowDeck 0.4) is Spearman 0.13 vs 0.118 for the
  defaults, too small a gain to judge on 7 events. Sun-facing ridge frames: 0, because the camera inventory is rebuilt
  every 7 days (last built Nov 17, before ridge cameras were added); the ALERTCalifornia cameras join at the Nov 24 ~21 UTC
  rebuild, so check camtruth.json sun_facing.n > 0 on Nov 25. Photo history (photoweather.json, 9,724 cell-days): Spearman
  0.005, best 0.013, so the share of photographers out doesn't track sky colour; it is not a target for this fit.
  Image ratings: webcam formula vs vivid 0.081 on 217 frames. Prediction log: 7 days.
  Ready about Dec 8: 30+ v2 events and 300+ sun-facing frames. Fit canvasFloor, lowBroken, lowDeck (camtruth's grid) on
  the events up to a cutoff date and test on the 10+ later events; webcam sky_warm is the main target, with CLIP vivid on
  sun-facing frames as a cross-check. Change the weights only if the held-out Spearman beats the defaults by more than a
  bootstrap over whole events (90%), then judge the ranking change with tools/scorecmp.py on the same forecast.
- Finer sampling of the sun-path cloud check (model grid cells of 10-25 km cause neighbouring-spot differences).
- A "view shadows" link to ShadeMap on spot pages (confirm the link format first).

## Known weak spots
- Starter spots more than 12 km from any hand spot get no hour-by-hour model (colour chance, sun-path cloud): neutral, not measured.
- Fire training towers (10) leave the starter tiles at the next seedclean run (monthly, or job.yml job=seedclean).
- Starter tiles keep orphan entries for dropped spots in feed/seedpop, feed/deep (harmless: keyed by id).
- Displayed scores are lower under v2 (unknown spots show about half their light score).
