"""Export the local `data/` directory into a consistent zip archive.

Usage:
    python scripts/export_data.py
    python scripts/export_data.py --output weatherhub_data.zip
"""
from __future__ import annotations

import argparse
from contextlib import closing
import shutil
import sqlite3
import tempfile
import zipfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_DATA_DIR = ROOT_DIR / "data"
DEFAULT_OUTPUT = ROOT_DIR / "weatherhub_data.zip"
SQLITE_SIDECARS = (".sqlite3-wal", ".sqlite3-shm", ".sqlite3-journal")


def _snapshot_sqlite(src: Path, dst: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    with closing(sqlite3.connect(src, timeout=30.0)) as source_conn, closing(sqlite3.connect(dst)) as target_conn:
        source_conn.backup(target_conn)


def export_data(data_dir: Path, output_zip: Path, *, include_raw: bool = True) -> dict[str, int]:
    if not data_dir.is_dir():
        raise FileNotFoundError(f"Không tìm thấy thư mục dữ liệu: {data_dir}")

    output_zip.parent.mkdir(parents=True, exist_ok=True)
    db_count = 0
    other_count = 0

    with tempfile.TemporaryDirectory(prefix="weatherhub_export_") as tmp:
        stage_data = Path(tmp) / "data"
        stage_data.mkdir(parents=True, exist_ok=True)

        for path in sorted(data_dir.rglob("*")):
            if not path.is_file():
                continue
            rel = path.relative_to(data_dir)
            if not include_raw and "raw" in rel.parts:
                continue
            if path.name.endswith(SQLITE_SIDECARS):
                continue

            dest = stage_data / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            if path.suffix == ".sqlite3":
                _snapshot_sqlite(path, dest)
                db_count += 1
            else:
                shutil.copy2(path, dest)
                other_count += 1

        with zipfile.ZipFile(output_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for file_path in sorted(stage_data.rglob("*")):
                if file_path.is_file():
                    zf.write(file_path, arcname=Path("data") / file_path.relative_to(stage_data))

    return {"databases": db_count, "other_files": other_count}


def main() -> int:
    parser = argparse.ArgumentParser(description="Đóng gói dữ liệu Weather Hub (data/) ra file zip.")
    parser.add_argument("--data-dir", type=Path, default=DEFAULT_DATA_DIR, help="Thư mục data nguồn.")
    parser.add_argument("--output", "-o", type=Path, default=DEFAULT_OUTPUT, help="Đường dẫn file .zip đầu ra.")
    parser.add_argument("--no-raw", action="store_true", help="Bỏ qua thư mục raw/ để file nhẹ hơn.")
    args = parser.parse_args()

    stats = export_data(args.data_dir.resolve(), args.output.resolve(), include_raw=not args.no_raw)
    size_mb = args.output.resolve().stat().st_size / (1024 * 1024)
    print(
        f"Đã đóng gói thành công: {args.output.resolve()}\n"
        f"- Số file SQLite đã snapshot an toàn: {stats['databases']}\n"
        f"- Số file khác: {stats['other_files']}\n"
        f"- Dung lượng file zip: {size_mb:.2f} MB"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
