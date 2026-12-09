"""Benchmark deterministic and Ollama ERA replies on the hold-out JSONL set."""
from __future__ import annotations

import argparse
import json
import re
import time
from pathlib import Path
from statistics import mean
from typing import Any

import httpx
from ml.validate_dataset import validate_sample
from backend.app.services.era_llm_service import _deterministic_chat_reply
from backend.app.services.era_ml_service import build_deterministic_narrative
from backend.app.storage.era_repository import BUILTIN_KNOWLEDGE_CARDS


def _load_records(path: str | Path, limit: int) -> list[dict[str, Any]]:
    records = []
    with Path(path).open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                records.append(json.loads(line))
                if limit and len(records) >= limit:
                    break
    return records


def _plain(value: str) -> str:
    import unicodedata
    text = unicodedata.normalize("NFD", str(value or "")).replace("đ", "d").replace("Đ", "D")
    return "".join(c for c in text if unicodedata.category(c) != "Mn").casefold()


def _matching_cards(prompt: str) -> list[dict[str, str]]:
    from backend.app.storage.era_repository import _STOPWORDS

    q_plain = _plain(prompt).strip()
    tokens = [tok for tok in re.findall(r"[a-z0-9+]+", q_plain) if len(tok) >= 2 and tok not in _STOPWORDS]
    if not tokens:
        return []
    scored = []
    for card in BUILTIN_KNOWLEDGE_CARDS:
        title_p = _plain(card.get("title", ""))
        kw_p = _plain(card.get("keywords", ""))
        sum_p = _plain(card.get("summary", ""))
        score = 0
        for tok in set(tokens):
            if tok in kw_p:
                score += 3
            elif tok in title_p:
                score += 2
            elif tok in sum_p:
                score += 1
        if len(q_plain) >= 5 and (q_plain in title_p or q_plain in kw_p):
            score += 4
        if score >= 4:
            scored.append((score, card))
    scored.sort(key=lambda item: item[0], reverse=True)
    return [card for _, card in scored[:3]]


def _user_prompt(messages: list[dict[str, Any]]) -> str:
    raw = "\n".join(str(m.get("content", "")) for m in messages if m.get("role") == "user")
    if "BIỂU ĐỒ ĐANG XEM (JSON):" in raw and "\n\n" in raw:
        return raw.rsplit("\n\n", 1)[-1].strip()
    return raw.strip()


def _fallback_reply(record: dict[str, Any]) -> str:
    messages = record["messages"][:-1]
    prompt = _user_prompt(messages)
    ctx = record.get("chart_context")
    if record.get("category") in ("single_chart", "compare_chart"):
        if isinstance(ctx, dict) and isinstance(ctx.get("stats"), dict):
            return build_deterministic_narrative(ctx)
        q = (ctx or {}).get("quality") if isinstance(ctx, dict) else {}
        grade = q.get("grade") if isinstance(q, dict) else None
        cov = q.get("coverage_pct") if isinstance(q, dict) else None
        if grade in ("C", "D"):
            cov_text = f" ({cov}%)" if cov is not None else ""
            return f"Lưu ý độ phủ dữ liệu ở hạng {grade}{cov_text}, cần thận trọng khi kết luận."
        return "Chưa đủ thống kê chi tiết trong ngữ cảnh biểu đồ để tổng hợp báo cáo đầy đủ."
    cards = [] if record.get("category") == "refusal" else _matching_cards(prompt)
    return _deterministic_chat_reply(prompt, chart_context=ctx, matched_cards=cards)


def _ollama_reply(record: dict[str, Any], url: str, model: str) -> str:
    response = httpx.post(f"{url.rstrip('/')}/api/chat", json={"model": model, "messages": record["messages"][:-1], "stream": False, "options": {"temperature": 0.2, "num_predict": 450}}, timeout=60.0)
    response.raise_for_status()
    return str((response.json().get("message") or {}).get("content") or "").strip()


def _pct(numerator: int, denominator: int) -> float:
    return round(100.0 * numerator / denominator, 2) if denominator else 100.0


def _report_markdown(report: dict[str, Any]) -> str:
    lines = ["# Benchmark ERA", "", "| Chỉ số | Giá trị |", "|---|---:|", f"| Chế độ | {report['mode']} |", f"| Mô hình | {report['model']} |", f"| Số mẫu | {report['evaluated_samples']} |", f"| Độ trễ trung bình (ms) | {report['avg_latency_ms']} |", f"| P95 độ trễ (ms) | {report['p95_latency_ms']} |", f"| Tỷ lệ đạt tổng thể (%) | {report['overall_pass_rate_pct']} |", f"| Trung thành số liệu (%) | {report['numeric_faithfulness_pct']} |", f"| Độ chính xác cảnh báo độ phủ (%) | {report['coverage_warning_accuracy_pct']} |", f"| Độ chính xác từ chối (%) | {report['refusal_accuracy_pct']} |", f"| Tuân thủ độ dài (%) | {report['length_compliance_pct']} |", "", "## Theo nhóm", "", "| Nhóm | Tổng | Đạt | Tỷ lệ (%) |", "|---|---:|---:|---:|"]
    lines.extend(f"| {cat} | {v['total']} | {v['passed']} | {v['pass_rate_pct']} |" for cat, v in report["by_category"].items())
    lines.extend(["", f"**Kết luận:** {'ĐẠT' if report['checks']['passed'] else 'CHƯA ĐẠT'}", ""])
    return "\n".join(lines)


def run_benchmark(*, test_path: str = "ml/datasets/era_test.jsonl", mode: str = "fallback", ollama_url: str = "http://127.0.0.1:11434", model: str = "weatherhub-era", limit: int = 0, out_dir: str = "ml/artifacts") -> dict[str, Any]:
    if mode not in {"fallback", "ollama"}: raise ValueError("mode must be fallback or ollama")
    records = _load_records(test_path, limit); results = []; latencies = []; failures = []
    for record in records:
        start = time.perf_counter(); reply = _fallback_reply(record) if mode == "fallback" else _ollama_reply(record, ollama_url, model); latencies.append((time.perf_counter() - start) * 1000)
        candidate = dict(record); candidate["messages"] = [*record["messages"][:-1], {"role": "assistant", "content": reply}]
        issues = validate_sample(candidate, max_words=380); results.append((record, issues))
        if issues and len(failures) < 15: failures.append({"id": record.get("id"), "category": record.get("category"), "issues": issues, "reply_preview": reply[:240]})
    total = len(results); chart = [(r, i) for r, i in results if r.get("category") in ("single_chart", "compare_chart", "chart_qa") and r.get("chart_context") is not None]
    coverage = [(r, i) for r, i in chart if ((r.get("chart_context") or {}).get("quality") or {}).get("grade") in ("C", "D")]; refusals = [(r, i) for r, i in results if r.get("category") == "refusal"]
    by_category = {}
    for record, issues in results:
        item = by_category.setdefault(str(record.get("category", "unknown")), {"total": 0, "passed": 0, "pass_rate_pct": 0.0}); item["total"] += 1; item["passed"] += not issues
    for item in by_category.values(): item["pass_rate_pct"] = _pct(item["passed"], item["total"])
    numeric = _pct(sum(not any(x.startswith("ungrounded_number:") for x in i) for _, i in chart), len(chart)); coverage_pct = _pct(sum("missing_coverage_warning" not in i for _, i in coverage), len(coverage)); refusal_pct = _pct(sum("missing_refusal_cue" not in i for _, i in refusals), len(refusals))
    checks = {"numeric_faithfulness_pct": numeric >= 97.0, "coverage_warning_accuracy_pct": coverage_pct >= 95.0, "refusal_accuracy_pct": refusal_pct >= 95.0}; checks["passed"] = all(checks.values())
    ordered = sorted(latencies); p95 = ordered[max(0, min(len(ordered) - 1, int(len(ordered) * .95 + .999) - 1))] if ordered else 0.0
    report = {"mode": mode, "model": model, "evaluated_samples": total, "avg_latency_ms": round(mean(latencies), 2) if latencies else 0.0, "p95_latency_ms": round(p95, 2), "overall_pass_rate_pct": _pct(sum(not i for _, i in results), total), "numeric_faithfulness_pct": numeric, "coverage_warning_accuracy_pct": coverage_pct, "refusal_accuracy_pct": refusal_pct, "length_compliance_pct": _pct(sum("too_long" not in i for _, i in results), total), "by_category": by_category, "targets": {"numeric_faithfulness_pct": 97.0, "coverage_warning_accuracy_pct": 95.0, "refusal_accuracy_pct": 95.0}, "checks": checks, "sample_failures": failures}
    output = Path(out_dir); output.mkdir(parents=True, exist_ok=True); (output / f"era_benchmark_{mode}.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"); (output / f"era_benchmark_{mode}.md").write_text(_report_markdown(report), encoding="utf-8")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(); parser.add_argument("--test-path", default="ml/datasets/era_test.jsonl"); parser.add_argument("--mode", choices=("fallback", "ollama"), default="fallback"); parser.add_argument("--ollama-url", default="http://127.0.0.1:11434"); parser.add_argument("--model", default="weatherhub-era"); parser.add_argument("--limit", type=int, default=0); parser.add_argument("--out-dir", default="ml/artifacts"); args = parser.parse_args()
    result = run_benchmark(test_path=args.test_path, mode=args.mode, ollama_url=args.ollama_url, model=args.model, limit=args.limit, out_dir=args.out_dir); print(json.dumps({"mode": result["mode"], "evaluated_samples": result["evaluated_samples"], "overall_pass_rate_pct": result["overall_pass_rate_pct"], "checks": result["checks"]}, ensure_ascii=False))

