"""
schemas.py
==========
Single source of truth for ALL data structures in the system.

Design principle: every agent state, every message payload, every command,
and every decision output is a Pydantic model defined here.

Why Pydantic?
  - Runtime validation catches bad data early
  - Pydantic models map directly to OpenAI structured outputs
  - Every field is self-documenting
  - Easy to serialise to JSON for logging

Nothing in this file performs computation — it only defines shapes.
"""

from __future__ import annotations

from enum import Enum
from typing import Dict, List, Literal, Optional, Union
from pydantic import BaseModel, ConfigDict, Field


# ===========================================================================
# ENUMERATIONS
# All categorical fields use enums so agents can only choose valid values.
# ===========================================================================

class AgentType(str, Enum):
    OPERATOR = "operator"
    FCS      = "fcs"
    MCV      = "mcv"
    EV       = "ev"


class PolicyMode(str, Enum):
    """The three operating philosophies the Operator can choose from."""
    REVENUE          = "revenue"          # Maximise income
    EQUITY           = "equity"           # Fair access across districts
    PEAK_RESILIENCE  = "peak_resilience"  # Clear congestion fast


class ResourceStatus(str, Enum):
    ACTIVE      = "active"
    DEGRADED    = "degraded"
    OFFLINE     = "offline"
    MAINTENANCE = "maintenance"


class MCVStatus(str, Enum):
    IDLE        = "idle"
    ENROUTE     = "enroute"
    DEPLOYED    = "deployed"
    CHARGING    = "charging"
    RETURNING   = "returning"
    RECHARGING  = "recharging"
    UNAVAILABLE = "unavailable"


class EVDecisionStatus(str, Enum):
    SEARCHING   = "searching"
    EVALUATING  = "evaluating"
    RESERVED    = "reserved"
    TRAVELING   = "traveling"
    WAITING     = "waiting"
    CHARGING    = "charging"
    SERVED      = "served"
    DROPPED     = "dropped"


class EVActionType(str, Enum):
    """The bounded set of actions an EV agent is allowed to take."""
    SELECT_FCS          = "select_fcs"
    SELECT_MCV_MP       = "select_mcv_meeting_point"
    WAIT_RECHECK        = "wait_recheck"
    ACCEPT_REASSIGNMENT = "accept_reassignment"
    LEAVE               = "leave"


class MessageType(str, Enum):
    FCS_STATUS_REPORT    = "fcs_status_report"
    MCV_STATUS_REPORT    = "mcv_status_report"
    EV_STATUS_REPORT     = "ev_status_report"
    POLICY_CONTEXT       = "policy_context"
    DEPLOYMENT_COMMAND   = "deployment_command"
    PRICING_COMMAND      = "pricing_command"
    REASSIGNMENT_COMMAND = "reassignment_command"
    EV_DECISION_REQUEST  = "ev_decision_request"
    EV_DECISION_RESPONSE = "ev_decision_response"
    RESERVATION_REQUEST  = "reservation_request"
    RESERVATION_RESPONSE = "reservation_response"
    ALERT                = "alert"


# ===========================================================================
# PRIMITIVES
# Small building blocks reused across many models.
# ===========================================================================

class Coordinates(BaseModel):
    x: float
    y: float


class SystemClock(BaseModel):
    simulation_time_min: int
    control_cycle_id:    str
    period_label:        Literal["peak", "normal", "offpeak"]


# ===========================================================================
# SHARED OPTION + KPI MODELS
# Reused by multiple agents.
# ===========================================================================

class FeasibleOption(BaseModel):
    """
    One charging option available to an EV (either an FCS slot or an MCV
    meeting point).  Tools compute these; the EV agent reads and decides.
    """
    option_id:                    str
    option_type:                  Literal["fcs", "meeting_point"]
    location:                     Coordinates
    estimated_travel_time_min:    float
    estimated_distance_km:        float
    estimated_wait_time_min:      float
    estimated_service_time_min:   float
    estimated_price_per_kwh:      float
    estimated_total_cost:         float
    reservation_available:        bool
    feasibility_reason:           Optional[str] = None


class ScoredOption(BaseModel):
    """
    A FeasibleOption augmented with a strategy score.
    Lower score = better (like a cost).
    Rank 1 = best option according to the strategy.
    """
    option:               FeasibleOption
    strategy_score:       float   # Lower is better
    strategy_rank:        int     # 1 = best
    score_breakdown:      Dict[str, float]  # e.g. {"time_cost":..., "price_cost":...}
    strategy_explanation: str


class PolicyKnobs(BaseModel):
    """
    Continuous dials the Operator can adjust to tune system behaviour.
    All values are in [0.0, 1.0].
    """
    pricing_aggressiveness:         float = Field(ge=0.0, le=1.0)
    congestion_response_sensitivity: float = Field(ge=0.0, le=1.0)
    driver_preference_emphasis:     float = Field(ge=0.0, le=1.0)
    fairness_weight:                float = Field(ge=0.0, le=1.0)
    reassignment_aggressiveness:    float = Field(ge=0.0, le=1.0)
    mcv_deployment_aggressiveness:  float = Field(ge=0.0, le=1.0)


class SystemKPIs(BaseModel):
    total_revenue:           float
    avg_wait_time_min:       float
    num_active_evs:          int
    num_waiting_evs:         int
    num_unserved_evs:        int
    district_fairness_index: float
    overall_fcs_utilization: float
    overall_mcv_utilization: float


# ===========================================================================
# AGENT STATE MODELS
# Long-lived objects that capture everything an agent knows about itself.
# ===========================================================================

class OperatorAgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id:   str
    agent_type: Literal["operator"] = "operator"
    clock:      SystemClock

    policy_mode:  PolicyMode
    policy_knobs: PolicyKnobs

    # Performance targets the operator is trying to hit
    target_revenue:       Optional[float] = None
    target_wait_time_min: Optional[float] = None
    target_unserved_rate: Optional[float] = None
    target_fairness:      Optional[float] = None

    kpis:                    SystemKPIs
    active_fcs_ids:          List[str]
    active_mcv_ids:          List[str]
    active_meeting_point_ids: List[str]

    alerts:                    List[str] = Field(default_factory=list)
    last_decision_explanation: Optional[str] = None


class FCSAgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id:    str
    agent_type:  Literal["fcs"] = "fcs"
    fcs_id:      str
    district_id: str
    location:    Coordinates

    status:           ResourceStatus
    num_ports:        int
    charging_rate_kw: float
    energy_budget_kwh: float
    base_price_per_kwh: float

    occupied_ports:          int
    available_ports:         int
    queue_length:            int
    avg_wait_time_min:       float
    predicted_wait_time_min: float
    current_utilization:     float

    energy_dispensed_current_cycle_kwh: float
    cumulative_energy_dispensed_kwh:    float
    current_revenue:                    float
    cumulative_revenue:                 float

    incoming_ev_count:  int
    completed_ev_count: int
    timed_out_ev_count: int

    overload_flag:          bool = False
    crisis_flag:            bool = False
    last_report_timestamp_min: int


class MCVAgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id:   str
    agent_type: Literal["mcv"] = "mcv"
    mcv_id:     str
    depot_id:   str
    location:   Coordinates

    status:                      MCVStatus
    current_meeting_point_id:    Optional[str]   = None
    assigned_meeting_point_id:   Optional[str]   = None
    eta_to_target_min:           Optional[float] = None

    battery_capacity_kwh:        float
    usable_service_energy_kwh:   float
    travel_reserve_energy_kwh:   float
    battery_soc:                 float
    battery_energy_remaining_kwh: float
    energy_available_for_service_kwh: float

    num_ports:                   int
    occupied_ports:              int
    available_ports:             int
    queue_at_current_meeting_point: int
    current_utilization:         float

    current_price_per_kwh:               float
    current_revenue:                     float
    cumulative_revenue:                  float
    energy_dispensed_current_cycle_kwh:  float
    cumulative_energy_dispensed_kwh:     float

    idle_duration_min:        float
    low_soc_flag:             bool = False
    must_return_flag:         bool = False
    last_report_timestamp_min: int


class EVPreferenceProfile(BaseModel):
    """
    Captures the EV owner's priorities.
    These weights are used by the EV strategy to score options.
    Set in ev_intent.py.
    """
    price_sensitivity:          float = Field(ge=0.0, le=1.0,
        description="How much does cost matter? 1.0 = cost is everything")
    waiting_tolerance:          float = Field(ge=0.0, le=1.0,
        description="Tolerance for waiting. 1.0 = fine with long waits")
    detour_tolerance:           float = Field(ge=0.0, le=1.0,
        description="Willingness to travel further. 1.0 = fine with detours")
    reassignment_willingness:   float = Field(ge=0.0, le=1.0)
    mcv_acceptance:             float = Field(ge=0.0, le=1.0,
        description="Openness to using mobile charger (MCV)")
    reliability_sensitivity:    float = Field(ge=0.0, le=1.0)
    risk_aversion:              float = Field(ge=0.0, le=1.0)


class EVAgentState(BaseModel):
    model_config = ConfigDict(extra="forbid")

    agent_id:    str
    agent_type:  Literal["ev"] = "ev"
    ev_id:       str
    vehicle_type: str
    home_district: Optional[str] = None

    location:                  Coordinates
    current_soc:               float   # 0.0 – 1.0
    minimum_safe_soc:          float
    battery_capacity_kwh:      float
    remaining_energy_need_kwh: float
    required_departure_time_min: Optional[int] = None
    trip_urgency_level:        Literal["low", "medium", "high"]

    preference_profile: EVPreferenceProfile

    # Signals injected by the operator (read from PolicyContextMessage)
    policy_mode:        PolicyMode
    congestion_signal:  Optional[float] = None
    fairness_signal:    Optional[float] = None
    load_balance_signal: Optional[float] = None

    feasible_options: List[FeasibleOption] = Field(default_factory=list)

    # Decision fields (filled in after agent acts)
    decision_status:      EVDecisionStatus  = EVDecisionStatus.SEARCHING
    chosen_action_type:   Optional[EVActionType] = None
    chosen_target_id:     Optional[str]    = None
    decision_reason:      Optional[str]    = None
    decision_confidence:  Optional[float]  = None

    # Outcome fields (filled in after service completes)
    arrival_time_min:      Optional[int]   = None
    charging_start_time_min: Optional[int] = None
    charging_end_time_min:   Optional[int] = None
    actual_wait_time_min:    Optional[float] = None
    actual_service_time_min: Optional[float] = None
    actual_total_cost:       Optional[float] = None
    served_flag:             bool = False
    dropped_flag:            bool = False
    drop_reason:             Optional[str] = None


# ===========================================================================
# COMMUNICATION PAYLOADS
# These are the data objects that travel between agents.
# ===========================================================================

class FCSStatusReport(BaseModel):
    """Sent by FCS agent UP to the Operator."""
    fcs_id:                  str
    status:                  ResourceStatus
    queue_length:            int
    avg_wait_time_min:       float
    predicted_wait_time_min: float
    occupied_ports:          int
    available_ports:         int
    current_utilization:     float
    current_revenue:         float
    local_unserved_count:    int
    alerts:                  List[str] = Field(default_factory=list)


class MCVStatusReport(BaseModel):
    """Sent by MCV agent UP to the Operator."""
    mcv_id:                  str
    status:                  MCVStatus
    location:                Coordinates
    current_meeting_point_id: Optional[str]   = None
    eta_to_target_min:       Optional[float]  = None
    battery_soc:             float
    energy_available_for_service_kwh: float
    occupied_ports:          int
    available_ports:         int
    queue_at_current_meeting_point: int
    current_utilization:     float
    current_revenue:         float
    must_return_flag:        bool
    alerts:                  List[str] = Field(default_factory=list)


class EVStatusReport(BaseModel):
    """Sent by EV agent to the Operator after a decision is made."""
    ev_id:               str
    decision_status:     EVDecisionStatus
    chosen_action_type:  Optional[EVActionType] = None
    chosen_target_id:    Optional[str]   = None
    actual_wait_time_min: Optional[float] = None
    actual_total_cost:   Optional[float]  = None
    served_flag:         bool = False
    dropped_flag:        bool = False
    drop_reason:         Optional[str] = None


class PolicyContextMessage(BaseModel):
    """
    Broadcast DOWN from Operator to all agents.
    Tells everyone what the current policy priorities are
    and how strong the various system signals are.
    """
    policy_mode:          PolicyMode
    policy_knobs:         PolicyKnobs
    congestion_signal:    Optional[float] = None  # 0–1, how congested
    fairness_signal:      Optional[float] = None  # 0–1, how unequal
    load_balance_signal:  Optional[float] = None  # 0–1, load imbalance
    explanation:          Optional[str]   = None


class DeploymentCommand(BaseModel):
    """Operator → MCV: go to this meeting point (or return to depot)."""
    target_mcv_id:           str
    deploy_to_meeting_point_id: Optional[str] = None
    return_to_depot:         bool = False
    priority:                int  = Field(default=3, ge=1, le=5)
    reason:                  Optional[str] = None


class PricingCommand(BaseModel):
    """Operator → FCS or MCV: change your pricing."""
    target_resource_type: Literal["fcs", "mcv", "global"]
    target_resource_id:   Optional[str]   = None
    updated_price_per_kwh: Optional[float] = None
    pricing_context_note:  Optional[str]  = None


class ReassignmentCommand(BaseModel):
    """Operator → EV: consider moving to a different resource."""
    ev_id:                     str
    recommended_action_type:   EVActionType
    recommended_target_id:     Optional[str] = None
    reason:                    str


class ReservationRequest(BaseModel):
    ev_id:                       str
    option_id:                   str
    option_type:                 Literal["fcs", "meeting_point"]
    requested_arrival_time_min:  int


class ReservationResponse(BaseModel):
    accepted:              bool
    reservation_id:        Optional[str]   = None
    reason:                Optional[str]   = None
    updated_wait_time_min: Optional[float] = None


# ===========================================================================
# AGENT STRUCTURED OUTPUT MODELS
# These are the JSON schemas that agents MUST return.
# The OpenAI Agents SDK enforces them via structured outputs.
# ===========================================================================

class OperatorDecisionOutput(BaseModel):
    """
    What the Operator agent must produce every control cycle.
    The SDK forces the LLM to return exactly this shape.
    """
    policy_mode:           PolicyMode
    policy_knobs:          PolicyKnobs
    deployment_commands:   List[DeploymentCommand] = Field(default_factory=list)
    pricing_commands:      List[PricingCommand]    = Field(default_factory=list)
    reassignment_commands: List[ReassignmentCommand] = Field(default_factory=list)
    # Plain-English explanation of why these decisions were made
    explanation:           str


class EVAgentDecisionOutput(BaseModel):
    """
    What the EV agent must produce when asked to choose.
    The SDK forces the LLM to return exactly this shape.
    """
    action_type:         EVActionType
    target_id:           Optional[str]   = None
    reason:              str
    fallback_action_type: Optional[EVActionType] = None
    fallback_target_id:  Optional[str]   = None
    # How confident is the agent in this choice? (0–1)
    confidence:          float = Field(ge=0.0, le=1.0)


class FCSLocalDecisionOutput(BaseModel):
    """What the FCS agent produces locally."""
    overload_alert:          bool
    reservation_open:        bool
    suggested_support_needed: bool
    note:                    str


class MCVLocalDecisionOutput(BaseModel):
    """What the MCV agent produces locally."""
    continue_current_mission: bool
    return_to_depot:          bool
    accept_new_assignment:    bool
    note:                     str
