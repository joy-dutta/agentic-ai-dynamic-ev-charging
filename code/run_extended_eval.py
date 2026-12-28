"""
Run the extended EV charging evaluation from inside the ev_charging_agents folder.

Full LLM-backed experiment (explicit opt-in):
    python run_extended_eval.py --live

Quick non-LLM smoke test:
    python run_extended_eval.py --skip-llm

Outputs:
    flow_logs/extended_eval/
"""

from __future__ import annotations

import argparse

import operator_intent
from extended_evaluation import run_extended_evaluation


def main() -> None:
    parser = argparse.ArgumentParser(description="Run extended EV charging evaluation.")
    parser.add_argument(
        "--skip-llm",
        action="store_true",
        help="Run only non-LLM controllers for a quick local smoke test.",
    )
    parser.add_argument("--live", action="store_true", help="Explicitly enable paid live LLM requests.")
    parser.add_argument(
        "--quiet",
        action="store_true",
        help="Suppress live per-run progress messages.",
    )
    args = parser.parse_args()
    if args.skip_llm and args.live:
        parser.error("Choose either --skip-llm or --live.")

    policy_mode = getattr(operator_intent.POLICY_MODE, "value", str(operator_intent.POLICY_MODE))
    if policy_mode != "revenue":
        raise SystemExit(
            "The extended evaluation is defined for revenue policy. "
            "Set POLICY_MODE = PolicyMode.REVENUE in operator_intent.py."
        )

    result = run_extended_evaluation(
        operator_intent,
        skip_llm=not args.live,
        progress=not args.quiet,
    )

    print("=" * 72)
    print("EXTENDED EV CHARGING EVALUATION COMPLETE")
    print("=" * 72)
    print(f"Output directory:        {result['output_dir']}")
    print(f"Sweep runs written:      {result['sweep_runs']}")
    print(f"Representative runs:     {result['representative_runs']}")
    print(f"Per-EV rows:             {result['per_ev_rows']}")
    print(f"Compliance audit rows:   {result['compliance_rows']}")
    print()
    print("Threshold summary:")
    for key, value in result["threshold_summary"].items():
        print(f"  {key}: {value}")
    print("=" * 72)


if __name__ == "__main__":
    main()
