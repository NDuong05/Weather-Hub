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
    st.markdown("""<style>
    [data-testid="stElementContainer"]:has(> .st-key-era5_theme_boot),
    .st-key-era5_theme_boot {position:absolute;width:0;height:0;overflow:hidden;}
    .st-key-era5_floating_chat, div:has(> .st-key-era5_floating_chat) {
        height: 0;
        min-height: 0;
        gap: 0;
    }
    .st-key-ai_chat_launcher {
        position: fixed !important;
        right: 12px !important;
        top: 3px !important;
        width: 99px !important;
        height: 55px !important;
        z-index: 1000;
    }
    .st-key-ai_chat_launcher .pet-launch-art {
        display: flex;
        align-items: center;
        gap: 5px;
        width: 99px;
        height: 55px;
        pointer-events: none;
    }
    .st-key-ai_chat_launcher .weather-pet {
        width: 56px !important;
        height: 55px !important;
        max-width: 56px !important;
        max-height: 55px !important;
        flex: none;
    }
    .weather-pet[data-mode="moon"] {display:none;}
    html[data-era-theme="dark"] .weather-pet[data-mode="sun"],
    body:has(.era5-shell[data-theme="dark"]) .weather-pet[data-mode="sun"] {display:none;}
    html[data-era-theme="dark"] .weather-pet[data-mode="moon"],
    body:has(.era5-shell[data-theme="dark"]) .weather-pet[data-mode="moon"] {display:block;}
    :root {
        --era-surface: light-dark(#ffffff, #121721);
        --era-border: light-dark(#c9dbd6, #273245);
        --era-ink: light-dark(#18332f, #f1f5f9);
        --era-muted: light-dark(#4b635e, #94a3b8);
        --era-accent: light-dark(#0f766e, #60a5fa);
        --era-hover: light-dark(#e5f1ed, #212b3c);
        --era-shadow-color: light-dark(#132e2a12, #0005);
    }
    [data-testid="stElementContainer"]:has(> .st-key-era5_theme_boot),
    .st-key-era5_theme_boot {position:absolute;width:0;height:0;overflow:hidden;}
    /* Keep the native theme menu mounted for the sidebar's appearance toggle. */
    [data-testid="stHeader"], [data-testid="stDecoration"],
    [data-testid="stMainMenuButton"] {
        visibility: hidden;
        pointer-events: none;
    }
    .block-container {
        max-width: 96% !important;
        width: 96% !important;
        padding-top: 3.5rem;
        padding-bottom: 2.5rem;
        padding-left: 2rem !important;
        padding-right: 2rem !important;
    }
    h1 {font-size:1.8rem!important;letter-spacing:-.025em;}
    h2 {font-size:1.2rem!important;}
    [data-testid="stVerticalBlock"] {gap:.8rem;}
    [data-testid="stMetricValue"] {font-size:1.6rem;}
    .st-key-workflow_section {margin-bottom:.4rem;}
    .st-key-workflow_content {min-height:65vh;}
    .st-key-workflow_section_header h2 {
        font-size:clamp(1.5rem, 2.5vw, 2rem)!important;
        font-weight:750;
        line-height:1.2;
        letter-spacing:-.025em;
    }
    html[data-weahub-destination="0"] [class*="st-key-workflow_page_"]:not(.st-key-workflow_page_0),
    html[data-weahub-destination="1"] [class*="st-key-workflow_page_"]:not(.st-key-workflow_page_1),
    html[data-weahub-destination="2"] [class*="st-key-workflow_page_"]:not(.st-key-workflow_page_2),
    html[data-weahub-destination="3"] [class*="st-key-workflow_page_"]:not(.st-key-workflow_page_3),
    html[data-weahub-destination] .st-key-workflow_content [data-stale="true"] {display:none;}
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
        animation: toast-slide-down 0.3s cubic-bezier(0.16, 1, 0.3, 1) !important;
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

    @keyframes toast-slide-down {
        from {
            transform: translateY(-50px);
            opacity: 0;
        }
        to {
            transform: translateY(0);
            opacity: 1;
        }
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
        display: flex;
        align-items: flex-start;
        gap: 1rem;
        padding: 1.1rem 1.35rem;
        border-radius: 12px;
        margin-bottom: 1.25rem;
        box-shadow: 0 4px 12px rgba(0,0,0,0.05);
        border: 1.5px solid transparent;
        animation: toast-slide-down 0.3s cubic-bezier(0.16, 1, 0.3, 1);
    }
    .era5-visual-alert.warning {
        background-color: rgba(245, 158, 11, 0.08);
        border-color: #f59e0b;
    }
    .era5-visual-alert.error {
        background-color: rgba(239, 68, 68, 0.08);
        border-color: #ef4444;
    }
    .era5-visual-alert.info {
        background-color: rgba(15, 118, 110, 0.08);
        border-color: #0f766e;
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
        color: var(--era-ink);
    }
    .era5-visual-alert.warning .alert-title {
        color: #d97706;
    }
    .era5-visual-alert.error .alert-title {
        color: #dc2626;
    }
    .era5-visual-alert .alert-desc {
        font-size: 0.95rem;
        line-height: 1.45;
        opacity: 0.92;
    }

    /* Pill-style soft rounded segmented controls across Main & Admin apps */
    [data-testid="stButtonGroup"] [role="radiogroup"],
    [data-testid="stButtonGroup"] > div {
        border-radius: 0 !important;
        overflow: visible !important;
        gap: 4px !important;
    }
    [data-testid="stButtonGroup"] button {
        margin: 0 !important;
        border-radius: 999px !important;
        border-left-width: 1px !important;
        border-right-width: 1px !important;
        transition: background-color 0.16s ease, border-color 0.16s ease, color 0.16s ease !important;
    }
    </style>""", unsafe_allow_html=True)
