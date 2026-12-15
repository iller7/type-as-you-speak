(() => {
  // Let the theme's skip link move keyboard focus as well as scroll position.
  document.getElementById("main-content")?.setAttribute("tabindex", "-1");
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  // The toggle's accessible names come from the build-time locale strings
  // (issue #182), with English as the fallback.
  const strings = (() => {
    try {
      return (
        JSON.parse(
          document.getElementById("tays-i18n-map")?.textContent || "{}",
        ).strings || {}
      );
    } catch {
      return {};
    }
  })();
  let saved;
  try {
    saved = localStorage.getItem("tays-theme");
  } catch {}
  const themeStylesheets = [...document.querySelectorAll("link[data-color-theme]")];
  let activeStylesheet = themeStylesheets.find((sheet) =>
    window.matchMedia(sheet.media || "all").matches,
  );
  activeStylesheet.media = "all";
  themeStylesheets.forEach((sheet) => {
    if (sheet !== activeStylesheet) sheet.remove();
  });
  let activeTheme = activeStylesheet.href.endsWith("just-the-docs-dark.css")
    ? "dark"
    : "light";
  let pendingStylesheet;
  function paintTheme(theme) {
    document.documentElement.dataset.theme = theme;
    document.documentElement.style.colorScheme = theme;
    document.documentElement.style.backgroundColor = "var(--panel)";
    document.querySelectorAll(".theme-toggle").forEach((button) => {
      button.setAttribute(
        "aria-label",
        theme === "dark"
          ? strings.use_light || "Use light theme"
          : strings.use_dark || "Use dark theme",
      );
      button.setAttribute(
        "title",
        strings.change_colour || "Change colour theme",
      );
    });
  }
  function loadThemeStyles(theme) {
    const href = new URL(
      `just-the-docs-${theme === "dark" ? "dark" : "default"}.css`,
      activeStylesheet.href,
    ).href;
    pendingStylesheet?.remove();
    pendingStylesheet = null;
    if (activeStylesheet.href === href) return;
    const incoming = activeStylesheet.cloneNode();
    incoming.removeAttribute("blocking");
    incoming.href = href;
    incoming.dataset.colorTheme = theme;
    incoming.onload = () => {
      if (pendingStylesheet !== incoming) return;
      activeStylesheet.remove();
      activeStylesheet = incoming;
      activeTheme = theme;
      pendingStylesheet = null;
    };
    incoming.onerror = () => {
      incoming.remove();
      if (pendingStylesheet !== incoming) return;
      pendingStylesheet = null;
      paintTheme(activeTheme);
      if (saved === "light" || saved === "dark") {
        saved = activeTheme;
        try {
          localStorage.setItem("tays-theme", saved);
        } catch {}
      }
    };
    pendingStylesheet = incoming;
    // Keep typography and hidden SVG sprites styled while the new sheet loads.
    activeStylesheet.before(incoming);
  }
  function apply(theme) {
    paintTheme(theme);
    loadThemeStyles(theme);
  }
  apply(
    saved === "light" || saved === "dark"
      ? saved
      : media.matches
        ? "dark"
        : "light",
  );
  document.querySelectorAll(".theme-toggle").forEach((button) => {
    button.addEventListener("click", () => {
      saved =
        document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      apply(saved);
      try {
        localStorage.setItem("tays-theme", saved);
      } catch {}
    });
  });
  // The theme wires this button through navigation, which minimal layouts omit.
  if (!document.getElementById("menu-button")) {
    document.getElementById("search-button")?.addEventListener("click", () => {
      document.getElementById("main-header").classList.add("nav-open");
      document.getElementById("search-input").focus();
    });
  }
  // The theme's horizontal table wrappers need a keyboard entry point.
  document.querySelectorAll(".table-wrapper").forEach((wrapper) => {
    wrapper.tabIndex = 0;
    wrapper.setAttribute("role", "region");
    let heading = wrapper.previousElementSibling;
    while (heading && !/^H[1-6]$/.test(heading.tagName)) {
      heading = heading.previousElementSibling;
    }
    if (heading?.id) wrapper.setAttribute("aria-labelledby", heading.id);
    else wrapper.setAttribute("aria-label", "Scrollable documentation table");
  });
  media.addEventListener("change", () => {
    if (!saved) apply(media.matches ? "dark" : "light");
  });
})();

// Language preference (issue #182): the selector navigates to the current
// page's counterpart in the chosen locale — or to that locale's index when
// this page is not translated, which is the explicit fallback (never a
// silently-English page). The choice is remembered, and navigation links
// are rewritten to the stored locale where a counterpart exists. No auto-
// redirect: the page you are on is never swapped behind your back, which
// would also disorient assistive technology.
(() => {
  const mapEl = document.getElementById("tays-i18n-map");
  if (!mapEl) return;
  let map;
  try {
    map = JSON.parse(mapEl.textContent);
  } catch {
    return;
  }
  let saved = null;
  try {
    saved = localStorage.getItem("tays-lang");
  } catch {}
  // The dropdown itself is native <details>/<summary> markup with real
  // links, so it opens and navigates without JavaScript; the script adds
  // the remembered preference and the usual close affordances (issue #182).
  document.querySelectorAll(".language-dropdown").forEach((details) => {
    const summary = details.querySelector("summary");
    details.querySelectorAll(".language-option").forEach((link) => {
      link.addEventListener("click", () => {
        try {
          localStorage.setItem("tays-lang", link.dataset.language);
        } catch {}
      });
    });
    details.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && details.open) {
        details.open = false;
        summary?.focus();
      }
    });
    document.addEventListener("click", (event) => {
      if (details.open && !details.contains(event.target)) {
        details.open = false;
      }
    });
  });
  // The theme's back-to-top label is site-wide config; the locale string
  // replaces it where one exists (issue #182).
  const backToTop = document.getElementById("back-to-top");
  if (backToTop && map.strings?.back_to_top) {
    backToTop.textContent = map.strings.back_to_top;
  }
  if (!saved || !map.pages || saved === map.current) return;
  const base = map.base || "";
  document
    .querySelectorAll("#site-nav a[href], .guide-navigation a[href]")
    .forEach((anchor) => {
      const href = anchor.getAttribute("href") || "";
      if (!href.startsWith("/")) return;
      const path = href.startsWith(base) ? href.slice(base.length) : href;
      const [withoutFragment, fragment] = path.split("#");
      // Map keys are page URLs ("/usage.html"); directory-style links
      // ("/fr/") match as-is, .html links through their own key.
      const target =
        map.pages[withoutFragment]?.[saved] ??
        map.pages[withoutFragment.replace(/\.html$/, "/")]?.[saved];
      if (!target) return;
      anchor.setAttribute("href", base + target + (fragment ? `#${fragment}` : ""));
    });
})();
