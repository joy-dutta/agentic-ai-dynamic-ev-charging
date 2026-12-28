"""
multi_fleet_simulation.py
=========================
Multi-resource EV charging simulation.

Scenario:
  - 20 x 20 km Manhattan-style service area
  - 3 Fixed Charging Stations (FCS), each with 4 DC fast-charging ports
  - 6 Mobile Charging Vehicles (MCV), each with 2 DC fast-charging ports
  - 10 EV arrivals, one per minute for 10 minutes
  - one central Operator policy used for the full run

The physical system model is intentionally deterministic and auditable. By
default, EV decisions use transparent policy/strategy scoring. If an LLM engine
is supplied, the same physical options are passed to Operator and EV LLM
decision brains, while the simulator still enforces feasibility constraints.
"""

from __future__ import annotations

import csv
import heapq
import math
import os
import random
from dataclasses import dataclass, field
from typing import Any, Iterable


# ---------------------------------------------------------------------------
# Physical and operational assumptions
# ---------------------------------------------------------------------------

RANDOM_SEED = 20260427
AREA_SIZE_KM = 20.0
CITY_SPEED_KMPH = 30.0
SIMULATION_MINUTES = 10

IDEAL_WAIT_TIME_MIN = 5.0
TARGET_WAIT_TIME_MIN = 10.0
SEVERE_WAIT_TIME_MIN = 18.0
CRITICAL_WAIT_TIME_MIN = 30.0
RETURN_WITHOUT_CHARGE_WAIT_MIN = 60.0

FCS_PORTS = 4
FCS_POWER_PER_PORT_KW = 180.0

MCV_COUNT = 6
MCV_PORTS = 2
MCV_POWER_PER_PORT_KW = 125.0
MCV_BATTERY_CAPACITY_KWH = 300.0
MCV_MIN_RESERVE_KWH = 20.0
MCV_DEPOT_RECHARGE_KW = 180.0

DEPOT_LOCATION = (10.0, 10.0)

FCS_BASE_PRICE_USD_PER_KWH = 0.42
MCV_BASE_PRICE_USD_PER_KWH = 0.50

FLOW_LOG_DIR = "flow_logs"
MASTER_LOG_FILE = "flow_log.txt"


ASSUMPTION_NOTES = [
    "FCS charging hardware is modeled as 4 x 180 kW DC fast-charge ports.",
    "MCVs are modeled after modern battery-backed mobile chargers: 300 kWh onboard energy, 2 x 125 kW ports.",
    "Charging service time uses EV average 10-80% DC charging power when available, capped by the resource port power.",
    "Road distance uses Manhattan distance in a 20 x 20 km grid; travel speed is 30 km/h.",
    "MCV minimum reserve is 20 kWh; an MCV rejects a reservation if accepting it would violate that reserve.",
]


@dataclass(frozen=True)
class EVModel:
    brand: str
    model: str
    usable_battery_kwh: float
    max_dc_kw: float
    avg_fast_dc_kw: float
    source_note: str


@dataclass(frozen=True)
class EVPreferenceProfile:
    price_sensitivity: float
    waiting_tolerance: float
    detour_tolerance: float
    mcv_acceptance: float
    reliability_sensitivity: float
    risk_aversion: float


@dataclass
class EVRequest:
    ev_id: str
    intent_id: str
    arrival_min: float
    location: tuple[float, float]
    model: EVModel
    strategy: str
    preferences: EVPreferenceProfile
    current_soc: float
    target_soc: float
    situation_description: str

    @property
    def energy_needed_kwh(self) -> float:
        raw_need = (self.target_soc - self.current_soc) * self.model.usable_battery_kwh
        return round(max(8.0, raw_need), 1)


@dataclass
class ChargingSession:
    ev_id: str
    resource_id: str
    start_min: float
    end_min: float
    energy_kwh: float


@dataclass
class ChargingResource:
    resource_id: str
    resource_type: str
    location: tuple[float, float]
    port_count: int
    power_per_port_kw: float
    price_per_kwh: float
    available_from_min: float = 0.0
    onboard_energy_kwh: float | None = None
    min_reserve_kwh: float = 0.0
    assigned_fcs_id: str | None = None
    port_available_heap: list[float] = field(default_factory=list)
    sessions: list[ChargingSession] = field(default_factory=list)
    status: str = "active"

    def __post_init__(self) -> None:
        if not self.port_available_heap:
            self.port_available_heap = [self.available_from_min] * self.port_count
        heapq.heapify(self.port_available_heap)

    def seed_existing_load(self, active_remaining_min: Iterable[float], queued_service_min: Iterable[float]) -> None:
        self.port_available_heap = [float(x) for x in active_remaining_min]
        while len(self.port_available_heap) < self.port_count:
            self.port_available_heap.append(0.0)
        heapq.heapify(self.port_available_heap)
        for duration in queued_service_min:
            self._reserve_without_record(0.0, float(duration))

    def _reserve_without_record(self, arrival_at_resource_min: float, service_min: float) -> tuple[float, float]:
        earliest_port_free = heapq.heappop(self.port_available_heap)
        start_min = max(arrival_at_resource_min, earliest_port_free, self.available_from_min)
        end_min = start_min + service_min
        heapq.heappush(self.port_available_heap, end_min)
        return start_min, end_min

    def estimate_slot(self, arrival_at_resource_min: float, service_min: float) -> tuple[float, float, float]:
        earliest_port_free = min(self.port_available_heap) if self.port_available_heap else self.available_from_min
        start_min = max(arrival_at_resource_min, earliest_port_free, self.available_from_min)
        wait_min = max(0.0, start_min - arrival_at_resource_min)
        end_min = start_min + service_min
        return wait_min, start_min, end_min

    def can_accept_energy(self, energy_kwh: float) -> bool:
        if self.onboard_energy_kwh is None:
            return True
        return (self.onboard_energy_kwh - energy_kwh) >= self.min_reserve_kwh

    def reserve(self, ev_id: str, arrival_at_resource_min: float, service_min: float, energy_kwh: float) -> ChargingSession:
        start_min, end_min = self._reserve_without_record(arrival_at_resource_min, service_min)
        if self.onboard_energy_kwh is not None:
            self.onboard_energy_kwh = round(self.onboard_energy_kwh - energy_kwh, 2)
            if self.onboard_energy_kwh <= self.min_reserve_kwh:
                self.status = "reserve_limited"
        session = ChargingSession(
            ev_id=ev_id,
            resource_id=self.resource_id,
            start_min=start_min,
            end_min=end_min,
            energy_kwh=energy_kwh,
        )
        self.sessions.append(session)
        return session

    def projected_queue_depth(self, now_min: float) -> int:
        busy_or_reserved = sum(1 for t in self.port_available_heap if t > now_min)
        return max(0, busy_or_reserved - self.port_count)

    def next_port_free_min(self) -> float:
        return min(self.port_available_heap) if self.port_available_heap else self.available_from_min


@dataclass
class MobileCharger:
    mcv_id: str
    resource: ChargingResource
    depot_location: tuple[float, float]
    status: str = "depot"
    assigned_fcs_id: str | None = None

    def is_idle_at_depot(self) -> bool:
        return self.status == "depot" and self.resource.onboard_energy_kwh is not None and (
            self.resource.onboard_energy_kwh > self.resource.min_reserve_kwh
        )

    def deploy_to(self, fcs: ChargingResource, current_min: float, travel_min: float, price_per_kwh: float) -> str:
        self.status = "enroute"
        self.assigned_fcs_id = fcs.resource_id
        self.resource.assigned_fcs_id = fcs.resource_id
        self.resource.location = fcs.location
        self.resource.available_from_min = current_min + travel_min
        self.resource.price_per_kwh = price_per_kwh
        self.resource.status = "enroute"
        self.resource.port_available_heap = [self.resource.available_from_min] * self.resource.port_count
        heapq.heapify(self.resource.port_available_heap)
        return (
            f"Deploy {self.mcv_id} to {fcs.resource_id}: depot-to-FCS travel={travel_min:.1f} min, "
            f"first service possible at t={self.resource.available_from_min:.1f}."
        )

    def update_status(self, current_min: float) -> None:
        if self.status == "enroute" and current_min >= self.resource.available_from_min:
            self.status = "deployed"
            self.resource.status = "active"


@dataclass
class DecisionOption:
    option_id: str
    resource: ChargingResource
    option_type: str
    fcs_id: str
    travel_distance_km: float
    travel_time_min: float
    wait_time_min: float
    service_time_min: float
    start_min: float
    end_min: float
    total_time_min: float
    total_cost_usd: float
    effective_power_kw: float
    reservation_available: bool
    score: float = 0.0
    rank: int = 0
    score_breakdown: dict[str, float] = field(default_factory=dict)
    explanation: str = ""


@dataclass
class EVDecisionRecord:
    ev: EVRequest
    options: list[DecisionOption]
    chosen: DecisionOption
    session: ChargingSession
    operator_notes: list[str]
    satisfaction_score: float
    decision_regret: float
    log_path: str
    decision_source: str = "deterministic"
    llm_reason: str | None = None
    llm_confidence: float | None = None
    served: bool = True
    unserved_reason: str | None = None


class EVIntentFactory:
    """Create realistic EV requests and intent profiles for the 10-arrival experiment."""

    def __init__(self, seed: int = RANDOM_SEED) -> None:
        self.random = random.Random(seed)

    def create_requests(self) -> list[EVRequest]:
        models = self._vehicle_mix()
        strategies = [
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
        for i, (model, strategy) in enumerate(zip(models, strategies), start=1):
            arrival_min = float(i - 1)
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

    def _random_location(self) -> tuple[float, float]:
        return (round(self.random.uniform(1.0, AREA_SIZE_KM - 1.0), 2), round(self.random.uniform(1.0, AREA_SIZE_KM - 1.0), 2))

    @staticmethod
    def _vehicle_mix() -> list[EVModel]:
        return [
            EVModel("Tesla", "Model Y Long Range AWD", 75.0, 250.0, 124.0, "EV Database: Model Y LR max 250 kW, avg 124 kW."),
            EVModel("Tesla", "Model 3 Long Range AWD", 75.0, 250.0, 125.0, "Tesla/EV Database class assumption: 250 kW peak class."),
            EVModel("Tesla", "Model Y Long Range AWD", 75.0, 250.0, 124.0, "EV Database: Model Y LR max 250 kW, avg 124 kW."),
            EVModel("Tesla", "Model 3 Long Range AWD", 75.0, 250.0, 125.0, "Tesla/EV Database class assumption: 250 kW peak class."),
            EVModel("Tesla", "Model S Long Range", 95.0, 250.0, 150.0, "Tesla long-range sedan class assumption, capped by charger average behavior."),
            EVModel("BYD", "Seal 82.5 kWh RWD Design", 82.5, 150.0, 100.0, "EV Database: BYD Seal max 150 kW, avg 100 kW."),
            EVModel("BYD", "ATTO 3", 60.5, 89.0, 71.0, "EV Database: BYD ATTO 3 max 89 kW, avg 71 kW."),
            EVModel("BYD", "Seal 82.5 kWh RWD Design", 82.5, 150.0, 100.0, "EV Database: BYD Seal max 150 kW, avg 100 kW."),
            EVModel("Geely", "EX5", 60.2, 160.0, 95.0, "EV Database: Geely EX5 max 160 kW, avg 95 kW."),
            EVModel("Volkswagen", "ID.4 Pro", 77.0, 175.0, 120.0, "EV Database: VW ID.4 Pro max 175 kW, avg 120 kW."),
        ]

    @staticmethod
    def _preferences_for_strategy(strategy: str) -> EVPreferenceProfile:
        if strategy == "time_optimized":
            return EVPreferenceProfile(
                price_sensitivity=0.15,
                waiting_tolerance=0.05,
                detour_tolerance=0.25,
                mcv_acceptance=0.85,
                reliability_sensitivity=0.65,
                risk_aversion=0.50,
            )
        if strategy == "cost_optimized":
            return EVPreferenceProfile(
                price_sensitivity=0.95,
                waiting_tolerance=0.70,
                detour_tolerance=0.65,
                mcv_acceptance=0.55,
                reliability_sensitivity=0.45,
                risk_aversion=0.35,
            )
        return EVPreferenceProfile(
            price_sensitivity=0.35,
            waiting_tolerance=0.25,
            detour_tolerance=0.45,
            mcv_acceptance=0.70,
            reliability_sensitivity=0.55,
            risk_aversion=0.45,
        )

    @staticmethod
    def _situation(
        ev_id: str,
        model: EVModel,
        strategy: str,
        current_soc: float,
        target_soc: float,
        location: tuple[float, float],
    ) -> str:
        if strategy == "time_optimized":
            priority = "The driver is time-sensitive and wants to minimize travel, queue, and charging duration."
        elif strategy == "cost_optimized":
            priority = "The driver is price-sensitive and is willing to wait or detour if the monetary cost is lower."
        else:
            priority = "The driver is pragmatic and chooses the best immediate weighted tradeoff across time, price, distance, and MCV suitability."
        return (
            f"{ev_id} is a {model.brand} {model.model} at location ({location[0]:.2f}, {location[1]:.2f}) km. "
            f"SoC is {current_soc:.0%}, target SoC is {target_soc:.0%}. {priority}"
        )


class MultiFleetSimulation:
    def __init__(
        self,
        operator_intent_module: Any,
        *,
        run_label: str = "deterministic",
        llm_engine: Any | None = None,
    ) -> None:
        self.operator_intent = operator_intent_module
        self.policy_mode = self._policy_mode_value(operator_intent_module.POLICY_MODE)
        self.policy_knobs = operator_intent_module.POLICY_KNOBS
        self.run_label = run_label
        self.llm_engine = llm_engine
        self.project_dir = os.path.dirname(__file__)
        self.flow_log_dir = os.path.join(self.project_dir, FLOW_LOG_DIR, run_label)
        self.master_log_path = os.path.join(self.project_dir, FLOW_LOG_DIR, f"flow_log_{run_label}.txt")
        os.makedirs(self.flow_log_dir, exist_ok=True)

        self.fcs_resources = self._build_fcs_resources()
        self.mcv_fleet = self._build_mcv_fleet()
        self.ev_requests = EVIntentFactory().create_requests()
        self.records: list[EVDecisionRecord] = []
        self.master_lines: list[str] = []

    @staticmethod
    def _policy_mode_value(policy_mode: Any) -> str:
        return getattr(policy_mode, "value", str(policy_mode))

    def run(self) -> dict[str, Any]:
        self._log_master_header()
        for ev in self.ev_requests:
            self._advance_mcv_statuses(ev.arrival_min)
            operator_notes = self._operator_control(ev.arrival_min, ev)
            options = self._build_options(ev)
            scored_options = self._score_options(ev, options)
            chosen = scored_options[0]
            decision_source = "deterministic"
            llm_reason = None
            llm_confidence = None
            if self.llm_engine is not None:
                llm_choice = self._ask_llm_for_ev_choice(ev, scored_options, operator_notes)
                if llm_choice is not None:
                    chosen = llm_choice["option"]
                    decision_source = "llm"
                    llm_reason = llm_choice["reason"]
                    llm_confidence = llm_choice["confidence"]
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
            record = EVDecisionRecord(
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
        self._write_summary_files(summary)
        return summary

    def _build_fcs_resources(self) -> dict[str, ChargingResource]:
        locations = {
            "FCS_1": (5.0, 5.0),
            "FCS_2": (15.0, 5.0),
            "FCS_3": (10.0, 15.0),
        }
        fcs = {
            fcs_id: ChargingResource(
                resource_id=fcs_id,
                resource_type="fcs",
                location=location,
                port_count=FCS_PORTS,
                power_per_port_kw=FCS_POWER_PER_PORT_KW,
                price_per_kwh=self._fcs_price(congested=True),
                assigned_fcs_id=fcs_id,
            )
            for fcs_id, location in locations.items()
        }
        # Peak-hour starting load: all stations have active sessions, but load differs.
        fcs["FCS_1"].seed_existing_load([16, 20, 24, 28], [22, 25, 28])
        fcs["FCS_2"].seed_existing_load([8, 12, 16, 20], [18])
        fcs["FCS_3"].seed_existing_load([12, 18, 24, 30], [24, 26])
        return fcs

    def _build_mcv_fleet(self) -> dict[str, MobileCharger]:
        fleet: dict[str, MobileCharger] = {}
        for idx in range(1, MCV_COUNT + 1):
            mcv_id = f"MCV_{idx}"
            resource = ChargingResource(
                resource_id=mcv_id,
                resource_type="mcv",
                location=DEPOT_LOCATION,
                port_count=MCV_PORTS,
                power_per_port_kw=MCV_POWER_PER_PORT_KW,
                price_per_kwh=self._mcv_price(),
                available_from_min=0.0,
                onboard_energy_kwh=MCV_BATTERY_CAPACITY_KWH,
                min_reserve_kwh=MCV_MIN_RESERVE_KWH,
                status="depot",
            )
            fleet[mcv_id] = MobileCharger(
                mcv_id=mcv_id,
                resource=resource,
                depot_location=DEPOT_LOCATION,
            )
        return fleet

    def _fcs_price(self, congested: bool) -> float:
        pricing = float(getattr(self.policy_knobs, "pricing_aggressiveness", 0.5))
        if self.policy_mode == "revenue":
            return round(FCS_BASE_PRICE_USD_PER_KWH + 0.05 * pricing, 2)
        if self.policy_mode == "peak_resilience" and congested:
            return round(FCS_BASE_PRICE_USD_PER_KWH + 0.02 * pricing, 2)
        return FCS_BASE_PRICE_USD_PER_KWH

    def _mcv_price(self) -> float:
        pricing = float(getattr(self.policy_knobs, "pricing_aggressiveness", 0.5))
        if self.policy_mode == "revenue":
            return round(MCV_BASE_PRICE_USD_PER_KWH + 0.05 * pricing, 2)
        if self.policy_mode == "peak_resilience":
            return round(max(0.38, MCV_BASE_PRICE_USD_PER_KWH - 0.10 * pricing), 2)
        return MCV_BASE_PRICE_USD_PER_KWH

    def _advance_mcv_statuses(self, current_min: float) -> None:
        for mcv in self.mcv_fleet.values():
            mcv.update_status(current_min)

    def _operator_control(self, current_min: float, ev: EVRequest) -> list[str]:
        notes = [
            f"Operator mode={self.policy_mode}; target wait <= {TARGET_WAIT_TIME_MIN:.0f} min, ideal {IDEAL_WAIT_TIME_MIN:.0f} min.",
            f"Observed EV arrival: {ev.ev_id} at t={current_min:.1f} min, strategy={ev.strategy}, energy_need={ev.energy_needed_kwh:.1f} kWh.",
        ]
        fcs_waits = self._project_fcs_waits_for_ev(current_min, ev)
        for fcs_id, wait in fcs_waits:
            notes.append(f"Projected FCS wait for {ev.ev_id} at {fcs_id}: {wait:.1f} min before new MCV action.")

        llm_deploy_targets: list[str] | None = None
        if self.llm_engine is not None:
            try:
                status = self._operator_status_payload(current_min)
                decision = self.llm_engine.operator_decision(
                    policy_mode=self.policy_mode,
                    policy_knobs=self._policy_knobs_dict(),
                    ev=self._ev_payload(ev),
                    fcs_waits=[{"fcs_id": fcs_id, "projected_wait_min": wait} for fcs_id, wait in fcs_waits],
                    status=status,
                )
                llm_deploy_targets = [
                    str(target)
                    for target in decision.get("deploy_fcs_ids", [])
                    if str(target) in self.fcs_resources
                ]
                explanation = str(decision.get("explanation", "")).strip()
                notes.append(
                    "LLM Operator brain: "
                    + (explanation if explanation else "No explanation returned.")
                )
                if not llm_deploy_targets:
                    notes.append("LLM Operator brain requested no new MCV deployment.")
            except Exception as exc:
                notes.append(f"LLM Operator brain unavailable; deterministic operator rule used. Error type: {type(exc).__name__}")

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

        if deployments == 0:
            notes.append("No new MCV deployment this minute; current capacity and policy threshold are used.")
        return notes

    def _operator_status_payload(self, current_min: float) -> dict[str, Any]:
        return {
            "current_min": current_min,
            "fcs": [
                {
                    "fcs_id": fcs.resource_id,
                    "location": fcs.location,
                    "ports": fcs.port_count,
                    "price_per_kwh": fcs.price_per_kwh,
                    "next_port_free_min": round(fcs.next_port_free_min(), 2),
                    "projected_queue_depth": fcs.projected_queue_depth(current_min),
                }
                for fcs in self.fcs_resources.values()
            ],
            "mcvs": [
                {
                    "mcv_id": mcv.mcv_id,
                    "status": mcv.status,
                    "assigned_fcs_id": mcv.assigned_fcs_id,
                    "energy_remaining_kwh": mcv.resource.onboard_energy_kwh,
                    "available_from_min": round(mcv.resource.available_from_min, 2),
                }
                for mcv in self.mcv_fleet.values()
            ],
        }

    def _policy_knobs_dict(self) -> dict[str, float]:
        return {
            "pricing_aggressiveness": float(getattr(self.policy_knobs, "pricing_aggressiveness", 0.0)),
            "congestion_response_sensitivity": float(getattr(self.policy_knobs, "congestion_response_sensitivity", 0.0)),
            "driver_preference_emphasis": float(getattr(self.policy_knobs, "driver_preference_emphasis", 0.0)),
            "fairness_weight": float(getattr(self.policy_knobs, "fairness_weight", 0.0)),
            "reassignment_aggressiveness": float(getattr(self.policy_knobs, "reassignment_aggressiveness", 0.0)),
            "mcv_deployment_aggressiveness": float(getattr(self.policy_knobs, "mcv_deployment_aggressiveness", 0.0)),
        }

    @staticmethod
    def _ev_payload(ev: EVRequest) -> dict[str, Any]:
        return {
            "ev_id": ev.ev_id,
            "intent_id": ev.intent_id,
            "arrival_min": ev.arrival_min,
            "location": ev.location,
            "brand": ev.model.brand,
            "model": ev.model.model,
            "strategy": ev.strategy,
            "current_soc": ev.current_soc,
            "target_soc": ev.target_soc,
            "energy_needed_kwh": ev.energy_needed_kwh,
            "situation_description": ev.situation_description,
        }

    def _project_fcs_waits_for_ev(self, current_min: float, ev: EVRequest) -> list[tuple[str, float]]:
        waits: list[tuple[str, float]] = []
        for fcs in self.fcs_resources.values():
            distance = self._manhattan_km(ev.location, fcs.location)
            travel = self._travel_time_min(distance)
            service = self._service_time_min(ev, fcs)
            wait, _, _ = fcs.estimate_slot(current_min + travel, service)
            waits.append((fcs.resource_id, wait))
        return waits

    def _active_mcv_count_for_fcs(self, fcs_id: str) -> int:
        return sum(1 for mcv in self.mcv_fleet.values() if mcv.assigned_fcs_id == fcs_id and mcv.status in {"enroute", "deployed"})

    def _next_idle_mcv(self) -> MobileCharger | None:
        for mcv in self.mcv_fleet.values():
            if mcv.is_idle_at_depot():
                return mcv
        return None

    def _build_options(self, ev: EVRequest) -> list[DecisionOption]:
        options: list[DecisionOption] = []
        for fcs in self.fcs_resources.values():
            options.append(self._option_for_resource(ev, fcs, fcs.resource_id))
        for mcv in self.mcv_fleet.values():
            if mcv.assigned_fcs_id is None:
                continue
            resource = mcv.resource
            if not resource.can_accept_energy(ev.energy_needed_kwh):
                continue
            options.append(self._option_for_resource(ev, resource, mcv.assigned_fcs_id))
        return options

    def _option_for_resource(self, ev: EVRequest, resource: ChargingResource, fcs_id: str) -> DecisionOption:
        distance = self._manhattan_km(ev.location, resource.location)
        travel_time = self._travel_time_min(distance)
        service_time = self._service_time_min(ev, resource)
        arrival_at_resource = ev.arrival_min + travel_time
        wait_time, start_min, end_min = resource.estimate_slot(arrival_at_resource, service_time)
        effective_power = self._effective_power_kw(ev, resource)
        total_time = travel_time + wait_time + service_time
        total_cost = ev.energy_needed_kwh * resource.price_per_kwh
        reservation_available = resource.can_accept_energy(ev.energy_needed_kwh)
        return DecisionOption(
            option_id=f"{resource.resource_id}@{fcs_id}" if resource.resource_type == "mcv" else resource.resource_id,
            resource=resource,
            option_type=resource.resource_type,
            fcs_id=fcs_id,
            travel_distance_km=distance,
            travel_time_min=travel_time,
            wait_time_min=wait_time,
            service_time_min=service_time,
            start_min=start_min,
            end_min=end_min,
            total_time_min=total_time,
            total_cost_usd=total_cost,
            effective_power_kw=effective_power,
            reservation_available=reservation_available,
        )

    def _score_options(self, ev: EVRequest, options: list[DecisionOption]) -> list[DecisionOption]:
        if not options:
            raise RuntimeError(f"No feasible options for {ev.ev_id}")

        if ev.strategy == "time_optimized":
            for option in options:
                option.score = option.total_time_min
                option.score_breakdown = {
                    "total_time_min": round(option.total_time_min, 2),
                    "wait_time_min": round(option.wait_time_min, 2),
                    "travel_time_min": round(option.travel_time_min, 2),
                    "service_time_min": round(option.service_time_min, 2),
                }
                option.explanation = "time_optimized: minimize travel + wait + service time."
        elif ev.strategy == "cost_optimized":
            for option in options:
                option.score = option.total_cost_usd
                option.score_breakdown = {
                    "total_cost_usd": round(option.total_cost_usd, 2),
                    "price_per_kwh": round(option.resource.price_per_kwh, 2),
                    "energy_needed_kwh": round(ev.energy_needed_kwh, 2),
                }
                option.explanation = "cost_optimized: minimize total monetary charging cost."
        else:
            self._score_greedy(ev, options)

        scored = sorted(options, key=lambda item: (item.score, item.total_time_min, item.total_cost_usd))
        for idx, option in enumerate(scored, start=1):
            option.rank = idx
        return scored

    def _score_greedy(self, ev: EVRequest, options: list[DecisionOption]) -> None:
        times = [o.total_time_min for o in options]
        costs = [o.total_cost_usd for o in options]
        distances = [o.travel_distance_km for o in options]

        ev_time = 1.0 - ev.preferences.waiting_tolerance
        ev_price = ev.preferences.price_sensitivity
        ev_dist = 1.0 - ev.preferences.detour_tolerance
        total = ev_time + ev_price + ev_dist
        ev_weights = (ev_time / total, ev_price / total, ev_dist / total)

        policy_profiles = {
            "peak_resilience": (0.70, 0.10, 0.20),
            "revenue": (0.15, 0.70, 0.15),
        }
        policy_weights = policy_profiles.get(self.policy_mode, ev_weights)
        emphasis = float(getattr(self.policy_knobs, "driver_preference_emphasis", 0.5))
        w_time = emphasis * ev_weights[0] + (1.0 - emphasis) * policy_weights[0]
        w_price = emphasis * ev_weights[1] + (1.0 - emphasis) * policy_weights[1]
        w_dist = emphasis * ev_weights[2] + (1.0 - emphasis) * policy_weights[2]
        w_sum = w_time + w_price + w_dist
        w_time, w_price, w_dist = w_time / w_sum, w_price / w_sum, w_dist / w_sum

        for option in options:
            norm_time = self._normalise(option.total_time_min, min(times), max(times))
            norm_cost = self._normalise(option.total_cost_usd, min(costs), max(costs))
            norm_dist = self._normalise(option.travel_distance_km, min(distances), max(distances))
            mcv_adjustment = 0.0
            if option.option_type == "mcv":
                mcv_adjustment += max(0.0, 0.5 - ev.preferences.mcv_acceptance) * 0.25
                if self.policy_mode == "peak_resilience" and ev.preferences.mcv_acceptance >= 0.5:
                    mcv_adjustment -= 0.08
                if self.policy_mode == "revenue":
                    mcv_adjustment += 0.03
            option.score = (
                w_time * norm_time
                + w_price * norm_cost
                + w_dist * norm_dist
                + mcv_adjustment
            )
            option.score_breakdown = {
                "norm_time": round(norm_time, 3),
                "norm_cost": round(norm_cost, 3),
                "norm_distance": round(norm_dist, 3),
                "w_time": round(w_time, 3),
                "w_price": round(w_price, 3),
                "w_distance": round(w_dist, 3),
                "mcv_adjustment": round(mcv_adjustment, 3),
                "final_score": round(option.score, 4),
            }
            option.explanation = (
                "greedy: minimize immediate weighted score from time, price, distance, "
                "and MCV preference/policy adjustment."
            )

    def _ask_llm_for_ev_choice(
        self,
        ev: EVRequest,
        scored_options: list[DecisionOption],
        operator_notes: list[str],
    ) -> dict[str, Any] | None:
        option_payloads = []
        for option in scored_options:
            option_payloads.append(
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
            )
        try:
            decision = self.llm_engine.ev_decision(
                policy_mode=self.policy_mode,
                ev=self._ev_payload(ev),
                operator_notes=operator_notes,
                options=option_payloads,
            )
        except Exception as exc:
            operator_notes.append(f"LLM EV brain unavailable; deterministic top-ranked option used. Error type: {type(exc).__name__}")
            return None

        chosen_id = str(decision.get("chosen_option_id", "")).strip()
        chosen = next((option for option in scored_options if option.option_id == chosen_id), None)
        if chosen is None:
            operator_notes.append(
                f"LLM EV brain returned invalid option '{chosen_id}'. Deterministic top-ranked option used."
            )
            return None
        reason = str(decision.get("reason", "")).strip() or "LLM selected this feasible option."
        try:
            confidence = float(decision.get("confidence", 0.0))
        except (TypeError, ValueError):
            confidence = 0.0
        confidence = max(0.0, min(1.0, confidence))
        return {"option": chosen, "reason": reason, "confidence": confidence}

    @staticmethod
    def _normalise(value: float, minimum: float, maximum: float) -> float:
        if abs(maximum - minimum) < 1e-9:
            return 0.5
        return (value - minimum) / (maximum - minimum)

    @staticmethod
    def _manhattan_km(a: tuple[float, float], b: tuple[float, float]) -> float:
        return round(abs(a[0] - b[0]) + abs(a[1] - b[1]), 2)

    @staticmethod
    def _travel_time_min(distance_km: float) -> float:
        return round((distance_km / CITY_SPEED_KMPH) * 60.0, 2)

    def _effective_power_kw(self, ev: EVRequest, resource: ChargingResource) -> float:
        return max(20.0, min(resource.power_per_port_kw, ev.model.avg_fast_dc_kw))

    def _service_time_min(self, ev: EVRequest, resource: ChargingResource) -> float:
        effective_power = self._effective_power_kw(ev, resource)
        return round((ev.energy_needed_kwh / effective_power) * 60.0, 2)

    def _satisfaction_score(self, ev: EVRequest, chosen: DecisionOption, options: list[DecisionOption]) -> float:
        return self._satisfaction_score_for_option(ev, chosen, options)

    def _satisfaction_score_for_option(self, ev: EVRequest, chosen: DecisionOption, options: list[DecisionOption]) -> float:
        min_cost = min(o.total_cost_usd for o in options)
        min_time = min(o.total_time_min for o in options)
        cost_utility = min(1.0, min_cost / max(chosen.total_cost_usd, 0.01))
        time_utility = min(1.0, min_time / max(chosen.total_time_min, 0.01))
        # The published experiment normalizes wait against the best feasible wait.
        min_wait = min(o.wait_time_min for o in options)
        wait_utility = math.exp(-max(0.0, chosen.wait_time_min - min_wait) / TARGET_WAIT_TIME_MIN)
        reliability_utility = 1.0 if chosen.reservation_available else 0.0

        if ev.strategy == "time_optimized":
            weights = (0.55, 0.15, 0.20, 0.10)
        elif ev.strategy == "cost_optimized":
            weights = (0.15, 0.60, 0.15, 0.10)
        else:
            weights = (0.35, 0.30, 0.20, 0.15)

        score = (
            weights[0] * time_utility
            + weights[1] * cost_utility
            + weights[2] * wait_utility
            + weights[3] * reliability_utility
        )
        return round(100.0 * score, 1)

    @staticmethod
    def _decision_regret(chosen: DecisionOption, options: list[DecisionOption]) -> float:
        best = min(o.score for o in options)
        worst = max(o.score for o in options)
        if abs(worst - best) < 1e-9:
            return 0.0
        return round(100.0 * max(0.0, chosen.score - best) / (worst - best), 1)

    def _log_master_header(self) -> None:
        self.master_lines = [
            "EV Charging Multi-Agent Fleet Simulation",
            "=" * 72,
            f"Run label: {self.run_label}",
            f"Area: {AREA_SIZE_KM:.0f} x {AREA_SIZE_KM:.0f} km Manhattan grid",
            f"Operator policy: {self.policy_mode}",
            f"FCS count: {len(self.fcs_resources)} | MCV count: {len(self.mcv_fleet)} | EV requests: {len(self.ev_requests)}",
            f"Target wait: ideal <= {IDEAL_WAIT_TIME_MIN:.0f} min, acceptable <= {TARGET_WAIT_TIME_MIN:.0f} min",
            "",
            "Assumptions:",
        ]
        self.master_lines.extend([f"- {note}" for note in ASSUMPTION_NOTES])
        self.master_lines.append("")

    def _append_master_ev_summary(self, record: EVDecisionRecord) -> None:
        self.master_lines.append(
            f"{record.ev.ev_id} | {record.ev.model.brand} {record.ev.model.model} | "
            f"strategy={record.ev.strategy} | chose={record.chosen.option_id} | "
            f"source={record.decision_source} | "
            f"wait={record.chosen.wait_time_min:.1f} min | total={record.chosen.total_time_min:.1f} min | "
            f"cost=${record.chosen.total_cost_usd:.2f} | satisfaction={record.satisfaction_score:.1f} | "
            f"served={record.served}"
        )

    def _write_ev_log(
        self,
        ev: EVRequest,
        options: list[DecisionOption],
        chosen: DecisionOption,
        session: ChargingSession,
        operator_notes: list[str],
        satisfaction: float,
        regret: float,
        decision_source: str,
        llm_reason: str | None,
        llm_confidence: float | None,
    ) -> str:
        safe_model = ev.model.model.replace(" ", "_").replace(".", "")
        filename = f"flow_log_{ev.ev_id}_{ev.model.brand}_{safe_model}.txt"
        path = os.path.join(self.flow_log_dir, filename)
        lines: list[str] = [
            f"Flow Log for {ev.ev_id}",
            "=" * 72,
            f"Intent file: {ev.intent_id}",
            f"Arrival minute: {ev.arrival_min:.1f}",
            f"Vehicle: {ev.model.brand} {ev.model.model}",
            f"Battery: usable={ev.model.usable_battery_kwh:.1f} kWh, SoC={ev.current_soc:.0%}, target={ev.target_soc:.0%}",
            f"Energy needed: {ev.energy_needed_kwh:.1f} kWh",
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
                    f"  travel_distance={option.travel_distance_km:.2f} km, travel_time={option.travel_time_min:.1f} min",
                    f"  wait={option.wait_time_min:.1f} min, service={option.service_time_min:.1f} min, total={option.total_time_min:.1f} min",
                    f"  effective_power={option.effective_power_kw:.1f} kW, cost=${option.total_cost_usd:.2f}",
                    f"  score={option.score:.4f}, breakdown={option.score_breakdown}",
                    f"  explanation={option.explanation}",
                ]
            )
        lines.extend(
            [
                "",
                "Final EV Decision",
                "-" * 72,
                f"Chosen option: {chosen.option_id}",
                f"Decision source: {decision_source}",
                f"Charging starts at t={session.start_min:.1f} min and ends at t={session.end_min:.1f} min.",
                f"Reservation resource: {session.resource_id}",
                f"Satisfaction score: {satisfaction:.1f}/100",
                f"Decision regret: {regret:.1f}/100",
                "Satisfaction method: multi-attribute utility over time, cost, wait, and reservation reliability.",
                "Regret method: normalized gap between the chosen score and the best available score for this EV intent.",
            ]
        )
        if llm_reason is not None:
            lines.extend(
                [
                    f"LLM reason: {llm_reason}",
                    f"LLM confidence: {llm_confidence:.2f}" if llm_confidence is not None else "LLM confidence: n/a",
                ]
            )
        with open(path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
        return path

    def _build_summary(self) -> dict[str, Any]:
        by_strategy: dict[str, int] = {}
        by_resource_type: dict[str, int] = {}
        waits = [r.chosen.wait_time_min for r in self.records]
        satisfaction_scores = [r.satisfaction_score for r in self.records]
        decisions = []
        for record in self.records:
            by_strategy[record.ev.strategy] = by_strategy.get(record.ev.strategy, 0) + 1
            by_resource_type[record.chosen.option_type] = by_resource_type.get(record.chosen.option_type, 0) + 1
            decisions.append(
                {
                    "ev_id": record.ev.ev_id,
                    "brand": record.ev.model.brand,
                    "model": record.ev.model.model,
                    "strategy": record.ev.strategy,
                    "chosen_option": record.chosen.option_id,
                    "resource_type": record.chosen.option_type,
                    "fcs_location": record.chosen.fcs_id,
                    "wait_min": round(record.chosen.wait_time_min, 2),
                    "total_time_min": round(record.chosen.total_time_min, 2),
                    "cost_usd": round(record.chosen.total_cost_usd, 2),
                    "satisfaction": record.satisfaction_score,
                    "decision_regret": record.decision_regret,
                    "decision_source": record.decision_source,
                    "llm_confidence": record.llm_confidence,
                    "llm_reason": record.llm_reason,
                    "log_path": record.log_path,
                }
            )
        mcv_deployed = sum(1 for mcv in self.mcv_fleet.values() if mcv.assigned_fcs_id is not None)
        return {
            "operator_policy": self.policy_mode,
            "simulation_minutes": SIMULATION_MINUTES,
            "ev_count": len(self.records),
            "fcs_count": len(self.fcs_resources),
            "mcv_count": len(self.mcv_fleet),
            "mcv_deployed": mcv_deployed,
            "average_wait_min": round(sum(waits) / len(waits), 2) if waits else 0.0,
            "max_wait_min": round(max(waits), 2) if waits else 0.0,
            "average_satisfaction": round(sum(satisfaction_scores) / len(satisfaction_scores), 1) if satisfaction_scores else 0.0,
            "by_strategy": by_strategy,
            "by_resource_type": by_resource_type,
            "decisions": decisions,
            # Backward-compatible fields for older main.py variants.
            "ev_strategy": "mixed: greedy/time_optimized/cost_optimized",
            "ev_top_strategy_pick": decisions[0]["chosen_option"] if decisions else None,
            "ev_agent_choice": decisions[-1]["chosen_option"] if decisions else None,
            "ev_agent_action": "multi_ev_simulation",
            "ev_confidence": (sum(satisfaction_scores) / len(satisfaction_scores) / 100.0) if satisfaction_scores else 0.0,
            "reservations": [d["chosen_option"] for d in decisions],
            "flow_log_dir": self.flow_log_dir,
            "master_log": self.master_log_path,
        }

    def _write_summary_files(self, summary: dict[str, Any]) -> None:
        self.master_lines.extend(
            [
                "",
                "Final Summary",
                "=" * 72,
                f"Operator policy: {summary['operator_policy']}",
                f"EVs served/reserved: {summary['ev_count']}",
                f"MCVs deployed: {summary['mcv_deployed']} of {summary['mcv_count']}",
                f"Average wait: {summary['average_wait_min']:.2f} min",
                f"Maximum wait: {summary['max_wait_min']:.2f} min",
                f"Average satisfaction: {summary['average_satisfaction']:.1f}/100",
                f"Choices by resource type: {summary['by_resource_type']}",
                f"Choices by EV strategy: {summary['by_strategy']}",
                "",
                f"Per-EV logs directory: {self.flow_log_dir}",
            ]
        )
        with open(self.master_log_path, "w", encoding="utf-8") as handle:
            handle.write("\n".join(self.master_lines) + "\n")

        summary_path = os.path.join(self.flow_log_dir, "simulation_summary.csv")
        with open(summary_path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
                    "ev_id",
                    "brand",
                    "model",
                    "strategy",
                    "chosen_option",
                    "resource_type",
                    "fcs_location",
                    "wait_min",
                    "total_time_min",
                    "cost_usd",
                    "satisfaction",
                    "decision_regret",
                    "decision_source",
                    "llm_confidence",
                    "llm_reason",
                    "log_path",
                ],
            )
            writer.writeheader()
            writer.writerows(summary["decisions"])


def run_multi_fleet_simulation(
    operator_intent_module: Any,
    *,
    run_label: str = "deterministic",
    llm_engine: Any | None = None,
) -> dict[str, Any]:
    simulation = MultiFleetSimulation(
        operator_intent_module,
        run_label=run_label,
        llm_engine=llm_engine,
    )
    return simulation.run()
