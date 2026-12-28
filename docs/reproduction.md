# Reproduce the IEEE Network proof of concept

The reference results are shipped as frozen records. You can reproduce their reported numerical values without making an API request. In the original study, arrival generation and physical calculations are deterministic given the seed, but an external LLM's fresh response cannot be guaranteed identical just by using the same seed.

## Set up

The archived-output replay was tested locally using Python 3.14.4 with Pydantic 2.13.3, and Python 3.12.7 with Pydantic 2.10.3. The supplied dependency file uses the former Pydantic version.

```sh
python -m venv .venv
```

Activate the virtual environment with the command appropriate for your system, then run:

```sh
python -m pip install -r requirements.txt
python -B reproduce.py verify
```

The verification checks the package manifest, all published Table 2 values, the full archived sweep and representative runs, the 490 EV-side compliance rows, the original ten-EV comparison, and all reconstructed simulator trajectories. It checks dispatch identities and ranked options, selections, reserve accounting and queue start times against the archived decision logs. No API key is read and no live request is made by these checks.

## Choose a run

All commands below are run from this paper folder. Output paths must not already exist. Saved results in `results/` are not overwritten.

```sh
python -B reproduce.py archive
python -B reproduce.py example --out runs/example_01
python -B reproduce.py replay --out runs/full_replay_01
python -B reproduce.py deterministic --out runs/baselines_01
python -B reproduce.py normal --out runs/normal_01
```

| Command | What it creates or checks |
|---|---|
| `archive` | Recomputes aggregate results from the frozen per-run outputs and verifies the publication table. |
| `example` | Replays the three 10-EV sweep controllers with the original sweep seed. |
| `replay` | Replays all 72 extended runs, reconstructs all 1,350 recorded charging decisions and exports Table 2. |
| `deterministic` | Regenerates just the fixed and satisfaction baseline runs; no LLM decisions are injected. |
| `normal` | Recreates the earlier two-controller example and the comparison table. |
| `verify` | Runs the full checks using a temporary directory and verifies frozen file hashes. |

For the offline LLM trajectory replay, the available archived records contain the actual deployed mobile targets, the chosen option, explanations and feasible option IDs. The replay feeds the applied dispatch and accepted choice into the restored simulator, regenerates all physical and satisfaction metrics, and checks against the archived outcome. It does not recover proposals that were filtered before an action, hidden reasoning, or exact raw API responses. API timing fields are not asserted as regenerated latencies; the original measurements remain in the saved tables.

## Optional live LLM replication

This is an explicitly requested paid experiment. It uses the GPT-4.1-mini model identifier in [config.py](../code/config.py) with the bounded JSON decision prompts and temperature 0.1. The original keys and provider account identifiers are not distributed, nor is a historical API backend guaranteed to remain identical.

```sh
python -m pip install -r requirements-live.txt
```

Supply your own `OPENAI_API_KEY` as a session environment variable using a secure local method. For example, in PowerShell 7, use `Read-Host -MaskInput` to enter it without placing the key in a source file or command history:

```powershell
$env:OPENAI_API_KEY = Read-Host -MaskInput "OpenAI API key"
python -B reproduce.py live --out runs/live_01
Remove-Item Env:OPENAI_API_KEY
```

The full original extended campaign recorded 980 model calls (490 operator and 490 EV calls); a new run can consume paid API resources, may experience different latencies and can yield different decisions or fallbacks. The live command copies the code into its own run directory before executing the campaign so archived evidence remains untouched. Check the newly generated manifest, compliance audit, baseline and LLM results instead of assuming exact numerical agreement. The saved historical model outputs remain the reproducible reference. Treat freshly generated logs as local output until reviewed for release.

[Paper overview](../README.md) | [Data and seeds](../data/README.md) | [Results guide](../results/README.md)
