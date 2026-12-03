import argparse
import csv
import random
from datetime import date, datetime, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRAIN_COLUMNS = (
    "train_name",
    "service_type",
    "station",
    "eva",
    "date",
    "hour",
    "delay_min",
    "cancelled",
    "platform_changed",
)
WEATHER_COLUMNS = ("station", "datetime", "precipitation", "snowfall")
SERVICE_TYPES = ("ICE", "IC", "RE", "RB", "S-Bahn")
SERVICE_WEIGHTS = (0.15, 0.1, 0.35, 0.25, 0.15)
STOPS_PER_DAY = 900
EXPECTED_DAYS = 90
EXPECTED_STATIONS = 10
HEAVY_RAIN_MM = 2.0
RUSH_HOURS = {7, 8, 16, 17, 18}


def load_stations(stations_path: Path) -> list[dict[str, str]]:
    with stations_path.open(encoding="utf-8", newline="") as stations_file:
        reader = csv.DictReader(stations_file)
        required_columns = {"eva", "station"}
        if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
            raise ValueError(
                f"{stations_path} must contain 'eva' and 'station' columns"
            )
        stations = [
            {"eva": row["eva"].strip(), "station": row["station"].strip()}
            for row in reader
            if row.get("eva", "").strip() and row.get("station", "").strip()
        ]

    station_names = [station["station"] for station in stations]
    station_ids = [station["eva"] for station in stations]
    if len(stations) != EXPECTED_STATIONS:
        raise ValueError(f"expected {EXPECTED_STATIONS} stations; found {len(stations)}")
    if len(set(station_names)) != len(stations) or len(set(station_ids)) != len(stations):
        raise ValueError(f"{stations_path} contains duplicate stations or EVA IDs")
    return stations


def load_weather(
    weather_path: Path, station_names: set[str]
) -> tuple[dict[tuple[str, date, int], dict[str, float]], list[date]]:
    weather_by_hour: dict[tuple[str, date, int], dict[str, float]] = {}
    dates: set[date] = set()

    with weather_path.open(encoding="utf-8", newline="") as weather_file:
        reader = csv.DictReader(weather_file)
        if not reader.fieldnames or not set(WEATHER_COLUMNS).issubset(reader.fieldnames):
            raise ValueError(
                f"{weather_path} must contain station, datetime, precipitation, and snowfall columns"
            )

        for row in reader:
            timestamp = datetime.fromisoformat(row["datetime"])
            key = (row["station"], timestamp.date(), timestamp.hour)
            if key in weather_by_hour:
                raise ValueError(f"{weather_path} contains duplicate weather hour: {key}")
            weather_by_hour[key] = {
                "precipitation": float(row["precipitation"]),
                "snowfall": float(row["snowfall"]),
            }
            dates.add(timestamp.date())

    if not weather_by_hour:
        raise ValueError(f"{weather_path} contains no weather records")

    ordered_dates = sorted(dates)
    if len(ordered_dates) != EXPECTED_DAYS:
        raise ValueError(f"expected {EXPECTED_DAYS} weather dates; found {len(ordered_dates)}")
    expected_dates = [
        ordered_dates[0] + timedelta(days=offset) for offset in range(EXPECTED_DAYS)
    ]
    if ordered_dates != expected_dates:
        raise ValueError(f"{weather_path} dates must be consecutive")

    weather_stations = {key[0] for key in weather_by_hour}
    if weather_stations != station_names:
        raise ValueError("weather stations do not match the station master data")
    expected_hours = EXPECTED_DAYS * 24 * EXPECTED_STATIONS
    if len(weather_by_hour) != expected_hours:
        raise ValueError(
            f"expected {expected_hours} unique station-hours; found {len(weather_by_hour)}"
        )

    return weather_by_hour, ordered_dates


def _delay_for_stop(
    station_name: str,
    hour: int,
    weather: dict[str, float],
    rng: random.Random,
) -> int:
    base_delay = {
        "Frankfurt Hbf": 12,
        "Hamburg Hbf": 1,
    }.get(station_name, 5)
    delay = max(0, round(rng.gauss(base_delay, 4)))

    if hour in RUSH_HOURS:
        delay += rng.randint(5, 15)

    if weather["snowfall"] > 0:
        delay += rng.randint(10, 25)
    elif weather["precipitation"] >= HEAVY_RAIN_MM:
        delay += rng.randint(5, 15)

    return delay


def generate_trains(
    stations_path: Path,
    weather_path: Path,
    output_path: Path,
    stops_per_day: int = STOPS_PER_DAY,
    seed: int = 42,
) -> int:
    if not 700 <= stops_per_day <= 1200:
        raise ValueError("stops per day must be between 700 and 1200")

    stations = load_stations(stations_path)
    station_names = {station["station"] for station in stations}
    weather_by_hour, dates = load_weather(weather_path, station_names)
    rng = random.Random(seed)
    hour_weights = [2 if hour in RUSH_HOURS else 1 for hour in range(24)]
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=TRAIN_COLUMNS)
        writer.writeheader()

        for current_date in dates:
            for _ in range(stops_per_day):
                station = rng.choice(stations)
                hour = rng.choices(range(24), weights=hour_weights, k=1)[0]
                weather = weather_by_hour[(station["station"], current_date, hour)]
                delay = _delay_for_stop(station["station"], hour, weather, rng)
                cancelled = int(rng.random() < 0.01)
                platform_changed = int(rng.random() < 0.06)
                if cancelled:
                    delay += rng.randint(30, 90)

                service_type = rng.choices(
                    SERVICE_TYPES, weights=SERVICE_WEIGHTS, k=1
                )[0]
                train_name = f"{service_type} {rng.randint(1, 9999):04d}"
                writer.writerow(
                    {
                        "train_name": train_name,
                        "service_type": service_type,
                        "station": station["station"],
                        "eva": station["eva"],
                        "date": current_date.isoformat(),
                        "hour": hour,
                        "delay_min": delay,
                        "cancelled": cancelled,
                        "platform_changed": platform_changed,
                    }
                )

    return len(dates) * stops_per_day


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic train-stop delays using station and weather effects."
    )
    parser.add_argument(
        "--stations",
        type=Path,
        default=PROJECT_ROOT / "config" / "stations.csv",
        help="Station master CSV (default: config/stations.csv)",
    )
    parser.add_argument(
        "--weather",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "weather.csv",
        help="Hourly weather CSV (default: data/raw/weather.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "train_stops.csv",
        help="Output CSV (default: data/raw/train_stops.csv)",
    )
    parser.add_argument(
        "--stops-per-day",
        type=int,
        default=STOPS_PER_DAY,
        help="Stops to generate per day (700-1200; default: 900)",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    try:
        row_count = generate_trains(
            args.stations,
            args.weather,
            args.output,
            args.stops_per_day,
            args.seed,
        )
    except ValueError as error:
        parser.error(str(error))

    print(f"Wrote {row_count} train stops to {args.output}")


if __name__ == "__main__":
    main()
