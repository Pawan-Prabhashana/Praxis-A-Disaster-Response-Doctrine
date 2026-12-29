"""ORM model registry.

Importing every model here ensures ``Base.metadata`` is fully populated (for
Alembic and for relationship resolution) whenever ``app.models`` is imported.
"""

from __future__ import annotations

from app.db.base import Base
from app.models.admin_region import AdminRegion
from app.models.after_action import AfterAction
from app.models.brief import Brief
from app.models.data_source import DataSource
from app.models.district_daily_weather import DistrictDailyWeather
from app.models.district_static_features import DistrictStaticFeatures
from app.models.hazard_layer import HazardLayer
from app.models.impact_record import ImpactRecord
from app.models.incident import Incident
from app.models.playbook import Playbook
from app.models.river import DischargeForecast, RiverPoint
from app.models.road import RoadClosure, RoadSegment
from app.models.scenario import Scenario
from app.models.shelter import Shelter
from app.models.stress_run import StressRun
from app.models.weather import WeatherReading

__all__ = [
    "Base",
    "AdminRegion",
    "AfterAction",
    "Brief",
    "DataSource",
    "DischargeForecast",
    "DistrictDailyWeather",
    "DistrictStaticFeatures",
    "HazardLayer",
    "ImpactRecord",
    "Incident",
    "Playbook",
    "RiverPoint",
    "RoadClosure",
    "RoadSegment",
    "Scenario",
    "Shelter",
    "StressRun",
    "WeatherReading",
]
