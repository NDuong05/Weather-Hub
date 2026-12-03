"""Import a Weather Hub data archive (`weatherhub_data.zip`) into the local `data/` directory.

Usage:
    python scripts/import_data.py
    python scripts/import_data.py path/to/weatherhub_data.zip
"""
from __future__ import annotations

import argparse
from contextlib import closing
import shutil
import sqlite3
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
DEFAULT_ARCHIVE = ROOT_DIR / "weatherhub_data.zip"


def _validate_archive(zf: zipfile.ZipFile) -> list[zipfile.ZipInfo]:
    members = []
    for info in zf.infolist():
        if info.is_dir():
            continue
        rel = Path(info.filename)
        if rel.is_absolute() or ".." in rel.parts or not rel.parts or rel.parts[0] != "data":
            raise ValueError(f"Đường dẫn trong file zip không hợp lệ: {info.filename}")
        members.append(info)
    if not members:
        raise ValueError("File zip không chứa dữ liệu trong thư mục data/.")
    return members


def import_data(archive_path: Path, target_data_dir: Path, *, backup: bool = True) -> dict[str, int]:
    if not archive_path.is_file():
        raise FileNotFoundError(f"Không tìm thấy file zip: {archive_path}")

    with tempfile.TemporaryDirectory(prefix="weatherhub_import_") as tmp:
        stage_root = Path(tmp)
        with zipfile.ZipFile(archive_path, "r") as zf:
            members = _validate_archive(zf)
            for info in members:
                zf.extract(info, stage_root)

        staged_data = stage_root / "data"
        db_files = sorted(staged_data.rglob("*.sqlite3"))
        for db in db_files:
            with closing(sqlite3.connect(db)) as conn:
                status = conn.execute("PRAGMA quick_check").fetchone()
                if not status or status[0] != "ok":
                    raise RuntimeError(f"File SQLite bị lỗi toàn vẹn: {db.name}")

        if target_data_dir.exists():
            try:
                if backup:
                    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
                    backup_dir = target_data_dir.parent / f"{target_data_dir.name}_backup_{stamp}"
                    shutil.move(str(target_data_dir), str(backup_dir))
                    print(f"Đã sao lưu dữ liệu cũ sang: {backup_dir}")
                else:
                    shutil.rmtree(target_data_dir)
            except PermissionError as exc:
                raise RuntimeError(
                    "Không thể ghi đè thư mục data/ vì file đang bị khóa. "
                    "Hãy dừng dịch vụ đang mở file (hoặc docker compose down) trước rồi chạy lại lệnh."
                ) from exc

        shutil.move(str(staged_data), str(target_data_dir))
        return {"databases": len(db_files), "total_files": len(members)}


def main() -> int:
    parser = argparse.ArgumentParser(description="Nhập dữ liệu Weather Hub từ file zip vào thư mục data/.")
    parser.add_argument("archive", nargs="?", type=Path, default=DEFAULT_ARCHIVE, help="Đường dẫn file .zip.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Thư mục data đích.")
    parser.add_argument("--no-backup", action="store_true", help="Không sao lưu thư mục data/ cũ trước khi ghi đè.")
    args = parser.parse_args()

    stats = import_data(args.archive.resolve(), args.data_dir.resolve(), backup=not args.no_backup)
    print(
        f"Đã nhập dữ liệu thành công vào: {args.data_dir.resolve()}\n"
        f"- Tổng số file: {stats['total_files']} (gồm {stats['databases']} file SQLite đã kiểm tra toàn vẹn)\n"
        "Bạn có thể chạy migrate sang PostgreSQL (scripts/migrate_sqlite_to_postgres.py) rồi bật docker compose up -d."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
