const MOBILE = "(max-width: 760px)";
const THEME_KEY = "era5.appearance.v1";

function icon(value) {
  const node = document.createElement("span");
  node.className = "era5-icon";
  node.setAttribute("aria-hidden", "true");
  node.textContent = value;
  return node;
}

function button(label, glyph, className, onClick, iconOnly = false) {
  const node = document.createElement("button");
  node.type = "button";
  node.className = className;
  node.setAttribute("aria-label", label);
  node.title = label;
  node.append(icon(glyph));
  if (!iconOnly) {
    const text = document.createElement("span");
    text.className = "era5-button-label";
    text.textContent = label;
    node.append(text);
  }
  node.addEventListener("click", onClick);
  return node;
}

function nativeTheme() {
  const app = document.querySelector('[data-testid="stApp"]');
  const mode = app && getComputedStyle(app).colorScheme;
  return ["light", "dark"].includes(mode) ? mode : null;
}

// Wait for Streamlit to apply the theme before a component event requests a rerun.
function applyTheme(mode, onComplete) {
  if (nativeTheme() === mode) {
    onComplete(true);
    return;
  }
  const menu = document.querySelector('[data-testid="stMainMenuButton"]');
  if (!menu) {
    onComplete(false);
    return;
  }
  const wasOpen = menu.getAttribute("aria-expanded") === "true";
  if (!wasOpen) menu.click();
  const label = mode === "dark" ? "Dark" : "Light";
  const select = (attempt = 0) => {
    const desired = document.querySelector(`[data-testid="stMainMenuItem-theme-${label}"]`);
    if (!desired && attempt < 10) {
      requestAnimationFrame(() => select(attempt + 1));
      return;
    }
    if (desired && desired.getAttribute("aria-checked") !== "true") desired.click();
    if (!wasOpen && menu.getAttribute("aria-expanded") === "true") menu.click();
    const waitForTheme = (frame = 0) => {
      if (nativeTheme() === mode) onComplete(true);
      else if (frame < 10) requestAnimationFrame(() => waitForTheme(frame + 1));
      else onComplete(false);
    };
    waitForTheme();
  };
  select();
}

export default function({data, parentElement, setTriggerValue}) {
  const root = parentElement.querySelector(".era5-shell");
  if (!root) return;
  const firstRender = !root.workspace;
  if (firstRender) {
    let savedTheme;
    try { savedTheme = localStorage.getItem(THEME_KEY); } catch (_) {}
    const theme = ["light", "dark"].includes(savedTheme) ? savedTheme : nativeTheme() || data.theme;
    let collapsed = false;
    try { collapsed = localStorage.getItem("era5.sidebar.collapsed") === "true"; } catch (_) {}
    root.workspace = {theme, collapsed, drawer: false};
  }
  const state = root.workspace;
  function syncTheme() {
    if (state.applyingTheme) return state.applyingTheme;
    const mode = state.theme;
    const pending = new Promise(resolve => applyTheme(mode, resolve));
    state.applyingTheme = pending;
    pending.then(() => {
      if (state.applyingTheme === pending) state.applyingTheme = null;
    });
    return pending;
  }
  if (firstRender) {
    syncTheme().then(applied => {
      if (applied && state.theme !== data.theme && root.isConnected) {
        setTriggerValue("theme", state.theme);
      }
    });
  }
  function updateSidebar() {
    root.dataset.collapsed = String(state.collapsed);
    root.dataset.drawer = String(state.drawer);
    try {
      document.documentElement.style.setProperty(
        "--era5-sidebar-width", state.collapsed ? "4.5rem" : "15rem",
      );
    } catch (_) {}
    const menu = root.querySelector(".era5-mobile-menu");
    menu?.setAttribute("aria-expanded", String(state.drawer));
    const control = root.querySelector(".era5-sidebar-collapse");
    if (control) {
      const mobile = matchMedia(MOBILE).matches;
      const label = mobile ? "Đóng menu điều hướng" : state.collapsed ? "Mở rộng sidebar" : "Thu gọn sidebar";
      control.setAttribute("aria-label", label);
      control.setAttribute("aria-expanded", String(mobile ? state.drawer : !state.collapsed));
      control.title = label;
      control.querySelector(".era5-icon").textContent = mobile ? "close" :
        state.collapsed ? "keyboard_double_arrow_right" : "keyboard_double_arrow_left";
    }
  }
  function render() {
    root.dataset.theme = state.theme;
    try { document.documentElement.setAttribute("data-era-theme", state.theme); } catch (_) {}
    const panel = document.createElement("aside");
    panel.className = "era5-workspace-sidebar";
    panel.setAttribute("aria-label", "Điều hướng khí tượng");
    panel.id = "era5-sidebar-panel";
    const header = document.createElement("header");
    header.className = "era5-sidebar-header";
    const brand = document.createElement("strong");
    brand.className = "weahub-wordmark";
    brand.append("Weather ");
    const hub = document.createElement("span");
    hub.textContent = "Hub";
    brand.append(hub);
    const mobile = matchMedia(MOBILE).matches;
    const collapse = button(mobile ? "Đóng menu điều hướng" : state.collapsed ? "Mở rộng sidebar" : "Thu gọn sidebar",
      mobile ? "close" : state.collapsed ? "keyboard_double_arrow_right" : "keyboard_double_arrow_left", "era5-sidebar-collapse",
      () => {
        if (matchMedia(MOBILE).matches) state.drawer = false;
        else {
          state.collapsed = !state.collapsed;
          try { localStorage.setItem("era5.sidebar.collapsed", String(state.collapsed)); } catch (_) {}
          try {
            clearTimeout(state.animTimer);
            document.documentElement.setAttribute("data-sidebar-anim", "true");
            state.animTimer = setTimeout(() => {
              document.documentElement.removeAttribute("data-sidebar-anim");
            }, 260);
          } catch (_) {}
        }
        updateSidebar();
        (matchMedia(MOBILE).matches ? root.querySelector(".era5-mobile-menu") : root.querySelector(".era5-sidebar-collapse"))?.focus();
      }, true);
    collapse.setAttribute("aria-expanded", String(mobile ? state.drawer : !state.collapsed));
    collapse.setAttribute("aria-controls", panel.id);
    header.append(brand, collapse);
    const nav = document.createElement("nav");
    nav.className = "era5-sidebar-nav";
    nav.setAttribute("aria-label", "Điều hướng");
    const navLabel = document.createElement("span");
    navLabel.className = "era5-sidebar-nav-label";
    navLabel.setAttribute("aria-hidden", "true");
    navLabel.textContent = "ĐIỀU HƯỚNG";
    nav.append(navLabel);
    for (const item of data.navigation) {
      const row = button(item.label, item.icon, "era5-sidebar-row", () => {
        const wasDrawer = state.drawer;
        state.drawer = false;
        updateSidebar();
        if (wasDrawer) root.querySelector(".era5-mobile-menu")?.focus();
        if (item.id !== data.active) {
          document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
          if (data.dismissAdminNoticeOnNavigate) {
            document.querySelector(".admin-notice button")?.click();
          }
          setTriggerValue("navigate", item.id);
        }
      });
      if (item.id === data.active) row.setAttribute("aria-current", "page");
      nav.append(row);
    }
    const bottom = document.createElement("div");
    bottom.className = "era5-sidebar-bottom";
    const footer = document.createElement("footer");
    footer.className = "era5-sidebar-footer";
    const theme = button(state.theme === "light" ? "Bật chế độ tối" : "Bật chế độ sáng",
      state.theme === "light" ? "dark_mode" : "light_mode", "era5-sidebar-theme", async event => {
        if (state.applyingTheme) return;
        const previous = state.theme;
        const next = previous === "light" ? "dark" : "light";
        state.theme = next;
        if (!await syncTheme()) {
          state.theme = previous;
          return;
        }
        try { localStorage.setItem(THEME_KEY, next); } catch (_) {}
        if (!root.isConnected) return;
        render();
        root.querySelector(".era5-sidebar-theme")?.focus();
        setTriggerValue("theme", next);
      }, true);
    theme.setAttribute("aria-pressed", String(state.theme === "dark"));
    if (data.guest) {
      footer.append(button("Đăng nhập", "login", "era5-sidebar-login", () => {
        state.drawer = false;
        updateSidebar();
        document.querySelector('[data-testid="stMain"]')?.scrollTo(0, 0);
        setTriggerValue("login", true);
      }), theme);
    } else {
      const profile = document.createElement("div");
      profile.className = "era5-sidebar-profile";
      const avatar = document.createElement("span");
      avatar.className = "era5-sidebar-avatar";
      avatar.textContent = data.username ? data.username.slice(0, 1).toUpperCase() : "·";
      const name = document.createElement("strong");
      name.className = "era5-button-label";
      name.textContent = data.username;
      profile.append(avatar, name);
      footer.append(profile, theme,
        button("Đăng xuất", "logout", "era5-sidebar-logout", () => setTriggerValue("logout", true), true));
    }
    bottom.append(footer);
    panel.append(header, nav, bottom);
    const open = button("Mở menu điều hướng", "menu", "era5-mobile-menu", () => {
      state.drawer = !state.drawer;
      updateSidebar();
      const target = root.querySelector(state.drawer ? ".era5-sidebar-collapse" : ".era5-mobile-menu");
      target?.focus();
    }, true);
    open.setAttribute("aria-expanded", String(state.drawer));
    open.setAttribute("aria-controls", panel.id);
    const backdrop = document.createElement("div");
    backdrop.className = "era5-sidebar-backdrop";
    backdrop.onclick = () => { state.drawer = false; updateSidebar(); root.querySelector(".era5-mobile-menu")?.focus(); };
    panel.style.visibility = "hidden";
    root.replaceChildren(open, backdrop, panel);
    updateSidebar();
    requestAnimationFrame(() => { panel.style.visibility = ""; });
  }
  const sig = JSON.stringify([data.active, data.guest, data.username, data.navigation, data.dismissAdminNoticeOnNavigate]);
  const existing = root.querySelector(".era5-workspace-sidebar");
  if (existing && state.navSig === sig) {
    root.dataset.theme = state.theme;
    try { document.documentElement.setAttribute("data-era-theme", state.theme); } catch (_) {}
    updateSidebar();
    return () => state.cleanup?.();
  }
  state.navSig = sig;
  if (state.detachHandlers) state.detachHandlers();
  const onKeydown = event => {
    if (!state.drawer || !matchMedia(MOBILE).matches) return;
    if (event.key === "Escape") {
      event.preventDefault();
      state.drawer = false;
      updateSidebar();
      root.querySelector(".era5-mobile-menu")?.focus();
    } else if (event.key === "Tab") {
      const panel = root.querySelector(".era5-workspace-sidebar");
      const controls = Array.from(panel.querySelectorAll('button:not([disabled]), a[href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'));
      const active = root.getRootNode().activeElement;
      const index = controls.indexOf(active);
      if (index === -1 || (event.shiftKey && index === 0) || (!event.shiftKey && index === controls.length - 1)) {
        event.preventDefault();
        (event.shiftKey ? controls[controls.length - 1] : controls[0])?.focus();
      }
    }
  };
  const onFocus = event => {
    if (state.drawer && matchMedia(MOBILE).matches && !event.composedPath().includes(root.querySelector(".era5-workspace-sidebar"))) {
      root.querySelector(".era5-sidebar-collapse")?.focus();
    }
  };
  document.addEventListener("keydown", onKeydown, true);
  document.addEventListener("focusin", onFocus, true);
  state.detachHandlers = () => {
    document.removeEventListener("keydown", onKeydown, true);
    document.removeEventListener("focusin", onFocus, true);
  };
  state.cleanup = () => {
    state.detachHandlers();
    if (state.drawer) {
      state.drawer = false;
      root.querySelector(".era5-mobile-menu")?.focus();
    }
  };
  const focused = root.getRootNode().activeElement;
  const focusedButton = state.drawer && root.contains(focused) ? focused : null;
  const focusIndex = focusedButton ? Array.from(root.querySelectorAll(".era5-workspace-sidebar button")).indexOf(focusedButton) : -1;
  render();
  if (state.drawer && matchMedia(MOBILE).matches) {
    (root.querySelectorAll(".era5-workspace-sidebar button")[focusIndex] || root.querySelector(".era5-sidebar-collapse"))?.focus();
  }
  return () => state.cleanup();
}
