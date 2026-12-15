{%- assign nav_locale = page.lang | default: 'en' -%}
{%- assign ui = site.data.i18n.strings[nav_locale] | default: site.data.i18n.strings.en -%}
<details class="page-outline" open markdown="1">
<summary>{{ ui.on_this_page | default: 'On this page' }}</summary>

1. TOC
{:toc}

</details>
