(() => {
  // Let the theme's skip link move keyboard focus as well as scroll position.
  document.getElementById("main-content")?.setAttribute("tabindex", "-1");
  const media = window.matchMedia("(prefers-color-scheme: dark)");
  let saved;
  try {
    saved = localStorage.getItem("tays-theme");
  } catch {}
  function apply(theme) {
    document.documentElement.dataset.theme = theme;
    if (window.jtd) jtd.setTheme(theme === "dark" ? "dark" : "default");
    document.querySelectorAll(".theme-toggle").forEach((button) => {
      button.setAttribute(
        "aria-label",
        theme === "dark" ? "Use light theme" : "Use dark theme",
      );
    });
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
