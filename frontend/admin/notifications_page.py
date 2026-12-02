"""Admin notification publishing and management."""
from html import escape

import streamlit as st

from frontend.api_client import DashboardApiClient, DashboardApiError
from frontend.notifications import NOTIFICATION_CATEGORIES, NOTIFICATION_LEVELS

from .shell import format_vn_time, render_page_header


def _render_notifications_page(api: DashboardApiClient) -> None:
    render_page_header(
        "Quản lý thông báo",
        "Đăng thông báo nền tảng, dòng thời gian cập nhật và theo dõi lượt đọc của người dùng.",
    )
    with st.container(border=True, key="admin_system_announcement", gap="small"):
        _render_notification_manager(api)


def _publish_notification(api: DashboardApiClient) -> None:
    fields = {
        "title": st.session_state["admin_notification_title"].strip(),
        "message": st.session_state["admin_notification_message"].strip(),
        "category": st.session_state["admin_notification_category"],
        "level": st.session_state["admin_notification_level"],
        "pinned": st.session_state["admin_notification_pinned"],
    }
    if not fields["title"] or not fields["message"]:
        st.session_state["admin_notification_error"] = "Vui lòng nhập tiêu đề và nội dung thông báo."
        return
    try:
        api.admin_create_notification(**fields)
    except DashboardApiError as exc:
        st.session_state["admin_notification_error"] = str(exc)
    else:
        st.session_state.update({
            "admin_notification_title": "", "admin_notification_message": "",
            "admin_notification_category": "announcement", "admin_notification_level": "info",
            "admin_notification_pinned": False,
        })
        st.toast("Đã đăng thông báo.", icon=":material/check_circle:")


def _render_system_announcement(api: DashboardApiClient) -> None:
    announcement = api.get_system_announcement()
    with st.expander("Banner thông báo toàn hệ thống"):
        with st.form("admin_announcement_form", border=False):
            enabled = st.toggle("Hiện banner trên trang làm việc", value=announcement["enabled"],
                                key="admin_announcement_enabled")
            levels = tuple(NOTIFICATION_LEVELS)
            level = st.selectbox("Mức độ", levels, index=levels.index(announcement.get("level", "info")),
                                 format_func=NOTIFICATION_LEVELS.__getitem__, key="admin_announcement_level")
            message = st.text_input("Nội dung banner", value=announcement.get("message", ""),
                                    key="admin_announcement_message")
            submitted = st.form_submit_button("Lưu banner", key="admin_save_announcement")
        if submitted:
            try:
                api.admin_update_announcement(enabled, level, message.strip())
            except DashboardApiError as exc:
                st.error(str(exc))
            else:
                st.toast("Đã lưu banner thông báo.", icon=":material/check_circle:")
                st.rerun()


def _render_notification_manager(api: DashboardApiClient) -> None:
    st.subheader("Thông báo hệ thống")
    with st.form("admin_notification_form", border=False):
        st.text_input("Tiêu đề", max_chars=160, key="admin_notification_title")
        category, level = st.columns(2, gap="small")
        category.selectbox(
            "Loại", tuple(NOTIFICATION_CATEGORIES), format_func=NOTIFICATION_CATEGORIES.__getitem__,
            key="admin_notification_category",
        )
        level.selectbox(
            "Mức độ", tuple(NOTIFICATION_LEVELS), format_func=NOTIFICATION_LEVELS.__getitem__,
            key="admin_notification_level",
        )
        st.text_area("Nội dung", max_chars=4000, key="admin_notification_message")
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            st.checkbox("Ghim lên đầu", key="admin_notification_pinned")
            st.form_submit_button(
                "Đăng thông báo", key="admin_publish_notification", type="primary", icon=":material/send:",
                on_click=_publish_notification, args=(api,),
            )
    if error := st.session_state.pop("admin_notification_error", None):
        st.error(error)

    st.markdown("**Thông báo đã đăng**")
    try:
        with st.spinner("Đang tải danh sách thông báo…"):
            notifications = api.admin_list_notifications()
    except DashboardApiError as exc:
        st.caption(f"Không tải được danh sách thông báo. {exc}")
        return
    if not notifications:
        st.caption("Chưa có thông báo nào.")
    for notification in notifications:
        _render_notification_row(api, notification)


def _render_notification_row(api: DashboardApiClient, notification: dict) -> None:
    notification_id = notification["id"]
    active, pinned = notification["is_active"], notification["pinned"]
    with st.container(border=True, key=f"admin_notification_{notification_id}", gap="xsmall"):
        with st.container(horizontal=True, vertical_alignment="center", gap="small"):
            title = escape(notification["title"])
            st.html(f'<strong>{title}</strong>')
            if pinned:
                st.badge("Đã ghim", icon=":material/push_pin:")
            st.badge(NOTIFICATION_CATEGORIES[notification["category"]], color="gray")
            st.badge(NOTIFICATION_LEVELS[notification["level"]], color={
                "info": "blue", "warning": "orange", "maintenance": "red",
            }[notification["level"]])
            st.badge("Đang hiện" if active else "Đang ẩn", color="green" if active else "gray")
        st.text(notification["message"])
        st.caption(f"Đã đọc {notification['read_count']:,} · {format_vn_time(notification['created_at'])} (UTC+7)")
        changes = {}
        with st.container(horizontal=True, gap="small"):
            if st.button(
                "Ẩn" if active else "Hiện", key=f"admin_notification_active_{notification_id}",
                icon=":material/visibility_off:" if active else ":material/visibility:", type="tertiary",
            ):
                changes["is_active"] = not active
            if st.button(
                "Bỏ ghim" if pinned else "Ghim", key=f"admin_notification_pin_{notification_id}",
                icon=":material/push_pin:", type="tertiary",
            ):
                changes["pinned"] = not pinned
            if st.button("Xóa", key=f"admin_notification_delete_{notification_id}",
                         icon=":material/delete:", type="tertiary"):
                _confirm_delete_notification(api, notification_id, notification["title"])
        if changes:
            try:
                api.admin_update_notification(notification_id, **changes)
            except DashboardApiError as exc:
                st.error(str(exc))
            else:
                st.rerun()


@st.dialog("Xóa thông báo")
def _confirm_delete_notification(api: DashboardApiClient, notification_id: int, title: str) -> None:
    st.text(f'Xóa vĩnh viễn thông báo “{title}”?')
    with st.container(horizontal=True, gap="small"):
        if st.button("Xóa thông báo", key=f"admin_notification_delete_confirm_{notification_id}", type="primary"):
            try:
                api.admin_delete_notification(notification_id)
            except DashboardApiError as exc:
                st.error(str(exc))
            else:
                st.toast("Đã xóa thông báo.", icon=":material/check_circle:")
                st.rerun()
        if st.button("Hủy", key=f"admin_notification_delete_cancel_{notification_id}"):
            st.rerun()
