# One ten-EV run: deterministic controller

This folder follows the same ten drivers through the deterministic controller's charging choices.

Start with the run summary to see waiting, time and the preference score for the group.

Open an individual driver log to see what the simulator offered, which option was taken and when the driver could charge.

Compare that driver with the other controller on the same demand stream before attributing a difference to the decision rule.

[Back to the parent guide](../README.md)

## Files and folders

| File or folder | What it contains | Why it matters |
|---|---|---|
| [Individual EV logs](#individual-ev-logs): 10 files (e.g., [`flow_log_EV_001_Tesla_Model_Y_Long_Range_AWD.txt`](flow_log_EV_001_Tesla_Model_Y_Long_Range_AWD.txt), [`flow_log_EV_002_Tesla_Model_3_Long_Range_AWD.txt`](flow_log_EV_002_Tesla_Model_3_Long_Range_AWD.txt)) | One simulated vehicle's decision or event log. | Follow arrivals, options and the reported decision for that EV; use the run summary for totals. |
| [`simulation_summary.csv`](simulation_summary.csv) | Controller-level totals for one archived run. | Start here before opening individual vehicle events. |

### Individual EV logs

- [`flow_log_EV_001_Tesla_Model_Y_Long_Range_AWD.txt`](flow_log_EV_001_Tesla_Model_Y_Long_Range_AWD.txt)
- [`flow_log_EV_002_Tesla_Model_3_Long_Range_AWD.txt`](flow_log_EV_002_Tesla_Model_3_Long_Range_AWD.txt)
- [`flow_log_EV_003_Tesla_Model_Y_Long_Range_AWD.txt`](flow_log_EV_003_Tesla_Model_Y_Long_Range_AWD.txt)
- [`flow_log_EV_004_Tesla_Model_3_Long_Range_AWD.txt`](flow_log_EV_004_Tesla_Model_3_Long_Range_AWD.txt)
- [`flow_log_EV_005_Tesla_Model_S_Long_Range.txt`](flow_log_EV_005_Tesla_Model_S_Long_Range.txt)
- [`flow_log_EV_006_BYD_Seal_825_kWh_RWD_Design.txt`](flow_log_EV_006_BYD_Seal_825_kWh_RWD_Design.txt)
- [`flow_log_EV_007_BYD_ATTO_3.txt`](flow_log_EV_007_BYD_ATTO_3.txt)
- [`flow_log_EV_008_BYD_Seal_825_kWh_RWD_Design.txt`](flow_log_EV_008_BYD_Seal_825_kWh_RWD_Design.txt)
- [`flow_log_EV_009_Geely_EX5.txt`](flow_log_EV_009_Geely_EX5.txt)
- [`flow_log_EV_010_Volkswagen_ID4_Pro.txt`](flow_log_EV_010_Volkswagen_ID4_Pro.txt)
