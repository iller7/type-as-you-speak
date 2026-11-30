(() => {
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
  media.addEventListener("change", () => {
    if (!saved) apply(media.matches ? "dark" : "light");
  });
})();
