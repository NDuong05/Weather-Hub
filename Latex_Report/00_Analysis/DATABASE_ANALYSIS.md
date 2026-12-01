# PHÂN TÍCH CƠ SỞ DỮ LIỆU 3 LỚP SQLITE (`DATABASE_ANALYSIS`)

## 1. Tổng quan 3 lớp lưu trữ và chế độ nhật ký (Journal Mode)
Hệ thống sử dụng SQLite làm công nghệ lưu trữ chính, phân tách vật lý thành 3 lớp tệp riêng biệt:
1. **Lớp 1 — Quản trị & Điều khiển (`data/cache/auth.sqlite3`, `AuthRepository`):** Bật `PRAGMA foreign_keys = ON` với `timeout=10` (mã nguồn hiện tại không gọi `PRAGMA journal_mode=WAL` cho tệp này).
2. **Lớp 2 — Bộ nhớ đệm Open-Meteo dùng chung (`data/cache/shared_open_meteo.sqlite3`, `SharedOpenMeteoCache`):** Bật tường minh `PRAGMA journal_mode=WAL`, `timeout=10`.
3. **Lớp 3 — Kho riêng theo từng tài khoản (`data/users/<user_id>/cache/`):**
   - `climate.sqlite3` (`ClimateRepository` & `CollectionRepository`): Bật tường minh `PRAGMA journal_mode=WAL`, `timeout=30.0`.
   - `jobs.sqlite3` (`JobRepository` & `SynchronizationRepository`): Sử dụng chế độ journal mặc định của SQLite (`timeout=30.0`).

*(Ghi chú trung thực: Báo cáo ghi nhận đúng hiện trạng mã nguồn là `climate.sqlite3` và `shared_open_meteo.sqlite3` bật WAL tường minh, còn `auth.sqlite3` và `jobs.sqlite3` dùng mặc định.)*

## 2. Schema chi tiết từng tệp cơ sở dữ liệu

### 2.1. `auth.sqlite3` (10 bảng)
| Bảng | Khóa chính (PK) | Các cột chính | Ràng buộc & Chỉ mục |
|---|---|---|---|
| `users` | `id` | `username`, `password_hash`, `is_admin`, `is_active`, `created_at`, `last_login_at`, `last_active_at` | `username COLLATE NOCASE UNIQUE` |
| `auth_sessions` | `token_hash` | `user_id`, `created_at`, `expires_at`, `revoked_at` | `FK(user_id) -> users(id) ON DELETE CASCADE`; `ix_auth_sessions_user_id` |
| `admin_handoffs` | `ticket_hash` | `user_id`, `expires_at`, `consumed_at` | `FK(user_id) -> users(id) ON DELETE CASCADE` |
| `admin_audit_logs` | `id` | `actor_user_id`, `actor_username`, `action`, `target_type`, `target_id`, `detail`, `created_at` | `ix_admin_audit_logs_created_at(created_at DESC)` |
| `system_settings` | `key` | `value` (JSON), `updated_at` | Lưu `era_policy`, `system_announcement` |
| `era_knowledge_cards` | `id` | `title`, `keywords`, `summary`, `is_active`, `is_builtin`, `updated_at` | Quản lý thẻ tri thức ERA |
| `system_notifications` | `id` | `title`, `message`, `level`, `category`, `pinned`, `is_active`, `author_username`, `created_at` | `CHECK(level)`, `CHECK(category)`; 2 index sắp xếp ghim/thời gian |
| `notification_reads` | `(user_id, notification_id)` | `read_at` | `FK -> users(id), system_notifications(id) ON DELETE CASCADE` |
| `era_usage_logs` | `id` | `user_id`, `username`, `latency_ms`, `ok`, `error`, `created_at` | 2 index theo `(user_id, created_at DESC)` và `(created_at DESC)` |
| `collection_live_schedules` | `(user_id, collection_id)` | `place_name`, `enabled`, `requested_interval_hours`, `last_refreshed_at`, `disabled_reason`, `updated_at` | `FK(user_id) -> users(id) ON DELETE CASCADE`; `CHECK(requested_interval_hours IN (1,3,6,24))` |

### 2.2. `shared_open_meteo.sqlite3` (2 bảng)
| Bảng | Khóa chính (PK) | Các cột chính | Ghi chú |
|---|---|---|---|
| `shared_location_grids` | `(dataset, req_lat, req_lon)` | `grid_lat`, `grid_lon`, `updated_at` | `req_lat`/`req_lon` làm tròn 4 chữ số thập phân |
| `shared_hourly_observations` | `(dataset, grid_lat, grid_lon, time_utc, variable)` | `unit`, `value`, `fetched_at`, `is_historical` | `grid_lat`/`grid_lon` làm tròn 10 số; `ix_shared_obs_lookup`; `is_historical=0` hết hạn sau 1800s |

### 2.3. `climate.sqlite3` (9 bảng: 3 bảng cache kế thừa + 6 bảng snapshot)
- **Bảng kế thừa (`ClimateRepository`):**
  - `climate_points` PK `(dataset, variable, grid_latitude, grid_longitude, time_utc)`
  - `climate_locations` PK `(dataset, variable, requested_latitude, requested_longitude)`
  - `climate_areas` PK `(dataset, variable, north, west, south, east)`
- **Bảng snapshot (`CollectionRepository` — toàn vẹn tham chiếu quản lý trong transaction):**
  - `collections` (`id` PK, `job_id` UNIQUE, `metadata` JSON, `status`, `created_at`, `finished_at`, `summary` JSON, `error`, `worker_pid`, `worker_identity`)
  - `collection_variables` PK `(collection_id, variable)`, cột `role` (`requested` | `additional`)
  - `collection_observations` PK `(collection_id, dataset, variable, grid_latitude, grid_longitude, time_utc)`, cột `unit`, `value`
  - `collection_artifacts` PK `(collection_id, path)`, cột `sha256`, `bytes`, `imported_at`, `parser_version`
  - `collection_quality_issues` PK `(collection_id, ordinal)`, cột `payload` JSON
  - `collection_grids` PK `(collection_id, latitude, longitude)`

### 2.4. `jobs.sqlite3` (3 bảng)
- `download_jobs` (`job_id` PK, `request_key`, `collection_id`, `merged`, `place_name`, `requested_start`, `requested_end`, `status`, `progress`, `worker_pid`, `worker_identity`, `quality_json`, ...; index `active_request_idx`, `jobs_collection_idx`).
- `download_quality_issues` (`id` PK AUTOINCREMENT, `job_id`, `payload`; index `quality_job_idx`).
- `synchronization_states` (`sync_id` PK, `variable`, `start_date`, `latest_available_date`, `last_synced_date`, `job_id`, `status`, ...).

## 3. Cơ chế Staging, Hợp nhất giao dịch & `collected_intervals`
1. Khi tạo tác vụ Open-Meteo, `find_open_meteo_target()` tìm bộ đã hoàn tất (`complete`/`partial`) trùng `dataset` và lưới (hoặc tọa độ 4 số thập phân) để gán `metadata["staging_target_id"]`.
2. Trong lúc tải, `CollectionRepository.capture()` ghi dữ liệu vào snapshot tạm trong **cùng transaction** với `climate_points` (`INSERT OR IGNORE`).
3. Khi kết thúc (`finish(..., completion=(jobs, artifact))`), dưới khóa `collection_lock(user_id, target)`, hệ thống `ATTACH DATABASE` `jobs.sqlite3` thành `jobs_db`, mở `BEGIN IMMEDIATE`, cập nhật trạng thái job, gọi `_merge_into_existing()` chuyển toàn bộ `collection_observations` (`ON CONFLICT DO UPDATE` nếu dữ liệu mới hơn), gộp `collection_variables`, `collection_grids`, `collection_artifacts`, lọc trùng `collection_quality_issues` (tối đa 5000 dòng), tính lại `_summarize()` và xóa bản ghi staging.
4. `_coalesce_intervals()` sắp xếp các khoảng ISO UTC và gộp hai khoảng nếu `start <= prev_end + 1 giờ`; các khoảng cách xa (>1 giờ) được giữ rời nhau trong `collected_intervals`, trong khi bảng `download_jobs` vẫn lưu phạm vi gốc của từng tác vụ.
