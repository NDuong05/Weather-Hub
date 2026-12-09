import json
from pathlib import Path

from ml.validate_dataset import validate_dataset_dir, validate_sample


def _record(reply="Nhiệt độ đạt 24.0 °C vào lúc 14:00 UTC+7.", grade="A"):
    return {
        "id": "sample-1", "category": "single_chart", "split": "train", "window_key": "w1",
        "chart_context": {"temperature": 24.0, "timestamp": "14:00", "quality": {"grade": grade}},
        "messages": [
            {"role": "system", "content": "Bạn là trợ lý thời tiết."},
            {"role": "user", "content": "Nhiệt độ ngày 2026-07-12 là bao nhiêu?"},
            {"role": "assistant", "content": reply},
        ],
    }


def test_validate_sample_passes_faithful_single_chart():
    assert validate_sample(_record()) == []


def test_validate_sample_catches_fabricated_number():
    issues = validate_sample(_record("Nhiệt độ đạt 99.9 °C."))
    assert any(issue.startswith("ungrounded_number:99.9") for issue in issues)


def test_validate_sample_catches_missing_coverage_warning_on_grade_d():
    assert "missing_coverage_warning" in validate_sample(_record(grade="D"))


def test_validate_sample_catches_overly_long_reply():
    issues = validate_sample(_record(" ".join(["từ"] * 381)))
    assert "too_long" in issues


def test_validate_dataset_dir_detects_train_test_window_leakage(tmp_path):
    train = _record()
    test = _record()
    test["split"] = "test"
    for split, record in (("train", train), ("val", train), ("test", test)):
        (tmp_path / f"era_{split}.jsonl").write_text(json.dumps(record) + "\n", encoding="utf-8")
    report = validate_dataset_dir(tmp_path, tmp_path / "report.json")
    assert report["leakage_count"] == 1
    assert report["passed"] is False
