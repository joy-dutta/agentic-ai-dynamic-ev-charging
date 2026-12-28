"""Verify the published results or rerun their simulator without API calls."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent
REFERENCE = ROOT / "results" / "extended"
sys.path.insert(0, str(ROOT / "code"))

PAPER_TABLE = {
    (10, "deterministic_fixed"): (85.0, 12.52, 44.42, 0.00, 0),
    (10, "deterministic_satisfaction"): (94.9, 0.69, 43.49, 2.67, 0),
    (10, "llm_full"): (96.7, 1.57, 46.03, 0.00, 20),
    (30, "deterministic_fixed"): (80.5, 15.08, 47.80, 3.67, 0),
    (30, "deterministic_satisfaction"): (94.3, 0.50, 43.48, 13.00, 0),
    (30, "llm_full"): (97.5, 5.61, 54.07, 2.33, 60),
}
LATENCY_FIELDS = {"operator_llm_latency_mean_sec", "operator_llm_latency_max_sec",
                  "ev_llm_latency_mean_sec", "ev_llm_latency_max_sec"}


def native(path):
    path = path.absolute()
    return Path("\\\\?\\" + str(path)) if os.name == "nt" else path


def read_csv(path):
    with native(path).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    assert rows
    with native(path).open("x", encoding="utf-8", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(rows)


def read_json(path):
    return json.loads(native(path).read_text(encoding="utf-8-sig"))


def key(row):
    return row["scenario_id"], row["controller"], str(row["seed"])


def compare(actual, expected, *, excluded=(), label=""):
    assert set(actual) == set(expected), label
    for field in expected:
        if field in excluded:
            continue
        value, ref = actual[field], expected[field]
        if isinstance(value, (float, int)) and not isinstance(value, bool):
            assert abs(value - float(ref)) < 1e-8, (label, field, value, ref)
        else:
            assert str(value) == str(ref), (label, field, value, ref)


def verify_files():
    manifest = read_json(ROOT / "release_manifest.json")
    secret = re.compile(rb"sk-[A-Za-z0-9_-]{15,}|Bearer\s+[A-Za-z0-9_-]{15,}|[A-Za-z]:[\\/]+Users[\\/]", re.I)
    for name, expected in manifest["files"].items():
        contents = native(ROOT / name).read_bytes()
        assert hashlib.sha256(contents).hexdigest() == expected, name
        if Path(name).suffix in {".py", ".csv", ".json", ".txt", ".md"}:
            assert not secret.search(contents), f"Sensitive pattern: {name}"
    print(f"Verified {len(manifest['files'])} packaged files and credential/path patterns.")


class ArchivedEngine:
    """Feed the historical applied dispatch and accepted EV choice back to the simulator.

    Raw API responses were not preserved. Operator proposals that led to no action
    cannot be recovered; replay reconstructs the applied targets, not hidden reasoning.
    """

    def __init__(self, rows, folder):
        self.events = {}
        for row in rows:
            ev_id = row["ev_id"]
            log = native(folder / row["log_path"]).read_text(encoding="utf-8")
            deployments = re.findall(r"^Deploy (MCV_\d+) to (FCS_\d+):", log, re.M)
            explanation = re.search(r"^LLM Operator brain: (.*)$", log, re.M)
            self.events[ev_id] = (row, deployments, explanation.group(1) if explanation else "Archived dispatch replay.")
        self.operator_calls = []
        self.ev_calls = []

    def operator_decision(self, *, ev, **kwargs):
        ev_id = ev["ev_id"]
        self.operator_calls.append(ev_id)
        _, deployments, explanation = self.events[ev_id]
        return {"deploy_fcs_ids": [fcs for _, fcs in deployments], "explanation": explanation}

    def ev_decision(self, *, ev, options, **kwargs):
        ev_id = ev["ev_id"]
        self.ev_calls.append(ev_id)
        row, _, _ = self.events[ev_id]
        chosen = row["chosen_option"]
        if chosen not in {option["option_id"] for option in options}:
            raise ValueError("Archived option is not feasible in the replay")
        return {"chosen_option_id": chosen, "reason": row["llm_reason"],
                "confidence": float(row["llm_confidence"] or 0)}


def check_events(simulation, saved, folder):
    for record, row in zip(simulation.records, saved, strict=True):
        log = native(folder / row["log_path"]).read_text(encoding="utf-8")
        expected = re.findall(r"^Deploy (MCV_\d+) to (FCS_\d+):", log, re.M)
        actual = re.findall(r"^Deploy (MCV_\d+) to (FCS_\d+):", "\n".join(record.operator_notes), re.M)
        assert actual == expected, (row["ev_id"], "dispatch")
        assert [o.option_id for o in record.options] == re.findall(r"^Rank \d+: (.+)$", log, re.M), (row["ev_id"], "ranked offers")
        if "estimated_satisfaction=" in log:
            archived_scores = re.findall(r"estimated_satisfaction=([0-9.]+)/100", log)
            assert [simulation._satisfaction_score_for_option(record.ev, o, record.options) for o in record.options] == [float(s) for s in archived_scores], (row["ev_id"], "option utility")
        assert record.chosen.option_id == row["chosen_option"]
        assert record.chosen.reservation_available
        assert record.session.start_min >= record.ev.arrival_min + record.chosen.travel_time_min - 1e-8
        assert abs(record.session.start_min - record.chosen.start_min) < 1e-8
        assert abs(record.session.end_min - record.chosen.end_min) < 1e-8
    for mcv in simulation.mcv_fleet.values():
        assert mcv.resource.onboard_energy_kwh >= mcv.resource.min_reserve_kwh


def verify_table(aggregate):
    published = []
    for row in aggregate:
        scenario = row["scenario_id"]
        if scenario not in {"representative_hybrid_threshold", "representative_strong_stress"}:
            continue
        pair = int(row["ev_count"]), row["controller"]
        if pair not in PAPER_TABLE:
            continue
        values = (round(float(row["avg_satisfaction_mean"]), 1), round(float(row["avg_wait_min_mean"]), 2),
                  round(float(row["avg_total_time_min_mean"]), 2), round(float(row["mcv_selected_count_mean"]), 2),
                  int(float(row["total_llm_calls_mean"])))
        assert values == PAPER_TABLE[pair], (pair, values)
        assert int(row["seed_count"]) == 3
        published.append(dict(ev_count=pair[0], controller=pair[1], satisfaction=values[0], wait_min=values[1],
                              total_time_min=values[2], mcv_selected=values[3], llm_calls=values[4]))
    assert len(published) == 6
    return published


def verify_archive():
    import extended_evaluation as ext
    sweep = read_csv(REFERENCE / "sweep_results.csv")
    representative = read_csv(REFERENCE / "representative_results.csv")
    assert len(sweep) == 33 and len(representative) == 39
    runs = sweep + representative
    groups = {}
    for row in read_csv(REFERENCE / "per_ev_choices.csv"):
        groups.setdefault(key(row), []).append(row)
    assert len(groups) == 72 and sum(map(len, groups.values())) == 1350
    for run in runs:
        rows = groups[key(run)]
        assert len(rows) == int(run["ev_count"])
        assert len({r["ev_id"] for r in rows}) == len(rows)
        for source, target, dp in (("actual_satisfaction", "avg_satisfaction", 1), ("wait_min", "avg_wait_min", 2),
                                   ("total_time_min", "avg_total_time_min", 2), ("cost_usd", "avg_cost_usd", 2)):
            assert abs(statistics.mean(float(r[source]) for r in rows) - float(run[target])) <= (0.0500001 if dp == 1 else 0.01001)
        assert sum(r["chosen_resource_type"] == "mcv" for r in rows) == int(run["mcv_selected_count"])
    audits = read_csv(REFERENCE / "compliance_audit.csv")
    assert len(audits) == 490
    assert all(r["selected_in_feasible_set"] == "True" and r["invalid_output_flag"] == "False" and r["fallback_used_flag"] == "False" for r in audits)
    assert all(int(r["invalid_llm_output_count"]) == int(r["fallback_count"]) == 0 for r in runs)
    assert sum(int(r["ev_llm_calls"]) for r in runs) == len(audits)
    assert sum(int(r["total_llm_calls"]) for r in runs) == 980
    for run in runs:
        assert int(run["total_llm_calls"]) == int(run["operator_llm_calls"]) + int(run["ev_llm_calls"])
    numeric = [{k: v if k in {"scenario_id", "controller"} else float(v) for k, v in r.items()} for r in representative]
    aggregate = ext._aggregate_representative_rows(numeric)
    for actual, saved in zip(aggregate, read_csv(REFERENCE / "aggregate_summary.csv"), strict=True):
        compare(actual, saved, label="aggregates")
    table = verify_table(aggregate)
    threshold = ext._find_threshold(sweep)
    saved = read_json(REFERENCE / "threshold_summary.json")
    for field, val in threshold.items():
        assert val == saved[field]
    assert ext._find_strong_stress_scenario(sweep) == saved["strong_stress_scenario"]
    assert not saved["fallback_burst_stage_needed"] and not saved["fallback_outage_stage_needed"]
    print("Archived evidence: 72 runs, 1,350 choices, 490 feasible LLM selections, 980 calls, all six published Table 2 rows.")
    return runs, groups, audits, table


def replay(out, deterministic_only=False, example=False):
    import extended_evaluation as ext
    import operator_intent as op
    runs, groups, audits, _ = verify_archive()
    scenarios = {s["scenario_id"]: s for s in read_json(REFERENCE / "run_manifest.json")["scenarios"]}
    checked, complete_rows, new_audits = [], [], []
    if example:
        runs = [r for r in runs if r["scenario_id"] == "stage1_ev10_ia60"]
    if deterministic_only:
        runs = [r for r in runs if not r["controller"].startswith("llm")]
    out.mkdir(parents=True, exist_ok=False)
    with TemporaryDirectory(prefix="seems-ieee-") as scratch:
        for i, run in enumerate(runs):
            scenario, controller, seed = key(run)
            config = ext.ScenarioConfig(**scenarios[scenario])
            folder = REFERENCE / "per_run_logs" / scenario / controller / f"seed_{seed}"
            saved = read_csv(folder / "simulation_summary.csv")
            engine = ArchivedEngine(saved, folder) if controller.startswith("llm") else None
            simulation = ext.ExtendedFleetSimulation(op, controller=controller, seed=int(seed), ev_count=config.ev_count,
                interarrival_sec=config.interarrival_sec, run_label=str(Path(scratch) / f"run_{i}"), llm_engine=engine,
                fcs_outage_until_min=config.fcs_outage_until_min)
            summary = simulation.run()
            row = ext._summary_row(config, controller, int(seed), summary)
            compare(row, run, excluded=LATENCY_FIELDS, label=key(run))
            choices = simulation.per_ev_rows(scenario)
            for actual, ref in zip(choices, groups[key(run)], strict=True):
                compare(actual, ref, label=(*key(run), ref["ev_id"]))
            check_events(simulation, saved, folder)
            expected_audits = [r for r in audits if key(r) == key(run)]
            for actual, expected in zip(summary["compliance_rows"], expected_audits, strict=True):
                audited = dict(scenario_id=scenario, controller=controller, seed=int(seed), **actual)
                compare(audited, expected, label="audit")
                new_audits.append(audited)
            for field in LATENCY_FIELDS:
                row.pop(field)  # replay execution time is not the archived API latency
            checked.append(row)
            complete_rows.extend(choices)
    write_csv(out / "runs.csv", checked)
    write_csv(out / "per_ev_choices.csv", complete_rows)
    if new_audits:
        write_csv(out / "compliance_audit.csv", new_audits)
    if not deterministic_only and not example:
        representative = [r for r in checked if r["scenario_id"].startswith("representative_")]
        aggregate = ext._aggregate_representative_rows(representative)
        write_csv(out / "table_2.csv", verify_table(aggregate))
        write_csv(out / "aggregate_summary.csv", aggregate)
    print(f"Replayed {len(checked)} runs and {len(complete_rows)} decisions without API calls.")


def normal(out):
    import multi_fleet_simulation as sim
    import operator_intent as op
    from comparison_runner import _build_comparison
    out.mkdir(parents=True, exist_ok=False)
    summaries = []
    for name in ("deterministic", "llm"):
        folder = ROOT / "results" / "normal" / name
        saved = read_csv(folder / "simulation_summary.csv")
        engine = ArchivedEngine(saved, folder) if name == "llm" else None
        simulation = sim.MultiFleetSimulation(op, run_label=str(out / name), llm_engine=engine)
        # The base model constructs another master path from the run label.
        simulation.master_log_path = str(out / name / "master_log.txt")
        summary = simulation.run()
        for actual, expected in zip(summary["decisions"], saved, strict=True):
            compare(actual, expected, excluded={"log_path", "llm_reason", "llm_confidence"}, label=name)
        check_events(simulation, saved, folder)
        summaries.append(summary)
    comparison = _build_comparison(*summaries, None)
    saved_comparison = read_csv(ROOT / "results/normal/deterministic_vs_llm_comparison.csv")
    for actual, saved in zip(comparison["comparison_rows"], saved_comparison, strict=True):
        compare(actual, saved, label="normal comparison")
    assert (comparison["deterministic_average_satisfaction"], comparison["llm_average_satisfaction"],
            comparison["deterministic_average_wait_min"], comparison["llm_average_wait_min"],
            comparison["llm_ev_decisions_accepted"]) == (85.8, 96.8, 12.47, 2.47, 10)
    write_csv(out / "deterministic_vs_llm_comparison.csv", comparison["comparison_rows"])
    print(f"Normal experiment replayed: {summaries[0]['average_satisfaction']} vs {summaries[1]['average_satisfaction']} satisfaction.")


def verify_fallback():
    import extended_evaluation as ext
    import operator_intent as op

    class InvalidEngine:
        def operator_decision(self, **kwargs):
            raise RuntimeError("private error detail must not enter logs")

        def ev_decision(self, **kwargs):
            return {"chosen_option_id": "NONEXISTENT_RESOURCE"}

    with TemporaryDirectory(prefix="seems-fallback-") as tmp:
        simulation = ext.ExtendedFleetSimulation(op, controller="llm_full", ev_count=2,
            interarrival_sec=60, seed=20260427, run_label=str(Path(tmp) / "check"), llm_engine=InvalidEngine())
        summary = simulation.run()
        assert summary["fallback_count"] == 4
        assert summary["invalid_llm_output_count"] == 2
        assert summary["accepted_llm_pick_count"] == 0
        assert all(r.decision_source == "fallback_deterministic_satisfaction" and r.chosen.reservation_available for r in simulation.records)
        assert all("private error detail" not in "\n".join(r.operator_notes) for r in simulation.records)
        assert all(r["fallback_used_flag"] and r["invalid_output_flag"] for r in summary["compliance_rows"])
    print("Bounded-action fallback and error-message privacy check passed.")


def main():
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", choices=("verify", "archive", "example", "replay", "deterministic", "normal", "live"))
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    if args.task == "verify":
        verify_files()
        with TemporaryDirectory(prefix="seems-verify-") as tmp:
            replay(Path(tmp) / "extended")
            normal(Path(tmp) / "normal")
        verify_fallback()
        return
    if args.task == "archive":
        _, _, _, rows = verify_archive()
        for row in rows:
            print(row)
        return
    if args.out is None:
        parser.error("Choose a new output directory with --out")
    out = args.out.resolve()
    if args.task == "normal":
        normal(out)
    elif args.task == "live":
        if not os.environ.get("OPENAI_API_KEY", "").strip():
            parser.error("Set your own OPENAI_API_KEY before running the paid experiment")
        import shutil
        import subprocess
        out.mkdir(parents=True, exist_ok=False)
        shutil.copytree(ROOT / "code", out / "code", ignore=shutil.ignore_patterns("__pycache__", "flow_logs"))
        subprocess.run([sys.executable, "-B", str(out / "code" / "run_extended_eval.py"), "--live"], check=True)
    else:
        replay(out, deterministic_only=args.task == "deterministic", example=args.task == "example")


if __name__ == "__main__":
    main()
