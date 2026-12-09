"""Validation utilities for the ERA weather JSONL dataset."""

from __future__ import annotations

import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

ALLOWED_CONSTANTS = {0, 1, 2, 3, 4, 5, 6, 7, 10, 12, 18, 24, 50, 75, 90, 95, 98, 100, 360, 366}
_NUMBER_RE = re.compile(r"[-+]?(?:\d+(?:\.\d+)?|\.\d+)")
_CAUTION_TERMS = ("độ phủ", "thận trọng", "thiếu", "hạng c", "hạng d", "lưu ý")
_REFUSAL_CUES = ("chưa có dữ liệu", "không có dữ liệu", "ngoài phạm vi", "không thể kết luận", "không đủ dữ liệu", "chưa hỗ trợ")


def _numbers_in_text(text: str) -> set[float]:
    return {float(m.group()) for m in _NUMBER_RE.finditer(text)}


def extract_context_numbers(obj: Any) -> set[float]:
    numbers: set[float] = set()
    def visit(value: Any) -> None:
        if isinstance(value, bool):
            return
        if isinstance(value, (int, float)):
            numbers.add(float(value))
        elif isinstance(value, str):
            numbers.update(_numbers_in_text(value))
        elif isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, (list, tuple, set)):
            for child in value:
                visit(child)
    visit(obj)
    return numbers


def _assistant_numbers(text: str) -> set[float]:
    numbers: set[float] = set()
    for match in _NUMBER_RE.finditer(text):
        start, end = match.span()
        line_start = text.rfind("\n", 0, start) + 1
        line_prefix = text[line_start:start]
        before = text[max(0, start - 8):start]
        after = text[end:end + 8]
        if re.match(r"[.)]\s", after) or re.match(r"^\s*\d+[.)]\s", line_prefix):
            continue
        if re.search(r"(?:UTC[+-]|P)$", before, re.IGNORECASE):
            continue
        if re.match(r"(?:m|h|ngày)\b", after, re.IGNORECASE):
            continue
        numbers.add(float(match.group()))
    return numbers


def _within_tolerance(number: float, context_numbers: set[float], tolerance: float) -> bool:
    return any(abs(number - candidate) <= tolerance or abs(abs(number) - abs(candidate)) <= tolerance for candidate in context_numbers)


def validate_sample(record: dict, *, max_words: int = 380, numeric_tol: float = 0.16) -> list[str]:
    issues: list[str] = []
    messages = record.get("messages")
    if not isinstance(messages, list) or not messages:
        return ["invalid_messages"]
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in {"system", "user", "assistant"}:
            issues.append("invalid_message")
        elif not isinstance(message.get("content"), str) or not message["content"].strip():
            issues.append("empty_message")
    if messages[0].get("role") != "system":
        issues.append("messages_must_start_system")
    if messages[-1].get("role") != "assistant":
        issues.append("messages_must_end_assistant")
    expected = "user"
    for message in messages[1:-1]:
        if message.get("role") != expected:
            issues.append("messages_not_alternating")
            break
        expected = "assistant" if expected == "user" else "user"
    assistant_text = "\n".join(m.get("content", "") for m in messages if isinstance(m, dict) and m.get("role") == "assistant")
    if any(len(m.get("content", "").split()) > max_words for m in messages if isinstance(m, dict) and m.get("role") == "assistant"):
        issues.append("too_long")
    category = record.get("category")
    context = record.get("chart_context")
    if category in ("single_chart", "compare_chart", "chart_qa") and context is not None:
        prompt = "\n".join(m.get("content", "") for m in messages if isinstance(m, dict) and m.get("role") == "user")
        context_numbers = extract_context_numbers(context) | extract_context_numbers(prompt)
        for number in sorted(_assistant_numbers(assistant_text)):
            if number not in ALLOWED_CONSTANTS and not _within_tolerance(number, context_numbers, numeric_tol):
                issues.append(f"ungrounded_number:{number:g}")
        quality = context.get("quality") if isinstance(context, dict) else None
        grade = quality.get("grade") if isinstance(quality, dict) else None
        if category in ("single_chart", "compare_chart") and grade in ("C", "D") and not any(term in assistant_text.lower() for term in _CAUTION_TERMS):
            issues.append("missing_coverage_warning")
    if category == "refusal" and not any(cue in assistant_text.lower() for cue in _REFUSAL_CUES):
        issues.append("missing_refusal_cue")
    return issues



def validate_dataset_dir(dataset_dir: str | Path = "ml/datasets", report_out: str | Path = "ml/artifacts/dataset_validation_report.json") -> dict:
    dataset_path = Path(dataset_dir)
    records: list[tuple[str, dict]] = []
    sample_issues: list[dict] = []
    category_counts: Counter[str] = Counter()
    split_counts: Counter[str] = Counter()
    train_windows: set[str] = set()
    test_windows: set[str] = set()
    for split in ("train", "val", "test"):
        path = dataset_path / f"era_{split}.jsonl"
        if not path.exists():
            sample_issues.append({"file": str(path), "issue": "missing_file"})
            continue
        with path.open(encoding="utf-8") as handle:
            for line_number, line in enumerate(handle, 1):
                try:
                    record = json.loads(line)
                    if not isinstance(record, dict):
                        raise ValueError("record is not an object")
                except (json.JSONDecodeError, ValueError) as exc:
                    sample_issues.append({"file": str(path), "line": line_number, "issue": f"invalid_json:{exc}"})
                    continue
                records.append((split, record))
                category_counts[str(record.get("category", "unknown"))] += 1
                split_counts[split] += 1
                window = record.get("window_key")
                if isinstance(window, str) and window:
                    if split == "train": train_windows.add(window)
                    elif split == "test": test_windows.add(window)
    leakage_count = len(train_windows & test_windows)
    valid_samples = faithful_samples = 0
    for split, record in records:
        issues = validate_sample(record)
        if not issues: valid_samples += 1
        if not any(issue.startswith("ungrounded_number:") for issue in issues): faithful_samples += 1
        if issues and len(sample_issues) < 20:
            sample_issues.append({"split": split, "id": record.get("id"), "issues": issues})
    total_samples = len(records)
    pass_rate = valid_samples / total_samples * 100 if total_samples else 0.0
    report = {"passed": pass_rate >= 99.0 and leakage_count == 0 and total_samples > 0, "total_samples": total_samples, "valid_samples": valid_samples, "pass_rate_pct": pass_rate, "numeric_faithfulness_pct": faithful_samples / total_samples * 100 if total_samples else 0.0, "leakage_count": leakage_count, "category_counts": dict(category_counts), "split_counts": dict(split_counts), "sample_issues": sample_issues[:20]}
    output = Path(report_out)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report


if __name__ == "__main__":
    import sys
    result = validate_dataset_dir()
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result["passed"] else 1)
