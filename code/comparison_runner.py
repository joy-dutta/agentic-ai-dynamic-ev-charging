"""
comparison_runner.py
====================
Run the same fleet scenario twice:

1. deterministic baseline
2. LLM-assisted operator/EV brain

Then write individual and aggregate satisfaction comparisons.
"""

from __future__ import annotations

import csv
import os
from typing import Any

from multi_fleet_simulation import run_multi_fleet_simulation


def run_comparison(operator_intent_module: Any) -> dict[str, Any]:
    project_dir = os.path.dirname(__file__)
    comparison_dir = os.path.join(project_dir, "flow_logs")
    os.makedirs(comparison_dir, exist_ok=True)

    deterministic = run_multi_fleet_simulation(
        operator_intent_module,
        run_label="deterministic",
        llm_engine=None,
    )

    llm_summary: dict[str, Any] | None = None
    llm_error: str | None = None
    skip_llm = os.getenv("EV_SIM_SKIP_LLM", "1").strip().lower() in {"1", "true", "yes"}
    if skip_llm:
        llm_error = "LLM comparison skipped because EV_SIM_SKIP_LLM=1."
    else:
        try:
            from llm_brain import LLMDecisionEngine

            llm_summary = run_multi_fleet_simulation(
                operator_intent_module,
                run_label="llm",
                llm_engine=LLMDecisionEngine(),
            )
        except Exception as exc:
            llm_error = type(exc).__name__

    comparison = _build_comparison(deterministic, llm_summary, llm_error)
    _write_comparison_files(project_dir, comparison_dir, comparison)
    return comparison


def _build_comparison(
    deterministic: dict[str, Any],
    llm_summary: dict[str, Any] | None,
    llm_error: str | None,
) -> dict[str, Any]:
    rows = []
    llm_by_ev = {
        row["ev_id"]: row
        for row in (llm_summary or {}).get("decisions", [])
    }
    for det in deterministic["decisions"]:
        llm = llm_by_ev.get(det["ev_id"])
        row = {
            "ev_id": det["ev_id"],
            "brand": det["brand"],
            "model": det["model"],
            "strategy": det["strategy"],
            "deterministic_choice": det["chosen_option"],
            "deterministic_resource_type": det["resource_type"],
            "deterministic_wait_min": det["wait_min"],
            "deterministic_total_time_min": det["total_time_min"],
            "deterministic_cost_usd": det["cost_usd"],
            "deterministic_satisfaction": det["satisfaction"],
            "llm_choice": None,
            "llm_resource_type": None,
            "llm_wait_min": None,
            "llm_total_time_min": None,
            "llm_cost_usd": None,
            "llm_satisfaction": None,
            "llm_decision_source": None,
            "satisfaction_delta": None,
            "llm_reason": None,
        }
        if llm is not None:
            row.update(
                {
                    "llm_choice": llm["chosen_option"],
                    "llm_resource_type": llm["resource_type"],
                    "llm_wait_min": llm["wait_min"],
                    "llm_total_time_min": llm["total_time_min"],
                    "llm_cost_usd": llm["cost_usd"],
                    "llm_satisfaction": llm["satisfaction"],
                    "llm_decision_source": llm.get("decision_source"),
                    "satisfaction_delta": round(llm["satisfaction"] - det["satisfaction"], 1),
                    "llm_reason": llm.get("llm_reason"),
                }
            )
        rows.append(row)

    if llm_summary is not None:
        avg_delta = round(llm_summary["average_satisfaction"] - deterministic["average_satisfaction"], 1)
        llm_avg = llm_summary["average_satisfaction"]
        llm_wait = llm_summary["average_wait_min"]
        llm_resource_type = llm_summary["by_resource_type"]
        llm_decision_count = sum(
            1 for row in llm_summary["decisions"] if row.get("decision_source") == "llm"
        )
    else:
        avg_delta = None
        llm_avg = None
        llm_wait = None
        llm_resource_type = None
        llm_decision_count = None

    return {
        "operator_policy": deterministic["operator_policy"],
        "ev_count": deterministic["ev_count"],
        "mcv_count": deterministic["mcv_count"],
        "deterministic": deterministic,
        "llm": llm_summary,
        "llm_error": llm_error,
        "comparison_rows": rows,
        "deterministic_average_satisfaction": deterministic["average_satisfaction"],
        "llm_average_satisfaction": llm_avg,
        "average_satisfaction_delta": avg_delta,
        "deterministic_average_wait_min": deterministic["average_wait_min"],
        "llm_average_wait_min": llm_wait,
        "deterministic_by_resource_type": deterministic["by_resource_type"],
        "llm_by_resource_type": llm_resource_type,
        "llm_ev_decisions_accepted": llm_decision_count,
        # Main.py-friendly keys.
        "mcv_deployed": deterministic["mcv_deployed"] if llm_summary is None else llm_summary["mcv_deployed"],
        "average_wait_min": deterministic["average_wait_min"] if llm_summary is None else llm_summary["average_wait_min"],
        "max_wait_min": deterministic["max_wait_min"] if llm_summary is None else llm_summary["max_wait_min"],
        "average_satisfaction": deterministic["average_satisfaction"] if llm_summary is None else llm_summary["average_satisfaction"],
        "by_resource_type": deterministic["by_resource_type"] if llm_summary is None else llm_summary["by_resource_type"],
        "by_strategy": deterministic["by_strategy"],
        "flow_log_dir": os.path.dirname(deterministic["flow_log_dir"]),
    }


def _write_comparison_files(project_dir: str, comparison_dir: str, comparison: dict[str, Any]) -> None:
    csv_path = os.path.join(comparison_dir, "deterministic_vs_llm_comparison.csv")
    with open(csv_path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(
            handle,
            fieldnames=[
                "ev_id",
                "brand",
                "model",
                "strategy",
                "deterministic_choice",
                "deterministic_resource_type",
                "deterministic_wait_min",
                "deterministic_total_time_min",
                "deterministic_cost_usd",
                "deterministic_satisfaction",
                "llm_choice",
                "llm_resource_type",
                "llm_wait_min",
                "llm_total_time_min",
                "llm_cost_usd",
                "llm_satisfaction",
                "llm_decision_source",
                "satisfaction_delta",
                "llm_reason",
            ],
        )
        writer.writeheader()
        writer.writerows(comparison["comparison_rows"])

    text_path = os.path.join(comparison_dir, "deterministic_vs_llm_comparison.txt")
    lines = [
        "DETERMINISTIC VS LLM SATISFACTION COMPARISON",
        "=" * 72,
        f"Operator policy: {comparison['operator_policy']}",
        f"EV count: {comparison['ev_count']}",
        "",
        "Deterministic baseline:",
        f"- Average satisfaction: {comparison['deterministic_average_satisfaction']}/100",
        f"- Average wait: {comparison['deterministic_average_wait_min']} min",
        f"- Choices by resource: {comparison['deterministic_by_resource_type']}",
        "",
    ]
    if comparison["llm"] is None:
        lines.extend(
            [
                "LLM-assisted run was not completed.",
                f"Reason: {comparison['llm_error']}",
                "",
                "Set a valid OPENAI_API_KEY and do not set EV_SIM_SKIP_LLM=1 to run the LLM comparison.",
            ]
        )
    else:
        lines.extend(
            [
                "LLM-assisted run:",
                f"- Average satisfaction: {comparison['llm_average_satisfaction']}/100",
                f"- Average wait: {comparison['llm_average_wait_min']} min",
                f"- Choices by resource: {comparison['llm_by_resource_type']}",
                f"- EV choices accepted from LLM: {comparison['llm_ev_decisions_accepted']} of {comparison['ev_count']}",
                f"- Average satisfaction delta: {comparison['average_satisfaction_delta']} points",
            ]
        )
    lines.extend(
        [
            "",
            "Why an LLM may improve satisfaction:",
            "- The deterministic run follows a fixed scoring rule.",
            "- The LLM Operator can request earlier MCV deployment when the written context suggests future congestion relief.",
            "- The LLM sees the EV's written situation plus all feasible option metrics.",
            "- It can override the deterministic rank-1 option when the written context suggests a better satisfaction tradeoff.",
            "- The LLM is still bounded: it can only choose an existing feasible option.",
            "- A higher LLM score is expected when the language context helps it avoid a narrow fixed-score choice, but the result is measured, not assumed.",
            "",
            "How EV satisfaction is calculated:",
            "- This is the EV user's satisfaction score, not operator revenue.",
            "- The same satisfaction formula is used for the deterministic and LLM-assisted runs.",
            "- time_utility = min(1, best_total_time / chosen_total_time).",
            "- cost_utility = min(1, best_cost / chosen_cost).",
            "- wait_utility = exp(-max(0, chosen_wait - best_wait) / 10).",
            "- reliability_utility = 1 when the reservation is feasible, otherwise 0.",
            "- time_optimized weights: time 0.55, cost 0.15, wait 0.20, reliability 0.10.",
            "- cost_optimized weights: time 0.15, cost 0.60, wait 0.15, reliability 0.10.",
            "- greedy weights: time 0.35, cost 0.30, wait 0.20, reliability 0.15.",
            "- final_satisfaction = 100 * weighted utility.",
            "- satisfaction_delta = LLM satisfaction - deterministic satisfaction for the same EV.",
            "",
            "Per-EV comparison:",
        ]
    )
    for row in comparison["comparison_rows"]:
        lines.append(
            f"- {row['ev_id']} {row['strategy']}: deterministic={row['deterministic_choice']} "
            f"({row['deterministic_satisfaction']}/100), "
            f"llm={row['llm_choice']} ({row['llm_satisfaction']}/100, source={row['llm_decision_source']}), "
            f"delta={row['satisfaction_delta']}"
        )
    with open(text_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")

    master_path = os.path.join(project_dir, "flow_log.txt")
    with open(master_path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _print_cli_summary(comparison: dict[str, Any]) -> None:
    print("=" * 72)
    print("DETERMINISTIC VS LLM COMPARISON")
    print("=" * 72)
    print(f"Operator policy:            {comparison['operator_policy']}")
    print(f"EV requests compared:       {comparison['ev_count']}")
    print(f"Deterministic satisfaction: {comparison['deterministic_average_satisfaction']:.1f}/100")
    if comparison["llm_average_satisfaction"] is None:
        print("LLM satisfaction:           not completed")
        print(f"Reason:                     {comparison['llm_error']}")
    else:
        print(f"LLM satisfaction:           {comparison['llm_average_satisfaction']:.1f}/100")
        print(f"Satisfaction delta:         {comparison['average_satisfaction_delta']:+.1f} points")
        print(f"Accepted EV LLM picks:      {comparison['llm_ev_decisions_accepted']} / {comparison['ev_count']}")
    print()
    print("Comparison text:            ev_charging_agents/flow_log.txt")
    print("Detailed comparison text:   ev_charging_agents/flow_logs/deterministic_vs_llm_comparison.txt")
    print("Detailed comparison CSV:    ev_charging_agents/flow_logs/deterministic_vs_llm_comparison.csv")
    print("=" * 72)


if __name__ == "__main__":
    import operator_intent

    result = run_comparison(operator_intent)
    _print_cli_summary(result)
