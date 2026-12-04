"""Generate static evidence and a portable, interactive Plotly report."""
from pathlib import Path
import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.offline import get_plotlyjs

from scripts.model import OUTPUT, ALERT_THRESHOLD, alert_stats

PAPER, INK, RULE, GRID, ACCENT = "#ffffff", "#252822", "#666d63", "#c7cdc7", "#446655"
COLORS = {"Seasonal baseline": RULE, "Weather + storage": INK,
          "Weather forecast revisions": ACCENT, "Weather + pipeline": INK}
CHART_DASHES = {"Seasonal baseline": "dot", "Weather + storage": "dash",
                "Weather forecast revisions": "solid", "Weather + pipeline": "dashdot"}


def static_charts(prices, scores):
    winter = prices[prices.date.dt.month.isin([11, 12, 1, 2, 3])]
    fig, ax = plt.subplots(figsize=(10, 3.5), layout="constrained")
    groups = [part.basis for _, part in winter.groupby("winter")]
    ax.boxplot(groups, showfliers=False)
    ax.set_xticks(range(1, len(groups) + 1), [str(n) for n in sorted(winter.winter.unique())])
    ax.set(title="New York basis across observed winters",
           ylabel="Transco Zone 6 NY minus Henry Hub ($/MMBtu)", xlabel="Winter ending year")
    ax.grid(axis="y", alpha=.25)
    comparison = scores.query('target == "basis" and horizon == 1')
    sample = "Archived forecasts" if "Archived forecasts" in comparison["sample"].values else "Full archive"
    comparison = comparison[comparison["sample"].eq(sample)]
    fig2, ax = plt.subplots(figsize=(8, 3.1), layout="constrained")
    ax.barh(comparison.model, comparison.brier, color="#237c89")
    ax.invert_yaxis()
    ax.set(title=f"One-day forecast error on matching dates | {sample}", xlabel="Brier score (lower is better)")
    ax.grid(axis="x", alpha=.25)
    return fig, fig2


def chart_layout(fig, height=340):
    fig.update_layout(template="plotly_white", paper_bgcolor=PAPER, plot_bgcolor=PAPER,
                      colorway=[INK, ACCENT, RULE],
                      margin=dict(l=58, r=25, t=35, b=57), height=height,
                      font=dict(family="Menlo, Cascadia Mono, Courier New, monospace", size=12, color=INK),
                      legend=dict(orientation="h", y=-.17), hovermode="closest")
    fig.update_xaxes(gridcolor=GRID)
    fig.update_yaxes(gridcolor=GRID)
    return fig


def charts(prices, predictions, scores, seasonal):
    coverage = prices[prices.date.dt.month.isin([11, 12, 1, 2, 3])].groupby("winter").size()
    history = chart_layout(go.Figure(go.Bar(x=coverage.index, y=coverage, marker_color=INK)))
    history.update_yaxes(title="Matched quote dates")
    history.update_xaxes(title="Winter ending year", dtick=1)

    sample = "Archived forecasts" if "Archived forecasts" in predictions["sample"].values else "Full archive"
    subset = predictions[(predictions["sample"].eq(sample)) & predictions.target.eq("basis") &
                         predictions.horizon.eq(1)]
    calibration = chart_layout(go.Figure())
    calibration.add_scatter(x=[0, 1], y=[0, 1], line=dict(dash="dot", color=RULE),
                            name="Perfect calibration")
    for model, group in subset.groupby("model", sort=False):
        buckets = pd.cut(group.probability, bins=[0, .025, .05, .1, .2, .4, .6, 1], include_lowest=True)
        points = group.groupby(buckets, observed=True).agg(p=("probability", "mean"),
                                                         rate=("spike", "mean"), n=("spike", "size"))
        calibration.add_scatter(x=points.p, y=points.rate, mode="lines+markers", customdata=points.n,
                                name=model, line_color=COLORS[model], line_dash=CHART_DASHES[model],
                                hovertemplate="Forecast %{x:.1%}<br>Observed %{y:.1%}<br>%{customdata} quotes")
    calibration.update_xaxes(title="Mean forecast", tickformat=".0%")
    calibration.update_yaxes(title="Observed spike frequency", tickformat=".0%")

    focus = "Weather forecast revisions" if sample == "Archived forecasts" else "Weather + storage"
    tradeoff = chart_layout(go.Figure())
    by_model = predictions[predictions["sample"].eq(sample) & predictions.target.eq("basis") &
                           predictions.model.eq(focus)]
    for horizon, group in by_model.groupby("horizon"):
        thresholds = np.arange(.03, .51, .02)
        rows = [alert_stats(group, threshold) for threshold in thresholds]
        tradeoff.add_scatter(x=[r["false_alarms_per_winter"] for r in rows],
                             y=[r["warned"] / max(r["episodes"], 1) for r in rows],
                             customdata=thresholds, mode="lines+markers", name=f"{horizon} day",
                             hovertemplate="Threshold %{customdata:.0%}<br>False alarms %{x:.1f}/winter<br>Episodes warned %{y:.1%}")
    tradeoff.update_xaxes(title="False alarms per winter")
    tradeoff.update_yaxes(title="Spike episodes warned before onset", tickformat=".0%", range=[0, 1.05])

    error = chart_layout(go.Figure())
    if "target_weather_error" in subset:
        comparison = subset[subset.model.eq(focus)].dropna(subset=["target_weather_error"])
        for label, group in comparison.groupby("spike"):
            error.add_box(y=group.target_weather_error, name="Spike" if label else "Other quotes",
                          marker_color=ACCENT if label else INK, boxpoints=False)
    error.update_yaxes(title="Realized NYC HDD minus forecast HDD")
    error.add_hline(y=0, line_color=RULE, line_dash="dot")

    enso = chart_layout(go.Figure())
    if not seasonal.empty:
        for column, label in [("actual", "Observed"), ("baseline", "All previous winters"),
                              ("enso_probability", "ENSO analogs")]:
            enso.add_scatter(x=seasonal.winter, y=seasonal[column], mode="lines+markers",
                             customdata=seasonal.oni, name=label,
                             hovertemplate="Winter %{x}<br>Spike frequency %{y:.1%}<br>Prewinter ONI %{customdata:+.1f} °C")
    enso.update_xaxes(title="Winter ending year", dtick=1)
    enso.update_yaxes(title="Share of quoted winter days", tickformat=".0%")
    return history, calibration, tradeoff, error, enso


def replay_data(predictions):
    series = {}
    for key, group in predictions.groupby(["sample", "target", "horizon", "winter"], sort=False):
        values = {}
        for model, data in group.groupby("model", sort=False):
            values[model] = data.sort_values("date")[["date", "issue_date", "basis", "ny", "henry",
                                                     "probability", "spike", "spike_threshold"]].round(6)
        series["|".join(map(str, key))] = {model: json.loads(data.to_json(orient="records", date_format="iso"))
                                          for model, data in values.items()}
    return series


def write_dashboard(prices, predictions, scores, seasonal):
    template = Path(__file__).with_name("dashboard.html").read_text()
    figures = charts(prices, predictions, scores, seasonal)
    replacements = {"__PLOTLY__": get_plotlyjs(), "__REPLAY__": json.dumps(replay_data(predictions)),
                    "__FIGURES__": "[" + ",".join(fig.to_json() for fig in figures) + "]",
                    "__COLORS__": json.dumps(COLORS), "__THRESHOLD__": str(ALERT_THRESHOLD),
                    "__SCORES__": scores.round(5).to_json(orient="records")}
    for needle, value in replacements.items():
        template = template.replace(needle, value)
    path = OUTPUT / "winter-risk-replay.html"
    path.write_text(template)
    return path


def save(prices, predictions, scores, seasonal):
    OUTPUT.mkdir(exist_ok=True)
    predictions.to_csv(OUTPUT / "predictions.csv", index=False)
    scores.to_csv(OUTPUT / "forecast_scores.csv", index=False)
    seasonal.to_csv(OUTPUT / "enso_sensitivity.csv", index=False)
    for name, figure in zip(["winter_basis", "forecast_brier"], static_charts(prices, scores)):
        figure.savefig(OUTPUT / f"{name}.png", dpi=170)
        plt.close(figure)
    return write_dashboard(prices, predictions, scores, seasonal)
