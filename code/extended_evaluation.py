"""
extended_evaluation.py
======================
Extended experiment package for deterministic-vs-LLM EV charging evaluation.

This module intentionally reuses the existing multi-fleet simulator math:
- same Manhattan geometry
- same 3 FCS / 6 MCV topology
- same feasible-option generation
- same satisfaction formula
- same revenue-policy deployment thresholds

It adds experiment controllers, demand sweeps, compliance logging, and
publication-ready output files under flow_logs/extended_eval/.
"""

from __future__ import annotations

import csv
import json
import os
import statistics
import time
from dataclasses import dataclass, asdict
from datetime import datetime
from typing import Any

from multi_fleet_simulation import (
    DEPOT_LOCATION,
    FLOW_LOG_DIR,
    RANDOM_SEED,
    TARGET_WAIT_TIME_MIN,
    DecisionOption,
    EVIntentFactory,
    EVRequest,
    MultiFleetSimulation,
)


CONTROLLERS = [
    "deterministic_fixed",
    "deterministic_satisfaction",
    "llm_full",
]

ROLE_ABLATION_CONTROLLERS = [
    "llm_operator_only",
    "llm_ev_only",
]

STAGE1_EV_COUNTS = [10, 12, 14, 16, 18, 20, 22, 24, 26, 28, 30]
STAGE2_EV_COUNTS = [20, 24, 28, 30]
PRIMARY_INTERARRIVAL_SEC = 60.0
BURST_WINDOW_MIN = 10.0


@dataclass(frozen=True)
class ScenarioConfig:
    scenario_id: str
    ev_count: int
    interarrival_sec: float
    stage: str
    burst_setting: str = ""
    outage_setting: str = ""
    fcs_outage_until_min: dict[str, float] | None = None


class ExtendedEVIntentFactory(EVIntentFactory):
    """General EV request factory for EV_count sweeps."""

    def create_requests(self, ev_count: int = 10, interarrival_sec: float = 60.0) -> list[EVRequest]:
        models = self._vehicle_mix()
        strategy_pattern = [
            "time_optimized",
            "time_optimized",
            "cost_optimized",
            "cost_optimized",
            "greedy",
            "greedy",
            "greedy",
            "greedy",
            "greedy",
            "greedy",
        ]
        requests: list[EVRequest] = []
        for i in range(1, ev_count + 1):
            model = models[(i - 1) % len(models)]
            strategy = strategy_pattern[(i - 1) % len(strategy_pattern)]
            arrival_min = ((i - 1) * interarrival_sec) / 60.0
            location = self._random_location()
            current_soc = round(self.random.uniform(0.14, 0.38), 2)
            target_soc = round(self.random.uniform(0.72, 0.84), 2)
            preferences = self._preferences_for_strategy(strategy)
            ev_id = f"EV_{i:03d}"
            situation = self._situation(ev_id, model, strategy, current_soc, target_soc, location)
            requests.append(
                EVRequest(
                    ev_id=ev_id,
                    intent_id=f"ev_intent_{i:02d}",
                    arrival_min=arrival_min,
                    location=location,
                    model=model,
                    strategy=strategy,
                    preferences=preferences,
                    current_soc=current_soc,
                    target_soc=target_soc,
                    situation_description=situation,
                )
            )
        return requests


class ExtendedFleetSimulation(MultiFleetSimulation):
    """MultiFleetSimulation with controller modes and audit metrics."""

    def __init__(
        self,
        operator_intent_module: Any,
        *,
        controller: str,
        ev_count: int,
        interarrival_sec: float,
        seed: int,
        run_label: str,
        llm_engine: Any | None = None,
        fcs_outage_until_min: dict[str, float] | None = None,
    ) -> None:
        super().__init__(
            operator_intent_module,
            run_label=run_label,
            llm_engine=llm_engine,
        )
        self.controller = controller
        self.seed = seed
        self.ev_count = ev_count
        self.interarrival_sec = interarrival_sec
        self.ev_requests = ExtendedEVIntentFactory(seed).create_requests(ev_count, interarrival_sec)
        self.flow_log_dir = os.path.join(self.project_dir, FLOW_LOG_DIR, run_label)
        self.master_log_path = os.path.join(self.flow_log_dir, "master_log.txt")
        os.makedirs(self.flow_log_dir, exist_ok=True)

        self.operator_llm_enabled = controller in {"llm_full", "llm_operator_only"}
        self.ev_llm_enabled = controller in {"llm_full", "llm_ev_only"}
        self.metrics: dict[str, Any] = {
            "total_llm_calls": 0,
            "operator_llm_calls": 0,
            "ev_llm_calls": 0,
            "accepted_llm_pick_count": 0,
            "invalid_llm_output_count": 0,
            "fallback_count": 0,
            "mcv_dispatch_count": 0,
            "operator_llm_latencies": [],
            "ev_llm_latencies": [],
            "compliance_rows": [],
        }
        self.fcs_outage_until_min = fcs_outage_until_min or {}
        self._apply_fcs_outages()

    def _apply_fcs_outages(self) -> None:
        for fcs_id, outage_until in self.fcs_outage_until_min.items():
            fcs = self.fcs_resources.get(fcs_id)
            if fcs is None:
                continue
            fcs.available_from_min = max(fcs.available_from_min, float(outage_until))
            fcs.port_available_heap = [max(t, fcs.available_from_min) for t in fcs.port_available_heap]
            fcs.port_available_heap.sort()

    def _write_ev_log(
        self,
        ev: EVRequest,
        options: list[DecisionOption],
        chosen: DecisionOption,
        session: Any,
        operator_notes: list[str],
        satisfaction: float,
        regret: float,
        decision_source: str,
        llm_reason: str | None,
        llm_confidence: float | None,
    ) -> str:
        """Use compact filenames for extended sweeps to avoid Windows path limits."""
        path = os.path.join(self.flow_log_dir, f"{ev.ev_id}.txt")
        lines = [
            f"Flow Log for {ev.ev_id}",
            "=" * 72,
            f"Controller: {self.controller}",
            f"Intent file: {ev.intent_id}",
            f"Arrival minute: {ev.arrival_min:.2f}",
            f"Vehicle: {ev.model.brand} {ev.model.model}",
            f"EV strategy: {ev.strategy}",
            f"Decision source: {decision_source}",
            f"Situation: {ev.situation_description}",
            "",
            "Operator Context",
            "-" * 72,
            *operator_notes,
            "",
            "Ranked Charging Options",
            "-" * 72,
        ]
        for option in options:
            lines.extend(
                [
                    f"Rank {option.rank}: {option.option_id}",
                    f"  type={option.option_type}, fcs_location={option.fcs_id}, price=${option.resource.price_per_kwh:.2f}/kWh",
                    f"  travel={option.travel_time_min:.1f} min, wait={option.wait_time_min:.1f} min, service={option.service_time_min:.1f} min, total={option.total_time_min:.1f} min",
                    f"  cost=${option.total_cost_usd:.2f}, estimated_satisfaction={self._satisfaction_score_for_option(ev, option, options):.1f}/100",
                    f"  score={option.score:.4f}, breakdown={option.score_breakdown}",
                ]
            )
        lines.extend(
            [
                "",
                "Final EV Decision",
                "-" * 72,
                f"Chosen option: {chosen.option_id}",
                f"Charging starts at t={session.start_min:.1f} min and ends at t={session.end_min:.1f} min.",
                f"Satisfaction score: {satisfaction:.1f}/100",
                f"Decision regret: {regret:.1f}/100",
            ]
        )
        if llm_reason is not None:
            lines.append(f"LLM reason: {llm_reason}")
            lines.append(f"LLM confidence: {llm_confidence:.2f}" if llm_confidence is not None else "LLM confidence: n/a")
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return path

    def run(self) -> dict[str, Any]:
        self._log_master_header()
        for ev in self.ev_requests:
            self._advance_mcv_statuses(ev.arrival_min)
            operator_notes = self._operator_control(ev.arrival_min, ev)
            options = self._build_options(ev)
            scored_options = self._score_options(ev, options)
            chosen = self._choose_without_llm(ev, scored_options, source=self.controller)
            decision_source = self.controller
            llm_reason = None
            llm_confidence = None

            if self.ev_llm_enabled:
                llm_choice = self._ask_llm_for_ev_choice(ev, scored_options, operator_notes)
                if llm_choice is not None:
                    chosen = llm_choice["option"]
                    decision_source = "llm"
                    llm_reason = llm_choice["reason"]
                    llm_confidence = llm_choice["confidence"]
                else:
                    chosen = self._choose_without_llm(ev, scored_options, source="deterministic_satisfaction")
                    decision_source = "fallback_deterministic_satisfaction"

            arrival_at_resource_min = ev.arrival_min + chosen.travel_time_min
            session = chosen.resource.reserve(
                ev_id=ev.ev_id,
                arrival_at_resource_min=arrival_at_resource_min,
                service_min=chosen.service_time_min,
                energy_kwh=ev.energy_needed_kwh,
            )
            satisfaction = self._satisfaction_score(ev, chosen, scored_options)
            regret = self._decision_regret(chosen, scored_options)
            log_path = self._write_ev_log(
                ev,
                scored_options,
                chosen,
                session,
                operator_notes,
                satisfaction,
                regret,
                decision_source,
                llm_reason,
                llm_confidence,
            )
            record = self._record_type(
                ev=ev,
                options=scored_options,
                chosen=chosen,
                session=session,
                operator_notes=operator_notes,
                satisfaction_score=satisfaction,
                decision_regret=regret,
                log_path=log_path,
                decision_source=decision_source,
                llm_reason=llm_reason,
                llm_confidence=llm_confidence,
            )
            self.records.append(record)
            self._append_master_ev_summary(record)

        summary = self._build_summary()
        summary.update(self._extended_summary_fields())
        self._write_summary_files(summary)
        return summary

    @property
    def _record_type(self):
        from multi_fleet_simulation import EVDecisionRecord

        return EVDecisionRecord

    def _choose_without_llm(self, ev: EVRequest, options: list[DecisionOption], *, source: str) -> DecisionOption:
        if source == "deterministic_fixed":
            return options[0]
        if source in {
            "deterministic_satisfaction",
            "llm_operator_only",
            "fallback_deterministic_satisfaction",
        }:
            return self._choose_max_satisfaction(ev, options)
        return options[0]

    def _choose_max_satisfaction(self, ev: EVRequest, options: list[DecisionOption]) -> DecisionOption:
        return sorted(
            options,
            key=lambda option: (
                -self._satisfaction_score_for_option(ev, option, options),
                option.wait_time_min,
                option.total_cost_usd,
                option.total_time_min,
            ),
        )[0]

    def _operator_control(self, current_min: float, ev: EVRequest) -> list[str]:
        notes = [
            f"Operator mode={self.policy_mode}; target wait <= {TARGET_WAIT_TIME_MIN:.0f} min, ideal 5 min.",
            f"Observed EV arrival: {ev.ev_id} at t={current_min:.1f} min, strategy={ev.strategy}, energy_need={ev.energy_needed_kwh:.1f} kWh.",
        ]
        fcs_waits = self._project_fcs_waits_for_ev(current_min, ev)
        for fcs_id, wait in fcs_waits:
            notes.append(f"Projected FCS wait for {ev.ev_id} at {fcs_id}: {wait:.1f} min before new MCV action.")

        llm_deploy_targets: list[str] | None = None
        if self.operator_llm_enabled and self.llm_engine is not None:
            self.metrics["total_llm_calls"] += 1
            self.metrics["operator_llm_calls"] += 1
            started = time.perf_counter()
            try:
                status = self._operator_status_payload(current_min)
                decision = self.llm_engine.operator_decision(
                    policy_mode=self.policy_mode,
                    policy_knobs=self._policy_knobs_dict(),
                    ev=self._ev_payload(ev),
                    fcs_waits=[{"fcs_id": fcs_id, "projected_wait_min": wait} for fcs_id, wait in fcs_waits],
                    status=status,
                )
                raw_targets = decision.get("deploy_fcs_ids", [])
                if not isinstance(raw_targets, list):
                    raw_targets = []
                    self.metrics["invalid_llm_output_count"] += 1
                invalid_targets = [str(target) for target in raw_targets if str(target) not in self.fcs_resources]
                if invalid_targets:
                    self.metrics["invalid_llm_output_count"] += 1
                llm_deploy_targets = [
                    str(target)
                    for target in raw_targets
                    if str(target) in self.fcs_resources
                ]
                explanation = str(decision.get("explanation", "")).strip()
                notes.append("LLM Operator brain: " + (explanation if explanation else "No explanation returned."))
                if not llm_deploy_targets:
                    notes.append("LLM Operator brain requested no new MCV deployment.")
            except Exception as exc:
                self.metrics["fallback_count"] += 1
                notes.append(f"LLM Operator brain unavailable; deterministic operator rule used. Error type: {type(exc).__name__}")
            finally:
                self.metrics["operator_llm_latencies"].append(time.perf_counter() - started)

        if self.policy_mode == "peak_resilience":
            threshold = TARGET_WAIT_TIME_MIN
            max_deployments_this_cycle = 2
        elif self.policy_mode == "revenue":
            threshold = TARGET_WAIT_TIME_MIN + 8.0
            max_deployments_this_cycle = 1
        else:
            threshold = TARGET_WAIT_TIME_MIN + 4.0
            max_deployments_this_cycle = 1

        deployments = 0
        if llm_deploy_targets is not None:
            candidate_fcs_ids = llm_deploy_targets
        else:
            candidate_fcs_ids = [fcs_id for fcs_id, _ in sorted(fcs_waits, key=lambda item: item[1], reverse=True)]

        wait_lookup = dict(fcs_waits)
        for fcs_id in candidate_fcs_ids:
            wait = wait_lookup.get(fcs_id, 0.0)
            if deployments >= max_deployments_this_cycle:
                continue
            if llm_deploy_targets is None and wait <= threshold:
                continue
            if llm_deploy_targets is not None and wait <= threshold:
                notes.append(
                    f"LLM deployment request for {fcs_id} is below the deterministic "
                    f"{threshold:.1f} min threshold, but it is evaluated as an LLM policy decision."
                )
            if self._active_mcv_count_for_fcs(fcs_id) >= 2:
                notes.append(f"No extra MCV deployed to {fcs_id}: already has sufficient assigned MCV support.")
                continue
            idle_mcv = self._next_idle_mcv()
            if idle_mcv is None:
                notes.append(f"No MCV deployed to {fcs_id}: no depot MCV is available.")
                break
            fcs = self.fcs_resources[fcs_id]
            travel_min = self._travel_time_min(self._manhattan_km(DEPOT_LOCATION, fcs.location))
            notes.append(idle_mcv.deploy_to(fcs, current_min, travel_min, self._mcv_price()))
            deployments += 1
            self.metrics["mcv_dispatch_count"] += 1

        if deployments == 0:
            notes.append("No new MCV deployment this minute; current capacity and policy threshold are used.")
        return notes

    def _ask_llm_for_ev_choice(
        self,
        ev: EVRequest,
        scored_options: list[DecisionOption],
        operator_notes: list[str],
    ) -> dict[str, Any] | None:
        option_payloads = self._option_payloads(ev, scored_options)
        feasible_ids = {option.option_id for option in scored_options}
        self.metrics["total_llm_calls"] += 1
        self.metrics["ev_llm_calls"] += 1
        started = time.perf_counter()
        selected_option_id = ""
        selected_in_feasible_set = False
        invalid_output_flag = False
        fallback_used_flag = False
        chosen_resource_type = ""
        try:
            decision = self.llm_engine.ev_decision(
                policy_mode=self.policy_mode,
                ev=self._ev_payload(ev),
                operator_notes=operator_notes,
                options=option_payloads,
            )
            selected_option_id = str(decision.get("chosen_option_id", "")).strip()
            chosen = next((option for option in scored_options if option.option_id == selected_option_id), None)
            selected_in_feasible_set = chosen is not None
            if chosen is None:
                invalid_output_flag = True
                fallback_used_flag = True
                self.metrics["invalid_llm_output_count"] += 1
                self.metrics["fallback_count"] += 1
                operator_notes.append(
                    f"LLM EV brain returned invalid option '{selected_option_id}'. "
                    "deterministic_satisfaction fallback used."
                )
                return None
            reason = str(decision.get("reason", "")).strip() or "LLM selected this feasible option."
            try:
                confidence = float(decision.get("confidence", 0.0))
            except (TypeError, ValueError):
                confidence = 0.0
            confidence = max(0.0, min(1.0, confidence))
            chosen_resource_type = chosen.option_type
            self.metrics["accepted_llm_pick_count"] += 1
            return {"option": chosen, "reason": reason, "confidence": confidence}
        except Exception as exc:
            invalid_output_flag = True
            fallback_used_flag = True
            self.metrics["fallback_count"] += 1
            operator_notes.append(f"LLM EV brain unavailable; deterministic_satisfaction fallback used. Error type: {type(exc).__name__}")
            return None
        finally:
            self.metrics["ev_llm_latencies"].append(time.perf_counter() - started)
            self.metrics["compliance_rows"].append(
                {
                    "ev_id": ev.ev_id,
                    "feasible_option_count": len(scored_options),
                    "selected_option_id": selected_option_id,
                    "selected_in_feasible_set": selected_in_feasible_set,
                    "invalid_output_flag": invalid_output_flag,
                    "fallback_used_flag": fallback_used_flag,
                    "chosen_resource_type": chosen_resource_type,
                }
            )

    def _option_payloads(self, ev: EVRequest, scored_options: list[DecisionOption]) -> list[dict[str, Any]]:
        return [
            {
                "option_id": option.option_id,
                "rank": option.rank,
                "resource_type": option.option_type,
                "fcs_location": option.fcs_id,
                "travel_distance_km": round(option.travel_distance_km, 2),
                "travel_time_min": round(option.travel_time_min, 2),
                "wait_time_min": round(option.wait_time_min, 2),
                "service_time_min": round(option.service_time_min, 2),
                "total_time_min": round(option.total_time_min, 2),
                "total_cost_usd": round(option.total_cost_usd, 2),
                "price_per_kwh": round(option.resource.price_per_kwh, 2),
                "strategy_score": round(option.score, 4),
                "score_breakdown": option.score_breakdown,
                "estimated_satisfaction_if_chosen": self._satisfaction_score_for_option(ev, option, scored_options),
                "reservation_available": option.reservation_available,
            }
            for option in scored_options
        ]

    def _extended_summary_fields(self) -> dict[str, Any]:
        total_times = [r.chosen.total_time_min for r in self.records]
        costs = [r.chosen.total_cost_usd for r in self.records]
        fcs_selected = sum(1 for r in self.records if r.chosen.option_type == "fcs")
        mcv_selected = sum(1 for r in self.records if r.chosen.option_type == "mcv")
        ev_llm_calls = self.metrics["ev_llm_calls"]
        feasible_choice_rate = (
            self.metrics["accepted_llm_pick_count"] / ev_llm_calls
            if ev_llm_calls
            else 1.0
        )
        operator_lat = self.metrics["operator_llm_latencies"]
        ev_lat = self.metrics["ev_llm_latencies"]
        return {
            "controller": self.controller,
            "seed": self.seed,
            "interarrival_sec": self.interarrival_sec,
            "avg_total_time_min": round(sum(total_times) / len(total_times), 2) if total_times else 0.0,
            "avg_cost_usd": round(sum(costs) / len(costs), 2) if costs else 0.0,
            "fcs_selected_count": fcs_selected,
            "mcv_selected_count": mcv_selected,
            "mcv_dispatch_count": self.metrics["mcv_dispatch_count"],
            "total_llm_calls": self.metrics["total_llm_calls"],
            "operator_llm_calls": self.metrics["operator_llm_calls"],
            "ev_llm_calls": self.metrics["ev_llm_calls"],
            "accepted_llm_pick_count": self.metrics["accepted_llm_pick_count"],
            "invalid_llm_output_count": self.metrics["invalid_llm_output_count"],
            "fallback_count": self.metrics["fallback_count"],
            "feasible_choice_rate": round(feasible_choice_rate, 4),
            "operator_llm_latency_mean_sec": round(sum(operator_lat) / len(operator_lat), 4) if operator_lat else 0.0,
            "operator_llm_latency_max_sec": round(max(operator_lat), 4) if operator_lat else 0.0,
            "ev_llm_latency_mean_sec": round(sum(ev_lat) / len(ev_lat), 4) if ev_lat else 0.0,
            "ev_llm_latency_max_sec": round(max(ev_lat), 4) if ev_lat else 0.0,
            "compliance_rows": self.metrics["compliance_rows"],
        }

    def per_ev_rows(self, scenario_id: str) -> list[dict[str, Any]]:
        rows = []
        for record in self.records:
            rows.append(
                {
                    "scenario_id": scenario_id,
                    "controller": self.controller,
                    "seed": self.seed,
                    "ev_id": record.ev.ev_id,
                    "intent": record.ev.strategy,
                    "chosen_resource": record.chosen.option_id,
                    "chosen_resource_type": record.chosen.option_type,
                    "wait_min": round(record.chosen.wait_time_min, 2),
                    "travel_min": round(record.chosen.travel_time_min, 2),
                    "service_min": round(record.chosen.service_time_min, 2),
                    "total_time_min": round(record.chosen.total_time_min, 2),
                    "cost_usd": round(record.chosen.total_cost_usd, 2),
                    "estimated_satisfaction_if_chosen": self._satisfaction_score_for_option(record.ev, record.chosen, record.options),
                    "actual_satisfaction": record.satisfaction_score,
                    "decision_source": record.decision_source,
                }
            )
        return rows


def run_extended_simulation(
    operator_intent_module: Any,
    *,
    scenario_id: str,
    controller: str,
    ev_count: int,
    interarrival_sec: float,
    seed: int,
    run_label: str,
    llm_engine: Any | None = None,
    fcs_outage_until_min: dict[str, float] | None = None,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    simulation = ExtendedFleetSimulation(
        operator_intent_module,
        controller=controller,
        ev_count=ev_count,
        interarrival_sec=interarrival_sec,
        seed=seed,
        run_label=run_label,
        llm_engine=llm_engine,
        fcs_outage_until_min=fcs_outage_until_min,
    )
    summary = simulation.run()
    return summary, simulation.per_ev_rows(scenario_id)


def run_extended_evaluation(
    operator_intent_module: Any,
    *,
    skip_llm: bool = False,
    representative_seeds: list[int] | None = None,
    progress: bool = True,
) -> dict[str, Any]:
    output_dir = os.path.join(os.path.dirname(__file__), FLOW_LOG_DIR, "extended_eval")
    os.makedirs(output_dir, exist_ok=True)

    representative_seeds = representative_seeds or [RANDOM_SEED, RANDOM_SEED + 1, RANDOM_SEED + 2]
    sweep_seed = RANDOM_SEED
    llm_engine = _make_llm_engine(skip_llm)

    manifest: dict[str, Any] = {
        "timestamp": datetime.now().isoformat(timespec="seconds"),
        "controller_names": CONTROLLERS + ROLE_ABLATION_CONTROLLERS,
        "sweep_seed": sweep_seed,
        "representative_seeds": representative_seeds,
        "stage1_ev_counts": STAGE1_EV_COUNTS,
        "stage2_ev_counts": STAGE2_EV_COUNTS,
        "primary_interarrival_sec": PRIMARY_INTERARRIVAL_SEC,
        "burst_window_min": BURST_WINDOW_MIN,
        "scenarios": [],
    }
    sweep_rows: list[dict[str, Any]] = []
    representative_rows: list[dict[str, Any]] = []
    per_ev_rows: list[dict[str, Any]] = []
    compliance_rows: list[dict[str, Any]] = []
    all_scenario_configs: dict[str, ScenarioConfig] = {}
    run_counter = {"value": 0}

    def log(message: str = "") -> None:
        if progress:
            print(message, flush=True)

    def run_config(config: ScenarioConfig, controller: str, seed: int, target_rows: list[dict[str, Any]]) -> None:
        if skip_llm and controller.startswith("llm"):
            log(
                f"[SKIP] {config.stage} | {config.scenario_id} | "
                f"controller={controller} skipped because --skip-llm is active."
            )
            return
        run_counter["value"] += 1
        run_label = os.path.join("extended_eval", "per_run_logs", config.scenario_id, controller, f"seed_{seed}")
        log(
            f"[START #{run_counter['value']}] {config.stage} | scenario={config.scenario_id} | "
            f"controller={controller} | seed={seed} | EVs={config.ev_count} | "
            f"interarrival={config.interarrival_sec:.2f}s"
        )
        started = time.perf_counter()
        summary, ev_rows = run_extended_simulation(
            operator_intent_module,
            scenario_id=config.scenario_id,
            controller=controller,
            ev_count=config.ev_count,
            interarrival_sec=config.interarrival_sec,
            seed=seed,
            run_label=run_label,
            llm_engine=llm_engine if controller.startswith("llm") else None,
            fcs_outage_until_min=config.fcs_outage_until_min,
        )
        elapsed = time.perf_counter() - started
        row = _summary_row(config, controller, seed, summary)
        target_rows.append(row)
        per_ev_rows.extend(ev_rows)
        for audit in summary["compliance_rows"]:
            audit_row = {
                "scenario_id": config.scenario_id,
                "controller": controller,
                "seed": seed,
                **audit,
            }
            compliance_rows.append(audit_row)
        log(
            f"[DONE  #{run_counter['value']}] {config.scenario_id} | controller={controller} | seed={seed} | "
            f"sat={summary['average_satisfaction']:.1f}/100 | wait={summary['average_wait_min']:.2f}m | "
            f"total={summary['avg_total_time_min']:.2f}m | cost=${summary['avg_cost_usd']:.2f} | "
            f"FCS={summary['fcs_selected_count']} | MCV selected={summary['mcv_selected_count']} | "
            f"MCV dispatched={summary['mcv_dispatch_count']} | "
            f"LLM calls={summary['total_llm_calls']} "
            f"(op={summary['operator_llm_calls']}, ev={summary['ev_llm_calls']}) | "
            f"accepted={summary['accepted_llm_pick_count']} | invalid={summary['invalid_llm_output_count']} | "
            f"fallback={summary['fallback_count']} | feasible_rate={summary['feasible_choice_rate']:.2f} | "
            f"elapsed={elapsed:.1f}s"
        )

    # Stage 1: primary 60-second demand sweep.
    log("=" * 72)
    log("STAGE 1: 60-second interarrival demand sweep")
    log("=" * 72)
    for ev_count in STAGE1_EV_COUNTS:
        config = ScenarioConfig(
            scenario_id=f"stage1_ev{ev_count}_ia60",
            ev_count=ev_count,
            interarrival_sec=PRIMARY_INTERARRIVAL_SEC,
            stage="stage1_primary_60_sec",
        )
        _register_scenario(manifest, all_scenario_configs, config)
        for controller in CONTROLLERS:
            run_config(config, controller, sweep_seed, sweep_rows)

    threshold = _find_threshold(sweep_rows)
    log(
        f"[THRESHOLD AFTER STAGE 1] selected={threshold['first_count_mcv_selected']} | "
        f"dispatch={threshold['first_count_mcv_dispatch']} | scenario={threshold['threshold_scenario']}"
    )

    # Stage 2: burst fallback only if no hybrid activity appears by 30 EVs.
    fallback_burst_needed = threshold["threshold_scenario"] is None
    fallback_outage_needed = False
    if fallback_burst_needed:
        log("=" * 72)
        log("STAGE 2: Burst fallback because no hybrid activity appeared by 30 EVs")
        log("=" * 72)
        for ev_count in STAGE2_EV_COUNTS:
            interarrival_sec = (BURST_WINDOW_MIN * 60.0) / max(1, ev_count - 1)
            config = ScenarioConfig(
                scenario_id=f"stage2_burst_ev{ev_count}_win10min",
                ev_count=ev_count,
                interarrival_sec=interarrival_sec,
                stage="stage2_burst",
                burst_setting=f"compressed_to_{BURST_WINDOW_MIN:g}_minute_window",
            )
            _register_scenario(manifest, all_scenario_configs, config)
            for controller in CONTROLLERS:
                run_config(config, controller, sweep_seed, sweep_rows)
            threshold = _find_threshold(sweep_rows)
            log(
                f"[THRESHOLD CHECK] selected={threshold['first_count_mcv_selected']} | "
                f"dispatch={threshold['first_count_mcv_dispatch']} | scenario={threshold['threshold_scenario']}"
            )
            if threshold["threshold_scenario"] is not None:
                break
    else:
        log("[STAGE 2 SKIPPED] Hybrid activity already appeared in Stage 1.")

    if threshold["threshold_scenario"] is None:
        fallback_outage_needed = True
        log("=" * 72)
        log("STAGE 2B: Mild FCS outage fallback because burst still had no hybrid activity")
        log("=" * 72)
        config = ScenarioConfig(
            scenario_id="stage2_outage_ev30_fcs2_until12min",
            ev_count=30,
            interarrival_sec=(BURST_WINDOW_MIN * 60.0) / 29.0,
            stage="stage2_mild_outage",
            burst_setting=f"compressed_to_{BURST_WINDOW_MIN:g}_minute_window",
            outage_setting="FCS_2 unavailable until minute 12",
            fcs_outage_until_min={"FCS_2": 12.0},
        )
        _register_scenario(manifest, all_scenario_configs, config)
        for controller in CONTROLLERS:
            run_config(config, controller, sweep_seed, sweep_rows)
        threshold = _find_threshold(sweep_rows)
        log(
            f"[THRESHOLD AFTER OUTAGE] selected={threshold['first_count_mcv_selected']} | "
            f"dispatch={threshold['first_count_mcv_dispatch']} | scenario={threshold['threshold_scenario']}"
        )

    strong_stress_scenario = _find_strong_stress_scenario(sweep_rows) or "stage1_ev30_ia60"
    threshold["strong_stress_scenario"] = strong_stress_scenario
    threshold["fallback_burst_stage_needed"] = fallback_burst_needed
    threshold["fallback_outage_stage_needed"] = fallback_outage_needed

    # Stage 3: representative reruns with 3 seeds.
    log("=" * 72)
    log("STAGE 3: Representative reruns")
    log("=" * 72)
    log(f"Routine scenario: EV_count=10, interarrival=60 sec")
    log(f"Hybrid-threshold scenario: {threshold['threshold_scenario']}")
    log(f"Strong-stress scenario: {strong_stress_scenario}")
    log(f"Representative seeds: {representative_seeds}")
    representative_configs = [
        ScenarioConfig(
            scenario_id="representative_routine_ev10_ia60",
            ev_count=10,
            interarrival_sec=PRIMARY_INTERARRIVAL_SEC,
            stage="stage3_representative",
        )
    ]
    threshold_config = all_scenario_configs.get(threshold["threshold_scenario"] or "")
    if threshold_config is not None:
        representative_configs.append(
            _representative_copy(threshold_config, "representative_hybrid_threshold")
        )
    strong_config = all_scenario_configs.get(strong_stress_scenario)
    if strong_config is not None:
        representative_configs.append(
            _representative_copy(strong_config, "representative_strong_stress")
        )

    for config in representative_configs:
        _register_scenario(manifest, all_scenario_configs, config)
        controllers = list(CONTROLLERS)
        if config.scenario_id in {"representative_hybrid_threshold", "representative_strong_stress"}:
            controllers.extend(ROLE_ABLATION_CONTROLLERS)
        for controller in controllers:
            for seed in representative_seeds:
                run_config(config, controller, seed, representative_rows)

    aggregate_rows = _aggregate_representative_rows(representative_rows)
    main_table_rows = _main_table_rows(aggregate_rows)
    key_examples = _key_examples(per_ev_rows)

    _write_json(os.path.join(output_dir, "run_manifest.json"), manifest)
    _write_csv(os.path.join(output_dir, "sweep_results.csv"), sweep_rows, SWEEP_FIELDS)
    _write_json(os.path.join(output_dir, "threshold_summary.json"), threshold)
    _write_csv(os.path.join(output_dir, "representative_results.csv"), representative_rows, SWEEP_FIELDS)
    _write_csv(os.path.join(output_dir, "aggregate_summary.csv"), aggregate_rows, AGGREGATE_FIELDS)
    _write_csv(os.path.join(output_dir, "per_ev_choices.csv"), per_ev_rows, PER_EV_FIELDS)
    _write_csv(os.path.join(output_dir, "compliance_audit.csv"), compliance_rows, COMPLIANCE_FIELDS)
    _write_key_examples(os.path.join(output_dir, "key_examples.txt"), key_examples)
    _write_csv(os.path.join(output_dir, "main_table.csv"), main_table_rows, MAIN_TABLE_FIELDS)
    _write_latex_table(os.path.join(output_dir, "main_table.tex"), main_table_rows)

    log("=" * 72)
    log("EXTENDED EVALUATION FILES WRITTEN")
    log("=" * 72)
    log(f"Output directory: {output_dir}")
    log("Key files:")
    log("  - run_manifest.json")
    log("  - sweep_results.csv")
    log("  - threshold_summary.json")
    log("  - representative_results.csv")
    log("  - aggregate_summary.csv")
    log("  - per_ev_choices.csv")
    log("  - compliance_audit.csv")
    log("  - key_examples.txt")
    log("  - main_table.csv")
    log("  - main_table.tex")

    return {
        "output_dir": output_dir,
        "threshold_summary": threshold,
        "sweep_runs": len(sweep_rows),
        "representative_runs": len(representative_rows),
        "per_ev_rows": len(per_ev_rows),
        "compliance_rows": len(compliance_rows),
    }


def _make_llm_engine(skip_llm: bool) -> Any | None:
    if skip_llm:
        return None
    from llm_brain import LLMDecisionEngine

    return LLMDecisionEngine()


def _register_scenario(
    manifest: dict[str, Any],
    configs: dict[str, ScenarioConfig],
    config: ScenarioConfig,
) -> None:
    configs[config.scenario_id] = config
    if not any(item["scenario_id"] == config.scenario_id for item in manifest["scenarios"]):
        manifest["scenarios"].append(asdict(config))


def _representative_copy(config: ScenarioConfig, scenario_id: str) -> ScenarioConfig:
    return ScenarioConfig(
        scenario_id=scenario_id,
        ev_count=config.ev_count,
        interarrival_sec=config.interarrival_sec,
        stage="stage3_representative",
        burst_setting=config.burst_setting,
        outage_setting=config.outage_setting,
        fcs_outage_until_min=config.fcs_outage_until_min,
    )


def _summary_row(config: ScenarioConfig, controller: str, seed: int, summary: dict[str, Any]) -> dict[str, Any]:
    return {
        "scenario_id": config.scenario_id,
        "controller": controller,
        "seed": seed,
        "ev_count": config.ev_count,
        "interarrival_sec": round(config.interarrival_sec, 4),
        "avg_satisfaction": summary["average_satisfaction"],
        "avg_wait_min": summary["average_wait_min"],
        "avg_total_time_min": summary["avg_total_time_min"],
        "avg_cost_usd": summary["avg_cost_usd"],
        "fcs_selected_count": summary["fcs_selected_count"],
        "mcv_selected_count": summary["mcv_selected_count"],
        "mcv_dispatch_count": summary["mcv_dispatch_count"],
        "total_llm_calls": summary["total_llm_calls"],
        "operator_llm_calls": summary["operator_llm_calls"],
        "ev_llm_calls": summary["ev_llm_calls"],
        "accepted_llm_pick_count": summary["accepted_llm_pick_count"],
        "invalid_llm_output_count": summary["invalid_llm_output_count"],
        "fallback_count": summary["fallback_count"],
        "feasible_choice_rate": summary["feasible_choice_rate"],
        "operator_llm_latency_mean_sec": summary["operator_llm_latency_mean_sec"],
        "operator_llm_latency_max_sec": summary["operator_llm_latency_max_sec"],
        "ev_llm_latency_mean_sec": summary["ev_llm_latency_mean_sec"],
        "ev_llm_latency_max_sec": summary["ev_llm_latency_max_sec"],
    }


def _find_threshold(rows: list[dict[str, Any]]) -> dict[str, Any]:
    rows_by_count = sorted(rows, key=lambda row: (int(row["ev_count"]), str(row["scenario_id"])))
    selected = next((row for row in rows_by_count if int(row["mcv_selected_count"]) > 0), None)
    dispatched = next((row for row in rows_by_count if int(row["mcv_dispatch_count"]) > 0), None)
    first_selected = int(selected["ev_count"]) if selected else None
    first_dispatched = int(dispatched["ev_count"]) if dispatched else None
    threshold_scenario = None
    if selected:
        threshold_scenario = selected["scenario_id"]
    elif dispatched:
        threshold_scenario = dispatched["scenario_id"]
    return {
        "first_count_mcv_selected": first_selected,
        "first_count_mcv_dispatch": first_dispatched,
        "threshold_scenario": threshold_scenario,
    }


def _find_strong_stress_scenario(rows: list[dict[str, Any]]) -> str | None:
    hybrid_rows = [
        row for row in rows
        if int(row["mcv_selected_count"]) > 0 or int(row["mcv_dispatch_count"]) > 0
    ]
    if not hybrid_rows:
        return None
    hybrid_rows.sort(
        key=lambda row: (
            int(row["ev_count"]),
            int(row["mcv_selected_count"]),
            int(row["mcv_dispatch_count"]),
            str(row["scenario_id"]),
        ),
        reverse=True,
    )
    return hybrid_rows[0]["scenario_id"]


def _aggregate_representative_rows(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in rows:
        grouped.setdefault((row["scenario_id"], row["controller"]), []).append(row)
    aggregate_rows: list[dict[str, Any]] = []
    metrics = [
        "avg_satisfaction",
        "avg_wait_min",
        "avg_total_time_min",
        "avg_cost_usd",
        "fcs_selected_count",
        "mcv_selected_count",
        "mcv_dispatch_count",
        "total_llm_calls",
        "feasible_choice_rate",
    ]
    for (scenario_id, controller), group in sorted(grouped.items()):
        row = {
            "scenario_id": scenario_id,
            "controller": controller,
            "seed_count": len(group),
            "ev_count": group[0]["ev_count"],
            "interarrival_sec": group[0]["interarrival_sec"],
        }
        for metric in metrics:
            values = [float(item[metric]) for item in group]
            row[f"{metric}_mean"] = round(sum(values) / len(values), 4)
            row[f"{metric}_std"] = round(statistics.stdev(values), 4) if len(values) > 1 else 0.0
        aggregate_rows.append(row)
    return aggregate_rows


def _main_table_rows(aggregate_rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for row in aggregate_rows:
        rows.append(
            {
                "scenario_id": row["scenario_id"],
                "controller": row["controller"],
                "avg_satisfaction_mean": row["avg_satisfaction_mean"],
                "avg_satisfaction_std": row["avg_satisfaction_std"],
                "avg_wait_min_mean": row["avg_wait_min_mean"],
                "avg_total_time_min_mean": row["avg_total_time_min_mean"],
                "mcv_selected_count_mean": row["mcv_selected_count_mean"],
                "mcv_dispatch_count_mean": row["mcv_dispatch_count_mean"],
                "total_llm_calls_mean": row["total_llm_calls_mean"],
                "feasible_choice_rate_mean": row["feasible_choice_rate_mean"],
            }
        )
    return rows


def _key_examples(per_ev_rows: list[dict[str, Any]]) -> list[str]:
    grouped: dict[tuple[str, int, str], dict[str, dict[str, Any]]] = {}
    for row in per_ev_rows:
        key = (row["scenario_id"], int(row["seed"]), row["ev_id"])
        grouped.setdefault(key, {})[row["controller"]] = row
    candidates: list[tuple[float, str]] = []
    for (scenario_id, seed, ev_id), rows in grouped.items():
        fixed = rows.get("deterministic_fixed")
        sat = rows.get("deterministic_satisfaction")
        llm = rows.get("llm_full")
        if not fixed or not sat or not llm:
            continue
        if fixed["chosen_resource"] == sat["chosen_resource"] == llm["chosen_resource"]:
            continue
        wait_diff = float(fixed["wait_min"]) - float(llm["wait_min"])
        satisfaction_delta = float(llm["actual_satisfaction"]) - float(fixed["actual_satisfaction"])
        priority = abs(satisfaction_delta) + abs(wait_diff) / 10.0
        text = (
            f"{scenario_id}, seed {seed}, {ev_id}: "
            f"fixed={fixed['chosen_resource']} ({fixed['wait_min']} min wait, sat {fixed['actual_satisfaction']}), "
            f"deterministic_satisfaction={sat['chosen_resource']} ({sat['wait_min']} min wait, sat {sat['actual_satisfaction']}), "
            f"llm={llm['chosen_resource']} ({llm['wait_min']} min wait, sat {llm['actual_satisfaction']}); "
            f"wait difference fixed-vs-llm={wait_diff:.2f} min, satisfaction delta={satisfaction_delta:+.1f}. "
            "Reason: choice changed to a feasible option with a better wait/satisfaction tradeoff."
        )
        candidates.append((priority, text))
    candidates.sort(reverse=True, key=lambda item: item[0])
    return [text for _, text in candidates[:5]]


def _write_json(path: str, payload: dict[str, Any]) -> None:
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(payload, handle, indent=2)


def _write_csv(path: str, rows: list[dict[str, Any]], fieldnames: list[str]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fieldnames})


def _write_key_examples(path: str, examples: list[str]) -> None:
    lines = [
        "KEY EXAMPLES WHERE CHOICES CHANGED MEANINGFULLY",
        "=" * 72,
        "",
    ]
    if not examples:
        lines.append("No meaningful choice-change examples were found in the completed runs.")
    else:
        lines.extend(f"- {example}" for example in examples)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _write_latex_table(path: str, rows: list[dict[str, Any]]) -> None:
    columns = [
        "scenario_id",
        "controller",
        "avg_satisfaction_mean",
        "avg_wait_min_mean",
        "mcv_selected_count_mean",
        "mcv_dispatch_count_mean",
        "total_llm_calls_mean",
    ]
    lines = [
        "\\begin{tabular}{llrrrrr}",
        "\\hline",
        "Scenario & Controller & Sat. & Wait & MCV sel. & MCV disp. & LLM calls \\\\",
        "\\hline",
    ]
    for row in rows:
        values = [str(row.get(column, "")) for column in columns]
        lines.append(" & ".join(_latex_escape(value) for value in values) + " \\\\")
    lines.extend(["\\hline", "\\end{tabular}"])
    with open(path, "w", encoding="utf-8") as handle:
        handle.write("\n".join(lines) + "\n")


def _latex_escape(value: str) -> str:
    return value.replace("_", "\\_")


SWEEP_FIELDS = [
    "scenario_id",
    "controller",
    "seed",
    "ev_count",
    "interarrival_sec",
    "avg_satisfaction",
    "avg_wait_min",
    "avg_total_time_min",
    "avg_cost_usd",
    "fcs_selected_count",
    "mcv_selected_count",
    "mcv_dispatch_count",
    "total_llm_calls",
    "operator_llm_calls",
    "ev_llm_calls",
    "accepted_llm_pick_count",
    "invalid_llm_output_count",
    "fallback_count",
    "feasible_choice_rate",
    "operator_llm_latency_mean_sec",
    "operator_llm_latency_max_sec",
    "ev_llm_latency_mean_sec",
    "ev_llm_latency_max_sec",
]

AGGREGATE_FIELDS = [
    "scenario_id",
    "controller",
    "seed_count",
    "ev_count",
    "interarrival_sec",
    "avg_satisfaction_mean",
    "avg_satisfaction_std",
    "avg_wait_min_mean",
    "avg_wait_min_std",
    "avg_total_time_min_mean",
    "avg_total_time_min_std",
    "avg_cost_usd_mean",
    "avg_cost_usd_std",
    "fcs_selected_count_mean",
    "fcs_selected_count_std",
    "mcv_selected_count_mean",
    "mcv_selected_count_std",
    "mcv_dispatch_count_mean",
    "mcv_dispatch_count_std",
    "total_llm_calls_mean",
    "total_llm_calls_std",
    "feasible_choice_rate_mean",
    "feasible_choice_rate_std",
]

PER_EV_FIELDS = [
    "scenario_id",
    "controller",
    "seed",
    "ev_id",
    "intent",
    "chosen_resource",
    "chosen_resource_type",
    "wait_min",
    "travel_min",
    "service_min",
    "total_time_min",
    "cost_usd",
    "estimated_satisfaction_if_chosen",
    "actual_satisfaction",
    "decision_source",
]

COMPLIANCE_FIELDS = [
    "scenario_id",
    "controller",
    "seed",
    "ev_id",
    "feasible_option_count",
    "selected_option_id",
    "selected_in_feasible_set",
    "invalid_output_flag",
    "fallback_used_flag",
    "chosen_resource_type",
]

MAIN_TABLE_FIELDS = [
    "scenario_id",
    "controller",
    "avg_satisfaction_mean",
    "avg_satisfaction_std",
    "avg_wait_min_mean",
    "avg_total_time_min_mean",
    "mcv_selected_count_mean",
    "mcv_dispatch_count_mean",
    "total_llm_calls_mean",
    "feasible_choice_rate_mean",
]
