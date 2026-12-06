from datetime import date
from types import SimpleNamespace
import pytest
import requests

from backend.app.domain.schemas import Location
from backend.app.providers.cds_retry import (
    CDSTransientError,
    retrieve_with_retry,
    retryable,
)
from backend.app.providers.errors import ClimateDataError
from backend.app.providers.open_meteo import OpenMeteoProvider


def _http_error(status: int):
    err = requests.HTTPError(f"HTTP {status}")
    err.response = SimpleNamespace(status_code=status)
    return err


def test_cds_retryable_classification():
    for code in (408, 429, 500, 502, 503, 504):
        assert retryable(_http_error(code)) is True
    assert retryable(CDSTransientError()) is True
    assert retryable(requests.Timeout("slow")) is True
    assert retryable(requests.ConnectionError("reset")) is True

    for code in (400, 401, 403, 404):
        assert retryable(_http_error(code)) is False
    assert retryable(requests.exceptions.SSLError("bad cert")) is False
    assert retryable(ValueError("bad payload")) is False


def test_retrieve_with_retry_backs_off_and_succeeds():
    attempts = 0
    sleeps = []

    class FlakyClient:
        def retrieve(self, dataset, request, target):
            nonlocal attempts
            attempts += 1
            if attempts < 3:
                raise CDSTransientError(SimpleNamespace(status_code=503))

    settings = SimpleNamespace(cds_max_attempts=4, cds_retry_base_seconds=2)
    retrieve_with_retry(FlakyClient(), "era5", {}, "out.nc", settings, sleep=sleeps.append)

    assert attempts == 3
    assert sleeps == [2, 4]


def test_retrieve_with_retry_does_not_retry_fatal_errors_and_respects_cap():
    calls = 0

    class FatalClient:
        def retrieve(self, dataset, request, target):
            nonlocal calls
            calls += 1
            raise requests.exceptions.SSLError("cert mismatch")

    settings = SimpleNamespace(cds_max_attempts=3, cds_retry_base_seconds=1)
    with pytest.raises(requests.exceptions.SSLError):
        retrieve_with_retry(FatalClient(), "era5", {}, "out.nc", settings, sleep=lambda _: None)
    assert calls == 1

    # Exhausts max_attempts on transient error and caps sleep at 30s
    sleeps = []

    class AlwaysDownClient:
        def retrieve(self, dataset, request, target):
            raise requests.Timeout("timeout")

    settings_high = SimpleNamespace(cds_max_attempts=3, cds_retry_base_seconds=20)
    with pytest.raises(requests.Timeout):
        retrieve_with_retry(AlwaysDownClient(), "era5", {}, "out.nc", settings_high, sleep=sleeps.append)
    assert sleeps == [20, 30]


def test_open_meteo_provider_rejects_area_and_out_of_range_dates():
    settings = SimpleNamespace(
        era5_dataset="reanalysis-era5-single-levels",
        era5_land_dataset="reanalysis-era5-land",
        open_meteo_dataset="open_meteo_gfs",
    )
    provider = OpenMeteoProvider(settings=settings, repository=None)

    with pytest.raises(ClimateDataError, match="một tọa độ"):
        provider.download_area("2m_temperature", None, date(2026, 5, 1), date(2026, 5, 2), "hourly")

    with pytest.raises(ClimateDataError, match="5 năm"):
        provider._fetch(Location(latitude=10.8, longitude=106.7), date(2010, 1, 1), date(2010, 1, 2))
