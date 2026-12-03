# 🚆 DB Delay Radar

**Train punctuality analytics for the Deutsche Bahn network: Python data pipeline + Power BI star schema dashboard.**

![Dashboard overview](images/dashboard_overview.png)

---

## Problem

Train delays are one of the most visible service failures in public transport. For Deutsche Bahn they matter because:

- **Passengers** miss connections, lose working time, and lose trust in rail as an alternative to the car.
- **Operations** teams need to know *where* and *when* delays build up (which hubs, which hours, which weather) to plan staff, platforms and buffer times.
- **Management** is measured on punctuality KPIs: DB counts a stop as *on time* when it is **less than 6 minutes late**.

This project builds a small, end-to-end analytics product that answers:

1. How punctual is the network overall, and how does that change day by day?
2. Which stations perform best, and which are the delay hotspots?
3. How much delay (in hours) is the network accumulating, and how often are trains cancelled?

## Data

**Synthetic operational data representing Deutsche Bahn network performance.** No real DB data or paid API is used. All data is generated in Python with a fixed random seed, so the results are fully reproducible.

| Table | Rows | Grain | Description |
|---|---|---|---|
| `fact_train_stops` | 81,000 | one train stop | train, service type (ICE, IC, RE, RB, S-Bahn), station, date, hour, `delay_min`, `cancelled`, `platform_changed` |
| `dim_stations` | 10 | one station | major Hbf stations (EVA number, city, federal state) |
| `dim_date` | 90 | one day | calendar attributes (month, weekday, weekend flag) |
| `weather` | 21,600 | station × hour | temperature, precipitation, snowfall, wind speed and gusts |

Realistic patterns built into the generator:

- **Station profiles:** Frankfurt Hbf is a chronic delay hotspot; Hamburg Hbf is the most punctual hub.
- **Rush hours** (07–08 and 16–18) add extra delay.
- **Weather impact:** snowfall and heavy rain (≥ 2 mm/h) increase delays.
- **Cancellations** (~1% of stops) and **platform changes** (~6% of stops).

## Architecture

```text
Weather Generator      src/generate_weather.py   → data/raw/weather.csv
        ↓
Train Generator        src/generate_trains.py    → data/raw/train_stops.csv
        ↓
Data Processing        src/build_dataset.py      → data/processed/*.csv (star schema)
        ↓
Power BI               powerbi/db-delay-radar.pbix
```

### Star schema

```text
dim_stations ──1:*──┐
                    │
dim_date ─────1:*── fact_train_stops
                    │
weather ──────1:*───┘   (joined on station_hour_key)
```

![Data model](images/data_model.png)

## Measures (DAX)

```dax
On Time % =
DIVIDE(
    COUNTROWS(FILTER(fact_train_stops, fact_train_stops[delay_min] < 6)),
    COUNTROWS(fact_train_stops)
)

Avg Delay =
AVERAGEX(
    FILTER(fact_train_stops, fact_train_stops[cancelled] = 0),
    fact_train_stops[delay_min]
)

Cancellation Rate =
DIVIDE(SUM(fact_train_stops[cancelled]), COUNTROWS(fact_train_stops))

Total Delay Hours =
DIVIDE(
    CALCULATE(SUM(fact_train_stops[delay_min]), fact_train_stops[cancelled] = 0),
    60
)
```

`Avg Delay` and `Total Delay Hours` exclude cancelled stops, so cancellations don't inflate the delay figures (they are tracked separately in `Cancellation Rate`).

## Dashboard: Overview

| KPI | Value |
|---|---|
| On-Time % (< 6 min) | **34.4%** |
| Avg Delay | **9.2 min** |
| Cancellation Rate | **1.03%** |
| Total Delay Hours | **≈ 12,300 h** |

**Visuals**

- **Daily Trend:** On-Time % vs. Avg Delay per day (dual axis).
- **Top Stations:** On-Time % by station. Hamburg Hbf leads with 56%.
- **Worst Stations:** Avg Delay by station. Frankfurt Hbf averages 15.6 min, about 1.8× the other hubs.

**Key insight:** delays are concentrated, not uniform. One hub (Frankfurt) drags its on-time rate down to ~3%, while the remaining stations cluster around 35%. Targeting the worst hub would move the network KPI more than spreading effort evenly.

## How to run

```powershell
python src/generate_weather.py
python src/generate_trains.py
python src/build_dataset.py
```

Then open `powerbi/db-delay-radar.pbix` in Power BI Desktop and click **Refresh**.

## Tech stack

Python (standard library: csv, random, argparse) · CSV star schema · Power BI Desktop · DAX · Git/GitHub

## Author

**Swetha Raj**, Data & Marketing Analyst · [Portfolio](https://datacraft-sr.github.io)
