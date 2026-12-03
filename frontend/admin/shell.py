"""Authentication, navigation, and shared presentation for Weather Hub Admin."""
import os
import time
from dataclasses import replace
from html import escape
from datetime import UTC, datetime
from hashlib import sha256
from typing import Callable, Literal
from uuid import uuid4

import streamlit as st

from backend.app.domain.time_utils import to_vietnam_time
from frontend.api_client import DEFAULT_TIMEOUT_SECONDS, DashboardApiClient, DashboardApiError
from frontend.appearance import apply_appearance
from frontend.workspace_sidebar import _SIDEBAR


_TOKEN_KEY = "admin_access_token"
_EXPIRY_KEY = "admin_expires_at"
_ADMIN_ROLE_ERROR = "Tài khoản này không có quyền quản trị."
_ADMIN_NAV = {
    "overview": ("Tổng quan", "dashboard"),
    "accounts": ("Quản lý người dùng", "manage_accounts"),
    "collections": ("Quản lý thu thập", "cloud_download"),
    "live-schedules": ("Quản lý cập nhật", "sync"),
    "notifications": ("Quản lý thông báo", "notifications"),
    "system": ("Cấu hình AI", "smart_toy"),
}
_BRIDGE = st.components.v2.component(
    "era5_admin_session_bridge",
    html="<span aria-hidden='true'></span>",
    js="""
export default function({data, parentElement, setStateValue}) {
  if (data.mode === 'read' && parentElement.adminSessionRead !== data.request) {
    parentElement.adminSessionRead = data.request;
    let session = null;
    try { session = JSON.parse(sessionStorage.getItem(data.key)); } catch (_) {}
    setStateValue('restored', {session});
  } else if (data.mode === 'write' || data.mode === 'clear') {
    try {
      if (data.mode === 'write') sessionStorage.setItem(data.key, JSON.stringify(data.session));
      else sessionStorage.removeItem(data.key);
    } catch (_) {}
  }
}
""",
)


def _client() -> DashboardApiClient:
    return DashboardApiClient(
        base_url=os.getenv("API_BASE_URL", "http://127.0.0.1:8000"),
        timeout_seconds=float(os.getenv("API_TIMEOUT_SECONDS", str(DEFAULT_TIMEOUT_SECONDS))),
        access_token=st.session_state.get(_TOKEN_KEY),
    )


def _store_admin_session(payload: dict) -> None:
    st.session_state.update({
        _TOKEN_KEY: payload["access_token"],
        _EXPIRY_KEY: payload["expires_at"],
        "admin_username": payload["username"],
        "admin_restore_ready": True,
    })


def _render_admin_login() -> None:
    with st.container(horizontal_alignment="center"):
        with st.container(width=440):
            with st.form("admin_login_form", clear_on_submit=True):
                theme = "dark" if st.context.theme.type == "dark" else "light"
                st.html(f'<strong class="admin-wordmark" data-theme="{theme}">Weather <span>Hub</span></strong>')
                st.header("Đăng nhập Quản trị", anchor=False)
                st.caption("Weather Hub Admin")
                st.text_input("Tên đăng nhập", key="admin_login_username", autocomplete="username")
                st.text_input(
                    "Mật khẩu", type="password", key="admin_login_password", autocomplete="current-password"
                )
                st.form_submit_button(
                    "Đăng nhập quản trị", key="admin_login_submit", type="primary", width="stretch",
                    on_click=_submit_admin_login,
                )
                if message := st.session_state.pop("admin_login_error", None):
                    st.error(message)


def _submit_admin_login() -> None:
    api = replace(_client(), access_token=None)
    username = st.session_state["admin_login_username"]
    password = st.session_state["admin_login_password"]
    try:
        payload = api.login(username, password)
    except DashboardApiError as exc:
        st.session_state["admin_login_error"] = str(exc)
        return
    is_admin = payload.get("is_admin")
    if is_admin is None and payload.get("access_token"):
        try:
            me = replace(api, access_token=payload["access_token"]).current_user()
            is_admin = bool(me.get("is_admin"))
        except DashboardApiError:
            is_admin = False
    if is_admin is not True:
        try:
            replace(api, access_token=payload["access_token"]).logout()
        except DashboardApiError:
            pass
        st.session_state["admin_login_error"] = _ADMIN_ROLE_ERROR
        return
    _store_admin_session(payload)


def _navigate_admin() -> None:
    event = st.session_state.get("era5_admin_sidebar")
    section = getattr(event, "navigate", None)
    if section in _ADMIN_NAV:
        st.session_state["admin_section"] = section
        st.query_params["view"] = section


def navigate_admin(section: str, **preset_state) -> None:
    """Open an admin section and initialize its filters before rendering widgets."""
    if section not in _ADMIN_NAV:
        raise ValueError(f"Unknown admin section: {section}")
    st.session_state.update(preset_state)
    st.session_state["admin_section"] = section
    st.query_params["view"] = section
    st.rerun()


def vietnam_datetime(value: int | float | str | None) -> datetime | None:
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            instant = datetime.fromtimestamp(value, UTC)
        elif isinstance(value, str):
            instant = datetime.fromisoformat(value)
        else:
            return None
        return to_vietnam_time(instant)
    except (ValueError, OSError, OverflowError):
        return None


def format_vn_time(value: int | float | str | None) -> str:
    instant = vietnam_datetime(value)
    return instant.strftime("%H:%M · %d/%m/%Y") if instant is not None else "—"


def status_color(color: str | None) -> str:
    palette = {
        "green": ("#166534", "#86efac"), "blue": ("#1d4ed8", "#93c5fd"),
        "orange": ("#92400e", "#fcd34d"), "red": ("#b91c1c", "#fca5a5"),
        "gray": ("#475569", "#cbd5e1"),
    }
    if color not in palette:
        return ""
    light, dark = palette[color]
    return f"color: {dark if st.context.theme.type == 'dark' else light}"


def format_bytes(num_bytes: int | None) -> str:
    byte_count = max(0, num_bytes or 0)
    if byte_count < 1024:
        return f"{byte_count} B"
    size = float(byte_count)
    for unit in ("KB", "MB", "GB"):
        size /= 1024
        if size < 1024:
            return f"{size:.1f} {unit}"
    return f"{size / 1024:.1f} TB"


def format_idle_duration(idle_seconds: int | None) -> str:
    if idle_seconds is None:
        return "—"
    for unit, seconds in (("ngày", 86400), ("giờ", 3600), ("phút", 60)):
        if idle_seconds >= seconds:
            return f"{idle_seconds // seconds} {unit} trước"
    return "Vừa xong"


def render_kpi(
    key: str,
    tone: Literal["green", "amber", "red", "blue"],
    label: str,
    value: str | int | float | None,
    *,
    filters: dict[str, str] | None = None,
    section: str | None = None,
    delta: str | int | float | None = None,
    delta_color: Literal["normal", "inverse", "off"] = "normal",
    delta_arrow: Literal["auto", "off"] = "auto",
    delta_description: str | None = None,
    help: str | None = None,
) -> None:
    with st.container(key=f"admin_kpi_tone_{tone}_{key}", height="stretch"):
        st.metric(
            label, value, delta=delta, delta_color=delta_color, delta_arrow=delta_arrow,
            delta_description=delta_description, help=help, border=True, height="stretch",
        )
        if section is not None:
            if st.button(f"Mở {label}", key=f"admin_kpi_action_{key}", help=help, width="stretch"):
                navigate_admin(section, **(filters or {}))
        elif filters is not None:
            st.button(
                " ", key=f"admin_kpi_action_{key}", on_click=st.session_state.update, args=(filters,),
                help=f"Lọc theo {label}", width="stretch",
            )


def render_page_header(
    title: str,
    subtitle: str,
    *,
    on_refresh: Callable[[], None] | None = None,
    action_render: Callable[[], None] | None = None,
) -> None:
    with st.container(key="admin_page_header"):
        st.html(
            '<div class="admin-page-banner">'
            f"<h2>{escape(title)}</h2>"
            f"<p>{escape(subtitle)}</p>"
            f'<span class="admin-page-time">{escape(format_vn_time(time.time()))} (UTC+7)</span>'
            "</div>"
        )
        with st.container(key="admin_page_header_actions", horizontal=True,
                          horizontal_alignment="right", vertical_alignment="center"):
            st.button("Làm mới", key="admin_page_refresh", icon=":material/refresh:", on_click=on_refresh)
            if action_render is not None:
                action_render()


def _logout_admin(api: DashboardApiClient) -> None:
    try:
        api.logout()
    except DashboardApiError:
        pass
    st.session_state.clear()
    st.session_state["admin_restore_ready"] = True
    st.query_params.clear()


def _current_admin(api: DashboardApiClient) -> dict | None:
    try:
        user = api.current_user()
    except DashboardApiError as exc:
        if exc.status_code not in {401, 403}:
            st.error(f"Tạm thời không kết nối được máy chủ API: {exc}")
            st.button("Thử lại", type="primary", on_click=st.rerun)
            return None
        st.session_state.pop(_TOKEN_KEY, None)
        st.session_state.pop(_EXPIRY_KEY, None)
        st.session_state.pop("admin_username", None)
        st.session_state["admin_restore_ready"] = True
        st.session_state["admin_login_error"] = "Phiên quản trị không còn hợp lệ. Vui lòng đăng nhập lại."
        st.rerun()
    if not user.get("is_admin"):
        st.session_state.clear()
        st.session_state["admin_restore_ready"] = True
        st.session_state["admin_login_error"] = _ADMIN_ROLE_ERROR
        st.rerun()
    st.session_state["admin_username"] = user["username"]
    return user


def _render_admin_sidebar(api: DashboardApiClient, username: str) -> None:
    section = st.session_state.get("admin_section")
    if section not in _ADMIN_NAV:
        requested = st.query_params.get("view")
        section = requested if requested in _ADMIN_NAV else "overview"
        st.session_state["admin_section"] = section
    _SIDEBAR(
        key="era5_admin_sidebar",
        height=0,
        data={
            "navigation": [
                {"id": key, "label": label, "icon": icon}
                for key, (label, icon) in _ADMIN_NAV.items()
            ],
            "active": section,
            "theme": st.context.theme.type or "light",
            "username": username,
        },
        on_theme_change=lambda: None,
        on_navigate_change=_navigate_admin,
        on_logout_change=lambda: _logout_admin(api),
    )


def main() -> None:
    from .collections import _render_collections
    from .live_schedules import _render_live_schedules
    from .overview import _render_overview
    from .notifications_page import _render_notifications_page
    from .system import _render_system
    from .users import _render_accounts

    apply_appearance(shell=bool(st.session_state.get(_TOKEN_KEY)))
    st.html("""<style>
        .st-key-era5_admin_sidebar, .st-key-era5_admin_auth_bridge,
        [data-testid="stElementContainer"]:has(> .st-key-era5_admin_sidebar) {
            position: absolute;
            height: 0;
            min-height: 0;
            inset-block-start: 0;
        }
        .block-container [data-testid="stVerticalBlock"]:has(> div > .st-key-admin_workspace),
        .st-key-admin_workspace {
            gap: 0 !important;
        }
        body {
            --admin-accent:#0f766e;
            --admin-kpi-green:#059669;
            --admin-kpi-amber:#d97706;
            --admin-kpi-red:#dc2626;
            --admin-kpi-blue:#0284c7;
            --kpi-tint:13%;
            --kpi-border:52%;
            --admin-accent-soft:rgba(15, 118, 110, 0.08);
            --admin-accent-tint:rgba(15, 118, 110, 0.04);
            --admin-accent-border:rgba(15, 118, 110, 0.34);
            --admin-shadow:0 1px 2px #132e2a0a, 0 4px 12px #132e2a0d;
            --admin-primary:#0f766e;
            --admin-primary-hover:#115e59;
            --admin-primary-ink:#fff;
            --admin-surface:#fff;
            --admin-border:#cde0db;
            --admin-ink:#18332f;
            --admin-muted:#4b635e;
            --admin-header:light-dark(#e8f3ef, #172030);
            --admin-hover:#eef6f3;
            --admin-active-ink:#176044;
            --admin-active-bg:#e3f5ea;
            --admin-warning-ink:#794408;
            --admin-warning-bg:#fff1d7;
            --admin-wordmark-ink:#17221c;
            --admin-hub-bg:#237845;
            --admin-hub-ink:#fff;
        }
        body:has(.era5-shell[data-theme="dark"], .admin-wordmark[data-theme="dark"]) {
            --admin-accent:#60a5fa;
            --admin-kpi-green:#34d399;
            --admin-kpi-amber:#fbbf24;
            --admin-kpi-red:#f87171;
            --admin-kpi-blue:#60a5fa;
            --kpi-tint:16%;
            --kpi-border:54%;
            --admin-accent-soft:rgba(96, 165, 250, 0.13);
            --admin-accent-tint:rgba(96, 165, 250, 0.055);
            --admin-accent-border:rgba(96, 165, 250, 0.38);
            --admin-shadow:0 4px 14px rgba(0, 0, 0, 0.24);
            --admin-primary:#2563eb;
            --admin-primary-hover:#3b82f6;
            --admin-primary-ink:#ffffff;
            --admin-surface:#121721;
            --admin-border:#273245;
            --admin-ink:#f1f5f9;
            --admin-muted:#94a3b8;
            --admin-header:#172030;
            --admin-hover:#212b3c;
            --admin-active-ink:#34d399;
            --admin-active-bg:color-mix(in srgb, #34d399 12%, var(--admin-surface));
            --admin-warning-ink:#fbbf24;
            --admin-warning-bg:color-mix(in srgb, #fbbf24 12%, var(--admin-surface));
            --admin-wordmark-ink:#fff;
            --admin-hub-bg:#ff9d24;
            --admin-hub-ink:#101010;
        }
        .admin-wordmark {
            display:inline-flex; align-items:center; gap:.11em; color:var(--admin-wordmark-ink);
            font-size:1.55rem; font-weight:850; letter-spacing:-.065em; line-height:1; margin-bottom:.35rem;
        }
        .admin-wordmark span {
            padding:.14em .23em .17em; border-radius:.27em;
            background:var(--admin-hub-bg); color:var(--admin-hub-ink); font-weight:650;
        }
        .st-key-admin_login_view [data-testid="stForm"] {
            background:var(--admin-surface); border-color:var(--admin-border);
            border-radius:.75rem; box-shadow:var(--admin-shadow);
        }
        :is(.st-key-admin_login_view, .st-key-admin_workspace, [data-testid="stDialog"])
        :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]):enabled {
            background:var(--admin-primary); border-color:var(--admin-primary); color:var(--admin-primary-ink);
        }
        :is(.st-key-admin_login_view, .st-key-admin_workspace, [data-testid="stDialog"])
        :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]):enabled :is(p, span) {
            color:var(--admin-primary-ink);
        }
        :is(.st-key-admin_login_view, .st-key-admin_workspace, [data-testid="stDialog"])
        :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"]):enabled:hover {
            background:var(--admin-primary-hover); border-color:var(--admin-primary-hover);
            color:var(--admin-primary-ink);
        }
        .st-key-admin_workspace :is(h1, h2) {
            font-size:clamp(1.55rem, 2.5vw, 1.9rem) !important;
            letter-spacing:-.025em;
            line-height:1.2;
        }
        .st-key-admin_workspace [data-testid="stMetric"] {
            background:linear-gradient(180deg, var(--admin-accent-tint), transparent 48%) var(--admin-surface);
            border-color:var(--admin-border);
            border-radius:.75rem;
            box-shadow:var(--admin-shadow);
            transition:border-color .18s ease, box-shadow .18s ease;
        }
        .st-key-admin_workspace [data-testid="stMetric"]:hover {
            border-color:var(--admin-accent-border);
        }
        .st-key-admin_workspace [data-testid="stMetricLabel"] {
            color:var(--admin-muted); font-weight:600;
        }
        .st-key-admin_workspace [data-testid="stMetricLabel"] p {white-space:normal}
        .st-key-admin_workspace [data-testid="stMetricValue"] {
            color:var(--admin-accent);
            font-weight:700;
            font-variant-numeric:tabular-nums;
        }
        [class*="st-key-admin_kpi_tone_green_"] {--admin-accent:var(--admin-kpi-green)}
        [class*="st-key-admin_kpi_tone_amber_"] {--admin-accent:var(--admin-kpi-amber)}
        [class*="st-key-admin_kpi_tone_red_"] {--admin-accent:var(--admin-kpi-red)}
        [class*="st-key-admin_kpi_tone_blue_"] {--admin-accent:var(--admin-kpi-blue)}
        [class*="st-key-admin_kpi_tone_"] {
            position:relative;
            --admin-accent-tint:color-mix(in srgb, var(--admin-accent) var(--kpi-tint), transparent);
            --admin-accent-border:color-mix(in srgb, var(--admin-accent) var(--kpi-border), transparent);
        }
        [class*="st-key-admin_kpi_tone_"] [class*="st-key-admin_kpi_action_"] {
            position:absolute;
            inset:0;
            z-index:2;
            opacity:0;
        }
        [class*="st-key-admin_kpi_action_"] button {
            position:absolute;
            inset:0;
            width:100%;
            height:100%;
            cursor:pointer;
        }
        .st-key-admin_workspace [class*="st-key-admin_kpi_tone_"] [data-testid="stMetric"] {
            border-color:var(--admin-accent-border);
        }
        [class*="st-key-admin_kpi_tone_"]:has(button:focus-visible) [data-testid="stMetric"] {
            outline:2px solid var(--admin-accent);
            outline-offset:2px;
        }
        .st-key-admin_page_header {position:relative; background:transparent !important; padding:0; border:0;}
        .admin-page-banner {
            position:relative;
            min-height:4.4rem;
            padding:.85rem 9.5rem .9rem 1.1rem;
            border:1px solid #273245;
            border-radius:.75rem;
            background:#172030 !important;
            color:#f1f5f9;
        }
        html[data-era-theme="light"] .admin-page-banner {
            background:#e8f3ef !important;
            border-color:#cde0db;
            color:#18332f;
        }
        .admin-page-banner h2 {
            margin:0; font-size:clamp(1.35rem, 2.2vw, 1.75rem); font-weight:750;
            letter-spacing:-.025em; line-height:1.2;
        }
        .admin-page-banner p {
            margin:.28rem 0 0; color:var(--admin-muted); font-size:.92rem; line-height:1.4;
        }
        .admin-page-banner .admin-page-time {
            position:absolute; right:7.25rem; top:50%; transform:translateY(-50%);
            color:var(--admin-muted); font-size:.85rem; white-space:nowrap;
        }
        .st-key-admin_page_header_actions {
            position:absolute; right:.75rem; top:50%; transform:translateY(-50%);
            width:auto !important;
        }
        .st-key-admin_workspace [data-testid="stCaptionContainer"] p {color:var(--admin-muted);opacity:1}
        .st-key-admin_workspace :is(h1, h2, h3) {color:var(--admin-ink)}
        .st-key-admin_workspace :is(.st-key-admin_health, [class*="st-key-admin_panel_"], .st-key-admin_live_inspector) {
            background:var(--admin-surface);
            border-color:var(--admin-border);
            border-radius:.75rem;
            box-shadow:var(--admin-shadow);
        }
        .st-key-admin_workspace [data-testid="stBaseButton-secondary"]:enabled:hover {
            border-color:var(--admin-accent-border);
            background:var(--admin-hover);
            color:var(--admin-accent);
        }
        .st-key-admin_workspace [data-testid="stTabs"] button[aria-selected="true"] {
            color:var(--admin-accent) !important;
            border-bottom-color:var(--admin-accent) !important;
        }
        .st-key-admin_workspace [data-testid="stTabs"] [data-baseweb="tab-highlight"] {
            background-color:var(--admin-accent) !important;
        }
        .st-key-admin_workspace [data-testid="stSegmentedControl"] button[aria-pressed="true"],
        .st-key-admin_workspace [data-testid="stPills"] button[aria-pressed="true"] {
            border-color:var(--admin-accent) !important;
            background:var(--admin-accent-soft) !important;
            color:var(--admin-accent) !important;
        }
        .st-key-admin_user_status [data-testid="stButtonGroup"] > div {
            gap:4px !important;
            overflow:visible !important;
            border-radius:0 !important;
        }
        .st-key-admin_user_status [data-testid="stButtonGroup"] button {
            margin:0 !important;
            padding:.24rem .52rem !important;
            min-height:2.05rem !important;
            white-space:nowrap !important;
        }
        .st-key-admin_user_status [data-testid="stButtonGroup"] button p {
            font-size:.81rem !important;
            line-height:1.25 !important;
        }
        .st-key-admin_workspace :is(input, textarea, [data-baseweb="select"] > div):focus-within {
            border-color:var(--admin-accent) !important;
            box-shadow:0 0 0 1px var(--admin-accent-border) !important;
        }
        .st-key-admin_health {margin-top:.15rem}
        .st-key-admin_health [data-testid="stCaptionContainer"] p {color:var(--admin-muted)}
        :is(.st-key-admin_panel_attention, .st-key-admin_panel_audit) {
            container-type:inline-size;
        }
        :is(.st-key-admin_attention_heading, .st-key-admin_audit_heading) {
            display:grid;
            grid-template-columns:minmax(0, 1fr) auto;
            align-items:center;
            min-height:2.5rem;
            column-gap:.5rem;
        }
        :is(.st-key-admin_attention_heading, .st-key-admin_audit_heading) h3 {
            font-size:clamp(1rem, 5.5cqi, 1.75rem);
        }
        .st-key-admin_audit_scroll {
            position:relative;
            min-height:max-content;
            overflow-y:auto;
            padding-bottom:2px;
        }
        /* The first three cards size the viewport. Older cards extend its scroll area. */
        .st-key-admin_audit_scroll > :has(> .st-key-admin_audit_more) {
            position:absolute;
            inset:calc(100% + .5rem) 0 auto;
        }
        .st-key-admin_audit_scroll [class*="st-key-admin_audit_card_"] {
            padding:.5rem .75rem;
            border-color:var(--admin-border);
        }
        .st-key-admin_audit_scroll [class*="st-key-admin_audit_entry_heading_"] {
            display:grid;
            grid-template-columns:minmax(0, 1fr) auto;
            align-items:start;
        }
        .st-key-admin_audit_scroll [data-testid="stText"] {
            font-size:.88rem;
            line-height:1.3;
        }
        .st-key-admin_audit_scroll [data-testid="stText"] span {
            white-space:pre-wrap;
            overflow-wrap:anywhere;
        }
        .st-key-admin_audit_scroll [data-testid="stCaptionContainer"] {
            opacity:1;
        }
        .st-key-admin_audit_scroll [data-testid="stCaptionContainer"] p {
            color:var(--admin-muted);
            white-space:nowrap;
            text-align:right;
            margin:0;
        }
        :is(.st-key-admin_accounts_view, .st-key-admin_history) [data-testid="stDataFrame"] {
            outline:1px solid var(--admin-border); outline-offset:-1px; border-radius:.65rem;
        }
        @media (min-width: 761px) {
            body:has(.era5-shell) .block-container:has(.st-key-admin_workspace) {
                padding-top: 3rem !important;
            }
        }
    </style>""")
    bridge_key = "era5.admin.v1." + sha256(os.getenv("API_BASE_URL", "http://127.0.0.1:8000").rstrip("/").encode()).hexdigest()[:20]
    token = st.session_state.get(_TOKEN_KEY)
    expires_at = st.session_state.get(_EXPIRY_KEY)
    valid_local = bool(token and type(expires_at) is int and expires_at > int(time.time()))
    with st.container(key="era5_admin_auth_bridge"):
        bridge = _BRIDGE(key="admin_browser_auth_bridge", data={
            "key": bridge_key,
            "request": st.session_state.setdefault("admin_restore_request", uuid4().hex),
            "mode": "write" if valid_local else "clear" if st.session_state.get("admin_restore_ready") else "read",
            "session": {"access_token": token, "expires_at": expires_at} if valid_local else None,
        }, height=0, on_restored_change=lambda: None)
    ticket = st.query_params.get("handoff")
    redeemed_ticket_key = sha256(ticket.encode()).hexdigest() if ticket else None
    already_redeemed = bool(
        ticket
        and st.session_state.get("admin_handoff_ticket_key") == redeemed_ticket_key
        and valid_local
    )
    api = _client()
    user = None
    if valid_local and (not ticket or already_redeemed):
        user = _current_admin(api)
        if user is None:
            return
    stage = st.empty()
    if not valid_local and not st.session_state.get("admin_restore_ready") and not ticket:
        restored = getattr(bridge, "restored", None)
        if isinstance(restored, dict):
            st.session_state["admin_restore_ready"] = True
            saved = restored.get("session")
            if isinstance(saved, dict):
                saved_token, saved_expiry = saved.get("access_token"), saved.get("expires_at")
                if isinstance(saved_token, str) and saved_token and type(saved_expiry) is int and saved_expiry > int(time.time()):
                    st.session_state[_TOKEN_KEY] = saved_token
                    st.session_state[_EXPIRY_KEY] = saved_expiry
                    st.rerun()
        elif st.session_state.get("admin_restore_ready") is False or st.context.headers.get("Sec-WebSocket-Key"):
            # A browser acknowledges the read even when it has no saved session.
            # AppTest and the HTTP agent can render the form without executing JavaScript.
            return
    if ticket and not already_redeemed:
        try:
            session = api.redeem_admin_handoff(ticket)
        except DashboardApiError as exc:
            st.query_params.clear()
            with stage.container(key="admin_handoff_view"):
                if exc.status_code == 401:
                    st.error("Mã chuyển trang đã hết hạn hoặc đã được dùng. Hãy tạo mã mới từ trang chính.")
                elif exc.status_code == 404:
                    st.error("Backend chưa có API chuyển trang admin. Hãy khởi động lại toàn bộ dịch vụ bằng docker compose up -d --build.")
                else:
                    st.error(f"Không thể xác nhận mã chuyển trang (HTTP {exc.status_code or 'lỗi kết nối'}): {exc}")
                retry_url = os.getenv("MAIN_APP_URL", "http://localhost:8501").rstrip("/") + "/?retry_admin=1"
                st.link_button("Tạo lại liên kết từ trang chính", retry_url, type="primary")
            return
        _store_admin_session(session)
        st.session_state["admin_handoff_ticket_key"] = redeemed_ticket_key
        st.query_params.clear()
        st.rerun()
    elif already_redeemed:
        # Streamlit can rerun before the browser applies query-param removal.
        # The exchange is one-time, so continue with the session already issued.
        st.query_params.clear()
    if user is None:
        with stage.container(key="admin_login_view"):
            _render_admin_login()
        return
    with stage.container(key="admin_workspace"):
        _render_admin_sidebar(api, user["username"])
        section = st.session_state.get("admin_section")
        if section == "accounts":
            with st.container(key="admin_accounts_view"):
                _render_accounts(api, user)
        elif section == "collections":
            with st.container(key="admin_collections_view"):
                _render_collections(api)
        elif section == "live-schedules":
            with st.container(key="admin_live_view"):
                _render_live_schedules(api)
        elif section == "system":
            with st.container(key="admin_system_view"):
                _render_system(api)
        elif section == "notifications":
            with st.container(key="admin_notifications_view"):
                _render_notifications_page(api)
        else:
            with st.container(key="admin_overview_view"):
                _render_overview(api)

