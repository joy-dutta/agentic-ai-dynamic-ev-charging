# Simulation and decision code

When a driver arrives, the simulator first works out which ports and mobile vehicles can actually serve the request.

The controller then ranks or selects from that set. Both deterministic and AI-assisted modes use the same physical calculations, so the comparison is about how they make the choice.

The code below separates the simulator, the operator and driver logic, and the runners that build the saved comparisons.

Use the small ten-EV example to follow one decision, or the extended runner and replay tools to inspect the published comparison.

| File | Role |
|---|---|
| [multi_fleet_simulation.py](multi_fleet_simulation.py) | Physical charging resources, request generation, Manhattan travel, port scheduling, deterministic ranking, reservations and utility. |
| [extended_evaluation.py](extended_evaluation.py) | Five controller modes, demand sweep, representative runs, audit and output tables. |
| [operator_intent.py](operator_intent.py) | Revenue-mode intent and operating policy parameters. |
| [llm_brain.py](llm_brain.py) | Operator and EV-side model prompts, structured JSON request and response contract. |
| [config.py](config.py) | Model identifier only; no secret credentials. |
| [schemas.py](schemas.py) | Typed operating-policy schemas. |
| [comparison_runner.py](comparison_runner.py) | Single-seed two-controller comparison and summary export. |
| [run_extended_eval.py](run_extended_eval.py) | Campaign entry point, offline unless live inference is explicitly selected. |

Use [reproduce.py](../reproduce.py) from the paper folder. It is the public entry point and verifies the archived results before replay. It writes fresh results into a user-selected directory rather than modifying the saved study. The technical guide and [model description](../docs/model-and-metrics.md) explain the physics and assumptions.

The [data guide](../data/README.md) records how we checked the reproduction against each saved choice, score, dispatch and published aggregate. The simulator reproduces the documented settings and preferences; it does not claim byte-for-byte recovery of every source file or raw API request.