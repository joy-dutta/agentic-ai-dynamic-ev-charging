"""
llm_brain.py
============
Bounded LLM decision layer for the fleet simulation.

The simulator computes feasible options and operational metrics first. The LLM
is then allowed to reason over those bounded options, but it cannot invent new
chargers or resources. This keeps the comparison fair:

  deterministic run = pure Python ranking
  LLM run           = same options + LLM reasoning brain
"""

from __future__ import annotations

import json
import os
from typing import Any

from config import OPENAI_MODEL


class LLMDecisionEngine:
    def __init__(self, model: str = OPENAI_MODEL) -> None:
        if not os.environ.get("OPENAI_API_KEY", "").strip():
            raise RuntimeError("Set OPENAI_API_KEY in your environment before live inference.")
        try:
            from openai import OpenAI
        except ImportError as exc:
            raise RuntimeError("OpenAI Python package is not installed.") from exc
        self.client = OpenAI(api_key=os.environ["OPENAI_API_KEY"])
        self.model = model

    def operator_decision(
        self,
        *,
        policy_mode: str,
        policy_knobs: dict[str, float],
        ev: dict[str, Any],
        fcs_waits: list[dict[str, Any]],
        status: dict[str, Any],
    ) -> dict[str, Any]:
        system = (
            "You are the central Operator Agent for a hybrid EV charging system. "
            "You can recommend MCV deployments, but only to existing FCS IDs. "
            "Return JSON only with keys deploy_fcs_ids and explanation."
        )
        user = {
            "task": "Decide whether to deploy one or more depot MCVs for this arriving EV.",
            "policy_mode": policy_mode,
            "policy_knobs": policy_knobs,
            "ev": ev,
            "projected_fcs_waits": fcs_waits,
            "system_status": status,
            "operational_thresholds_min": {
                "ideal_wait": 5,
                "target_wait": 10,
                "severe_wait": 18,
                "critical_wait": 30,
                "return_without_charge_wait": 60,
            },
            "revenue_interpretation": (
                "Revenue mode means maximize realized throughput and premium revenue, "
                "not simply keeping MCVs idle. Long FCS queues create lost customer "
                "time, abandonment risk, and lost energy sales."
            ),
            "rules": [
                "Classify waits <=5 minutes as ideal, 5-10 as acceptable, 10-18 as warning, 18-30 as severe, and >30 as critical.",
                "In revenue mode, deploy an available MCV when any FCS projected wait exceeds 18 minutes unless no MCV is available.",
                "When any FCS projected wait exceeds 30 minutes, MCV deployment is mandatory if an available MCV has enough energy.",
                "If two or more FCS locations are critical, recommend up to two MCV deployments and avoid sending both to the same FCS unless all other FCS waits are below the severe threshold.",
                "Never describe waits above 30 minutes as moderate.",
                "Treat high queues as lost throughput and lost revenue because EVs may abandon when projected wait exceeds 60 minutes.",
                "Use peak_resilience mode to reduce wait and load-balance aggressively.",
                "Only recommend FCS IDs that exist in projected_fcs_waits.",
                "Do not invent prices, chargers, or meeting points.",
            ],
            "json_schema": {
                "deploy_fcs_ids": ["FCS_1"],
                "explanation": "brief reason",
            },
        }
        return self._json_call(system, user)

    def ev_decision(
        self,
        *,
        policy_mode: str,
        ev: dict[str, Any],
        operator_notes: list[str],
        options: list[dict[str, Any]],
    ) -> dict[str, Any]:
        system = (
            "You are the EV decision brain. Choose exactly one option_id from "
            "the provided feasible options. Respect the EV's written context and "
            "strategy, but also consider predicted satisfaction, wait, total time, "
            "cost, and reservation reliability. Return JSON only."
        )
        user = {
            "task": "Choose the charging option that should maximize this EV driver's satisfaction.",
            "policy_mode": policy_mode,
            "ev": ev,
            "operator_notes": operator_notes,
            "feasible_ranked_options": options,
            "operational_thresholds_min": {
                "target_wait": 10,
                "severe_wait": 18,
                "critical_wait": 30,
                "return_without_charge_wait": 60,
            },
            "rules": [
                "Choose only one option_id that appears in feasible_ranked_options.",
                "Do not invent resources.",
                "Long waits must be penalized: options above 30 minutes are critical, and options above 60 minutes mean the EV may return without charging.",
                "For time_optimized or greedy EVs, prefer an MCV when it materially reduces wait/total time even if it costs more.",
                "If overriding the deterministic rank 1 option, explain the satisfaction reason clearly.",
                "A higher estimated_satisfaction_if_chosen is usually better, but also consider the EV's strategy and written situation.",
            ],
            "json_schema": {
                "chosen_option_id": "FCS_1",
                "reason": "brief reason",
                "confidence": 0.0,
            },
        }
        return self._json_call(system, user)

    def _json_call(self, system: str, payload: dict[str, Any]) -> dict[str, Any]:
        response = self.client.chat.completions.create(
            model=self.model,
            temperature=0.1,
            response_format={"type": "json_object"},
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": json.dumps(payload, indent=2)},
            ],
        )
        content = response.choices[0].message.content or "{}"
        try:
            parsed = json.loads(content)
        except json.JSONDecodeError as exc:
            raise RuntimeError("LLM returned non-JSON content.") from exc
        if not isinstance(parsed, dict):
            raise RuntimeError("LLM returned JSON, but it was not an object.")
        return parsed
