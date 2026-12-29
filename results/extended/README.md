# Extended results behind the IEEE Network paper

Suppose the paper shows that one controller gave a higher preference score but made drivers wait longer. Start with `main_table.csv` to see the trade-off, then open `aggregate_summary.csv` for the three-seed averages. If you want to see who waited or why one driver took a mobile offer, use the individual EV choices and run logs below.

[Back to the parent guide](../README.md)

## Files and folders

| File or folder | What it contains | Why it matters |
|---|---|---|
| [`per_run_logs`](per_run_logs) / [guide](per_run_logs/README.md) | Run folders organized by scenario, controller and seed. | Trace an aggregate back to its simulator record. |
| [`aggregate_summary.csv`](aggregate_summary.csv) | Means and variation across the representative seeds, with seed counts and additional timing, cost and service columns. | Use it to see where the reported averages come from. |
| [`compliance_audit.csv`](compliance_audit.csv) | The archived checks on EV-side AI selections, including feasibility and fallback. | Supports the bounded-choice claim for the 490 audited selections, not a general safety guarantee. |
| [`key_examples.txt`](key_examples.txt) | Readable examples drawn from the archived runs. | Helps a reader see what an individual recommendation or dispatch decision looks like. |
| [`main_table.csv`](main_table.csv) | Compact, paper-style comparison by scenario and controller. | Start here to match controller rows to the published Table 2; select the scenarios and controllers used in the paper. |
| [`per_ev_choices.csv`](per_ev_choices.csv) | Individual EV choices and their recorded outcomes. | Shows how choices about fixed or mobile charging contribute to the run summaries. |
| [`representative_results.csv`](representative_results.csv) | One row per representative run, including the operator-only and EV-only configurations. | Compare the same seed across controllers or trace a difference back to a single run. |
| [`run_manifest.json`](run_manifest.json) | The experiment settings and identifiers behind the extended run records. | Use it to match scenarios, controllers and seeds before comparing files. |
| [`sweep_results.csv`](sweep_results.csv) | Run rows as the number of requests changes. | Shows how the system was explored before selecting representative demand conditions, not another Table 2. |
| [`threshold_summary.json`](threshold_summary.json) | The sweep's record of when mobile service first appeared. | Explains why the hybrid-threshold case and the routine ten-EV case coincide. |
