# New York Natural Gas Basis Forecast

Can forecasts of cold in New York City and freeze risk in Appalachia, combined with storage and pipeline constraints, warn buyers of local gas price spikes?

## Forecast target

Daily basis is the Transco Zone 6 NY spot price minus the Henry Hub spot price, in dollars per MMBtu, for the same gas delivery day. The initial spike definition is basis above the 95th percentile of winter delivery days in the training period. Freeze that cutoff before scoring each held-out winter. Model the outright New York price as a secondary comparison.

## Candidate signals

- New York City heating demand, Appalachian freeze risk, their joint probability, and the latest released storage relative to seasonal norms.
- Spreads between upstream and downstream Transco price points where historical quotes are available.
- Active operational flow order counts and pipeline utilization at selected New York delivery points, calculated as scheduled flow divided by posted operating capacity for the same point and gas day. Preserve gaps in notice and capacity coverage.
- Weather forecast revisions for the same delivery date, plus realized errors from earlier dates once observations are available. Track whether cold arrived earlier or was more severe than forecast.
- El Niño status as a separate prewinter signal.

## Backtest and charts

Issue spike probabilities one, two, and three days ahead using only data available at the issue time. Compare with a seasonal base rate and a weather-and-storage model on whole held-out winters. Report probability calibration, Brier score, event detection, median warning lead time, and false alarms per winter. Count consecutive spike days as one episode when evaluating warnings. Plot the forecast probabilities, alert dates, observed basis, and spike threshold together.

First verify historical coverage and access terms for Transco Zone 6 NY prices, upstream quotes, pipeline notices, scheduled flows, and operating capacity.
