"""Backend support endpoints for the web client."""
import json
import re
import urllib.parse
import urllib.request
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response

from backend.app.api.auth_dependencies import require_current_user
from backend.app.api.collections import Service
from backend.app.services.web_export_service import EXCEL_MIME, build_collection_excel

router = APIRouter(prefix="/api/v1", tags=["web support"], dependencies=[Depends(require_current_user)])
GEOCODING_URL = "https://geocoding-api.open-meteo.com/v1/search"


@router.get("/places")
def places(query: str = Query(..., min_length=2, max_length=100)):
    query = query.strip()
    if len(query) < 2:
        raise HTTPException(422, "Query must contain at least two characters.")
    params = urllib.parse.urlencode({"name": query, "count": 8, "language": "vi", "format": "json"})
    try:
        with urllib.request.urlopen(f"{GEOCODING_URL}?{params}", timeout=8) as response:
            payload = json.load(response)
    except (OSError, ValueError) as exc:
        raise HTTPException(502, "Không kết nối được dịch vụ tìm địa điểm. Vui lòng thử lại.") from exc
    if not isinstance(payload, dict) or payload.get("error"):
        raise HTTPException(502, "Dịch vụ tìm địa điểm trả về phản hồi không hợp lệ.")
    items = payload.get("results")
    if items is None:
        items = []
    if not isinstance(items, list):
        raise HTTPException(502, "Dịch vụ tìm địa điểm trả về phản hồi không hợp lệ.")
    results = []
    for item in items[:8]:
        if not isinstance(item, dict):
            continue
        try:
            latitude, longitude = float(item["latitude"]), float(item["longitude"])
        except (KeyError, TypeError, ValueError, OverflowError):
            continue
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            continue
        parts = dict.fromkeys(p for p in (item.get("name"), item.get("admin1"), item.get("country")) if isinstance(p, str) and p)
        results.append({
            "label": f"{', '.join(parts)} ({latitude:.4f}, {longitude:.4f})",
            "latitude": latitude, "longitude": longitude,
        })
    return {"places": results}


@router.get("/collections/{collection_id}/export.xlsx")
def export_collection(
    collection_id: str,
    s: Service,
    variables: Annotated[list[str] | None, Query()] = None,
    latitude: float | None = None,
    longitude: float | None = None,
    start: str | None = None,
    end: str | None = None,
    frequency: Literal["hourly", "daily", "monthly", "yearly"] = "hourly",
    aggregation: Literal["auto", "mean", "min", "max", "sum"] = "auto",
):
    try:
        payloads = [
            s.query(collection_id, "timeseries", variable, latitude, longitude, start, end, frequency, aggregation)
            for variable in dict.fromkeys(variables or [None])
        ]
    except LookupError as exc:
        raise HTTPException(404, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    filename_id = re.sub(r"[^A-Za-z0-9_-]", "_", collection_id)
    return Response(
        build_collection_excel(payloads), media_type=EXCEL_MIME,
        headers={"Content-Disposition": f'attachment; filename="collection_{filename_id}.xlsx"'},
    )
