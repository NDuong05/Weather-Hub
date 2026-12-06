"""Source variable metadata for collection clients."""
from fastapi import APIRouter

from backend.app.domain.open_meteo_variables import VARIABLES

router = APIRouter(prefix="/api/v1/sources", tags=["sources"])


@router.get("/open_meteo/variables")
def open_meteo_variables():
    return {"variables": [
        {"variable": name, "label": spec.label,
         "unit": "°C" if spec.unit == "K" else spec.unit,
         "upstream_field": spec.field}
        for name, spec in VARIABLES.items()
    ]}
