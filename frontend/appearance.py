"""Small layout adjustments; colors and widgets follow Streamlit's native theme."""
import streamlit as st

_THEME_BOOT = st.components.v2.component(
    "era5_theme_boot",
    isolate_styles=False,
    html="<span aria-hidden='true'></span>",
    js="""
export default function({parentElement}) {
  if (parentElement.eraThemeBoot) return;
  parentElement.eraThemeBoot = true;
  let t;
  try { t = localStorage.getItem("era5.appearance.v1"); } catch (_) {}
  if (t !== "light" && t !== "dark") {
    t = matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }
  const root = document.documentElement;
  root.setAttribute("data-era-theme", t);
  try { parent.document.documentElement.setAttribute("data-era-theme", t); } catch (_) {}
  try {
    const collapsed = localStorage.getItem("era5.sidebar.collapsed") === "true";
    root.style.setProperty("--era5-sidebar-width", collapsed ? "4.5rem" : "15rem");
  } catch (_) {}
}
""",
)


def apply_appearance(*, shell=True):
    _THEME_BOOT(key="era5_theme_boot", data={}, height=0)
    sidebar = """
    :root { --era5-sidebar-width: 15rem; }
    [data-testid="stMain"] {
        margin-inline-start: var(--era5-sidebar-width);
        width: calc(100% - var(--era5-sidebar-width));
        min-width: 0;
        flex: 1 1 0%;
        transition: none !important;
    }
    body::before, .era5-workspace-sidebar {
        background: #f2f8f6;
        border-inline-end: 1px solid #cde0db;
    }
    body::before {
        content: "";
        position: fixed;
        inset: 0 auto 0 0;
        width: var(--era5-sidebar-width);
        z-index: 999990;
        pointer-events: none;
    }
    .era5-workspace-sidebar {
        position: fixed !important;
        inset: 0 auto 0 0;
        width: var(--era5-sidebar-width) !important;
        z-index: 999991;
        transition: none !important;
    }
    html[data-era-theme="dark"] body::before,
    html[data-era-theme="dark"] .era5-workspace-sidebar {
        background: #121721;
        border-inline-end-color: #273245;
    }
    .st-key-ai_chat_launcher {
        position: fixed !important;
        right: 12px !important;
        top: 3px !important;
        width: 99px !important;
        height: 55px !important;
        max-width: 99px !important;
        max-height: 55px !important;
        overflow: hidden !important;
        z-index: 1000;
    }
    .st-key-ai_chat_launcher .weather-pet {
        width: 56px !important;
        height: 55px !important;
        max-width: 56px !important;
        max-height: 55px !important;
    }
    @media (max-width: 760px) {
        [data-testid="stMain"] { margin-inline-start: 0; width: 100%; }
        body::before { display: none; }
    }
    """ if shell else ""
    st.markdown("""<style>""" + sidebar + """
    [data-testid="stElementContainer"]:has(> .st-key-era5_theme_boot),
    .st-key-era5_theme_boot {position:absolute;width:0;height:0;overflow:hidden;}
    [data-testid="stElementContainer"]:has(> .st-key-admin_page_header),
    .st-key-admin_page_header {
        background: transparent !important;
        animation: none !important;
        transition: none !important;
    }
    :root {
        --era-surface: light-dark(#ffffff, #121721);
        --era-border: light-dark(#c9dbd6, #273245);
        --era-ink: light-dark(#18332f, #f1f5f9);
        --era-muted: light-dark(#4b635e, #94a3b8);
        --era-accent: light-dark(#0f766e, #60a5fa);
        --era-hover: light-dark(#e5f1ed, #212b3c);
        --era-shadow-color: light-dark(#132e2a12, #0005);
    }
    /* Keep the native theme menu mounted for the sidebar's appearance toggle. */
    [data-testid="stHeader"], [data-testid="stDecoration"],
    [data-testid="stMainMenuButton"] {
        visibility: hidden !important;
        pointer-events: none !important;
    }
    .block-container {
        max-width: 96% !important;
        width: 96% !important;
        padding-top: 4rem;
        padding-bottom: 2.5rem;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
    }
    h1 {font-size:1.8rem!important;letter-spacing:-.025em;}
    h2 {font-size:1.2rem!important;}
    [data-testid="stVerticalBlock"] {gap:.8rem;}
    [data-testid="stMetricValue"] {font-size:1.6rem;}
    /* Streamlit exposes the same block test ID for bordered and plain containers. */
    :is([data-testid="stVerticalBlock"], [data-testid="stHorizontalBlock"]):where(
           .st-key-era5_login_card, .st-key-era5_home_preview, .st-key-era5_home_recent,
           .st-key-collection_form, .st-key-collection_job_detail, .st-key-latest_collection_job,
           [class*="st-key-home_sample_card_"], [class*="st-key-library_card_"],
           .st-key-stored_live_controls, .st-key-chart_live_controls,
           .st-key-admin_shared_cache, .st-key-admin_era_control, .st-key-admin_collection_inspector,
           .st-key-admin_collections_card, .st-key-admin_system_announcement,
           [class*="st-key-admin_notification_"]),
    .st-key-era_workspace [data-testid="stMetric"] {
        background-color:var(--era-surface);
        border-color:var(--era-border);
        border-radius:.75rem;
        box-shadow:0 2px 8px var(--era-shadow-color);
    }
    .st-key-era_workspace [data-testid="stMetric"] {
        background:linear-gradient(180deg, color-mix(in srgb, var(--era-accent) 6%, transparent),
            transparent 70%) var(--era-surface);
        border:1px solid var(--era-border);
        padding:.75rem .9rem;
    }
    .st-key-era_workspace [data-testid="stMetricLabel"] {color:var(--era-muted);}
    :is([data-testid="stBaseButton-primary"], [data-testid="stBaseButton-primaryFormSubmit"],
        [data-testid="stBaseLinkButton-primary"], [data-testid="stBaseDownloadButton-primary"]):enabled:hover {
        background-color:light-dark(#115e59, #3b82f6);
        border-color:light-dark(#115e59, #3b82f6);
        color:#ffffff;
    }
    .st-key-workflow_section {margin-bottom:.4rem;}
    .st-key-era_workspace, .st-key-workflow_content {contain:layout;}
    [data-testid="stAppViewContainer"] {scroll-behavior:auto !important;}
    [data-testid="stElementContainer"],
    [data-testid="stVerticalBlock"],
    [data-testid="stPlotlyChart"] {
        animation:none !important;
        transition:none !important;
    }
    [data-testid="stSkeleton"] {display:none !important;}
    [class*="st-key-workflow_page_"] {background:transparent !important;}
    .era5-home-assets, [data-testid="stElementContainer"]:has(.era5-home-assets) {
        position:absolute !important; width:0 !important; height:0 !important;
        overflow:hidden !important; margin:0 !important; padding:0 !important;
    }
    .st-key-era5_home_hero {
        background-color:#082037 !important;
        animation:none !important;
        transition:none !important;
    }
    .st-key-era5_home_preview, .st-key-era5_home_recent {
        animation:none !important;
        transition:none !important;
        contain:layout;
    }
    html[data-era-theme="dark"] .st-key-era5_home_hero {background-color:#121721 !important;}
    .st-key-workflow_section_header {
        position:relative;
        padding-bottom:.65rem;
        background:transparent !important;
        animation:none !important;
        transition:none !important;
    }
    .st-key-workflow_section_header [data-testid="stBaseButton-secondary"] {
        position:absolute; right:0; top:.15rem;
    }
    .user-page-banner h2 {
        margin:0;
        font-size:clamp(1.5rem, 2.5vw, 2rem)!important;
        font-weight:750;
        line-height:1.2;
        letter-spacing:-.025em;
        padding-bottom:.65rem;
        background:linear-gradient(90deg, color-mix(in srgb, var(--era-accent) 45%, var(--era-border)),
            var(--era-border) 32%) bottom / 100% 1px no-repeat;
    }
    .st-key-era_workspace [data-testid="stCaptionContainer"] p {opacity:1;}
    .latest-job-pulse {
        display:flex;align-items:center;gap:.22rem;
    }
    .latest-job-pulse i {
        width:.34rem;height:.34rem;border-radius:50%;background-color:#b66c27;
        animation:latest-job-pulse 1.35s ease-in-out infinite;
    }
    .latest-job-pulse i:nth-child(2) {animation-delay:.17s;}
    .latest-job-pulse i:nth-child(3) {animation-delay:.34s;}
    @keyframes latest-job-pulse {0%,70%,100% {opacity:.38;} 35% {opacity:1;}}
    @media(prefers-reduced-motion:reduce) {.latest-job-pulse i {animation:none;}}
    @media(max-width:640px) {.block-container {padding-left:1rem!important;padding-right:1rem!important;}}

    /* Hide source details expander visually */
    .st-key-hide_source_details_expander,
    .st-key-hide_source_details_expander * {
        display: none !important;
    }

    /* Move Streamlit toast notifications from bottom-right to top-left */
    [data-testid="stToastContainer"] {
        position: fixed !important;
        top: 4rem !important;
        bottom: auto !important;
        right: auto !important;
        left: 1rem !important;
        z-index: 99999999 !important;
        display: flex !important;
        flex-direction: column !important;
        gap: 0.65rem !important;
        pointer-events: auto !important;
    }

    [data-testid="stToast"] {
        min-width: 320px !important;
        max-width: 480px !important;
        padding: 0.85rem 1.15rem !important;
        border-radius: 0.75rem !important;
        box-shadow: 0 6px 20px var(--era-shadow-color) !important;
        background-color: var(--era-surface) !important;
        color: var(--era-ink) !important;
        border: 1px solid var(--era-border) !important;
        border-inline-start: 4px solid var(--era-accent) !important;
        font-size: 0.95rem !important;
        font-weight: 500 !important;
        line-height: 1.4 !important;
        animation: none !important;
    }

    [data-testid="stToast"] button {
        opacity: 0.8 !important;
        cursor: pointer !important;
        padding: 0.2rem !important;
        border-radius: 4px !important;
        transition: opacity 0.15s ease, background-color 0.15s ease !important;
    }

    [data-testid="stToast"] button:hover {
        opacity: 1 !important;
        background-color: var(--era-hover) !important;
    }

    .st-key-era5_auth_bridge {display:none;}
    .st-key-era5_login_card {max-width:30rem;margin:clamp(1rem,8vh,5rem) auto 0;}
    @media (orientation:portrait) {
        .st-key-era5_login_card {margin-top:0;}
        [data-testid="stToastContainer"] {max-width:calc(100vw - 1rem);}
        body:has(.st-key-ai_chat_shell) [data-testid="stToastContainer"] {top:8rem !important;}
    }

    @media (max-width: 640px) {
        [data-testid="stToastContainer"] {
            top: 3.75rem !important;
            right: 0.5rem !important;
            left: 0.5rem !important;
            min-width: auto !important;
        }
        [data-testid="stToast"] {
            min-width: auto !important;
            max-width: 100% !important;
        }
    }

    /* Intuitive visual alert cards */
    .era5-visual-alert {
        --alert-accent:var(--era-accent);
        display: flex;
        align-items: flex-start;
        gap: 1rem;
        padding: 1.1rem 1.35rem;
        border-radius: 12px;
        margin-bottom: 1.25rem;
        box-shadow: 0 2px 8px var(--era-shadow-color);
        background-color:color-mix(in srgb, var(--alert-accent) 8%, var(--era-surface));
        color:var(--era-ink);
        border:1px solid var(--era-border);
        border-inline-start:4px solid var(--alert-accent);
        animation: none;
    }
    .era5-visual-alert.warning {
        --alert-accent:light-dark(#92400e, #fbbf24);
    }
    .era5-visual-alert.error {
        --alert-accent:light-dark(#b91c1c, #f87171);
    }
    .era5-visual-alert .alert-icon {
        font-size: 1.8rem;
        line-height: 1;
        flex: none;
    }
    .era5-visual-alert .alert-content {
        flex: 1;
    }
    .era5-visual-alert .alert-title {
        font-weight: 700;
        font-size: 1.05rem;
        margin-bottom: 0.3rem;
        color: var(--alert-accent);
    }
    .era5-visual-alert .alert-desc {
        font-size: 0.95rem;
        line-height: 1.45;
        color: var(--era-muted);
    }

    /* Pill-style soft rounded segmented controls across Main & Admin apps */
    [data-testid="stButtonGroup"] [role="radiogroup"],
    [data-testid="stButtonGroup"] > div {
        border-radius: 999px !important;
        gap: 4px !important;
    }
    [data-testid="stButtonGroup"] button {
        border-radius: 999px !important;
        border-left-width: 1px !important;
        border-right-width: 1px !important;
        transition: none !important;
    }
    </style>""", unsafe_allow_html=True)
