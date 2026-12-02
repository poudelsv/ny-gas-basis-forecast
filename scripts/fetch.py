"""Download source data and cache EIA releases so the build is resumable."""
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from time import sleep
from io import StringIO
from pathlib import Path
import re
import sys
from urllib.parse import urljoin

from bs4 import BeautifulSoup
import pandas as pd
import requests

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
EIA = "https://www.eia.gov/naturalgas/weekly/includes/archive.php"
SITES = {"nyc": (40.78, -73.97, "USW00094728"),
         "appalachia": (40.50, -80.22, "USW00094823")}
START, END = "2016-10-01", "2026-01-21"


def download(url, path, params=None):
    if not path.exists():
        response = requests.get(url, params=params, timeout=45)
        response.raise_for_status()
        path.write_bytes(response.content)
    return path.read_text()


def rows(table):
    return [[cell.get_text(" ", strip=True) for cell in row.find_all(["td", "th"])]
            for row in table.find_all("tr")]


def number(value):
    return pd.to_numeric(value.replace(",", "").replace("$", ""), errors="coerce")


def release(link):
    published = datetime.strptime(link.rstrip("/")[-10:], "%Y/%m_%d").date()
    url = urljoin(EIA, link) + "/"
    cached = DATA / "eia" / f"{published}.html"
    if not cached.exists():
        sleep(0.45)
    try:
        html = download(url, cached)
    except requests.HTTPError as exc:
        if exc.response.status_code not in {403, 429}:
            raise
        sleep(1)
        html = download(url + "index.php", cached)
    soup = BeautifulSoup(html, "html.parser")
    prices, storage = [], []
    for table in soup.find_all("table"):
        entries = rows(table)
        if not entries:
            continue
        if entries[0] and entries[0][0].startswith("Spot Prices"):
            series = {r[0]: r[1:] for r in entries if r}
            for label, henry, ny in zip(entries[0][1:], series.get("Henry Hub", []),
                                        series.get("New York", [])):
                match = re.search(r"(\d{1,2})\s*-\s*([A-Za-z]{3})", label)
                if not match:
                    continue
                day = datetime.strptime(f"{match[1]}-{match[2]}-{published.year}", "%d-%b-%Y").date()
                if day > published:
                    day = day.replace(year=day.year - 1)
                if 0 < (published - day).days < 9 and pd.notna(number(ny)) and pd.notna(number(henry)):
                    prices.append((day, number(ny), number(henry), published, url))
        if any("Historical comparisons" in r for r in entries):
            for r in entries:
                if len(r) >= 5 and r[0] == "East":
                    storage.append((published, number(r[4]), url))
    return prices, storage


def market():
    (DATA / "eia").mkdir(exist_ok=True)
    index = download(EIA, DATA / "eia" / "index.html")
    links = sorted(set(re.findall(r"/naturalgas/weekly/archivenew_ngwu/\d{4}/\d{2}_\d{2}", index)))
    selected = [link for link in links if date(2016, 10, 1) <=
                datetime.strptime(link[-10:], "%Y/%m_%d").date() <= date(2026, 1, 22)
                and int(link[-5:-3]) in {1, 2, 3, 4, 10, 11, 12}]
    prices, storage, errors = [], [], []
    selected.sort(key=lambda link: (link[-10:-6] < "2021", link))
    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [(link, pool.submit(release, link)) for link in selected]
        for link, future in futures:
            try:
                p, s = future.result()
                prices.extend(p)
                storage.extend(s)
            except (requests.RequestException, ValueError) as exc:
                errors.append((link, str(exc)))
    pd.DataFrame(prices, columns=["date", "ny", "henry", "report_date", "source"]).sort_values(
        ["date", "report_date"]).drop_duplicates("date").to_csv(DATA / "prices.csv", index=False)
    pd.DataFrame(storage, columns=["published_date", "east_storage_deviation", "source"]).dropna().sort_values(
        "published_date").to_csv(DATA / "storage.csv", index=False)
    pd.DataFrame(errors, columns=["release", "error"]).to_csv(DATA / "fetch_errors.csv", index=False)
    print(f"EIA: {len(selected)} releases requested, {len(prices)} quotes, {len(storage)} storage records, {len(errors)} request errors", flush=True)


def enso():
    download("https://www.cpc.ncep.noaa.gov/data/indices/oni.ascii.txt", DATA / "oni.txt")


def observations():
    for name, (_, _, station) in SITES.items():
        path = DATA / f"{name}_noaa.csv"
        url = f"https://www.ncei.noaa.gov/data/global-historical-climatology-network-daily/access/{station}.csv"
        content = download(url, path)
        frame = pd.read_csv(StringIO(content), usecols=["DATE", "TMAX", "TMIN"])
        frame = frame[frame.DATE.between(START, END)].copy()
        frame.columns = ["date", "max_f", "min_f"]
        frame[["max_f", "min_f"]] = frame[["max_f", "min_f"]] * 0.18 + 32
        frame.to_csv(DATA / f"{name}_observed.csv", index=False)


def forecasts():
    for name, (lat, lon, _) in SITES.items():
        url = "https://previous-runs-api.open-meteo.com/v1/forecast"
        for year in range(2021, 2027):
            start = "2021-10-01" if year == 2021 else f"{year}-01-01"
            end = min(END, f"{year}-12-31")
            fields = [f"temperature_2m_previous_day{n}" for n in range(1, 6)]
            params = {"latitude":lat, "longitude":lon, "start_date":start, "end_date":end,
                      "hourly":",".join(fields), "models":"gfs_seamless", "temperature_unit":"fahrenheit",
                      "timezone":"America/New_York"}
            try:
                download(url, DATA / f"{name}_forecast_{year}.json", params)
            except requests.RequestException as exc:
                print(f"{name} {year}: {exc}", flush=True)


if __name__ == "__main__":
    DATA.mkdir(exist_ok=True)
    actions = {"market": market, "observations": observations, "forecasts": forecasts, "enso": enso}
    for key in sys.argv[1:] or actions:
        actions[key]()
