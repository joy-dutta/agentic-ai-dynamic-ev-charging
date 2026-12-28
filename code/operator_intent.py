"""
operator_intent.py
==================
╔══════════════════════════════════════════════════════════════════╗
║  EDIT THIS FILE to change what the Operator wants to achieve.   ║
║  This file is read once at startup by orchestrator.py.          ║
╚══════════════════════════════════════════════════════════════════╝

The Operator controls the WHOLE system.  Its intent here determines:
  - Which policy mode the system runs in
  - What numerical targets to meet
  - How aggressively to respond to congestion, pricing, deployment

---- POLICY MODE OPTIONS -----------------------------------------------
  "revenue"         → Maximise revenue. Higher prices. Less fairness concern.
  "equity"          → Fair access. Lower prices in disadvantaged districts.
  "peak_resilience" → Clear congestion fast. Deploy MCVs. Active load balancing.

---- HOW TO EXPERIMENT -------------------------------------------------
  Change POLICY_MODE to "revenue" and re-run → see if the EV gets a
  different pricing signal and makes a different choice.

  Increase TARGET_WAIT_TIME_MIN to 20 → the operator becomes less
  aggressive about deploying the MCV.

  Set POLICY_KNOBS.mcv_deployment_aggressiveness to 0.1 → MCV stays idle even if
  the FCS is congested.

---- DEMO SCENARIOS TO SHOW YOUR TEAM ----------------------------------
  1. Peak-resilience demo (default)
     POLICY_MODE = PolicyMode.PEAK_RESILIENCE
     POLICY_KNOBS.driver_preference_emphasis = 0.5
     POLICY_KNOBS.mcv_deployment_aggressiveness = 0.9

  2. Revenue-first demo
     POLICY_MODE = PolicyMode.REVENUE
     POLICY_KNOBS.pricing_aggressiveness = 0.9
     POLICY_KNOBS.driver_preference_emphasis = 0.2
     POLICY_KNOBS.mcv_deployment_aggressiveness = 0.2

  3. Equity demo
     POLICY_MODE = PolicyMode.EQUITY
     POLICY_KNOBS.fairness_weight = 1.0
     POLICY_KNOBS.driver_preference_emphasis = 0.35
     POLICY_KNOBS.reassignment_aggressiveness = 0.7

  4. Relaxed-peak demo
     POLICY_MODE = PolicyMode.PEAK_RESILIENCE
     TARGET_WAIT_TIME_MIN = 20.0
     POLICY_KNOBS.mcv_deployment_aggressiveness = 0.2
"""

from schemas import PolicyMode, PolicyKnobs

# ---------------------------------------------------------------------------
# POLICY MODE
# ---------------------------------------------------------------------------
# This is the highest-level intent.  The Operator agent uses this as its
# primary objective when deciding what commands to issue.
POLICY_MODE: PolicyMode = PolicyMode.REVENUE


# ---------------------------------------------------------------------------
# POLICY KNOBS
# ---------------------------------------------------------------------------
# Fine-grained dials that shape HOW the policy mode is pursued.
# All values are in [0.0, 1.0].
POLICY_KNOBS = PolicyKnobs(
    # How aggressively to change prices to manage demand
    pricing_aggressiveness=0.1,

    # How quickly to respond to queue build-up (1.0 = very reactive)
    congestion_response_sensitivity=0.1,

    # How much weight to give EV driver preferences in decisions
    driver_preference_emphasis=0.2,

    # How strongly to enforce fairness across districts
    fairness_weight=0.5,

    # How willingly to reassign EVs already heading to a resource
    reassignment_aggressiveness=0.2,

    # How readily to deploy/move the MCV
    mcv_deployment_aggressiveness=0.2,
)


# ---------------------------------------------------------------------------
# PERFORMANCE TARGETS
# ---------------------------------------------------------------------------
# The Operator agent uses these as benchmarks.
# If current KPIs are worse than targets, it should act more aggressively.
TARGET_REVENUE:       float = 500.0   # USD per cycle
TARGET_WAIT_TIME_MIN: float = 10.0   # minutes — if avg wait > this, act
TARGET_UNSERVED_RATE: float = 0.05   # fraction — if > 5% unserved, act
TARGET_FAIRNESS:      float = 0.80   # district fairness index — higher = fairer


# ---------------------------------------------------------------------------
# OPERATOR CONTEXT MESSAGE
# ---------------------------------------------------------------------------
# A plain-English description of the current situation that the LLM
# Operator agent will read before making decisions.
# Edit this to describe what the operator is worried about right now.
OPERATOR_SITUATION_DESCRIPTION: str = """
Current situation:
- The system has one Fixed Charging Station (FCS_1), one Mobile Charging Vehicle (MCV_1), and one active EV (EV_001) searching for a charging option.
- FCS_1 is active with all 4 ports occupied, queue=3, utilization=1.0, and a predicted wait of about 16 minutes.
- MCV_1 is available at Meeting Point MP_1 with spare charging ports and enough service energy.
- The current system snapshot has high FCS utilization, idle MCV capacity, moderate fairness shortfall, and active customer demand.
- Apply the configured POLICY_MODE and POLICY_KNOBS as the source of truth for the operator objective.
- In revenue mode, maximize realized throughput and premium revenue. Long queues are not revenue-protective: they create abandoned charging sessions, lost kWh sales, and poor customer outcomes.
- Treat projected waits above 18 minutes as severe and above 30 minutes as critical. If an idle MCV is available during severe/critical congestion, deployment is economically justified.
- If projected wait exceeds 60 minutes, the EV may leave without charging; this is a failed service event and should be avoided.
- In equity mode, prioritize fair access and affordability across districts.
- In peak_resilience mode, prioritize congestion relief, wait-time reduction, and load balancing.
- In relaxed peak-resilience settings, respond less aggressively when the configured wait/fairness/unserved targets allow it.
"""
