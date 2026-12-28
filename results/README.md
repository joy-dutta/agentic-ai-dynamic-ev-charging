# Results by research question

The published proof of concept asks what happens when an explainable, bounded LLM coordinates the same physical charging environment rather than replacing the simulator. These are the saved results from the original study, and they are separate from newly generated runs.

| What you want to understand | Evidence |
|---|---|
| The six published Table 2 rows | [Representative aggregates](extended/aggregate_summary.csv), [full comparison table](extended/main_table.csv), and the [paper README](../README.md#what-we-found). |
| When mobile support first appears | [33 sweep runs](extended/sweep_results.csv), [threshold finding](extended/threshold_summary.json). The threshold and routine case coincide at 10 EVs. |
| The three-seed comparisons | [39 representative run records](extended/representative_results.csv) including separate driver and operator role ablations. |
| Individual charging decisions | [1,350 per-EV choices](extended/per_ev_choices.csv), [detailed decision logs](extended/per_run_logs/) and [key examples](extended/key_examples.txt). |
| Feasible LLM selections and fallback behavior | [490 compliance rows](extended/compliance_audit.csv); invalid-output and fallback totals are zero in the archived extended evaluation. |
| Historical call latency and call budget | [Sweep runs](extended/sweep_results.csv) and [representative runs](extended/representative_results.csv) include operator and EV timing and call counts. |
| Original ten-EV example | [Comparison CSV](normal/deterministic_vs_llm_comparison.csv), [summary](normal/deterministic_vs_llm_comparison.txt) and per-controller records under `normal/`. |

## What the results show

For the 10-EV and 30-EV comparisons in Table 2, the full LLM-assisted controller had the highest modeled mean satisfaction among the three controllers presented in the publication table. The deterministic satisfaction controller had lower average queue waits and total times but selected mobile chargers more often. This supports an argument about different decision trade-offs, not superiority on every metric. The role ablations retained in the supplementary outputs show that operator-only coordination is also a strong comparator. The results describe modeled utility and reservation behavior under the synthetic scenario; they do not measure field service or surveyed driver satisfaction.

The two-controller example, using the base seed, reports 85.8 versus 96.8 satisfaction and 12.47 versus 2.47 minutes of average wait. The representative results use three seeds instead of that single example. These results are linked rather than mixed with the later guardrailed-edge paper. See [metric definitions](../docs/model-and-metrics.md) and [offline replay](../docs/reproduction.md).
