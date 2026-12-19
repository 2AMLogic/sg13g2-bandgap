#!/usr/bin/env python3
"""Shared re-derivation bodies for the dated characterization reports.

Each report's spotcheck.py pins its own record paths and calls into this
module; every function prints one labelled line per quoted figure, in the
order the report's README quotes them. Read-only: opens committed CSVs,
nothing is simulated. Following the sim/lib/ precedent for shared tooling
alongside the per-directory append-only evidence convention.
"""
import csv
import json
import math
import statistics as st
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SIM = ROOT / "sim"


def rows(rel):
    with open(SIM / rel, newline="") as fh:
        return list(csv.DictReader(fh))


def f(r, k):
    return float(r[k])


def rng(vals):
    return min(vals), max(vals)


def say(label, text):
    print(f"{label}: {text}")


def vref_pvt(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS"]
    v = [f(x, "vref_3ms_v") for x in ok]
    lo, hi = rng(v)
    nom = [x for x in r if x["corner_label"] == "typ" and x["temp_c"] == "27" and x["vdd_v"] == "3.30"][0]
    say("vref-pvt sch trim-bearing", f"{len(ok)}/{len(r)} PASS; vref {lo:.5f}..{hi:.5f} V; "
        f"vs 1.050 V: {100*(lo/1.05-1):+.2f}%..{100*(hi/1.05-1):+.2f}%; "
        f"nominal typ/27C/3.30V {f(nom,'vref_3ms_v'):.5f} V ({100*(f(nom,'vref_3ms_v')/1.05-1):+.3f}%); "
        f"max settle delta {max(f(x,'vref_settle_delta_v') for x in ok):.2g} V")
    t = rows(rec + "-tc.csv")
    tc = [f(x, "tc_ppm_per_c") for x in t]
    say("vref-pvt sch trim-bearing endpoint TC", f"{len(t)} groups; {min(tc):.1f}..{max(tc):.1f} ppm/C; "
        f"max |TC| {max(abs(c) for c in tc):.1f}; groups < 50: {sum(abs(c)<50 for c in tc)}; "
        f"groups < 20: {sum(abs(c)<20 for c in tc)}")


def psrr_pex(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS"]
    v = [f(x, "vref_op_v") for x in ok]
    say("psrr-pex vref_op (PEX trim-bearing, 27C/DC op only)", f"{len(ok)}/{len(r)} PASS; vref_op {min(v):.5f}..{max(v):.5f} V")
    d = [f(x, "psrr_dc_db") for x in ok]
    w = min(ok, key=lambda x: f(x, "psrr_dc_db"))
    say("PSRR@DC PEX trim-bearing", f"{min(d):.3f}..{max(d):.3f} dB; >60 dB: {sum(c>60 for c in d)}/{len(d)}; "
        f">70 dB: {sum(c>70 for c in d)}/{len(d)}; worst {f(w,'psrr_dc_db'):.4f} dB at "
        f"{w['corner_label']}/{w['temp_c']}C/{w['vdd_v']}V")
    nd = sorted(f(x, "psrr_dc_db") for x in ok)
    say("PSRR@DC PEX trim-bearing, 2nd/3rd worst", f"{nd[1]:.3f}, {nd[2]:.3f} dB")
    mins = [f(x, "psrr_min_db") for x in ok]
    say("PSRR above-DC min (PEX trim-bearing)", f"psrr_min_db {min(mins):.2f}..{max(mins):.2f} dB (HF notch, not the DC row)")


def psrr_sch(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS"]
    d = [f(x, "psrr_dc_db") for x in ok]
    w = min(ok, key=lambda x: f(x, "psrr_dc_db"))
    say("PSRR@DC sch trim-bearing", f"{min(d):.3f}..{max(d):.3f} dB; >60 dB: {sum(c>60 for c in d)}/{len(d)}; "
        f">70 dB: {sum(c>70 for c in d)}/{len(d)}; worst {f(w,'psrr_dc_db'):.4f} dB at "
        f"{w['corner_label']}/{w['temp_c']}C/{w['vdd_v']}V")


def psrr_sch_all(rec):
    """PSRR@DC over every row, including corners that fail the limit.

    A corner that fails the limit still has a measured PSRR, so unlike
    psrr_sch this does not filter on status; it prints the worst corner
    without its value.
    """
    psrr = rows(rec + ".csv")
    worst = min(psrr, key=lambda row: float(row["psrr_dc_db"]))
    db = [float(row["psrr_dc_db"]) for row in psrr]
    say("PSRR@DC sch trim-bearing",
        f"{min(db):.3f}..{max(db):.3f} dB; >60 dB: {sum(x > 60 for x in db)}/{len(db)}; "
        f">70 dB: {sum(x > 70 for x in db)}/{len(db)}; worst at "
        f"{worst['corner_label']}/{worst['temp_c']}C/{worst['vdd_v']}V")


def supply_grid(recs):
    sup = set()
    for rec in recs:
        sup |= {x["vdd_v"] for x in rows(rec + ".csv")}
    say("Supply grid actually swept by the current records", sorted(sup))


def iq(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS"]
    # Limit-graded CSVs retain the SPICE supply-current sign. Iq is quoted as a magnitude.
    q = [abs(f(x, "iq_avg_a")) * 1e6 for x in ok]
    w = max(ok, key=lambda x: abs(f(x, "iq_avg_a")))
    say("Iq sch trim-bearing", f"{len(ok)}/{len(r)} PASS; {min(q):.2f}..{max(q):.2f} uA; <50 uA: "
        f"{sum(c<50 for c in q)}/{len(q)}; <20 uA: {sum(c<20 for c in q)}/{len(q)}; worst "
        f"{w['corner_label']}/{w['temp_c']}C/{w['vdd_v']}V; margin to 50 uA {100*(1-max(q)/50):.1f}%; "
        f"max settle delta {max(f(x,'iq_settle_delta_a') for x in ok):.2g} A")


#: The ratified Iq row's bound, as the closed-loop-iq request carries it on
#: the signed average (Iq < 50 uA, spec/decision-records/0007).
IQ_LIMITS_MIN = -5e-05


def iq_signed_grade(rec):
    """Re-derive the Iq row's grade from a record's committed `klt sim` envelope.

    At every corner the graded average `iq_avg_a` keeps ngspice's sign
    (negative while the supply delivers current), `iq_2ms_a` and `iq_3ms_a`
    are magnitudes, and `value - limits.min` reproduces the stored margin,
    whose sign agrees with the recorded grade. The rollup must carry the
    ratified lower limit, reproduce the signed value and derived margin at
    a smallest-margin corner, and pass exactly when every corner passes.
    Raises ValueError naming the corners whose grade does not re-derive, so
    an envelope whose average was rewritten to a magnitude (the shape before
    #648) cannot be quoted as passing.
    """
    report = json.loads((SIM / (rec + "-report.json")).read_text(encoding="utf-8"))
    rollup = next(m for m in report["measurements"] if m.get("spec_row") == "iq")
    limits_min = rollup["limits"]["min"]
    if limits_min != IQ_LIMITS_MIN:
        raise ValueError(f"limits.min {limits_min:.6g}, not -5e-05")
    problems = []
    grades = {}
    for corner in report["corners"]:
        cid = corner["corner_id"]
        got = {m["name"]: m for m in corner["measurements"]}
        avg = got["iq_avg_a"]
        value, status, margin = avg["value"], avg["status"], avg["margin"]
        if not value < 0:
            problems.append(f"{cid}: iq_avg_a {value:.6g} is not negative")
        for name in ("iq_2ms_a", "iq_3ms_a"):
            if not got[name]["value"] >= 0:
                problems.append(f"{cid}: {name} {got[name]['value']:.6g} is not a magnitude")
        derived = value - limits_min
        if (derived >= 0) != (margin >= 0) or not math.isclose(derived, margin, rel_tol=1e-9, abs_tol=1e-18):
            problems.append(f"{cid}: margin {margin:.6g} differs from avg - limits.min {derived:.6g}")
        expected_status = "pass" if derived >= 0 else "fail"
        if status != expected_status:
            problems.append(f"{cid}: derived margin {derived:.6g} but status {status}")
        grades[cid] = (value, derived)
    smallest = min(margin for _, margin in grades.values())
    grid_status = "pass" if smallest >= 0 else "fail"
    if rollup["status"] != grid_status:
        problems.append(f"rollup status {rollup['status']}, expected {grid_status}")
    worst = rollup["worst_case"]
    binding = worst["corner_id"]
    if binding not in grades:
        problems.append(f"rollup worst case names unknown corner {binding}")
    else:
        binding_value, binding_margin = grades[binding]
        if binding_margin != smallest:
            problems.append(f"rollup worst case names {binding}, whose margin "
                            f"{binding_margin:.6g} is not the smallest {smallest:.6g}")
        if worst["value"] != binding_value:
            problems.append(f"rollup worst_case.value {worst['value']} differs from "
                            f"{binding} avg {binding_value:.6g}")
        if not math.isclose(worst["margin"], binding_margin, rel_tol=1e-9):
            problems.append(f"rollup worst_case.margin {worst['margin']} differs from "
                            f"{binding} derived margin {binding_margin:.6g}")
    if problems:
        raise ValueError("Iq grade does not re-derive: " + "; ".join(problems[:5]))
    say("Iq signed grade",
        f"{len(grades)}/{len(grades)} corners re-derived (avg < 0, samples >= 0, margin = avg - limits.min); "
        f"limits.min {limits_min:.6g} A; binding {binding}: avg {binding_value:.6g} A, "
        f"margin {binding_margin:.6g} A, {grid_status}; rollup names a smallest-margin corner")


def startup(rec, ttr_rec, trip_pex_rec):
    r = rows(rec + ".csv")
    say("startup sch trim-bearing", f"{sum(x['status']=='PASS' for x in r)}/{len(r)} PASS")
    r = rows(ttr_rec + ".csv")
    rt = [x["release_time_us"] for x in r if x["status"] == "PASS"]
    say("startup time-to-release sch trim-bearing", f"{len(rt)}/{len(r)} PASS; release_time_us values {sorted(set(rt))}; "
        f"max {max(float(c) for c in rt):.0f} us (ladder step 100 us)")
    r = rows(trip_pex_rec + ".csv")
    say("startup trip point PEX (2026-09-05)", f"{sum(x['status']=='PASS' for x in r)}/{len(r)} PASS")


def trim_coverage(rec, points_rec):
    r = rows(rec + ".csv")
    up = [f(x, "up_span_pct") for x in r]
    dn = [f(x, "down_span_pct") for x in r]
    ls = [f(x, "lsb_pct_of_target") for x in r]
    wd = [f(x, "worst_weight_dev_pct") for x in r]
    say("trim-coverage", f"{sum(x['group_status']=='PASS' for x in r)}/{len(r)} groups PASS; range up "
        f"+{min(up):.2f}..+{max(up):.2f}%, down -{min(dn):.2f}..-{max(dn):.2f}% (worst-case "
        f"+{min(up):.2f}/-{min(dn):.2f}); LSB {min(ls):.4f}..{max(ls):.4f} %/step; worst binary-weight "
        f"deviation {max(wd):.4f}%; monotonic in {sum(x['monotonic']=='yes' for x in r)}/{len(r)}")
    r = rows(points_rec + ".csv")
    say("trim-coverage points", f"{sum(x['status']=='PASS' for x in r)}/{len(r)} PASS")


def trim_mc(draws_rec, digest_rec):
    dg = rows(draws_rec + ".csv")
    dig = rows(digest_rec + ".csv")
    for pt in ("nominal", "bcs", "wcs", "negctrl"):
        d = [x for x in dg if x["point"] == pt]
        okd = [x for x in d if x["verify_status"] == "PASS"]
        m = [f(x, "max_dev_pct") for x in okd]
        say(f"trim-MC {pt}", f"N={len(d)} draws, {len(okd)} converged ({len(d)-len(okd)} excluded); "
            f"within +/-0.5% over -40..125C: {100*sum(int(x['within_0p5']) for x in okd)/len(okd):.1f}%; "
            f"3*sigma(max_dev) {3*st.stdev(m):.3f}%; worst draw {max(m):.2f}%; seeds "
            f"{d[0]['seed']}..{d[-1]['seed']}")
    for x in dig:
        say(f"trim-MC digest {x['corner_label']}", f"status {x['status']}, n_pass {int(float(x['n_pass']))}/{int(float(x['n_draws']))}, "
            f"frac_within_0p5 {float(x['frac_within_0p5_pct']):.2f}%, 3sigma {float(x['three_sigma_max_dev_pct']):.3f}%")
    nom = [x for x in dg if x["point"] == "nominal" and x["verify_status"] == "PASS"]
    d27 = [abs(f(x, "dev_27c_pct")) for x in nom]
    say("trim-MC nominal at the 27C trim point", f"max |dev_27c| {max(d27):.3f}%; draws with |dev_27c|<=0.5%: "
        f"{sum(c<=0.5 for c in d27)}/{len(d27)}")


def boxtc_trim(rec):
    bt = rows(rec + ".csv")
    bt.sort(key=lambda x: x["corner_label"])
    near = [x for x in bt if x["trim_code"] in ("127", "128", "129")]
    c128 = [x for x in near if x["trim_code"] == "128"]
    complete = [x for x in near if x["n_pass"] == x["n_grid"]]
    def box(xs):
        return [f(x, "box_tc_ppm_per_c") for x in xs]
    say("box TC trim-bearing, code 128", f"{len(c128)} groups; {min(box(c128)):.1f}..{max(box(c128)):.1f} ppm/C; "
        f"< 20: {sum(c<20 for c in box(c128))}; < 50: {sum(c<50 for c in box(c128))}")
    w = max(c128, key=lambda x: f(x, "box_tc_ppm_per_c"))
    say("box TC trim-bearing, code 128 worst", f"{w['corner_label']}/{w['vdd_v']}V {f(w,'box_tc_ppm_per_c'):.3f}")
    say("box TC trim-bearing, codes 127..129", f"{len(near)} groups; {min(box(near)):.1f}..{max(box(near)):.1f} ppm/C; "
        f"< 50: {sum(c<50 for c in box(near))}/{len(near)}; < 20: {sum(c<20 for c in box(near))}/{len(near)}")
    w = max(near, key=lambda x: f(x, "box_tc_ppm_per_c"))
    say("box TC trim-bearing worst near-band", f"{w['corner_label']}/{w['vdd_v']}V {f(w,'box_tc_ppm_per_c'):.3f} "
        f"(n_pass {w['n_pass']}/{w['n_grid']})")
    inc = [x for x in near if x["n_pass"] != x["n_grid"]]
    say("box TC groups with excluded points", f"{len(inc)} of {len(near)} near-band groups have n_pass<n_grid "
        f"({', '.join(x['corner_label']+'/'+x['vdd_v']+'V:'+x['n_pass']+'/'+x['n_grid'] for x in inc)})")
    say("box TC complete groups only", f"{len(complete)} groups; max {max(box(complete)):.3f}")


def vref_pvt_boxtc(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS"]
    v = [f(x, "vref_3ms_v") for x in ok]
    nom = [x for x in r if x["corner_label"] == "typ" and x["temp_c"] == "27" and x["vdd_v"] == "3.30"][0]
    say("box-TC grid sch trim-bearing", f"{len(ok)}/{len(r)} PASS; vref {min(v):.5f}..{max(v):.5f} V; "
        f"vs 1.050 V: {100*(min(v)/1.05-1):+.2f}%..{100*(max(v)/1.05-1):+.2f}%; "
        f"nominal typ/27C/3.30V {f(nom,'vref_3ms_v'):.5f} V ({100*(f(nom,'vref_3ms_v')/1.05-1):+.3f}%); "
        f"max settle delta {max(f(x,'vref_settle_delta_v') for x in ok):.2g} V")
    g = rows(rec + "-boxtc.csv")
    box = [f(x, "box_tc_ppm_per_c") for x in g]
    w = max(g, key=lambda x: f(x, "box_tc_ppm_per_c"))
    say("box TC trim-bearing 120-point grid, code 128", f"{len(g)} groups, complete: {sum(x['n_pass']==x['n_grid'] for x in g)}/{len(g)}; "
        f"{min(box):.2f}..{max(box):.2f} ppm/C; < 20: {sum(c<20 for c in box)}; < 50: {sum(c<50 for c in box)}; "
        f"worst {f(w,'box_tc_ppm_per_c'):.2f} at {w['corner_label']}/{w['vdd_v']}V")
    ep = [f(x, "endpoint_tc_ppm_per_c") for x in g]
    say("box TC trim-bearing 120-point grid endpoint TC", f"{len(g)} groups; {min(ep):.1f}..{max(ep):.1f} ppm/C; "
        f"max |TC| {max(abs(c) for c in ep):.1f}")
    vm = sum(x["vmin_temp_c"] == "125" for x in g)
    vt = {}
    for x in g:
        vt.setdefault(x["vmax_temp_c"], []).append(x["corner_label"])
    say("box TC trim-bearing 120-point grid extrema", f"vmin at 125 C in {vm}/{len(g)} groups; vmax at "
        + ", ".join(f"{t} C ({'/'.join(sorted(set(cs)))})" for t, cs in sorted(vt.items(), key=lambda kv: float(kv[0]))))


def pretrim_history(endpoint_tc_rec, sch_boxtc_rec, pex_boxtc_rec, aidsfree_rec):
    t = [f(x, "tc_ppm_per_c") for x in rows(endpoint_tc_rec + ".csv")]
    say("PEX pre-trim endpoint TC (STALE)", f"{min(t):.1f}..{max(t):.1f} ppm/C over {len(t)} groups")
    for rec, lab in ((sch_boxtc_rec, "sch pre-trim box TC (STALE)"),
                     (pex_boxtc_rec, "PEX pre-trim box TC (STALE)")):
        b = rows(rec + ".csv")
        k = "box_tc_ppm_per_c"
        w = max(b, key=lambda x: f(x, k))
        say(lab, f"{len(b)} groups; max {f(w,k):.1f} ppm/C at {w['corner_label']}/{w['vdd_v']}V (n_pass {w['n_pass']}/{w['n_grid']})")
    b = rows(aidsfree_rec + ".csv")
    say("pre-trim aids-free A/B", f"{len(b)} groups; header {list(b[0].keys())[:6]}")
    for x in b:
        print("   ", {k: x[k] for k in list(x.keys())[:12]})


def untrimmed_mc(draws_rec, digest_rec, pex_pvt_rec):
    dg = rows(draws_rec + ".csv")
    dig = rows(digest_rec + ".csv")
    for x in dig:
        say(f"untrimmed MC digest {x['corner_label']}", f"{x['temp_c']}C n_pass {int(float(x['n_pass']))}/{int(float(x['n_draws']))}, mean "
            f"{float(x['mean_vref_v']):.6f} V, 3sigma/mean {float(x['three_sigma_over_mean_pct']):.2f}%, "
            f"within 1%: {100*float(x['frac_within_1pct']):.1f}%, within 0.5%: {100*float(x['frac_within_0p5pct']):.1f}%")
    d = [f(x, "vref_v") for x in dg if x["point"] == "nominal" and x["status"] == "PASS"]
    say("untrimmed MC nominal recomputed from draws", f"N={len(d)} mean {st.mean(d):.6f} sigma {st.stdev(d):.6f} "
        f"3sigma/mean {100*3*st.stdev(d)/st.mean(d):.2f}%")
    dd = [f(x, "vref_v") for x in dg if x["point"] == "nominal" and x["status"] == "PASS"]
    tot = max(float(x["three_sigma_over_mean_pct"]) * float(x["mean_vref_v"]) / 1.05
              + abs(float(x["mean_vref_v"]) / 1.05 - 1) * 100
              for x in dig if "mismatch" in x["corner_label"])
    say("untrimmed worst-case 3sigma total vs 1.050 V (DR-0011's 15.3% sum, recomputed)", f"{tot:.2f}% vs the +/-16% line")
    say("untrimmed MC +/-16% band around 1.050 V", f"draws inside [0.882, 1.218] V: "
        f"{sum(0.882<=c<=1.218 for c in dd)}/{len(dd)}")
    r = rows(pex_pvt_rec + ".csv")
    v = [f(x, "vref_3ms_v") for x in r if x["status"] == "PASS"]
    nm = [x for x in r if x["corner_label"] == "typ" and x["temp_c"] == "27" and x["vdd_v"] == "3.30"][0]
    say("PEX pre-trim vref grid (STALE)", f"{len(v)} PASS; {min(v):.5f}..{max(v):.5f} V; nominal {f(nm,'vref_3ms_v'):.5f} V")


def loop_gain(rec):
    r = rows(rec + ".csv")
    ok = [x for x in r if x["status"] == "PASS" and x["quality"] == "ok"]
    say("loop-gain (supplementary, not a spec row)", f"{sum(x['status']=='PASS' for x in r)}/{len(r)} PASS, "
        f"{len(ok)} quality=ok rows")
    pm = [f(x, "phase_margin_deg") for x in r if x["phase_margin_deg"] not in ("", "NA", "nan")]
    if pm:
        say("loop-gain phase margin", f"{len(pm)} rows with a crossover; min {min(pm):.1f} deg")


def yield_report(rel):
    """One line per measurement of a committed `klt sim` yield-report JSON."""
    for measurement in json.loads((SIM / rel).read_text())["measurements"]:
        gate = measurement["sigma_target"]
        counts = measurement["converged_n"]
        say(f"item-6 {measurement['name']}",
            f"{counts['n_converged']}/{counts['n_requested']} converged; "
            f"95% lower bound {gate['lower_bound']:.4f}; target {gate['k']:g} met={gate['met']}")


def draws_parity(draws_rec, baseline_rec):
    """Compare a draws CSV against the first draws of an earlier run, then check negctrl.

    Joins by point and draw index so CSV row order has no bearing on the comparison.
    """
    draws = rows(draws_rec + ".csv")
    old_draws = rows(baseline_rec + ".csv")
    by_key = {(row["point"], row["draw_index"]): row for row in draws}
    pairs = [(row, by_key[row["point"], row["draw_index"]]) for row in old_draws]
    say("first 300 draws per point",
        f"{sum(a['status'] == b['status'] for a, b in pairs)}/{len(pairs)} matching statuses; "
        f"{sum(a['vref_v'] == b['vref_v'] for a, b in pairs)}/{len(pairs)} identical Vref strings")
    control = [row["vref_v"] for row in draws if row["point"] == "negctrl" and row["status"] == "PASS"]
    say("deterministic control", f"{len(control)} converged; distinct Vref (V) {sorted(set(control))}")


def spec_envelopes(reports):
    """One line per spec row: the spec-bound corner envelope of a record's report JSON.

    `reports` maps a spec_row name to the record path whose `-report.json` carries it.
    """
    for row_name, record in reports.items():
        report = json.loads((SIM / (record + "-report.json")).read_text())
        measurement = next(m for m in report["measurements"] if m.get("spec_row") == row_name)
        worst_case = measurement["worst_case"]
        say(f"item-5 envelope {row_name}",
            f"{measurement['status']}; limits {measurement['limits']}; worst {worst_case['value']:.6g} "
            f"at {worst_case['corner_id']} (margin {worst_case['margin']:.6g}); "
            f"corners {report['passed']}/{report['corner_count']} pass")
