# Follow a charging decision from setup to replay

A driver may be offered a mobile charger even when a fixed station is closer. To understand why, first check how the simulator calculates travel, the time in the queue, and the time spent charging.

The model guide shows how those quantities, price and reservation reliability contribute to the preference score. That is why a higher score does not necessarily mean a shorter queue.

Once you know what is being compared, use the folder map to find the matching runs, inputs and saved choices.

The reproduction guide shows how to apply the saved choices again without calling a live model, and explains what that replay cannot reproduce.

[Back to the parent guide](../README.md)

## Files and folders

| File or folder | What it contains | Why it matters |
|---|---|---|
| [`folder-map.md`](folder-map.md) | Repository map. | Find code, supporting inputs, results and run instructions without guessing from folder names. |
| [`model-and-metrics.md`](model-and-metrics.md) | The model assumptions, variables and metric definitions. | Explains what a wait, satisfaction score or resource count actually measures. |
| [`reproduction.md`](reproduction.md) | Setup and offline reproduction instructions, with live-run instructions where applicable. | Use the recorded evidence without rerunning a live model unless you intend to. |
