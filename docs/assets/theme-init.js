// Apply saved colours before the first paint; site.js loads theme styles safely.
(() => {
  let saved;
  try {
    saved = localStorage.getItem("tays-theme");
  } catch {}
  const theme =
    saved === "light" || saved === "dark"
      ? saved
      : window.matchMedia("(prefers-color-scheme: dark)").matches
        ? "dark"
        : "light";
  document.documentElement.dataset.theme = theme;
})();
