"""Forecast post-processing experiment (the Dec 7 test Eric approved), re-runnable on Actions:
diag.yml with script=mosexp.py -> branch diag-mosexp (ux/mosexp.txt).

Airport sunrise/sunset events from data/archive/leadfc x data/archive/skill, per region and lead day, held out by day
(fit on even days, test on odd, then the reverse). Low cloud: mean absolute error, RMSE and low-deck Heidke skill for
the default (GFS/HRRR), each other model, a plain mean, the skill-weighted blend (pipeline/mos.py), mean- vs median-bin
calibration, blend + median bins, and least-squares MOS. Low deck (>= 70% observed): Brier of climatology, a yes/no from
each model, and mos.py's logistic chance. Same functions as the nightly fit, so the numbers here are what gates it.

    python tools/mosexp.py [days]     (default 60)
"""
import datetime as dt, pathlib, sys
import numpy as np
ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import archive, mos   # noqa: E402

num = archive.num


def events(days):
    since = str(dt.date.today() - dt.timedelta(days=days))
    air = {(r["sid"], r["date"], r["kind"]): num(r["o_low"]) for r in archive.read("skill", since, "date") if r.get("model") == "best_match"}
    ev = {}
    for r in archive.read("leadfc", since, "date"):
        typ, pid = r["pt"].split(":", 1); lo = num(r["low"])
        if typ != "a" or lo is None or air.get((pid, r["date"], r["kind"])) is None: continue
        reg = "west" if num(r["lon"]) < -100 else "east"
        e = ev.setdefault((reg, int(r["lead"])), {}).setdefault((pid, r["date"], r["kind"]),
                                                               {"day": dt.date.fromisoformat(r["date"]).toordinal(), "obs": air[(pid, r["date"], r["kind"])], "f": {}})
        e["f"][r["model"]] = (lo, num(r["mid"]) or 0)
    return ev


def hss(p, o, thr=70):
    p, o = np.array(p) >= thr, np.array(o) >= thr
    a, b, c, d = (p & o).sum(), (p & ~o).sum(), (~p & o).sum(), (~p & ~o).sum(); n = a + b + c + d
    ex = ((a + b) * (a + c) + (c + d) * (b + d)) / n
    return (a + d - ex) / (n - ex) if n != ex else 0.0


def main(days=60):
    out = [f"Forecast post-processing experiment, last {days} days, held out by day (even/odd). MEASURED truth (airport reports)."]
    for (reg, lead), ev in sorted(events(days).items(), key=lambda x: (x[0][1], x[0][0])):
        models = [m for m in mos.BLEND if sum(1 for r in ev.values() if m in r["f"]) >= mos.MIN_N / 2]
        if "best_match" not in models or "ecmwf_ifs025" not in models: out.append(f"\n{reg} day {lead}: needs GFS and ECMWF"); continue
        rows = [r for r in ev.values() if all(m in r["f"] for m in models)]
        acc = {}
        def add(k, p, o): a = acc.setdefault(k, [[], []]); a[0].extend(p); a[1].extend(o)
        for par in (0, 1):
            tr = [r for r in rows if r["day"] % 2 == par]; te = [r for r in rows if r["day"] % 2 != par]
            if len(tr) < 50 or len(te) < 50: continue
            o, ot = [r["obs"] for r in te], [r["obs"] for r in tr]
            for m in models: add(m + (" (app default)" if m == "best_match" else ""), [r["f"][m][0] for r in te], o)
            add("plain mean of models", [float(np.mean([r["f"][m][0] for m in models])) for r in te], o)
            w = mos.blend_fit(tr, models); bt, be = mos._blend(tr, models, w), mos._blend(te, models, w)
            add(f"skill-weighted blend", be, o)
            mb = {}
            for x, y in zip(bt, ot): mb.setdefault(min(9, int(x // 10)), []).append(y)
            add("blend + mean-bin calibration", [{k: float(np.mean(v)) for k, v in mb.items() if len(v) >= 15}.get(min(9, int(x // 10)), x) for x in be], o)
            add("blend + median-bin calibration (nightly fit)", mos.binapply(mos.binfit(bt, ot), be), o)
            X = lambda rs: np.array([[1] + [r["f"][m][0] for m in models] + [r["f"][m][1] for m in models] for r in rs], float)
            add("least-squares MOS", list(np.clip(X(te) @ np.linalg.lstsq(X(tr), np.array(ot, float), rcond=None)[0], 0, 100)), o)
        n_days = len({r["day"] for r in rows})
        out.append(f"\n{reg.upper()} day {lead}: {len(rows)} events, {n_days} days, models {', '.join(models)}")
        out.append(f"  {'method':46s} {'MAE':>6s} {'RMSE':>6s} {'deck HSS':>9s}")
        for k, (p, o) in acc.items():
            p, o = np.array(p), np.array(o)
            out.append(f"  {k:46s} {np.mean(np.abs(p - o)):6.1f} {np.sqrt(np.mean((p - o) ** 2)):6.1f} {hss(p, o):9.2f}")
        f = mos.fit(list(ev.values()))
        t = f.get("test") or {}
        if t: out.append(f"  low deck (>= {mos.DECK}%, rate {t['deck_rate']}): Brier logistic {t['brier_deck']} vs climatology {t['brier_clim']} vs default yes/no {t['brier_default_yesno']}"
                         f"  -> nightly gate: blend {'ON' if f['on']['blend'] else 'off'}, deck {'ON' if f['on']['deck'] else 'off'} (weights {dict(zip(f.get('models', []), f.get('weights', [])))})")
    text = "\n".join(out); print(text)
    d = ROOT / "ux"; d.mkdir(exist_ok=True); (d / "mosexp.txt").write_text(text + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 60))
