"""Hourly weather estimates for saved hazards with a known place and time."""
import csv
from datetime import UTC, datetime, timedelta
from itertools import islice
from math import isfinite
from pathlib import Path

import httpx

from .classifications import WeatherCondition
from .comma_dataset import _read_numpy


WEATHER_CODES = {
    0: WeatherCondition.CLEAR,
    1: WeatherCondition.PARTLY_CLOUDY, 2: WeatherCondition.PARTLY_CLOUDY,
    3: WeatherCondition.OVERCAST,
    **dict.fromkeys((45, 48), WeatherCondition.FOG),
    **dict.fromkeys((51, 53, 55), WeatherCondition.DRIZZLE),
    **dict.fromkeys((56, 57, 66, 67), WeatherCondition.FREEZING_PRECIPITATION),
    **dict.fromkeys((61, 63, 65, 80, 81, 82), WeatherCondition.RAIN),
    **dict.fromkeys((71, 73, 75, 77, 85, 86), WeatherCondition.SNOW),
    **dict.fromkeys((95, 96, 99), WeatherCondition.THUNDERSTORM),
}


def _parse_time(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value)
        return stamp.replace(tzinfo=stamp.tzinfo or UTC).astimezone(UTC)
    except (ValueError, OverflowError):
        return None


def _number(value):
    return isinstance(value, (float, int)) and not isinstance(value, bool) and isfinite(value)


def _roadsens_start(root, recording_id):
    # The original sensor CSV stores Unix nanoseconds alongside elapsed seconds.
    # Check the inferred start against several rows before using it.
    try:
        raw = (root / "Raw Data").resolve()
        recording = (raw / str(recording_id)).resolve()
        if recording.parent != raw:
            return None
        with (recording / "Accelerometer.csv").open(encoding="utf-8-sig", newline="") as stream:
            starts = [int(row["time"]) / 1e9 - float(row["seconds_elapsed"])
                      for row in islice(csv.DictReader(stream), 5)]
        if len(starts) >= 2 and max(starts) - min(starts) < 0.1:
            start = datetime.fromtimestamp(starts[0], UTC)
            if 2000 <= start.year and start <= datetime.now(UTC):
                return start
    except (OSError, ValueError, KeyError, TypeError, OverflowError, RuntimeError, csv.Error):
        pass
    return None


def _comma_start(root, session):
    source = (session or {}).get("source_path")
    if not source:
        return None
    try:
        segment = Path(source).resolve().parent
        if not segment.is_relative_to((root / "datasets" / "comma2k19").resolve()):
            return None
        for name in ("global_pose", "global_pos"):
            try:
                timestamps = _read_numpy(segment / name, "frame_gps_times")
                if timestamps.ndim != 2 or timestamps.shape[1] != 2 or not len(timestamps):
                    continue
                week, seconds = (float(value) for value in timestamps[0])
                if not (week.is_integer() and 1900 <= week <= 2200 and 0 <= seconds < 604800):
                    continue
                # GPS was 18 seconds ahead of UTC during the comma2k19 recordings.
                start = datetime(1980, 1, 6, tzinfo=UTC) + timedelta(weeks=int(week), seconds=seconds - 18)
                if 2017 <= start.year <= 2019:
                    return start
            except (OSError, ValueError, EOFError):
                continue
    except (OSError, RuntimeError, ValueError):
        pass
    return None


def _capture_time(root, store, hazard, starts):
    if hazard.get("source_type") in ("camera", "stream"):
        return _parse_time(hazard.get("created_at")), "live"
    dataset = hazard.get("dataset_id")
    if dataset == "roadsens":
        # Live and replay processing save this value on the RoadSens sensor clock.
        elapsed = hazard.get("first_seen_s")
        if _number(elapsed) and abs(elapsed) < 7 * 86400:
            identity = str(hazard.get("recording_id"))
            key = (dataset, identity)
            if key not in starts:
                starts[key] = _roadsens_start(root, identity)
            if starts[key]:
                return starts[key] + timedelta(seconds=elapsed), "recording"
    if dataset == "comma2k19":
        elapsed = hazard.get("first_video_time_s", hazard.get("first_seen_s"))
        if _number(elapsed) and 0 <= elapsed < 7 * 86400:
            session_id = hazard.get("session_id")
            key = (dataset, session_id)
            if key not in starts:
                starts[key] = _comma_start(root, store.session(session_id))
            if starts[key]:
                return starts[key] + timedelta(seconds=elapsed), "recording"
    return None, None


def _weather_slot(hazard, stamp):
    if stamp is None or stamp.year < 1940 or stamp > datetime.now(UTC):
        return None
    latitude, longitude = hazard.get("latitude"), hazard.get("longitude")
    if not (_number(latitude) and _number(longitude) and -90 <= latitude <= 90 and -180 <= longitude <= 180):
        return None
    # Weather models cover a grid. Round the location before requesting or caching it.
    return round(latitude, 2) or 0.0, round(longitude, 2) or 0.0, stamp.replace(minute=0, second=0, microsecond=0)


def _day_key(slot):
    latitude, longitude, hour = slot
    return f"{latitude:.2f},{longitude:.2f},{hour.date()}"


def _hour_key(slot):
    return slot[2].strftime("%Y-%m-%dT%H:%M")


def enrich_hazards(root, store, hazards):
    starts = {}
    times = [_capture_time(root, store, hazard, starts) for hazard in hazards]
    slots = [_weather_slot(hazard, stamp) for hazard, (stamp, _) in zip(hazards, times)]
    days = store.weather_days([_day_key(slot) for slot in slots if slot])
    result = []
    for hazard, (stamp, basis), slot in zip(hazards, times, slots):
        detected = stamp or _parse_time(hazard.get("created_at"))
        row = {**hazard, "detected_at": detected.isoformat() if detected else None,
               "detection_time_basis": basis or ("logged" if detected else None),
               "weather": None, "weather_status": "unavailable"}
        if slot:
            day = days.get(_day_key(slot), {})
            hour = _hour_key(slot)
            if hour not in day:
                row["weather_status"] = "pending"
            else:
                row["weather"] = day[hour]
                if row["weather"]:
                    row["weather_status"] = "available"
        result.append(row)
    return result


def _fetch_day(slot):
    latitude, longitude, hour = slot
    day = hour.date()
    now = datetime.now(UTC)
    if (now.date() - day).days >= 10:
        url = "https://archive-api.open-meteo.com/v1/archive"
    else:
        url = "https://api.open-meteo.com/v1/forecast"
    response = httpx.get(url, params={
        "latitude": latitude, "longitude": longitude, "start_date": day.isoformat(), "end_date": day.isoformat(),
        "hourly": "weather_code,temperature_2m", "timezone": "GMT",
    }, timeout=5)
    response.raise_for_status()
    hourly = response.json()["hourly"]
    # A lookup earlier today can return a forecast for later hours. Fetch those
    # hours again once an observation exists at that time.
    elapsed_hours = now.hour + 1 if day == now.date() else 24
    result = {f"{day}T{hour_index:02d}:00": None for hour_index in range(elapsed_hours)}
    for at, code, temperature in zip(hourly["time"], hourly["weather_code"], hourly["temperature_2m"], strict=True):
        if not isinstance(at, str) or at not in result:
            continue
        condition = WEATHER_CODES.get(code, WeatherCondition.UNKNOWN) if _number(code) else WeatherCondition.UNKNOWN
        degrees = temperature if _number(temperature) else None
        if condition != WeatherCondition.UNKNOWN or degrees is not None:
            result[at] = {"condition": condition, "temperature_c": degrees,
                          "time_utc": at + ":00Z", "source": "Open-Meteo"}
    return result


def load_hazard_weather(root, store, hazard):
    stamp, _ = _capture_time(root, store, hazard, {})
    slot = _weather_slot(hazard, stamp)
    if slot:
        key = _day_key(slot)
        if _hour_key(slot) not in store.weather_days([key]).get(key, {}):
            store.save_weather_day(key, _fetch_day(slot))
    return enrich_hazards(root, store, [hazard])[0]
