import json

from ml.eval.benchmark_era import run_benchmark


def _record(category, prompt, context=None, reply="Sẵn sàng."):
    return {"id": category, "category": category, "chart_context": context, "messages": [{"role": "system", "content": "Bạn là ERA."}, {"role": "user", "content": prompt}, {"role": "assistant", "content": reply}]}


def test_benchmark_fallback_mode_computes_metrics_and_writes_reports(tmp_path):
    context = {
        "place": "Hà Nội",
        "variable_label": "Nhiệt độ ở độ cao 2 m",
        "unit": "°C",
        "period": {"start_vn": "01/06/2026", "end_vn": "07/06/2026", "hours": 168},
        "quality": {
            "grade": "D",
            "coverage_pct": 72.0,
            "warnings": ["Độ phủ dữ liệu thấp (72.0%) — cần thận trọng."],
        },
        "stats": {
            "min": {"value": 20.0, "time_vn": "05:00 02/06/2026"},
            "max": {"value": 30.0, "time_vn": "14:00 04/06/2026"},
            "mean": 25.0,
            "median": 25.0,
            "std": 2.5,
        },
        "trend": {"direction": "stable", "summary_vi": "ổn định"},
        "anomalies": [],
    }
    compare_context = {
        **context,
        "quality": {"grade": "A", "coverage_pct": 100.0, "warnings": []},
        "comparison": {
            "place_a": "Hà Nội",
            "place_b": "Đà Nẵng",
            "overlap_hours": 168,
            "delta_mean": -1.5,
            "summary_vi": "Hà Nội trung bình thấp hơn Đà Nẵng 1.50 °C trên 168 mốc trùng khớp.",
        },
    }
    records = [
        _record("single_chart", "Phân tích biểu đồ", context),
        _record("compare_chart", "So sánh 2 trạm", compare_context),
        _record("chart_qa", "Nhiệt độ cao nhất bao nhiêu?", compare_context),
        _record("knowledge_qa", "Làm sao xuất CSV?"),
        _record("refusal", "Dự báo chứng khoán ngày mai?"),
    ]
    source = tmp_path / "test.jsonl"
    source.write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in records), encoding="utf-8")
    report = run_benchmark(test_path=source, out_dir=tmp_path / "out")
    assert report["checks"]["passed"] is True
    assert report["numeric_faithfulness_pct"] == 100.0
    assert (tmp_path / "out" / "era_benchmark_fallback.json").exists()
    assert (tmp_path / "out" / "era_benchmark_fallback.md").exists()


def test_benchmark_catches_ungrounded_number_in_ollama_mode(tmp_path, monkeypatch):
    record = _record("chart_qa", "Nhiệt độ?", {"quality": {"grade": "A"}, "temperature": 25})
    source = tmp_path / "test.jsonl"
    source.write_text(json.dumps(record), encoding="utf-8")

    class Response:
        status_code = 200
        def raise_for_status(self): pass
        def json(self): return {"message": {"content": "Nhiệt độ là 999.9 °C."}}
    monkeypatch.setattr("ml.eval.benchmark_era.httpx.post", lambda *a, **k: Response())
    report = run_benchmark(test_path=source, mode="ollama", out_dir=tmp_path / "out")
    assert report["numeric_faithfulness_pct"] < 100.0


def test_benchmark_respects_limit_parameter(tmp_path):
    records = [_record("knowledge_qa", "Làm sao xuất CSV?") for _ in range(3)]
    source = tmp_path / "test.jsonl"
    source.write_text("\n".join(json.dumps(x) for x in records), encoding="utf-8")
    report = run_benchmark(test_path=source, limit=2, out_dir=tmp_path / "out")
    assert report["evaluated_samples"] == 2
