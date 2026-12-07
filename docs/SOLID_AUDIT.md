# Weather Hub — Audit SOLID và cấu trúc runtime

## Phạm vi

Audit này phản ánh working tree hiện tại sau đợt tái cấu trúc ngày **7 tháng 12 năm 2026**, gồm FastAPI + React + PostgreSQL. Toàn bộ kiểm chứng offline đều vượt qua **82 backend tests (`pytest`) + 24 frontend tests (`npm test`) + TypeScript/Vite build**.

## Cấu trúc hiện tại

```text
backend/app/
├── api/          # HTTP boundary chia theo domain:
│   ├── auth.py             # Public auth (register, login, logout, me, handoff)
│   ├── admin_common.py     # Shared admin guard, audit helper, read-only stats
│   ├── admin_users.py      # CRUD user, phân quyền, thu hồi phiên
│   ├── admin_system.py     # Notifications, banner, shared cache, health ping, audit logs
│   ├── admin_operations.py # Overview, live schedules, jobs & collection history
│   └── collections.py, climate.py, stored_climate.py, downloads.py, google_auth.py, poster.py, ...
├── core/         # settings, tenant/user context
├── domain/       # schema và business rules thuần
├── providers/    # adapter nguồn dữ liệu bên ngoài (Open-Meteo, ERA5, Mock)
├── services/     # orchestration nghiệp vụ + interface công khai (không lộ ._repository)
└── storage/      # repository tách theo domain:
    ├── auth_repository.py            # Users, sessions, handoffs + facade tương thích ngược
    ├── system_settings_repository.py # System settings, banner, notifications
    ├── live_schedule_repository.py   # Live refresh schedules & adaptive backoff
    ├── audit_repository.py           # Admin audit logs & overview queries
    └── climate_repository.py, collection_repository.py, job_repository.py, ...

web/src/
├── api.ts, auth.tsx, Toast.tsx, toastStore.ts, Skeleton.tsx, styles.css
└── features/
    ├── posterShared.ts               # Đồng bộ Poster Sáng/Tối & transform 1:1 giữa User/Admin
    ├── user/                         # Home, CollectPage, LibraryPage, CollectionDetail, Charts, DerivedCharts, SavedTable, VariableChipPicker, userShared, pins, variableCatalog
    └── admin/                        # AdminPages, UsersPage, CollectionsPage, LiveSchedulesPage, NotificationsPage, PosterPage, SystemPage, DashboardWidgets

tests/
└── test_*.py        # 82 unit/API regression tests offline
```

## Đánh giá theo 5 nguyên tắc SOLID

| Nguyên tắc | Kết luận | Bằng chứng sau tái cấu trúc |
|---|---|---|
| **S — Single Responsibility** | **Đạt** | `api/auth.py` (trước 677 dòng) đã tách thành 5 module rõ trách nhiệm (`auth`, `admin_common`, `admin_users`, `admin_system`, `admin_operations`). `storage/auth_repository.py` (trước 690 dòng) đã tách theo domain (`system_settings`, `live_schedule`, `audit`, `auth`). Frontend đã tách `user/index.tsx` (trước 499 dòng) thành `CollectPage`, `LibraryPage`, `CollectionDetail`, `userShared` và tách `LiveSchedulesPage` khỏi `CollectionsPage`. |
| **O — Open/Closed** | **Đạt** | `ClimateDataProvider` cho phép thay/thêm nguồn dữ liệu không sửa service; thêm nhóm tính năng admin mới chỉ cần tạo sub-router mới và gắn vào `auth.py` thay vì sửa 1 file lớn. |
| **L — Liskov Substitution** | **Đạt** | `MockProvider`, `OpenMeteoProvider`, `ERA5Provider` tuân thủ cùng contract `ClimateDataProvider` và pass bộ contract test. |
| **I — Interface Segregation** | **Đạt** | Tầng storage đã tách thành từng mixin/module theo đúng domain (system settings, live schedules, audit, users/sessions); tầng API chỉ gọi đúng nhóm method cần thiết. |
| **D — Dependency Inversion** | **Đạt** | Đã loại bỏ hoàn toàn các lệnh gọi lén `._repository` ở tầng `api/` và `main.py`; toàn bộ route nhận service qua FastAPI `Depends(get_auth_service)` và gọi method công khai của service. |

## Đề xuất tiếp theo (nếu mở rộng sản phẩm)

- Bổ sung lint/typecheck tự động (Ruff/Mypy) vào CI pipeline.
- Chạy thêm suite `tests/integration/test_postgres_rls.py` trên database PostgreSQL `_test` chuyên biệt trong CI.
