# New York Winter Gas Risk

This is a roughly six-minute walkthrough. Keep the slide deck, the executed notebook, and Winter Risk Replay open before starting. Switch to the notebook and replay when indicated.

## 0:00–0:50 · Why the premium matters

A business that buys natural gas in New York City faces two pieces of price risk. One is Henry Hub, which is the national benchmark in this project. The other is the local premium paid to get gas into New York. A business might hedge the national benchmark and still face a large bill if the local price disconnects from it during a cold spell.

I wanted to see whether public data could give the buyer advance warning of that second risk. My hypothesis was that New York heating demand and Appalachian freeze exposure, especially with low storage, might improve forecasts of local price spikes. A second question was whether revisions to weather forecasts provide a better signal than the forecast level alone.

## 0:50–1:40 · Target and training design

Open the notebook and scroll to the source and target section.

The target is daily New York basis in dollars per million British thermal units. I subtract Henry Hub from Transco Zone 6 New York on matching quote dates in the Energy Information Administration archive. I also model the full New York price as a comparison. The public archive labels quotes by date, which can include multiday packages. I keep those labels and evaluate only matched quotes.

For each held-out winter, I use earlier winters to set a cutoff at the ninety-fifth percentile. A quote above that cutoff is a spike. The cutoff stays fixed throughout that test winter. Then I issue separate probabilities one, two, and three calendar days ahead. This lets me evaluate timing rather than making predictions just after the first spike.

## 1:40–2:40 · Data and forecasting pipeline

Scroll to the feature construction and coverage table.

The price and storage tables come from the EIA weekly archive. Central Park weather captures New York demand conditions. Pittsburgh-area temperatures proxy for freeze exposure in Appalachia. NOAA provides the station observations, and Open-Meteo provides archived GFS forecasts. I use only reports that had already been published and allow time for station observations to become available.

A revision is a change between two forecasts for the same target day. I also look at changes to the forecast for the day before that target to see if a cold spell might be moving forward. Realized forecast errors measure what actually happened relative to the forecast. The target-day error is only a diagnostic. An error from an earlier day can be used once the observation is available.

The model uses median imputation, missing-value indicators, scaling, and regularized logistic regression. The comparison model estimates the seasonal spike rate by month. I refit each pipeline using only data from earlier winters.

## 2:40–3:35 · Backtest results

Return to the results slide or show the notebook’s Brier chart.

On the matched archive of weather forecasts, the one-day basis test covers 201 quote days in three held-out winters. The weather-revision model achieved a Brier score of about zero point zero four one five, compared with zero point zero four two eight for the seasonal baseline. Lower is better. The model improved probability error on this sample, but the absolute difference is small.

The warning results are more sobering. Setting a twenty percent rule gave the weather-revision model zero timely warnings across five spike episodes in this matched sample. The longer public-data backtest gives a different view. Its weather-and-storage model warned before four of eighteen episodes, with two false alerts per winter. The longer and shorter sample results should be compared only against their own baselines.

## 3:35–4:50 · Interactive replay

Open Winter Risk Replay and pick **Full archive**, **New York basis**, and **2022**. Point to the two stacked plots. Use the timeline scrubber, then change the alert threshold and the horizon.

The top plot shows the basis and the winter’s spike cutoff. The lower plot shows the forecast probability for each quote date. When I hover, the chart gives the date the forecast was issued. The replay lets me reveal each quote in sequence. I can switch the target to the outright New York price, which helps explain why a local premium needs its own model.

The alert threshold controls how often the model flags a date. Lowering it can catch more episodes, but also creates more false alarms. The trade-off chart shows that across the three forecast horizons. The calibration chart asks a different question. Among forecasts with similar probabilities, how often did a spike actually occur?

## 4:50–5:55 · El Niño and what is missing

Scroll to the prewinter ENSO chart and then return to the closing slide.

I used the August-through-October Oceanic Niño Index for a separate prewinter comparison. The method gives more weight to earlier winters with a similar warm classification, then shrinks back toward the all-winter rate. Here there are too few comparable warm winters for a strong conclusion. I treat that chart as a sensitivity exercise.

A bigger limitation is the pipeline data. The project accepts timestamped operational flow orders, upstream and downstream spreads, scheduled flows, and posted capacities. I could verify the public posting source, but not a complete historical panel, so those values were excluded from the reported backtest.

The main lesson was that a model can improve a probability score without giving a buyer enough lead time to act. I would judge any future version on whether it improves timely event coverage at a tolerable false-alarm rate, using only the information the buyer actually had.

## Sources

- [EIA Natural Gas Weekly Update archive](https://www.eia.gov/naturalgas/weekly/includes/archive.php)
- [EIA comparison of pricing hubs](https://www.eia.gov/todayinenergy/detail.php?id=63504)
- [NOAA GHCN daily records](https://www.ncei.noaa.gov/products/land-based-station/global-historical-climatology-network-daily)
- [Open-Meteo Previous Runs API](https://open-meteo.com/en/docs/previous-runs-api)
- [NOAA Oceanic Niño Index](https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt)
- [Williams 1Line postings](https://www.1line.williams.com/)
