"""ERA assistant configuration, usage, and shared cache."""
import pandas as pd
import streamlit as st

from backend.app.ai.agent import INSTRUCTIONS
from backend.app.ai.config import (
    DEFAULT_MAX_OUTPUT_TOKENS, DEFAULT_MODEL, DEFAULT_TIMEOUT_SECONDS, MIN_OUTPUT_TOKENS, PROVIDER_BASE_URLS,
)
from backend.app.ai.db_tools import GUIDES
from backend.app.ai.project_knowledge import normalize
from frontend.api_client import DashboardApiClient, DashboardApiError

from .shell import format_bytes, render_page_header


_PROVIDER_PRESETS = {
    "modelapi": ("ModelAPI.vn (Mặc định)", PROVIDER_BASE_URLS["modelapi"], (
        "gpt-6-luna", "gpt-6.2-sol", "gpt-6.2-astra", "gpt-6.1-sol", "gpt-6.1-terra",
        "gpt-6-sol", "gpt-6-astra", "gpt-5.6-sol", "gpt-5.6-luna", "gpt-5.6-terra",
    )),
    "gemini": ("Google Gemini (Free)", PROVIDER_BASE_URLS["gemini"], (
        "gemini-flash-lite-latest", "gemini-flash-latest",
        "gemini-3.8-flash", "gemini-3.5-flash", "gemini-3.1-flash-lite",
    )),
    "groq": ("Groq (Free)", PROVIDER_BASE_URLS["groq"], (
        "llama-3.3-70b-versatile", "llama-3.1-8b-instant", "qwen-qwq-32b",
    )),
    "openrouter": ("OpenRouter (Free)", PROVIDER_BASE_URLS["openrouter"], (
        "meta-llama/llama-3.3-70b-instruct:free", "google/gemma-3-27b-it:free",
        "deepseek/deepseek-chat-v3-0324:free",
    )),
    "mistral": ("Mistral AI (Free)", PROVIDER_BASE_URLS["mistral"], (
        "mistral-small-latest", "open-mistral-nemo",
    )),
    "openai": ("OpenAI", PROVIDER_BASE_URLS["openai"], ("gpt-4o-mini", "gpt-4.1-mini")),
    "custom": ("Tùy chỉnh (Custom URL)", "", ()),
}
_LEGACY_GROQ_MODELS = ("openai/gpt-oss-20b", "openai/gpt-oss-120b")
_PROVIDER_KEY_URLS = {
    "modelapi": ("ModelAPI.vn", "https://modelapi.vn"),
    "gemini": ("Google AI Studio", "https://aistudio.google.com/apikey"),
    "groq": ("Groq Console", "https://console.groq.com/keys"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/keys"),
    "mistral": ("Mistral AI", "https://console.mistral.ai/api-keys"),
    "openai": ("OpenAI Platform", "https://platform.openai.com/api-keys"),
}
_ERA_REASONING = {"low": "Thấp — phản hồi nhanh nhất", "medium": "Trung bình", "high": "Cao"}
_GUIDE_LABELS = {
    "supported_questions": "Ứng dụng hỗ trợ hỏi gì",
    "collect": "Cách thu thập",
    "saved_data": "Kho dữ liệu",
    "charts": "Biểu đồ",
    "quality": "Chất lượng dữ liệu",
    "missing_data": "Xử lý thiếu dữ liệu",
}
_PROMPT_KEY = "admin_era_system_prompt"
_KNOWLEDGE_FIELDS = ("title", "keywords", "summary", "is_active")


def _render_system(api: DashboardApiClient) -> None:
    render_page_header(
        "Cấu hình AI",
        "Quản lý nguồn AI, giới hạn sử dụng, chỉ thị và kiến thức của Trợ lý ERA.",
    )
    _render_era_control_card(api)


def _render_shared_cache_card(api: DashboardApiClient, cache: dict | None) -> None:
    with st.container(border=True, key="admin_shared_cache", gap="small"):
        head_l, head_r = st.columns([2, 2], vertical_alignment="center")
        with head_l:
            st.markdown("**Kho Cache dùng chung (Open-Meteo)**")
            st.caption("Tái sử dụng dữ liệu giữa các tài khoản (Gap-Filling & Singleflight).")
        if cache is None:
            st.caption("Không tải được thống kê cache dùng chung.")
            return
        with head_r.container(horizontal=True, horizontal_alignment="right", gap="small"):
            if st.button("Dọn cache Live hết hạn", key="admin_prune_shared_cache", icon=":material/cleaning_services:"):
                try:
                    result = api.admin_prune_shared_cache()
                except DashboardApiError as exc:
                    st.error(str(exc))
                else:
                    st.toast(f"Đã dọn {result['deleted']:,} bản ghi Live hết hạn.", icon=":material/check_circle:")
                    st.rerun()
            if st.button("Xóa sạch Shared Cache", key="admin_clear_shared_cache", icon=":material/delete:"):
                _confirm_clear_shared_cache(api)

        hits = cache.get("cache_hits", 0)
        fills = cache.get("gap_fills", 0)
        total = hits + fills + cache.get("cache_misses", 0)
        hit_rate = f"{hits / total:.1%}" if total else None
        grids, rows, hit, gap = st.columns(4, gap="small")
        grids.metric(
            "Điểm lưới đã cache", f"{cache.get('unique_grids', 0):,}",
            delta="Tọa độ Open-Meteo", delta_color="off", delta_arrow="off",
            border=True, height="stretch",
        )
        rows.metric(
            "Bản ghi dùng chung", f"{cache.get('total_rows', 0):,}",
            delta=format_bytes(cache.get("db_bytes")), delta_color="off", delta_arrow="off",
            border=True, height="stretch",
        )
        hit.metric(
            "Cache Hit (0 HTTP)", f"{hits:,}",
            delta=f"Tỷ lệ {hit_rate}" if hit_rate else "Chưa có lượt gọi", delta_color="off", delta_arrow="off",
            border=True, height="stretch",
        )
        gap.metric(
            "Gap-Fill / Gộp luồng", f"{fills:,} · {cache.get('singleflight_deduped', 0):,}",
            delta="Bù thiếu · Singleflight", delta_color="off", delta_arrow="off",
            border=True, height="stretch",
        )


@st.dialog("Xác nhận xóa cache dùng chung")
def _confirm_clear_shared_cache(api: DashboardApiClient) -> None:
    st.warning("Xóa toàn bộ bản ghi Open-Meteo dùng chung và đặt lại bộ đếm cache?")
    with st.container(horizontal=True, gap="small"):
        if st.button("Xóa toàn bộ cache", key="admin_clear_shared_cache_confirm", type="primary"):
            try:
                result = api.admin_clear_shared_cache()
            except DashboardApiError as exc:
                st.error(str(exc))
            else:
                st.toast(f"Đã xóa {result['deleted']:,} bản ghi cache.", icon=":material/check_circle:")
                st.rerun()
        if st.button("Hủy", key="admin_clear_shared_cache_cancel"):
            st.rerun()


def _reset_era_model_selection() -> None:
    st.session_state.pop("admin_era_model", None)
    st.session_state.pop("admin_era_custom_model", None)
    st.session_state.pop("admin_era_custom_url", None)


def _render_era_control_card(api: DashboardApiClient) -> None:
    try:
        control = api.admin_get_era_control()
    except DashboardApiError as exc:
        st.caption(f"Không tải được cấu hình ERA. {exc}")
        return

    policy, summary = control["policy"], control["summary"]
    effective = control.get("effective", {})
    active_model = effective.get("model")
    kpis = st.columns(4, gap="small")
    kpis[0].metric("Lượt hỏi 24h", summary["total_24h"], border=True, height="stretch")
    kpis[1].metric("Lỗi 24h", summary["error_count_24h"], border=True, height="stretch")
    kpis[2].metric("Độ trễ TB (ms)", summary["avg_latency_ms_24h"], border=True, height="stretch")
    if "effective" in control:
        kpis[3].metric(
            "Model đang dùng", active_model.rsplit("/", 1)[-1] if active_model else "—",
            help=active_model, border=True, height="stretch",
        )
    else:
        kpis[3].metric("Trạng thái", "Đang bật" if policy["enabled"] else "Đang tắt", border=True, height="stretch")

    if st.session_state.pop("admin_era_reset_key_fields", False):
        st.session_state.pop("admin_era_api_key", None)
        st.session_state.pop("admin_era_clear_api_key", None)
    for key in st.session_state.pop("admin_era_refresh_fields", ()):
        st.session_state.pop(key, None)

    with st.container(border=True, key="admin_era_control", gap="small"):
        _render_era_control_form(api, control, policy, summary, effective)


def _render_era_control_form(api: DashboardApiClient, control: dict, policy: dict, summary: dict, effective: dict) -> None:
    with st.container(horizontal=True, horizontal_alignment="distribute", vertical_alignment="center", gap="small"):
        st.markdown("**Cấu hình & Huấn luyện Trợ lý ERA**")
        submitted = st.button("Lưu cấu hình ERA", key="admin_save_era_policy",
                              type="primary", icon=":material/save:")
    save_status = st.empty()
    source_tab, controls_tab, studio_tab = st.tabs([
        "Cấu hình nguồn AI & Model", "Kiểm soát chức năng & Hạn mức", "Huấn luyện & Kiến thức ERA",
    ], key="admin_era_tabs")
    presets = _PROVIDER_PRESETS
    saved_preset = policy.get("provider_preset", "modelapi")
    if saved_preset == "default":
        saved_preset = "modelapi"
    saved_url = policy.get("base_url", "")
    saved_effort = policy.get("reasoning_effort") or "low"
    token_default = max(
        MIN_OUTPUT_TOKENS, effective.get("max_output_tokens") or policy.get("max_output_tokens") or DEFAULT_MAX_OUTPUT_TOKENS,
    )
    timeout_default = max(
        10, round(effective.get("timeout_seconds") or policy.get("timeout_seconds") or DEFAULT_TIMEOUT_SECONDS),
    )
    with source_tab:
        source_col, url_col = st.columns(2)
        preset = source_col.selectbox(
            "Nguồn API AI", tuple(presets), index=tuple(presets).index(saved_preset),
            format_func=lambda option: presets[option][0], key="admin_era_provider",
            on_change=_reset_era_model_selection,
        )
        _, preset_url, preset_models = presets[preset]
        if preset == "custom":
            base_url = url_col.text_input(
                "Base URL", value=saved_url if preset == saved_preset else "",
                key="admin_era_custom_url", placeholder="https://example.com/v1",
            ).strip()
        else:
            base_url = saved_url if preset == saved_preset else ""
            url_col.text_input("Base URL", value=base_url or preset_url, disabled=True)

        model_col, effort_col = st.columns(2)
        saved_model = policy.get("model") or DEFAULT_MODEL
        selected_model = saved_model if preset == saved_preset else next(iter(preset_models), "")
        suggestions = preset_models
        if preset == "groq":
            suggestions += _LEGACY_GROQ_MODELS
        model_options = (*suggestions, None)
        model = model_col.selectbox(
            "Model AI", model_options,
            index=model_options.index(selected_model) if selected_model in suggestions else len(suggestions),
            format_func=lambda option: "Nhập model tùy chỉnh" if option is None else option,
            key="admin_era_model",
        )
        if model is None:
            model = model_col.text_input("Tên model tùy chỉnh", value=selected_model, key="admin_era_custom_model")
        effort = effort_col.selectbox(
            "Mức suy luận (Reasoning)", tuple(_ERA_REASONING),
            index=tuple(_ERA_REASONING).index(saved_effort),
            format_func=_ERA_REASONING.__getitem__, key="admin_era_reasoning",
            help="Mức độ suy luận trước khi trả lời: Thấp (nhanh nhất, mặc định), Trung bình (cân bằng), Cao (phân tích sâu hơn nhưng chậm hơn).",
        )
        tokens_col, timeout_col = st.columns(2)
        max_output_tokens = tokens_col.number_input(
            "Độ dài tối đa phản hồi (tokens)", min_value=MIN_OUTPUT_TOKENS, max_value=4096,
            value=token_default, step=128, key="admin_era_max_output_tokens",
        )
        timeout_seconds = timeout_col.number_input(
            "Thời gian chờ phản hồi (giây)", min_value=10, max_value=120,
            value=timeout_default, step=5, key="admin_era_timeout_seconds",
        )
        key_col, key_meta = st.columns([2, 1], vertical_alignment="bottom")
        api_key = key_col.text_input(
            "API Key", type="password", key="admin_era_api_key",
            placeholder=policy.get("api_key_masked") or control.get("api_key_masked") or "Nhập API Key",
        ).strip()
        has_override = policy.get("has_api_key_override", control.get("has_api_key_override", False))
        with key_meta:
            st.badge(
                "Đang dùng key cấu hình trên Admin" if has_override
                else "Tạm dùng key khởi tạo",
                color="green" if has_override else "gray",
            )
            clear_api_key = has_override and st.checkbox(
                "Xóa key trên Admin", key="admin_era_clear_api_key",
            )
        if key_link := _PROVIDER_KEY_URLS.get(preset):
            link_label, link_url = key_link
            st.caption(f"Chưa có API Key? [Lấy key tại {link_label} ↗]({link_url})")
        test_connection = st.button(
            "Kiểm tra kết nối AI", key="admin_test_era_connection",
            icon=":material/network_check:", help="Kiểm tra nguồn AI & API Key đang nhập (không cần lưu trước).",
        )
        connection_status = st.empty()

    with controls_tab:
        toggles, quota = st.columns(2)
        enabled = toggles.toggle("Bật Trợ lý ERA toàn hệ thống", value=policy["enabled"], key="admin_era_enabled")
        hourly_limit = quota.number_input(
            "Giới hạn câu hỏi / giờ / user (0 = không giới hạn)",
            min_value=0, max_value=500, value=policy["hourly_limit"], step=1, key="admin_era_hourly_limit",
        )
        allow_db_tools = toggles.toggle("Cho phép ERA truy vấn kho dữ liệu SQLite",
                                       value=policy.get("allow_db_tools", True), key="admin_era_allow_db_tools")
        allow_ui_actions = toggles.toggle("Cho phép ERA gợi ý nút thao tác UI",
                                         value=policy.get("allow_ui_actions", True), key="admin_era_allow_ui_actions")
    with studio_tab:
        training_changes = _render_era_training(api, control.get("defaults", {}), policy)

    if submitted:
        values = {
            "provider_preset": preset, "base_url": base_url, "model": model.strip(),
            "reasoning_effort": effort, "allow_db_tools": allow_db_tools, "allow_ui_actions": allow_ui_actions,
        }
        previous = {
            "provider_preset": saved_preset, "base_url": saved_url,
            "model": saved_model,
            "reasoning_effort": saved_effort, "allow_db_tools": policy.get("allow_db_tools", True),
            "allow_ui_actions": policy.get("allow_ui_actions", True),
        }
        changes = {name: value for name, value in values.items() if value != previous[name]}
        changes.update(training_changes)
        if preset != saved_preset:
            changes["model"] = values["model"]
        if max_output_tokens != token_default:
            changes["max_output_tokens"] = max_output_tokens
        if timeout_seconds != timeout_default:
            changes["timeout_seconds"] = timeout_seconds
        if clear_api_key:
            changes["clear_api_key"] = True
        elif api_key:
            changes["api_key_override"] = api_key
        try:
            api.admin_update_era_control(enabled, hourly_limit, **changes)
        except DashboardApiError as exc:
            save_status.error(str(exc))
        else:
            st.session_state["admin_era_reset_key_fields"] = True
            _refresh_era_fields("Đã lưu cấu hình ERA.", *_era_training_field_keys(training_changes))

    if test_connection:
        test_payload = {
            "provider_preset": preset,
            "base_url": base_url,
            "model": model.strip(),
            "clear_api_key": bool(clear_api_key),
        }
        if api_key and not clear_api_key:
            test_payload["api_key_override"] = api_key
        try:
            result = api.admin_test_era_connection(**test_payload)
        except DashboardApiError as exc:
            connection_status.error(str(exc))
        else:
            status = connection_status.success if result["ok"] else connection_status.error
            status(f'{result["detail"]} · {result["latency_ms"]} ms')

    if users := summary["by_user"]:
        with st.expander("Tài khoản sử dụng ERA nhiều nhất"):
            st.dataframe(
                pd.DataFrame(users[:5]).rename(columns={
                    "username": "Tài khoản", "count_24h": "Lượt hỏi 24h", "count_7d": "Lượt hỏi 7 ngày",
                    "error_count_24h": "Lỗi 24h",
                }),
                hide_index=True, width="stretch", alt="Tài khoản sử dụng ERA nhiều nhất", key="admin_era_usage",
            )


def _refresh_era_fields(message: str, *keys: str) -> None:
    st.session_state["admin_era_refresh_fields"] = keys
    st.toast(message, icon=":material/check_circle:")
    st.rerun()


def _guide_key(topic: str) -> str:
    return f"admin_era_guide_{topic}"


def _era_training_field_keys(changes: dict) -> list[str]:
    keys = []
    if "system_prompt_override" in changes:
        keys.append(_PROMPT_KEY)
    if "admin_note" in changes:
        keys.append("admin_era_note")
    if "guides_override" in changes:
        keys.extend(_guide_key(topic) for topic in _GUIDE_LABELS)
    return keys


def _reset_era_training(api: DashboardApiClient, policy: dict, message: str, **changes) -> None:
    try:
        api.admin_update_era_control(policy["enabled"], policy["hourly_limit"], **changes)
    except DashboardApiError as exc:
        st.error(str(exc))
    else:
        _refresh_era_fields(message, *_era_training_field_keys(changes))


def _render_era_training(api: DashboardApiClient, defaults: dict, policy: dict) -> dict:
    default_prompt = defaults.get("system_prompt", INSTRUCTIONS)
    saved_prompt = policy.get("system_prompt_override", "")
    changes = {}
    with st.container(border=True, gap="small"):
        st.subheader("Chỉ thị hệ thống và ghi chú")
        st.badge(
            "Đang dùng System Prompt tùy chỉnh" if saved_prompt else "Đang dùng System Prompt mặc định",
            color="blue" if saved_prompt else "gray",
        )
        prompt = st.text_area(
            "Chỉ thị hệ thống (System Prompt)", value=saved_prompt or default_prompt,
            height=320, max_chars=12000, key=_PROMPT_KEY,
        ).strip()
        st.caption(
            "Lưu ý: Giữ nguyên tên các công cụ kỹ thuật (`prepare_collection`, `search_collections`, "
            "`analyze_chart`, `prepare_view`, `project_knowledge`, `answer_question`, `finish`) "
            "để ERA gọi đúng chức năng."
        )
        saved_note = policy.get("admin_note", "")
        note = st.text_area(
            "Ghi chú hướng dẫn thêm cho ERA (tùy chọn)", value=saved_note, max_chars=500, height=96,
            placeholder="Ví dụ: Ghi rõ đơn vị (°C, mm, m/s) và múi giờ UTC+7.", key="admin_era_note",
        ).strip()
        prompt_override = "" if prompt == default_prompt.strip() else prompt
        with st.container(horizontal=True, gap="small"):
            if st.button("Áp dụng chỉ thị & ghi chú", key="admin_era_apply_prompt",
                         type="primary", icon=":material/check:"):
                merged_prompt = f"{prompt}\n\n{note}".strip() if note else prompt
                merged_override = "" if merged_prompt == default_prompt.strip() else merged_prompt
                _reset_era_training(
                    api, policy, "Đã cập nhật Chỉ thị hệ thống ERA.",
                    system_prompt_override=merged_override, admin_note="",
                )
            if st.button("Khôi phục System Prompt mặc định", key="admin_era_reset_system_prompt",
                         disabled=not saved_prompt, icon=":material/restore:"):
                _reset_era_training(api, policy, "Đã khôi phục System Prompt mặc định.", system_prompt_override="")
    if prompt_override != saved_prompt:
        changes["system_prompt_override"] = prompt_override
    if note != saved_note:
        changes["admin_note"] = note

    _render_era_knowledge(api)

    saved_guides = policy.get("guides_override", {})
    with st.container(border=True, gap="small"):
        st.subheader("Hướng dẫn thao tác nhanh")
        with st.expander("Tùy chỉnh 6 câu trả lời hướng dẫn nhanh (usage_guide)", icon=":material/menu_book:"):
            st.caption("Dùng nút Lưu cấu hình ERA để áp dụng. Để trống một chủ đề để dùng câu trả lời mặc định.")
            default_guides = defaults.get("guides", GUIDES)
            guide_changes = {}
            for topic, label in _GUIDE_LABELS.items():
                default_text = default_guides[topic]
                text = st.text_area(
                    label, value=saved_guides.get(topic, default_text), height=112,
                    max_chars=2000, key=_guide_key(topic),
                ).strip()
                if text and text != default_text.strip():
                    guide_changes[topic] = text
            with st.container(horizontal=True, gap="small"):
                if st.button("Áp dụng hướng dẫn nhanh", key="admin_era_apply_guides",
                             type="primary", icon=":material/check:"):
                    _reset_era_training(api, policy, "Đã áp dụng hướng dẫn thao tác nhanh.", guides_override=guide_changes)
                if st.button("Khôi phục hướng dẫn mặc định", key="admin_era_reset_guides",
                             disabled=not saved_guides, icon=":material/restore:"):
                    _reset_era_training(api, policy, "Đã khôi phục các hướng dẫn mặc định.", guides_override={})
    if guide_changes != saved_guides:
        changes["guides_override"] = guide_changes
    return changes


def _render_era_knowledge(api: DashboardApiClient) -> None:
    with st.container(border=True, gap="small"):
        st.subheader("Kho kiến thức ERA")
        try:
            cards = api.admin_list_era_knowledge()
        except DashboardApiError as exc:
            st.error(f"Không tải được kho kiến thức ERA. {exc}")
            return
        builtin = sum(card["is_builtin"] for card in cards)
        active = sum(card["is_active"] for card in cards)
        st.caption(f"{builtin} thẻ hệ thống · {len(cards) - builtin} thẻ tự thêm · {active} đang bật")

        with st.expander("➕ Dạy thêm kiến thức mới cho ERA", key="admin_era_knowledge_add"):
            _render_era_knowledge_form(api)

        filters, search = st.columns([3, 2], vertical_alignment="bottom")
        category = filters.pills(
            "Loại thẻ", ["Tất cả", "Tự thêm", "Mặc định hệ thống"], default="Tất cả",
            required=True, key="admin_era_knowledge_type",
        )
        query = normalize(search.text_input(
            "Tìm thẻ kiến thức", key="admin_era_knowledge_search", placeholder="Theo tiêu đề hoặc từ khóa",
        ).strip())
        visible_cards = [
            card for card in cards
            if (category == "Tất cả" or card["is_builtin"] == (category == "Mặc định hệ thống"))
            and query in normalize(f"{card['title']} {card['keywords']}")
        ]
        if not visible_cards:
            st.caption("Không có thẻ kiến thức phù hợp.")
        for card in visible_cards:
            badges = [":gray-badge[Hệ thống]" if card["is_builtin"] else ":blue-badge[Tự thêm]"]
            if card["is_builtin"] and card["customized"]:
                badges.append(":green-badge[Đã tùy chỉnh]")
            if not card["is_active"]:
                badges.append(":orange-badge[Đang tắt]")
            label = " ".join([card["title"], *badges])
            with st.expander(label, key=f"admin_era_knowledge_card_{card['id']}", icon=":material/article:"):
                _render_era_knowledge_form(api, card)


def _render_era_knowledge_form(api: DashboardApiClient, card: dict | None = None) -> None:
    card_id = card["id"] if card else None
    prefix = f"admin_era_knowledge_{card_id or 'new'}"
    content = card or {}
    with st.form(prefix, border=False):
        title = st.text_input("Tiêu đề", value=content.get("title", ""), max_chars=160, key=f"{prefix}_title").strip()
        keywords = st.text_input(
            "Từ khóa kích hoạt (cách nhau bằng dấu cách/phẩy)", value=content.get("keywords", ""),
            max_chars=500, key=f"{prefix}_keywords",
        ).strip()
        summary = st.text_area(
            "Nội dung kiến thức", value=content.get("summary", ""), height=145, max_chars=4000, key=f"{prefix}_summary",
        ).strip()
        active = st.toggle("Đang bật", value=content.get("is_active", True), key=f"{prefix}_is_active")
        with st.container(horizontal=True, gap="small"):
            save = st.form_submit_button(
                "Lưu thẻ" if card else "Thêm thẻ kiến thức", key=f"{prefix}_save",
                type="primary", icon=":material/save:" if card else ":material/add:",
            )
            remove = False
            if card and card["customized"]:
                remove = st.form_submit_button(
                    "Khôi phục gốc" if card["is_builtin"] else "Xóa thẻ", key=f"{prefix}_remove",
                    icon=":material/restore:" if card["is_builtin"] else ":material/delete:",
                )
    keys = [f"{prefix}_{field}" for field in _KNOWLEDGE_FIELDS]
    if save:
        if not (title and keywords and summary):
            st.error("Nhập đủ tiêu đề, từ khóa và nội dung kiến thức.")
            return
        fields = dict(title=title, keywords=keywords, summary=summary, is_active=active)
        try:
            if card_id is None:
                api.admin_create_era_knowledge(**fields)
            else:
                api.admin_update_era_knowledge(card_id, **fields)
        except DashboardApiError as exc:
            st.error(str(exc))
        else:
            _refresh_era_fields("Đã lưu thẻ kiến thức ERA.", *keys)
    elif remove and card is not None:
        try:
            api.admin_delete_era_knowledge(card["id"])
        except DashboardApiError as exc:
            st.error(str(exc))
        else:
            message = "Đã khôi phục thẻ hệ thống." if card["is_builtin"] else "Đã xóa thẻ kiến thức."
            _refresh_era_fields(message, *keys)
