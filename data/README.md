# Inputs, seeds and provenance

The inputs are generated synthetically from the scenario and random seed. Locations, EV identifiers, battery states and vehicle types are part of the simulated case, not personal customer records.

| Input | Location |
|---|---|
| Original run manifest | [run_manifest.json](../results/extended/run_manifest.json) |
| Sweep | 10-30 EVs in steps of two; seed `20260427`; 60 seconds between arrivals. |
| Representative runs | Seeds `20260427`, `20260428`, `20260429`, 10-EV routine/threshold and 30-EV stress conditions. |
| Request generation | `ExtendedEVIntentFactory` in [extended_evaluation.py](../code/extended_evaluation.py) and `EVIntentFactory` in [multi_fleet_simulation.py](../code/multi_fleet_simulation.py). |
| Physical settings and preferences | [Model and metrics](../docs/model-and-metrics.md), [operator configuration](../code/operator_intent.py). |
| Archived decisions and feasibility | [per-EV choices](../results/extended/per_ev_choices.csv), [compliance audit](../results/extended/compliance_audit.csv) and [per-run decisions](../results/extended/per_run_logs/). |
| Source provenance | [source_provenance.json](source_provenance.json) records source and staged hashes; [release_manifest.json](../release_manifest.json) pins the final distributable files. |

The source provenance hashes identify the locally recovered materials before any reconstruction edits. Current working source files had later changes to the policy knobs and satisfaction calculation. The published experiment configuration was recovered from the existing technical recreation guide and verified by exact matching of all logged choices and outcomes after restoration. The original results are retained; only machine-specific log paths were made relative and unrelated or stale outputs were excluded. The public configuration contains only the model name. No private API configuration file or environment is included.

The original source for live prompt wording is the recovered LLM interface. Raw provider responses, complete raw prompts and provider-side model snapshot identifiers are not archived. As such, offline replay establishes the reported trajectories, not bitwise repetition of model sampling or historical server latency. Fresh live runs are independent, explicitly authorized tests.

[Reproduction guide](../docs/reproduction.md) | [Results guide](../results/README.md)
