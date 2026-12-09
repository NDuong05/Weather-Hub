"""PostgreSQL persistence for ERA v2 knowledge cards and usage logs."""
from __future__ import annotations

from contextlib import contextmanager
import json
from pathlib import Path
import re
import time
import unicodedata

from backend.app.storage import postgres

_CORE_BUILTIN_CARDS: list[dict[str, str]] = [
    {
        "id": "builtin-collect",
        "title": "Thu thập dữ liệu Open-Meteo",
        "keywords": "thu thap tai du lieu open-meteo toa do ban do dia diem",
        "summary": "Vào mục Thu thập để tìm địa danh, chọn điểm trực tiếp trên bản đồ Leaflet hoặc nhập tọa độ kinh/vĩ độ, chọn khoảng ngày (tối đa 366 ngày/lần) để tải đủ 18 biến khí tượng theo giờ từ Open-Meteo.",
    },
    {
        "id": "builtin-coverage",
        "title": "Cách đọc độ phủ dữ liệu",
        "keywords": "do phu coverage thieu du lieu hang tin cay khoang trong",
        "summary": "Độ phủ là tỷ lệ số giờ có quan sát thực tế trên tổng số giờ yêu cầu. Hạng A (≥98%) và B (≥90%) đủ tin cậy để phân tích xu hướng và so sánh; hạng C/D (<90%) cần thận trọng vì khoảng trống có thể làm lệch trung bình.",
    },
    {
        "id": "builtin-live",
        "title": "Tự động cập nhật & ghim Trang chủ",
        "keywords": "tu dong cap nhat live ghim pin trang chu uu tien",
        "summary": "Trong Kho dữ liệu, bấm Cập nhật trên thẻ bộ dữ liệu để bật tự động cập nhật (1h/3h/6h/12h/24h). Trang chủ ưu tiên hiển thị 3 bộ theo thứ tự: đang bật tự động cập nhật trước, sau đó theo thứ tự ghim, rồi đến mới nhất.",
    },
    {
        "id": "builtin-alerts",
        "title": "Cảnh báo ngưỡng thời tiết cá nhân",
        "keywords": "canh bao nguong alert nhiet do mua gio ap suat thong bao",
        "summary": "Vào Kho dữ liệu → Cảnh báo thời tiết để đặt luật (ví dụ Nhiệt độ ≥ 35 °C hoặc Lượng mưa ≥ 10 mm). Hệ thống tự đối chiếu sau mỗi lần tự động cập nhật (đã tự đổi Kelvin sang °C) hoặc khi bấm Kiểm tra ngay.",
    },
    {
        "id": "builtin-charts",
        "title": "Biểu đồ & góc nhìn đã lưu",
        "keywords": "bieu do charts goc nhin preset luu bo loc chu ky",
        "summary": "Trang Biểu đồ hỗ trợ vẽ nhiều biến cùng lúc theo giờ/ngày/tháng/năm, xem tóm tắt cực trị khí hậu và lưu nhanh cấu hình thành Góc nhìn (Preset) để mở lại chỉ bằng 1 lần bấm.",
    },
    {
        "id": "builtin-compare",
        "title": "So sánh 2 bộ dữ liệu",
        "keywords": "so sanh compare tuong quan chenh lech hai tram giai doan",
        "summary": "Ở phần Biểu đồ nâng cao cuối trang Biểu đồ, bạn có thể chọn 2 bộ dữ liệu có khoảng thời gian giao nhau để so sánh trực quan chênh lệch trung bình, cực trị và hệ số tương quan.",
    },
    {
        "id": "builtin-export",
        "title": "Xuất CSV, Excel & báo cáo in PDF",
        "keywords": "xuat export csv excel pdf in bao cao bang du lieu",
        "summary": "Mỗi biểu đồ hỗ trợ tải trực tiếp CSV; khu vực Thống kê hỗ trợ xuất Excel (.xlsx) dữ liệu gốc; thẻ Tóm tắt cực trị hỗ trợ in nhanh báo cáo PDF gọn gàng.",
    },
    {
        "id": "builtin-units",
        "title": "Đơn vị khí tượng & múi giờ UTC+7",
        "keywords": "don vi kelvin do c mm m/s hpa mui gio utc+7 viet nam",
        "summary": "Mọi mốc thời gian trên Weather-Hub hiển thị theo giờ Việt Nam (UTC+7). Nhiệt độ và điểm sương tự quy đổi từ Kelvin sang °C; mưa tính bằng mm; gió bằng m/s; bức xạ bằng MJ/m²; áp suất bằng hPa.",
    },
    {
        "id": "builtin-forecast",
        "title": "Dự báo 7 ngày & chi tiết 24 giờ",
        "keywords": "du bao forecast 7 ngay 24 gio hien tai binh minh hoang hon uv",
        "summary": "Cột phải Trang chủ hiển thị thời tiết hiện tại và xu hướng 7 ngày của trạm đang chọn. Bấm vào bất kỳ ngày nào để mở bảng dự báo chi tiết từng giờ (24 giờ, chỉ số UV, bình minh/hoàng hôn).",
    },
    {
        "id": "builtin-era",
        "title": "Trợ lý AI khí tượng ERA 2 tầng",
        "keywords": "era tro ly ai phan tich bieu do bat thuong isolationforest lightgbm",
        "summary": "ERA kết hợp Tầng 1 ML tự huấn luyện (IsolationForest phát hiện bất thường, Theil-Sen/Mann-Kendall phân tích xu hướng, LightGBM dự báo 24h) với Tầng 2 LLM tiếng Việt cục bộ để diễn giải chính xác theo đúng số liệu biểu đồ.",
    },
]


def _load_builtin_knowledge_cards() -> list[dict[str, str]]:
    cards: list[dict[str, str]] = list(_CORE_BUILTIN_CARDS)
    seen = {c["id"] for c in cards}
    cards_dir = Path(__file__).resolve().parent / "era_cards"
    if cards_dir.is_dir():
        for path in sorted(cards_dir.glob("part*.json")):
            try:
                loaded = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(loaded, list):
                continue
            for item in loaded:
                if not isinstance(item, dict):
                    continue
                cid = str(item.get("id") or "").strip()
                title = str(item.get("title") or "").strip()
                summary = str(item.get("summary") or "").strip()
                if cid and title and summary and cid not in seen:
                    seen.add(cid)
                    cards.append({
                        "id": cid,
                        "title": title,
                        "keywords": str(item.get("keywords") or "").strip(),
                        "summary": summary,
                    })
    return cards


BUILTIN_KNOWLEDGE_CARDS: list[dict[str, str]] = _load_builtin_knowledge_cards()
_SEEDED_DBS: set[str] = set()

_STOPWORDS = {
    "la", "gi", "bao", "nhieu", "cua", "cho", "co", "khong", "nay", "the", "nao",
    "hom", "duoc", "ve", "va", "hay", "khi", "sao", "tai", "toi", "ban", "minh",
    "mot", "cac", "nhung", "trong", "ngoai", "tren", "duoi", "voi", "thi", "ma",
    "tao", "may", "ai", "ten", "oi", "nha", "nhe", "a", "u", "di", "xem",
}


def _plain(value: object) -> str:
    text = unicodedata.normalize("NFD", str(value or ""))
    text = text.replace("đ", "d").replace("Đ", "D")
    return "".join(ch for ch in text if unicodedata.category(ch) != "Mn").casefold()


class EraRepository:
    def __init__(self, db_path: Path | str):
        self.db_path = Path(db_path)

    @contextmanager
    def _connect(self, *, read_only: bool = False):
        with postgres.session(self.db_path, read_only=read_only) as conn:
            yield conn

    @staticmethod
    def _card_dict(row) -> dict:
        return {
            "id": str(row["id"]),
            "title": str(row["title"] or ""),
            "keywords": str(row["keywords"] or ""),
            "summary": str(row["summary"] or ""),
            "is_active": bool(int(row["is_active"] or 0)),
            "is_builtin": bool(int(row["is_builtin"] or 0)),
            "updated_at": int(row["updated_at"] or 0),
        }

    def ensure_builtin_cards(self) -> int:
        now = int(time.time())
        with self._connect() as conn:
            for item in BUILTIN_KNOWLEDGE_CARDS:
                conn.execute(
                    """
                    INSERT INTO era_knowledge_cards (id, title, keywords, summary, is_active, is_builtin, updated_at)
                    VALUES (?, ?, ?, ?, 1, 1, ?)
                    ON CONFLICT (id) DO UPDATE SET
                        title = excluded.title,
                        keywords = excluded.keywords,
                        summary = excluded.summary,
                        updated_at = excluded.updated_at
                    WHERE era_knowledge_cards.is_builtin = 1
                    """,
                    (item["id"], item["title"], item["keywords"], item["summary"], now),
                )
        return len(BUILTIN_KNOWLEDGE_CARDS)

    def list_cards(self, *, active_only: bool = False) -> list[dict]:
        db_key = str(self.db_path)
        if db_key not in _SEEDED_DBS:
            self.ensure_builtin_cards()
            _SEEDED_DBS.add(db_key)
        where = " WHERE is_active = 1" if active_only else ""
        with self._connect(read_only=True) as conn:
            rows = conn.execute(
                f"SELECT id, title, keywords, summary, is_active, is_builtin, updated_at "
                f"FROM era_knowledge_cards{where} ORDER BY is_builtin DESC, updated_at DESC, id ASC"
            ).fetchall()
        return [self._card_dict(r) for r in rows]

    def search_cards(self, query: str, *, limit: int = 3) -> list[dict]:
        q_plain = _plain(query).strip()
        tokens = [tok for tok in re.findall(r"[a-z0-9+]+", q_plain) if len(tok) >= 2 and tok not in _STOPWORDS]
        if not tokens:
            return []
        scored: list[tuple[int, dict]] = []
        for card in self.list_cards(active_only=True):
            title_p = _plain(card["title"])
            kw_p = _plain(card["keywords"])
            sum_p = _plain(card["summary"])
            title_toks = set(re.findall(r"[a-z0-9+]+", title_p))
            kw_toks = set(re.findall(r"[a-z0-9+]+", kw_p))
            sum_toks = set(re.findall(r"[a-z0-9+]+", sum_p))
            score = 0
            for tok in set(tokens):
                if tok in kw_toks:
                    score += 3
                elif tok in title_toks:
                    score += 2
                elif tok in sum_toks:
                    score += 1
            if len(q_plain) >= 6 and (q_plain in title_p or q_plain in kw_p):
                score += 4
            if score >= 5:
                scored.append((score, card))
        scored.sort(key=lambda item: (-item[0], -item[1]["updated_at"], item[1]["id"]))
        return [card for _, card in scored[: max(1, limit)]]

    def upsert_card(
        self,
        card_id: str,
        *,
        title: str,
        keywords: str,
        summary: str,
        is_active: bool = True,
        is_builtin: bool = False,
    ) -> dict:
        now = int(time.time())
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO era_knowledge_cards (id, title, keywords, summary, is_active, is_builtin, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT (id) DO UPDATE SET
                    title = excluded.title,
                    keywords = excluded.keywords,
                    summary = excluded.summary,
                    is_active = excluded.is_active,
                    is_builtin = excluded.is_builtin,
                    updated_at = excluded.updated_at
                """,
                (card_id, title, keywords, summary, 1 if is_active else 0, 1 if is_builtin else 0, now),
            )
            row = conn.execute(
                "SELECT id, title, keywords, summary, is_active, is_builtin, updated_at FROM era_knowledge_cards WHERE id = ?",
                (card_id,),
            ).fetchone()
        return self._card_dict(row)

    def delete_card(self, card_id: str) -> bool:
        with self._connect() as conn:
            return conn.execute("DELETE FROM era_knowledge_cards WHERE id = ?", (card_id,)).rowcount > 0

    def record_usage(
        self,
        *,
        user_id: int | None,
        username: str,
        latency_ms: int,
        ok: bool,
        error: str | None = None,
        now: int | None = None,
    ) -> None:
        ts = int(time.time()) if now is None else int(now)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO era_usage_logs (user_id, username, latency_ms, ok, error, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                """,
                (user_id, username, int(latency_ms), 1 if ok else 0, error, ts),
            )

    def get_usage_summary(self, *, days: int = 7) -> dict:
        safe_days = max(1, int(days))
        cutoff = int(time.time()) - safe_days * 86400
        with self._connect(read_only=True) as conn:
            rows = conn.execute(
                """
                SELECT id, user_id, username, latency_ms, ok, error, created_at
                FROM era_usage_logs
                WHERE created_at >= ?
                ORDER BY created_at DESC
                LIMIT 100
                """,
                (cutoff,),
            ).fetchall()
        logs = [
            {
                "id": int(r["id"]),
                "user_id": int(r["user_id"]) if r["user_id"] is not None else None,
                "username": str(r["username"] or ""),
                "latency_ms": int(r["latency_ms"] or 0),
                "ok": bool(int(r["ok"] or 0)),
                "error": r["error"],
                "created_at": int(r["created_at"] or 0),
            }
            for r in rows
        ]
        total = len(logs)
        ok_count = sum(1 for item in logs if item["ok"])
        avg_ms = round(sum(item["latency_ms"] for item in logs) / total, 2) if total else 0.0
        return {
            "days": safe_days,
            "total_requests": total,
            "success_count": ok_count,
            "error_count": total - ok_count,
            "success_rate_pct": round(100.0 * ok_count / total, 2) if total else 100.0,
            "avg_latency_ms": avg_ms,
            "recent_logs": logs[:25],
        }
