from datetime import datetime
from io import BytesIO

import pytest
from openpyxl import load_workbook

from backend.app.domain.schemas import AggregationRequest, TimeSeriesResponse
from backend.app.services.aggregation import aggregate_series, resolve_aggregation
from backend.app.services.web_export_service import build_collection_excel


def test_excel_unions_timestamps_and_keeps_untrusted_text_literal():
    payloads = [
        {'variable': '=HYPERLINK("https://invalid")', 'unit': '=1+1', 'place_name': '=2+2',
         'source': '=3+3', 'data': [{'time': '2026-01-01T00:00:00Z', 'value': 2}]},
        {'variable': 'pressure_msl', 'unit': 'hPa',
         'data': [{'time': '2026-01-01T01:00:00Z', 'value': 1000}]},
    ]
    workbook = load_workbook(BytesIO(build_collection_excel(payloads)), data_only=False)
    data, summary = workbook['Du_lieu'], workbook['Thong_ke']
    assert data.max_row == 3 and data.max_column == 3
    assert data.cell(2, 1).value == datetime(2026, 1, 1, 7)
    assert [data.cell(2, c).value for c in (2, 3)] == [2, None]
    assert [data.cell(3, c).value for c in (2, 3)] == [None, 1000]
    assert summary.max_row == 3
    for sheet in workbook:
        for row in sheet:
            for cell in row:
                assert cell.data_type != 'f'
    assert summary.cell(2, 8).value == '=2+2'


@pytest.mark.parametrize('variable,values,expected', [
    ('pressure_msl', [1000, 1020], 1010),
    ('showers', [1, 2], 3),
    ('wind_direction', [350, 10], 0),
])
def test_partial_aggregation_and_coverage(variable, values, expected):
    request = AggregationRequest(variable=variable, location={'latitude': 0, 'longitude': 0},
        start='2026-01-01T00:00:00Z', end='2026-01-01T02:00:00Z', frequency='daily')
    series = TimeSeriesResponse(variable=variable, unit='unit', location=request.location, data=[
        {'time': '2026-01-01T00:00:00Z', 'value': values[0]},
        {'time': '2026-01-01T02:00:00Z', 'value': values[1]},
    ])
    result = aggregate_series(series, request, resolve_aggregation(variable, 'auto')).data[0]
    assert result.value == pytest.approx(expected, abs=1e-5)
    assert result.count == 2 and result.expected_count == 3
    assert result.coverage == pytest.approx(2 / 3, abs=1e-6)
    assert result.partial_period and not result.complete
