# Simulation and decision code

| File | Role |
|---|---|
| [multi_fleet_simulation.py](multi_fleet_simulation.py) | Physical charging resources, request generation, Manhattan travel, port scheduling, deterministic ranking, reservations and utility. |
| [extended_evaluation.py](extended_evaluation.py) | Five controller modes, demand sweep, representative runs, audit and output tables. |
| [operator_intent.py](operator_intent.py) | Revenue-mode intent and operating policy parameters. |
| [llm_brain.py](llm_brain.py) | Operator and EV-side model prompts, structured JSON request and response contract. |
| [config.py](config.py) | Model identifier only; no secret credentials. |
| [schemas.py](schemas.py) | Original typed operating-policy schemas. |
| [comparison_runner.py](comparison_runner.py) | Original two-controller comparison and summary export. |
| [run_extended_eval.py](run_extended_eval.py) | Campaign entry point, offline unless live inference is explicitly selected. |

Use [reproduce.py](../reproduce.py) from the paper folder. It is the public entry point and verifies the archived results before replay. It writes fresh results into a user-selected directory rather than modifying the saved study. The technical guide and [model description](../docs/model-and-metrics.md) explain the physics and assumptions.

The later working simulator was restored to the settings and satisfaction definition documented for this article, then checked against every archived selected option, score, dispatch and published aggregate. The source and archived-result provenance is documented in [data](../data/README.md). The restored code is a validated reproduction of the original study, not a claim of byte-identical recovery of every April source file or raw API request.
