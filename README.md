# New York Natural Gas Basis Forecast

Can forecasts of cold in New York City and freeze risk in Appalachia, combined with storage and pipeline constraints, warn buyers of local gas price spikes?

## Forecast target

Daily basis is the Transco Zone 6 NY spot price minus the Henry Hub spot price, in dollars per MMBtu, for the same published EIA quote date. The initial spike definition is basis above the 95th percentile of winter delivery days in the training period. Freeze that cutoff before scoring each held-out winter. Model the outright New York price as a secondary comparison.

## Candidate signals

- New York City heating demand, Appalachian freeze risk, their joint probability, and the latest released storage relative to seasonal norms.
- Spreads between upstream and downstream Transco price points where historical quotes are available.
- Active operational flow order counts and pipeline utilization at selected New York delivery points, calculated as scheduled flow divided by posted operating capacity for the same point and gas day. Preserve gaps in notice and capacity coverage.
- Weather forecast revisions for the same delivery date, plus realized errors from earlier dates once observations are available. Track whether cold arrived earlier or was more severe than forecast.
- El Niño status as a separate prewinter signal.

## Backtest and charts

Issue spike probabilities one, two, and three days ahead using only data available at the issue time. Compare with a seasonal base rate and a weather-and-storage model on whole held-out winters. Report probability calibration, Brier score, event detection, median warning lead time, and false alarms per winter. Count consecutive spike days as one episode when evaluating warnings. Plot the forecast probabilities, alert dates, observed basis, and spike threshold together.

First verify historical coverage and access terms for Transco Zone 6 NY prices, upstream quotes, pipeline notices, scheduled flows, and operating capacity.

## Reproduce the analysis

Use Python 3.11 or newer from the repository root.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python scripts/fetch.py
jupyter lab NY_Gas_Basis_Forecast.ipynb
```

Run all notebook cells. The final cell writes the offline **Winter Risk Replay** to `outputs/winter-risk-replay.html` along with score tables and two static figures. Source snapshots and generated files stay in local ignored directories. The downloader caches EIA releases and reports failed requests in `data/fetch_errors.csv`. It accepts individual steps such as `python scripts/fetch.py market`.

## Observed data and assumptions

- The [EIA weekly report archive](https://www.eia.gov/naturalgas/weekly/includes/archive.php) lists paired market quotes from the reported spot price table. This implementation joins **matching archive quote labels**. It uses no inferred weekend delivery prices. [EIA reference for regional benchmarks](https://www.eia.gov/todayinenergy/includes/region_explain.php).
- The storage value is the reported percentage difference from the East region's five-year norm. A report becomes available to the model the following morning. [EIA storage methodology](https://ir.eia.gov/ngs/methodology.html).
- [NOAA GHCN daily](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily) supplies Central Park and Pittsburgh International observations. [Open-Meteo Previous Runs](https://open-meteo.com/en/docs/previous-runs-api) supplies historical GFS forecasts. One prior-day offset is added to each tested horizon to keep the daily summary computable by the issue cutoff. Realized target-day weather errors are diagnostic only.
- The prewinter [NOAA ONI](https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt) analysis is retrospective and uses revised values and a small sample of independent analog winters.

## Optional pipeline snapshots

For a pipeline backtest, supply `data/pipeline.csv` from authorized timestamped sources. The open-data run does not assume missing OFOs equal zero or missing capacity implies no constraint. A historical series with verifiable coverage was not available for this run. Individual notices can be inspected through [Williams 1Line](https://www.1line.williams.com/).

| Column | Definition |
| --- | --- |
| `issue_date`, `date` | Forecast issue date and target quote date, as local calendar dates |
| `available_at` | Timestamp with timezone for the complete snapshot. Only data available at or before 08:00 New York time on the issue date are eligible. |
| `active_ofo_count` | Number of relevant distinct orders known to be active for the target date. Use zero only for verified notice coverage. |
| `scheduled_flow`, `operating_capacity` | Same delivery point, gas day, direction, scheduling cycle, and units |
| `upstream_price`, `downstream_price` | Latest two prices already published at the cutoff, matched by quote period and units |

Use one row per issue and target date for each published snapshot of the selected point or documented point aggregation. For a single-window forecast multiple snapshots may appear. The model chooses the latest eligible one and computes scheduled flow divided by operating capacity and downstream minus upstream price. Pipeline performance is evaluated only where all three features have coverage.

## Backtest findings

On 201 matched one-day basis forecasts across three held-out winters, the model with weather forecast revisions scored 0.0415 on Brier error versus 0.0428 for the seasonal baseline. At the illustrative 20% warning threshold it warned before none of the five spike episodes in that sample. In the longer eight-winter sample, the weather-and-storage model warned before four of 18 episodes with two false alerts per winter.

The [screencast walkthrough](Screencast.md) follows the research question, pipeline, notebook, interactive replay, and data limitations.
