# Model, assumptions and interpretation

This proof of concept illustrates tactical coordination of fixed charging stations (FCSs) and mobile charging vehicles (MCVs). It uses the same deterministic physical model across controller comparisons. The settings are specific to the IEEE Network paper and differ from the separate Stackelberg fleet optimization study.

## Physical and operational assumptions

| Assumption | Value and physical meaning |
|---|---|
| Service region | 20 x 20 km synthetic Manhattan road grid, modeled travel speed 30 km/h. |
| Fixed stations | Three, at (5,5), (15,5), (10,15) km, each with four 180 kW ports. |
| Mobile fleet | Six trucks at the depot (10,10) km. Each has two 125 kW ports, 300 kWh onboard and a 20 kWh reserve. |
| Eligible mobile sites | Existing FCS locations only; at most two assigned vehicles per FCS. The MCV must travel to that location before it can serve a charging session. |
| Demand | Synthetic EV locations and initial/target state of charge; repeated vehicle class and intent mix, 60-second arrivals in the reported runs. |
| Peak initial load | Each FCS has pre-existing active and queued sessions. Their exact service durations appear in `_build_fcs_resources` in the [model](../code/multi_fleet_simulation.py). |
| Revenue-mode tariff | Base FCS 0.42 USD/kWh, MCV 0.50 USD/kWh; add `0.05 * pricing_aggressiveness` and round to two decimal places. With aggressiveness 0.1, the observed rates are 0.42 and 0.51 USD/kWh. |
| Deterministic dispatch | Projected queue-wait threshold 18 minutes; at most one deployment per arrival in revenue mode. The LLM may request dispatch or hold based on context; deterministic site, fleet and energy rules still apply. |

The policy knobs used in the study are pricing 0.1, congestion response 0.1, driver preference 0.2, fairness 0.5, reassignment 0.2 and MCV deployment 0.2. The [operator configuration](../code/operator_intent.py) contains these values. Vehicle capacities and average fast-charge power are synthetic model inputs; they are not observations of individual real drivers.

## Calculate a charging option

For EV $i$ and charging resource $r$:

$$d_{ir}=|x_i-x_r|+|y_i-y_r|,\quad T_{travel}=60d_{ir}/30.$$

$$E_i=\max(8,(SoC_{target}-SoC_{initial})B_i).$$

$$P_{eff}=\max(20,\min(P_{port},P_{EV,avgDC})),\qquad T_{service}=60E_i/P_{eff}.$$

For arrival at the charger $t_a=t_i+T_{travel}$, let $A_r$ be the earliest available port time and $R_r$ the resource availability time including any mobile travel. Then:

$$t_{start}=\max(t_a,A_r,R_r),\quad T_{wait}=t_{start}-t_a,\quad T_{total}=T_{travel}+T_{wait}+T_{service}.$$

$$C_{ir}=E_i p_r.$$

A mobile option is included only if it is assigned to an FCS and can reserve the EV's requested energy while retaining its minimum reserve. Reserving a port updates its next free time, and mobile reservations deduct the booked energy. These equations describe a lightweight reservation and service simulator, not a validated electrical grid or field controller.

## Compare choices using satisfaction

Let $T^*$, $C^*$ and $W^*$ be the minimum total time, monetary cost and queue wait among that EV's current options. With a reservation indicator $u_r$, the utilities are

$$u_t=\min(1,T^*/T_{total}),\quad u_c=\min(1,C^*/C),\quad u_w=\exp[-\max(0,T_{wait}-W^*)/10].$$

$$S=100(w_tu_t+w_cu_c+w_wu_w+w_ru_r).$$

| EV intent | Time | Cost | Wait | Reservation |
|---|---:|---:|---:|---:|
| Time optimized | 0.55 | 0.15 | 0.20 | 0.10 |
| Cost optimized | 0.15 | 0.60 | 0.15 | 0.10 |
| Greedy | 0.35 | 0.30 | 0.20 | 0.15 |

Satisfaction is a relative modeled utility, not survey feedback or an absolute maximum-wait guarantee. The reference fixed rule ranks time-oriented EVs by total time, cost-oriented EVs by price and greedy EVs by min-max normalized time, price and distance, blending driver and operator weights plus a mobile adjustment. The stronger deterministic baseline sorts by descending satisfaction then ascending wait, cost and total time. The LLM receives the eligible options and may choose one with an explanation. The same utility is used to evaluate each choice.

## Interpret the measures

- **Wait** is queueing after the EV has traveled, not travel plus queueing.
- **Total time** includes travel, waiting and charging service.
- **MCV selected** counts EV assignments to mobile options; it is not the truck deployment count or vehicle utilization.
- **LLM calls** count the operator and EV events where a model is invoked, not tokens or power consumption. The archive includes recorded per-run call latency; offline replay does not recreate historical network timing.
- **Feasibility** here means the simulator-generated option contract, port/availability and reserve rules. The compliance evidence measures the 490 audited selections, not a universal physical safety guarantee.

See the [results](../results/README.md), [technical recreation guide](https://github.com/joy-dutta/SEEMS/blob/main/Agentic%20AI%20for%20Dynamic%20EV%20Charging/experiment-guides/AGENTIC_EXPERIMENT_RECREATION_TECHNICAL_GUIDE.pdf) and [reproduction instructions](reproduction.md).
