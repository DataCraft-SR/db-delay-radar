import argparse
import csv
from datetime import date, datetime, timedelta
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
TRAIN_INPUT_COLUMNS = (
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
WEATHER_COLUMNS = (
    "station_hour_key",
    "station",
    "datetime",
    "temperature_2m",
    "precipitation",
    "snowfall",
    "wind_speed_10m",
    "wind_gusts_10m",
)
FACT_COLUMNS = (
    "train_stop_key",
    "train_name",
    "service_type",
    "station_key",
    "station_hour_key",
    "date_key",
    "hour",
    "delay_min",
    "cancelled",
    "platform_changed",
)
STATION_COLUMNS = ("station_key", "eva", "station", "city", "state")
DATE_COLUMNS = (
    "date_key",
    "date",
    "year",
    "quarter",
    "month",
    "month_name",
    "day",
    "day_of_week",
    "day_name",
    "is_weekend",
)
EXPECTED_DAYS = 90
EXPECTED_STATIONS = 10


def _read_csv(path: Path, required_columns: tuple[str, ...]) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as input_file:
        reader = csv.DictReader(input_file)
        if not reader.fieldnames or not set(required_columns).issubset(reader.fieldnames):
            expected = ", ".join(required_columns)
            raise ValueError(f"{path} must contain these columns: {expected}")
        return list(reader)


def _write_csv(
    path: Path, columns: tuple[str, ...], rows: list[dict[str, object]]
) -> None:
    with path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def _build_date_dimension(dates: list[date]) -> list[dict[str, object]]:
    rows = []
    for current_date in dates:
        rows.append(
            {
                "date_key": current_date.strftime("%Y%m%d"),
                "date": current_date.isoformat(),
                "year": current_date.year,
                "quarter": (current_date.month - 1) // 3 + 1,
                "month": current_date.month,
                "month_name": current_date.strftime("%B"),
                "day": current_date.day,
                "day_of_week": current_date.isoweekday(),
                "day_name": current_date.strftime("%A"),
                "is_weekend": int(current_date.weekday() >= 5),
            }
        )
    return rows


def build_dataset(
    stations_path: Path,
    train_stops_path: Path,
    weather_path: Path,
    output_dir: Path,
) -> tuple[int, int, int, int]:
    stations = _read_csv(stations_path, ("eva", "station", "city", "state"))
    if len(stations) != EXPECTED_STATIONS:
        raise ValueError(f"expected {EXPECTED_STATIONS} stations; found {len(stations)}")

    station_by_name = {row["station"]: row for row in stations}
    station_by_eva = {row["eva"]: row for row in stations}
    if len(station_by_name) != len(stations) or len(station_by_eva) != len(stations):
        raise ValueError(f"{stations_path} contains duplicate stations or EVA IDs")

    weather_rows = _read_csv(weather_path, WEATHER_COLUMNS)
    weather_by_station_hour: dict[tuple[str, date, int], str] = {}
    weather_dates: set[date] = set()
    for row in weather_rows:
        timestamp = datetime.fromisoformat(row["datetime"])
        key = (row["station"], timestamp.date(), timestamp.hour)
        if key in weather_by_station_hour:
            raise ValueError(f"{weather_path} contains duplicate station-hour: {key}")
        station = station_by_name.get(row["station"])
        if station is None:
            raise ValueError(f"weather record references unknown station: {row['station']}")
        expected_key = f"{station['eva']}_{timestamp.strftime('%Y%m%d%H')}"
        if row["station_hour_key"] != expected_key:
            raise ValueError(f"invalid station_hour_key for {key}")
        weather_by_station_hour[key] = row["station_hour_key"]
        weather_dates.add(timestamp.date())

    if len(weather_dates) != EXPECTED_DAYS:
        raise ValueError(f"expected {EXPECTED_DAYS} weather dates; found {len(weather_dates)}")
    ordered_dates = sorted(weather_dates)
    expected_dates = [
        ordered_dates[0] + timedelta(days=offset) for offset in range(EXPECTED_DAYS)
    ]
    if ordered_dates != expected_dates:
        raise ValueError(f"{weather_path} dates must be consecutive")

    expected_weather_keys = {
        (station_name, current_date, hour)
        for station_name in station_by_name
        for current_date in ordered_dates
        for hour in range(24)
    }
    if set(weather_by_station_hour) != expected_weather_keys:
        raise ValueError(f"{weather_path} must contain one record per station and hour")

    train_rows = _read_csv(train_stops_path, TRAIN_INPUT_COLUMNS)
    fact_rows: list[dict[str, object]] = []
    train_dates: set[date] = set()
    for index, row in enumerate(train_rows, start=1):
        current_date = date.fromisoformat(row["date"])
        hour = int(row["hour"])
        if not 0 <= hour <= 23:
            raise ValueError(f"invalid hour in train stop row {index}: {hour}")
        station = station_by_eva.get(row["eva"])
        if station is None or station["station"] != row["station"]:
            raise ValueError(f"station and EVA ID do not match in train stop row {index}")

        station_hour_key = weather_by_station_hour.get(
            (row["station"], current_date, hour)
        )
        if station_hour_key is None:
            raise ValueError(
                f"no matching weather record for train stop row {index}"
            )
        train_dates.add(current_date)
        fact_rows.append(
            {
                "train_stop_key": index,
                "train_name": row["train_name"],
                "service_type": row["service_type"],
                "station_key": row["eva"],
                "station_hour_key": station_hour_key,
                "date_key": current_date.strftime("%Y%m%d"),
                "hour": hour,
                "delay_min": row["delay_min"],
                "cancelled": row["cancelled"],
                "platform_changed": row["platform_changed"],
            }
        )

    if train_dates != weather_dates:
        raise ValueError("train stops and weather must cover the same dates")
    if not 50_000 <= len(fact_rows) <= 100_000:
        raise ValueError(f"expected 50,000-100,000 train stops; found {len(fact_rows)}")

    station_dimension = [
        {
            "station_key": row["eva"],
            "eva": row["eva"],
            "station": row["station"],
            "city": row["city"],
            "state": row["state"],
        }
        for row in stations
    ]
    date_dimension = _build_date_dimension(ordered_dates)

    output_dir.mkdir(parents=True, exist_ok=True)
    _write_csv(output_dir / "fact_train_stops.csv", FACT_COLUMNS, fact_rows)
    _write_csv(output_dir / "dim_stations.csv", STATION_COLUMNS, station_dimension)
    _write_csv(output_dir / "dim_date.csv", DATE_COLUMNS, date_dimension)
    _write_csv(output_dir / "weather.csv", WEATHER_COLUMNS, weather_rows)
    return len(fact_rows), len(station_dimension), len(date_dimension), len(weather_rows)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build fact, dimension, and weather tables from the raw CSV files."
    )
    parser.add_argument(
        "--stations",
        type=Path,
        default=PROJECT_ROOT / "config" / "stations.csv",
        help="Station master CSV (default: config/stations.csv)",
    )
    parser.add_argument(
        "--train-stops",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "train_stops.csv",
        help="Raw train-stop CSV (default: data/raw/train_stops.csv)",
    )
    parser.add_argument(
        "--weather",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "weather.csv",
        help="Raw hourly weather CSV (default: data/raw/weather.csv)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=PROJECT_ROOT / "data" / "processed",
        help="Processed data directory (default: data/processed)",
    )
    args = parser.parse_args()

    try:
        counts = build_dataset(
            args.stations,
            args.train_stops,
            args.weather,
            args.output_dir,
        )
    except ValueError as error:
        parser.error(str(error))

    fact_count, station_count, date_count, weather_count = counts
    print(
        f"Wrote {fact_count} fact rows, {station_count} stations, "
        f"{date_count} dates, and {weather_count} weather rows to {args.output_dir}"
    )


if __name__ == "__main__":
    main()
