"""Point-in-time feature construction and expanding-winter probability backtest."""
from pathlib import Path
import json

import numpy as np
import pandas as pd
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

ROOT = Path(__file__).resolve().parents[1]
DATA, OUTPUT = ROOT / "data", ROOT / "outputs"
DAY = pd.Timedelta(days=1)
ALERT_THRESHOLD = 0.20
HORIZONS = (1, 2, 3)
REGIONS = ("nyc", "appalachia")


def winter_year(dates):
    return dates.dt.year + dates.dt.month.ge(11).astype(int)


def lookup(series, dates):
    return series.reindex(pd.DatetimeIndex(dates)).to_numpy()


def observations():
    fields = {}
    for region in REGIONS:
        raw = pd.read_csv(DATA / f"{region}_observed.csv", parse_dates=["date"]).set_index("date")
        fields[f"{region}_hdd"] = (65 - (raw.min_f + raw.max_f) / 2).clip(lower=0)
        fields[f"{region}_min"] = raw.min_f
    return pd.DataFrame(fields)


def archived_forecasts():
    regions = []
    for region in REGIONS:
        files = sorted(DATA.glob(f"{region}_forecast_*.json"))
        if not files:
            continue
        raw = pd.concat([pd.DataFrame(json.loads(path.read_text())["hourly"]) for path in files])
        raw.index = pd.DatetimeIndex(pd.to_datetime(raw.pop("time"))).normalize()
        aggregates = {}
        for n in range(1, 6):
            column = f"temperature_2m_previous_day{n}"
            if column not in raw:
                continue
            grouped = pd.to_numeric(raw[column], errors="coerce").groupby(level=0)
            complete = grouped.count().ge(23)
            aggregates[f"{region}_hdd_{n}"] = (65 - grouped.mean()).clip(lower=0).where(complete)
            aggregates[f"{region}_min_{n}"] = grouped.min().where(complete)
        regions.append(pd.DataFrame(aggregates))
    return pd.concat(regions, axis=1) if regions else pd.DataFrame()


def optional_pipeline(frame):
    """Join normalized provider snapshots known at the 08:00 ET issue cutoff."""
    path = DATA / "pipeline.csv"
    if not path.exists():
        return frame
    raw = pd.read_csv(path)
    for column in ("issue_date", "date"):
        raw[column] = pd.to_datetime(raw[column], errors="raise").dt.normalize()
    raw["available_at"] = pd.to_datetime(raw.available_at, utc=True)
    cutoff = (raw.issue_date + pd.Timedelta(hours=8)).dt.tz_localize("America/New_York")
    raw = raw.loc[raw.available_at.le(cutoff)].sort_values("available_at")
    raw = raw.drop_duplicates(["issue_date", "date"], keep="last")
    raw["utilization"] = raw.scheduled_flow.div(raw.operating_capacity.where(raw.operating_capacity.gt(0)))
    raw["along_transco_spread"] = raw.downstream_price - raw.upstream_price
    return frame.merge(raw[["issue_date", "date", "active_ofo_count", "utilization",
                            "along_transco_spread"]], on=["issue_date", "date"], how="left")


def inputs():
    prices = pd.read_csv(DATA / "prices.csv", parse_dates=["date", "report_date"]).sort_values("date")
    prices["basis"] = prices.ny - prices.henry
    prices["winter"] = winter_year(prices.date)
    storage = pd.read_csv(DATA / "storage.csv", parse_dates=["published_date"]).sort_values("published_date")
    observed, forecast = observations(), archived_forecasts()
    return prices, storage, observed, forecast


def features(prices, storage, observed, forecast, horizon):
    frame = prices.loc[prices.date.dt.month.isin([11, 12, 1, 2, 3])].copy()
    frame["issue_date"] = frame.date - horizon * DAY
    frame["month"] = frame.date.dt.month
    frame["season_sin"] = np.sin(2 * np.pi * frame.date.dt.dayofyear / 365.25)
    frame["season_cos"] = np.cos(2 * np.pi * frame.date.dt.dayofyear / 365.25)

    # Reports carry a publication date but no reliable morning publication timestamp.
    # A report is eligible starting the next calendar day.
    frame = pd.merge_asof(frame, storage[["published_date", "east_storage_deviation"]],
                          left_on="issue_date", right_on="published_date",
                          allow_exact_matches=False, tolerance=10 * DAY)
    last_quote = prices.drop_duplicates("report_date", keep="last")[["report_date", "basis"]].rename(
        columns={"report_date": "lag_report", "basis": "published_basis"})
    frame = pd.merge_asof(frame, last_quote.sort_values("lag_report"), left_on="issue_date",
                          right_on="lag_report", allow_exact_matches=False, tolerance=14 * DAY)

    # Station summaries are released after the observation day. Use a two-day lag.
    past = frame.issue_date - 2 * DAY
    frame["recent_hdd"] = lookup(observed.nyc_hdd.rolling(3, min_periods=2).mean(), past)
    frame["recent_freeze"] = np.maximum(32 - lookup(observed.appalachia_min, past), 0)
    frame["low_storage_cold"] = frame.recent_hdd * (-frame.east_storage_deviation).clip(lower=0)
    frame["observed_hdd"] = lookup(observed.nyc_hdd, frame.date)
    if {f"nyc_hdd_{horizon+2}", f"appalachia_min_{horizon+1}", "nyc_hdd_2"}.issubset(forecast.columns):
        # Use the extra day to keep all hourly run inputs on the safe side of 08:00 ET.
        offset = horizon + 1
        frame["forecast_hdd"] = lookup(forecast[f"nyc_hdd_{offset}"], frame.date)
        frame["forecast_freeze"] = np.maximum(
            32 - lookup(forecast[f"appalachia_min_{offset}"], frame.date), 0)
        frame["joint_cold"] = frame.forecast_hdd * frame.forecast_freeze
        frame["forecast_revision"] = frame.forecast_hdd - lookup(forecast[f"nyc_hdd_{offset+1}"], frame.date)
        frame["earlier_cold"] = (
            lookup(forecast[f"nyc_hdd_{offset}"], frame.date - DAY)
            - lookup(forecast[f"nyc_hdd_{offset+1}"], frame.date - DAY))
        frame["prior_weather_error"] = lookup(observed.nyc_hdd, past) - lookup(forecast.nyc_hdd_2, past)
        frame["target_weather_error"] = frame.observed_hdd - frame.forecast_hdd
        frame["forecast_low_storage"] = frame.forecast_hdd * (-frame.east_storage_deviation).clip(lower=0)
    return optional_pipeline(frame)


CORE = ["season_sin", "season_cos", "published_basis", "east_storage_deviation",
        "recent_hdd", "recent_freeze", "low_storage_cold"]
WEATHER = ["forecast_hdd", "forecast_freeze", "joint_cold", "forecast_revision",
           "earlier_cold", "prior_weather_error", "forecast_low_storage"]
PIPELINE = ["active_ofo_count", "utilization", "along_transco_spread"]


def score_fold(train, test, target, regime, horizon):
    cutoff = train[target].quantile(0.95)
    y_train = train[target].gt(cutoff).astype(int)
    if y_train.nunique() < 2:
        return []
    results = []
    variants = {"Seasonal baseline": [], "Weather + storage": CORE}
    if regime in {"Archived forecasts", "Pipeline snapshots"}:
        variants["Weather forecast revisions"] = CORE + WEATHER
    if regime == "Pipeline snapshots":
        variants["Weather + pipeline"] = CORE + WEATHER + PIPELINE
    for name, predictors in variants.items():
        if predictors:
            pipeline = make_pipeline(SimpleImputer(strategy="median", add_indicator=True),
                                     StandardScaler(), LogisticRegression(C=0.25, max_iter=1000))
            pipeline.fit(train[predictors], y_train)
            probability = pipeline.predict_proba(test[predictors])[:, 1]
        else:
            counts = pd.crosstab(train.month, y_train).reindex(columns=[0, 1], fill_value=0)
            rates = (counts[1] + 1) / (counts.sum(axis=1) + 20)
            probability = test.month.map(rates).fillna(y_train.mean()).to_numpy()
        keep = ["date", "issue_date", "winter", "basis", "ny", "henry", "recent_hdd", "east_storage_deviation"]
        keep += [column for column in WEATHER + PIPELINE + ["target_weather_error"] if column in test]
        scored = test[keep].copy()
        scored["probability"] = probability
        scored["spike"] = test[target] > cutoff
        scored["spike_threshold"] = cutoff
        scored["model"], scored["sample"], scored["target"], scored["horizon"] = name, regime, target, horizon
        results.append(scored)
    return results


def backtest(prices, storage, observed, forecast):
    results = []
    for horizon in HORIZONS:
        frame = features(prices, storage, observed, forecast, horizon)
        subsets = {"Full archive": frame}
        if set(WEATHER).issubset(frame.columns):
            subsets["Archived forecasts"] = frame.dropna(subset=["forecast_hdd", "forecast_freeze",
                                                               "forecast_revision", "earlier_cold"])
        if set(PIPELINE + WEATHER).issubset(frame.columns):
            subsets["Pipeline snapshots"] = subsets["Archived forecasts"].dropna(subset=PIPELINE)
        for regime, sample in subsets.items():
            for year, test in sample.groupby("winter"):
                train = sample[(sample.winter < year) & (sample.report_date < test.issue_date.min())]
                if train.winter.nunique() < 2 or len(train) < 100 or len(test) < 25:
                    continue
                for target in ["basis", "ny"]:
                    results.extend(score_fold(train, test, target, regime, horizon))
    if not results:
        raise ValueError("Insufficient price coverage. Re-run scripts/fetch.py market and inspect data/fetch_errors.csv.")
    return pd.concat(results, ignore_index=True)


def episodes(frame):
    """Group consecutive quoted spike days, with a maximum four-calendar-day gap."""
    events = []
    for year, winter in frame.sort_values("date").groupby("winter"):
        dates = winter.date
        onset = winter.spike & (~winter.spike.shift(fill_value=False) | dates.diff().gt(4 * DAY))
        labels = onset.cumsum()
        for _, event in winter.loc[winter.spike].groupby(labels[winter.spike]):
            events.append((year, event.date.min(), event.date.max()))
    return events


def alert_stats(group, threshold=ALERT_THRESHOLD):
    alerts = group[group.probability.ge(threshold)]
    events = episodes(group)
    warnings = []
    for winter, start, end in events:
        eligible = alerts[alerts.winter.eq(winter) & alerts.date.between(start, end)
                          & alerts.issue_date.lt(start)]
        if not eligible.empty:
            warnings.append((start - eligible.issue_date.min()).days)
    return {"episodes": len(events), "warned": len(warnings),
            "median_lead_days": np.median(warnings) if warnings else np.nan,
            "false_alarms_per_winter": (~alerts.spike).sum() / group.winter.nunique(),
            "alerts": len(alerts)}


def metrics(predictions):
    records = []
    for keys, group in predictions.groupby(["sample", "target", "horizon", "model"], sort=False):
        y, p = group.spike.astype(int), group.probability
        records.append(dict(zip(("sample", "target", "horizon", "model"), keys)) |
                       {"quotes": len(group), "winters": group.winter.nunique(),
                        "spike_rate": y.mean(), "brier": brier_score_loss(y, p),
                        "log_loss": log_loss(y, p, labels=[0, 1]),
                        "average_precision": average_precision_score(y, p) if y.any() else np.nan} |
                       alert_stats(group))
    return pd.DataFrame(records)


def enso_analysis(prices):
    """Retrospective seasonal sensitivity using a revised ONI series."""
    path = DATA / "oni.txt"
    if not path.exists():
        return pd.DataFrame()
    readings = pd.read_csv(path, sep=r"\s+")
    # ASO finishes before the November 15 scenario cutoff. Score December through March.
    oni = readings.loc[readings.SEAS.eq("ASO")].set_index("YR").ANOM
    winter = prices[prices.date.dt.month.isin([12, 1, 2, 3])].copy()
    records = []
    for year, group in winter.groupby("winter"):
        past = winter[winter.winter.lt(year)]
        if len(group) < 60 or past.winter.nunique() < 2 or year - 1 not in oni.index:
            continue
        cutoff = past.basis.quantile(0.95)
        earlier_rates = past.groupby("winter").basis.apply(lambda x: x.gt(cutoff).mean())
        phase = "El Niño-like" if oni[year - 1] >= .5 else "Other"
        earlier_phase = oni.reindex(earlier_rates.index - 1).to_numpy() >= .5
        matching = earlier_rates[earlier_phase == (phase == "El Niño-like")]
        # Shrink toward the all-winter base rate with two winters of prior weight.
        rate = earlier_rates.mean()
        records.append({"winter": year, "oni": oni[year - 1], "phase": phase,
                        "actual": group.basis.gt(cutoff).mean(), "baseline": rate,
                        "enso_probability": (matching.sum() + 2 * rate) / (len(matching) + 2),
                        "prior_analog_winters": len(matching), "quotes": len(group)})
    return pd.DataFrame(records)
