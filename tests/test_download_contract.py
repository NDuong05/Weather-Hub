from datetime import date

import pytest
from pydantic import ValidationError

from backend.app.domain.schemas import DownloadRequest


def payload(**updates):
    return dict(variable='2m_temperature', all_variables=True, source='open_meteo',
                location={'latitude': 16.06778, 'longitude': 108.22083},
                start_date='2026-12-03', end_date='2026-12-04',
                requested_start='2026-12-04T00:00:00+07:00',
                requested_end='2026-12-04T23:00:00+07:00', request_timezone='UTC+7') | updates


def test_collect_all_preserves_vietnam_interval():
    request = DownloadRequest(**payload())
    assert request.all_variables is True
    assert request.start_date == date(2026, 12, 3)
    assert request.requested_start.utcoffset().total_seconds() == 7 * 3600


@pytest.mark.parametrize('updates', [
    {'start_date': '2026-12-04'},
    {'end_date': '2026-12-02'},
    {'requested_end': None},
    {'requested_start': '2026-12-04T00:00:00Z'},
    {'requested_start': '2026-12-04T00:30:00+07:00'},
    {'location': None},
    {'location': {'latitude': 91, 'longitude': 108}},
])
def test_rejects_invalid_download_contract(updates):
    with pytest.raises(ValidationError):
        DownloadRequest(**payload(**updates))


def test_manual_coordinates_do_not_keep_stale_city_label():
    request = DownloadRequest(**payload(place_name='Đà Nẵng', selected_place={'latitude': 10, 'longitude': 106}))
    assert request.place_name is None
