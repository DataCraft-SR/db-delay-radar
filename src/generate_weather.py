import argparse
import csv
import math
import random
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]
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
HOURS_PER_DAY = 24
DEFAULT_DAYS = 90


def _weather_values(
    timestamp: datetime, daily_offset: float, rng: random.Random
) -> tuple[float, float, float, float, float]:
    day = timestamp.date()
    day_of_year = day.timetuple().tm_yday
    seasonal_average = 10 + 10 * math.cos(2 * math.pi * (day_of_year - 200) / 365.25)
    hourly_cycle = 3.5 * math.cos(2 * math.pi * (timestamp.hour - 15) / HOURS_PER_DAY)
    temperature = round(
        min(38, max(-15, seasonal_average + daily_offset + hourly_cycle + rng.gauss(0, 1.3))),
        1,
    )

    precipitation = round(rng.uniform(0.1, 3.5), 1) if rng.random() < 0.025 else 0.0
    snowfall = round(precipitation / 10, 2) if precipitation and temperature <= 1 else 0.0
    wind_speed = round(min(60, max(0, rng.gauss(15, 8))), 1)
    wind_gusts = round(min(100, wind_speed + rng.uniform(0, 20)), 1)
    return temperature, precipitation, snowfall, wind_speed, wind_gusts


def generate_weather(
    stations_path: Path,
    output_path: Path,
    start_date: date,
    end_date: date,
    seed: int = 42,
) -> int:
    if start_date > end_date:
        raise ValueError("start date must be on or before end date")

    with stations_path.open(encoding="utf-8", newline="") as stations_file:
        reader = csv.DictReader(stations_file)
        required_columns = {"eva", "station"}
        if not reader.fieldnames or not required_columns.issubset(reader.fieldnames):
            raise ValueError(
                f"{stations_path} must contain 'eva' and 'station' columns"
            )
        stations = [
            (row["eva"].strip(), row["station"].strip())
            for row in reader
            if row.get("eva", "").strip() and row.get("station", "").strip()
        ]

    if not stations:
        raise ValueError(f"{stations_path} contains no stations with EVA IDs and names")

    rng = random.Random(seed)
    day_count = (end_date - start_date).days + 1
    output_path.parent.mkdir(parents=True, exist_ok=True)

    with output_path.open("w", encoding="utf-8", newline="") as output_file:
        writer = csv.DictWriter(output_file, fieldnames=WEATHER_COLUMNS)
        writer.writeheader()
        for station_id, station_name in stations:
            for offset in range(day_count):
                current_date = start_date + timedelta(days=offset)
                daily_offset = rng.gauss(0, 3.5)
                for hour in range(HOURS_PER_DAY):
                    timestamp = datetime.combine(
                        current_date, time(hour=hour), tzinfo=timezone.utc
                    )
                    (
                        temperature,
                        precipitation,
                        snowfall,
                        wind_speed,
                        wind_gusts,
                    ) = _weather_values(timestamp, daily_offset, rng)
                    writer.writerow(
                        {
                            "station_hour_key": (
                                f"{station_id}_{timestamp.strftime('%Y%m%d%H')}"
                            ),
                            "station": station_name,
                            "datetime": timestamp.isoformat(timespec="seconds"),
                            "temperature_2m": temperature,
                            "precipitation": precipitation,
                            "snowfall": snowfall,
                            "wind_speed_10m": wind_speed,
                            "wind_gusts_10m": wind_gusts,
                        }
                    )

    return len(stations) * day_count * HOURS_PER_DAY


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Generate synthetic hourly weather records for each station."
    )
    parser.add_argument(
        "--start-date",
        type=date.fromisoformat,
        help="First date to generate (inclusive); defaults to the start of the last 90 days",
    )
    parser.add_argument(
        "--end-date",
        type=date.fromisoformat,
        help="Last date to generate (inclusive); defaults to today",
    )
    parser.add_argument(
        "--stations",
        type=Path,
        default=PROJECT_ROOT / "config" / "stations.csv",
        help="Station master CSV (default: config/stations.csv)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data" / "raw" / "weather.csv",
        help="Output CSV (default: data/raw/weather.csv)",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    if (args.start_date is None) != (args.end_date is None):
        parser.error("--start-date and --end-date must be provided together")

    end_date = args.end_date or datetime.now(timezone.utc).date()
    start_date = args.start_date or end_date - timedelta(days=DEFAULT_DAYS - 1)

    try:
        row_count = generate_weather(
            args.stations,
            args.output,
            start_date,
            end_date,
            args.seed,
        )
    except ValueError as error:
        parser.error(str(error))

    print(f"Wrote {row_count} weather records to {args.output}")


if __name__ == "__main__":
    main()
