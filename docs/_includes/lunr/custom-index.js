{%- comment -%}
  Project override (issue #182): scopes the search index to the language of
  the page being read — search is one help surface per locale, like the
  navigation. just-the-docs 0.12.0 includes this inside the document loop
  of assets/js/just-the-docs.js, immediately before each document is added
  to the index, so `continue` skips the other locales' entries. The
  runtime locale comes from the rendered <html lang>; entries carry their
  locale from _includes/lunr/custom-data.json.
{%- endcomment -%}
var entryLocale = docs[i].locale || "en";
var pageLocale = (document.documentElement.lang || "en").split("-")[0];
if (entryLocale !== pageLocale) { continue; }
