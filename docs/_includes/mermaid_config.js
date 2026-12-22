{
  // Site override of the theme's mermaid_config.js placeholder (the theme
  // ships it as `{}`, which renders every diagram in mermaid's stock
  // palette with its own font).
  //
  // Colours and fonts are deliberately NOT set here. Mermaid 13 emits a
  // var(--mermaid-<name>, ...) reference for every theme variable in each
  // rendered SVG, and assets/site.css maps those properties to the site
  // palette, so diagrams follow the light/dark toggle with no re-render.
  // (themeVariables values are colour-validated, so var() references placed
  // there are dropped — the CSS hook is the supported path.) Keep the
  // --mermaid-* mapping in site.css in sync with the vendored mermaid
  // bundle; the docs use flowchart and sequence diagrams.
  theme: 'base',
}