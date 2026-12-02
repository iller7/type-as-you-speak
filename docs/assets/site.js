(() => {
  // Let the theme's skip link move keyboard focus as well as scroll position.
  document.getElementById("main-content")?.setAttribute("tabindex", "-1");
  const media = window.matchMedia("(prefers-color-scheme: dark)");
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
        theme === "dark" ? "Use light theme" : "Use dark theme",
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
