# Agentic AI for Dynamic EV Charging

**Paper:** Agentic AI for Dynamic EV Charging: Explainable Coordination of Fixed Charging Stations and Mobile Charging Vehicles  
**Author:** J. Dutta  
**Venue and status:** Published in *IEEE Network*, vol. 40, no. 6, pp. 105-114, November 2026. [DOI: 10.1109/MNET.2026.3693605](https://doi.org/10.1109/MNET.2026.3693605)

This repository brings together the supporting materials for this paper.

## What problem are we solving?

Two drivers arrive at a busy charging station: one needs the quickest charge, while the other is willing to wait for a lower price.
The nearest fixed port is occupied, and a mobile charger may be able to help, but it has limited energy and needs time to reach a meeting point.
The operator has to decide whether dispatching it is worth the trip or whether a fixed port will free up soon enough.
An option that makes sense for one driver may not work for the other, and neither driver can tell why a particular option was offered without an explanation.

## Why we did this

We wanted to see whether AI could help the driver and operator make sense of those trade-offs. A recommendation should reflect their priorities and explain why it was made, but it should not override what the chargers can actually do. That is why we study explainable coordination separately from the simulator's checks on physical feasibility.

![Driver preference and operator intent inform a feasibility-first AI choice between fixed and mobile charging options.](figures/research_overview.png)

*The driver and operator express their priorities. The simulator checks queues, travel, battery and availability before presenting feasible options. The AI chooses within the permitted set and provides an explanation. The physical charging system remains under the simulator's operational rules; the figure is a conceptual workflow, not a deployed autonomous controller.*

## Where to start

1. **Understand the comparison:** [follow one charging decision](#follow-one-charging-decision), then see [what was tested](#what-was-tested) and how satisfaction differs from queue wait.
2. **Check the published results:** [what we found](#what-we-found) gives the six rows of Table 2 and explains how to read the trade-off.
3. **Replay the evidence:** [reproduce the proof of concept](#reproduce-the-proof-of-concept) starts with the offline check. Use [where to look](#where-to-look) to go straight to the code, seeds, archived results, or technical guides.

## What we built

In the proof of concept, the simulator checks which actions are feasible before the bounded large language model (LLM) layer makes a recommendation. The operator role considers whether to dispatch a mobile charger, while the EV role selects and explains an eligible option that reflects the driver's preference. This lets us ask what the AI layer adds when a choice that suits the driver is not necessarily the one with the shortest queue wait. The [experiment explanation](Experiment%20Documentation.md) describes both roles, the three controller modes and the satisfaction measure.

## Follow one charging decision

1. A driver arrives with a preference for time, cost or an immediate balanced trade-off.
2. The simulator updates resource availability and calculates feasible options.
3. A deterministic or bounded LLM-assisted controller selects one of those options under its specified rule.
4. The simulator applies the choice and records the outcome; the study compares satisfaction, waits, operator behavior and feasibility.

## What was tested

The proof of concept uses a synthetic service region with three fixed charging stations and six mobile charging vehicles. We compare a fixed-rule controller, a deterministic controller that maximizes estimated driver satisfaction, and a bounded LLM-assisted controller. Satisfaction combines time, price, wait, and reservation reliability, with weights that reflect what the driver asks for.

The extended evaluation varied the number of requests, tested representative seeds, and ran the operator and driver AI roles separately. The deterministic satisfaction baseline is strong on waiting time. The point of the AI layer is to coordinate preferences and operator intent within feasible choices, not to claim that it always produces the shortest wait or operates real chargers.

## What we found

The following reproduces the six rows of Table 2 from the published article. Every value is an average over three simulation seeds. The 10-EV case is both the routine and hybrid-threshold condition; the 30-EV case is the heavier stress condition.

| EVs | Controller | Satisfaction (/100) | Queue wait (min) | Total time (min) | EVs selecting MCVs | LLM calls |
|---:|---|---:|---:|---:|---:|---:|
| 10 | Fixed rule | 85.0 | 12.52 | 44.42 | 0.00 | 0 |
| 10 | Maximum satisfaction | 94.9 | 0.69 | 43.49 | 2.67 | 0 |
| 10 | Full LLM | 96.7 | 1.57 | 46.03 | 0.00 | 20 |
| 30 | Fixed rule | 80.5 | 15.08 | 47.80 | 3.67 | 0 |
| 30 | Maximum satisfaction | 94.3 | 0.50 | 43.48 | 13.00 | 0 |
| 30 | Full LLM | 97.5 | 5.61 | 54.07 | 2.33 | 60 |

The full LLM controller offers a different balance of satisfaction, waiting, journey time and mobile resource use. The deterministic satisfaction rule achieved the shortest average queue waits in both conditions. All 490 archived EV-side LLM decisions across the extended campaign selected feasible options, with no recorded invalid-output or fallback events. The [results guide](results/README.md) explains the metric definitions, role ablations, dispatch decisions and call timing.

For the plain-language takeaway and the files behind these results, see the [results guide](results/README.md#takeaway).

## Reproduce the proof of concept

Use the included code and archived decisions to rerun the published simulator without an internet connection or an API key:

```sh
python -m pip install -r requirements.txt
python -B reproduce.py verify
```

Verification regenerates the deterministic trajectories, replays the historical LLM selections and applied dispatch actions, checks all 72 extended runs and 1,350 per-EV choices, and verifies the single-seed ten-EV comparison. It does not ask a live model to generate the same decisions. A fresh paid run is optional and uses your own environment credentials. See the [reproduction guide](docs/reproduction.md).

## Where this could help

If a driver is sent past a nearby fixed station to a mobile charger, a useful recommendation should explain why the detour makes sense. The fixed station may have a long queue, and charging might start sooner at the mobile option even after the extra travel. On another trip, the driver might prefer a lower price, or the operator might want to keep the mobile charger available for another request. Making those trade-offs visible gives both sides a reason they can check. The study tests that division of responsibilities in simulation: the AI helps explain the choice, while verified resource calculations still determine what can be offered.

## Where to look

| I want to understand... | Start here |
|---|---|
| What the paper contributes | [Published article](https://doi.org/10.1109/MNET.2026.3693605) |
| The setup, controller modes, and how to read the results | [How the charging experiment works](Experiment%20Documentation.md) |
| What happens to a charging request in an example | [Plain-language experiment guide](https://github.com/joy-dutta/SEEMS/blob/main/Agentic%20AI%20for%20Dynamic%20EV%20Charging/experiment-guides/AGENTIC_EXPERIMENT_GUIDE_EASY_READ.pdf) |
| The equations, parameters, feasibility checks, and output columns | [Technical recreation guide](https://github.com/joy-dutta/SEEMS/blob/main/Agentic%20AI%20for%20Dynamic%20EV%20Charging/experiment-guides/AGENTIC_EXPERIMENT_RECREATION_TECHNICAL_GUIDE.pdf) |
| Understand the mathematical model and paper-specific assumptions | [Model and metrics](docs/model-and-metrics.md) |
| Run the simulator and reproduce Table 2 offline | [Reproduction guide](docs/reproduction.md) |
| Explore the recorded seeds, synthetic requests, and archived decisions | [Data guide](data/README.md) |
| Inspect the results, compliance checks and per-request explanations | [Results guide](results/README.md) |
| Read the implementation | [Code guide](code/README.md) |
| Find the experiment documentation and understand what is available | [Repository map](docs/folder-map.md) |

The code and input guides explain how the simulator is built and how its synthetic requests are generated. In the results, `results/normal/` holds the original comparison and `results/extended/` holds the extended campaign. At the root, `reproduce.py` runs the checks and replays; `requirements.txt` is for offline work, `requirements-live.txt` is for optional live runs, and `release_manifest.json` records the packaged file hashes. The figure in `figures/` shows the decision workflow rather than a measured outcome.

The two guide PDFs explain the practical setup and the calculations. Use this repository's simulator and results to reproduce the IEEE Network comparison. The [hybrid charging optimization companion](https://github.com/joy-dutta/hybrid-ev-charging-stackelberg) studies fleet size and dispatch under different infrastructure assumptions.

[Back to SEEMS](https://github.com/joy-dutta/SEEMS)

## License

Original software and supporting materials in this repository are available under the [MIT License](LICENSE). Linked articles and third-party materials retain their own terms.

## Folder guides

Use the [document guide](docs/README.md) for the model, repository map and replay instructions; the [figure guide](figures/README.md) explains the workflow illustration.

## How to Cite

**Cite the paper** when referring to the research contribution, methods, framework, or findings.

> J. Dutta, "Agentic AI for Dynamic EV Charging: Explainable Coordination of Fixed Charging Stations and Mobile Charging Vehicles," *IEEE Network*, vol. 40, no. 6, pp. 105-114, Nov. 2026, [doi: 10.1109/MNET.2026.3693605](https://doi.org/10.1109/MNET.2026.3693605). **Status:** Published.

**Cite the companion repository** when using the supporting materials for this study. The reference below identifies the paper's companion rather than the SEEMS project as a whole.

> J. Dutta, "Agentic AI for Dynamic EV Charging: Explainable Coordination of Fixed Charging Stations and Mobile Charging Vehicles: paper companion," GitHub repository, 2026. Available: [https://github.com/joy-dutta/agentic-ai-dynamic-ev-charging](https://github.com/joy-dutta/agentic-ai-dynamic-ev-charging).

```bibtex
@misc{agentic_ai_dynamic_ev_charging_repo,
  author       = {Dutta, Joy},
  title        = {{Agentic AI for Dynamic EV Charging: Explainable Coordination of Fixed Charging Stations and Mobile Charging Vehicles: paper companion}},
  howpublished = {\url{https://github.com/joy-dutta/agentic-ai-dynamic-ev-charging}},
  year         = {2026},
  note         = {Accessed: <month> <year>}
}
```
