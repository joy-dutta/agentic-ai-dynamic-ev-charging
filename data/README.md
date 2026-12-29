# Inputs, seeds and provenance

To compare controllers fairly, give them the same simulated arrivals. The scenario tells you how many vehicles arrive and how often; the seed identifies one repeatable stream.

The inputs also describe a simulated vehicle's location, energy needs and preference. They are not customer records.

Use the manifest and input generator to see which requests were shared, then follow the decision and compliance records to see what each controller did with them.

These links keep the single-seed example separate from the three-seed comparisons used in the paper.

| Input | Location |
|---|---|
| Run settings and identifiers | [run_manifest.json](../results/extended/run_manifest.json) |
| Sweep | 10-30 EVs in steps of two; seed `20260427`; 60 seconds between arrivals. |
| Representative runs | Seeds `20260427`, `20260428`, `20260429`, 10-EV routine/threshold and 30-EV stress conditions. |
| Request generation | `ExtendedEVIntentFactory` in [extended_evaluation.py](../code/extended_evaluation.py) and `EVIntentFactory` in [multi_fleet_simulation.py](../code/multi_fleet_simulation.py). |
| Physical settings and preferences | [Model and metrics](../docs/model-and-metrics.md), [operator configuration](../code/operator_intent.py). |
| Archived decisions and feasibility | [per-EV choices](../results/extended/per_ev_choices.csv), [compliance audit](../results/extended/compliance_audit.csv) and [per-run decisions](../results/extended/per_run_logs/). |
| Source provenance | [source_provenance.json](source_provenance.json) records source and staged hashes; [release_manifest.json](../release_manifest.json) pins the final distributable files. |

The source provenance record identifies the inputs and code used to build this reproducibility package. We used the technical recreation guide to match the published policy settings and satisfaction calculation, then checked the logged choices and outcomes. We made machine-specific log paths relative and kept the outputs relevant to this study. The public configuration specifies a model name but does not include private API configuration.

The LLM interface defines the prompts for optional live runs. Raw provider responses, complete raw prompts and provider-side model snapshot identifiers are not archived. As such, offline replay establishes the reported trajectories, not bitwise repetition of model sampling or historical server latency. Fresh live runs are independent, explicitly authorized tests.

[Reproduction guide](../docs/reproduction.md) | [Results guide](../results/README.md)
