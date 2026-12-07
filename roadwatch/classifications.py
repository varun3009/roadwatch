"""Stable categories for saved hazards and their weather estimates."""
import re
from enum import StrEnum

from .datasets import normalize_hazard


class HazardType(StrEnum):
    POTHOLE = "Pothole"
    LONGITUDINAL_CRACK = "Longitudinal crack"
    TRANSVERSE_CRACK = "Transverse crack"
    ALLIGATOR_CRACK = "Alligator crack"
    CRACK = "Crack"
    BUMP = "Bump"
    DEBRIS = "Debris"
    FLOODING = "Flooding"
    OTHER = "Other"
    UNKNOWN = "Unknown"


class WeatherCondition(StrEnum):
    CLEAR = "Clear"
    PARTLY_CLOUDY = "Partly cloudy"
    OVERCAST = "Overcast"
    FOG = "Fog"
    DRIZZLE = "Drizzle"
    RAIN = "Rain"
    FREEZING_PRECIPITATION = "Freezing precipitation"
    SNOW = "Snow"
    THUNDERSTORM = "Thunderstorm"
    UNKNOWN = "Unknown"


_CRACK_TYPES = {
    "longitudinal": HazardType.LONGITUDINAL_CRACK,
    "transverse": HazardType.TRANSVERSE_CRACK,
    "alligator": HazardType.ALLIGATOR_CRACK,
}
_HAZARD_ALIASES = {
    "pothole": HazardType.POTHOLE, "bump": HazardType.BUMP, "crack": HazardType.CRACK,
    "road_debris": HazardType.DEBRIS, "debris": HazardType.DEBRIS,
    "waterlogging": HazardType.FLOODING, "flooding": HazardType.FLOODING,
}
_UNKNOWN = {"", "unknown", "unavailable", "n_a", "na", "none", "null", "undefined"}


def hazard_category(record):
    fallback = HazardType.UNKNOWN
    for label in (record.get("class_name"), record.get("hazard_type")):
        if not isinstance(label, str):
            continue
        compact = re.sub(r"[^a-z0-9]+", "", label.casefold())
        subtype = _CRACK_TYPES.get(compact.removesuffix("cracks").removesuffix("crack"))
        if subtype is not None:
            return subtype
        normalized = normalize_hazard(label)
        if normalized in _HAZARD_ALIASES:
            return _HAZARD_ALIASES[normalized]
        if normalized not in _UNKNOWN:
            fallback = HazardType.OTHER
    return fallback
