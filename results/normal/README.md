# A ten-EV example you can follow driver by driver

Ten drivers arrive on the same simulated demand stream, and two controllers respond to those same requests.

The text summary is the quickest way to see what changed. Use the CSV if you want to compare the numerical outcomes side by side.

Then pick a driver and open the logs for the deterministic and AI-assisted runs to see which offer was selected and what followed.

This one-seed example explains the decisions. Use the separate three-seed results for the published Table 2 comparison.

[Back to the parent guide](../README.md)

## Files and folders

| File or folder | What it contains | Why it matters |
|---|---|---|
| [`deterministic`](deterministic) / [guide](deterministic/README.md) | Run summary and vehicle logs for this controller. | See the decisions behind the single-seed example. |
| [`llm`](llm) / [guide](llm/README.md) | Run summary and vehicle logs for this controller. | See the decisions behind the single-seed example. |
| [`deterministic_vs_llm_comparison.csv`](deterministic_vs_llm_comparison.csv) | Numerical comparison of the two controllers on the same simulated demand stream. | Compare wait, modeled satisfaction and the other saved measures for this example only. |
| [`deterministic_vs_llm_comparison.txt`](deterministic_vs_llm_comparison.txt) | Human-readable version of the ten-EV comparison. | A quick way to read the example before opening the individual logs. |
