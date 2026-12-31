---
lang: en
title: Accessibility
nav_order: 9
---

# Accessibility

The user interface and state reporting of this app target **WCAG 2.2 Level AA** — the W3C's current stable Recommendation. (WCAG 2.3 is still in draft and WCAG 3 is unreleased, so 2.2 AA is the concrete bar we hold against.) Dictation itself is voice-first, but everything around it — starting and stopping, settings, state changes, errors — must stay reachable without a pointer and without relying on sight alone.

{% include page-outline.md %}

## What we provide today

- **Desktop notifications for every state change.** Preparing, listening, and stopped are all announced through the desktop notification system (`notify-send`), which screen readers and notification stacks pick up. No state change is silent.
- **A global dictation key.** `tays keybind` prints the exact steps to bind a run-command shortcut on your desktop (KDE, GNOME, Sway, …). One press starts dictation, the next stops it — no mouse, no menu. The KDE Plasma applet offers the same start/stop from a menu. `tays keybind --push-to-talk` prints an optional hold-to-talk pair (`start` on press, `stop` on release) for the desktops that deliver key release events (Sway, Hyprland); the toggle stays the default, and both modes announce every state change.
- **Keyboard navigation in Settings.** Use the arrow keys on the model slider. In Corrections, press **Tab** to move from each list to its file path, Browse and Open in editor. **Shift+Tab** moves back. The accessible names identify which list each file control affects.
- **Visible focus and system theming.** The window uses the desktop's own style and colour palette, so it inherits the user's theme, font size, and focus indicators. Nothing in the window is mouse-only.
- **Plain-language help on every field and view.** Hovering **or tabbing** to any control — and the Monitor tab's waveform and transcript — shows its plain-English explanation in the window's Help panel: word-wrapped, never cropped, readable at a glance or by screen reader. The panel is the help surface; controls carry no duplicate hover tooltips. **F1** opens and shuts the panel from the keyboard: the Help button itself is deliberately not focusable (a focusable button would be toggled by the dictated space/enter it mirrors), so F1 keeps the panel off the mouse.

## Requirements when creating or modifying the GUI (PySide6)

- **Keyboard first.** Every new interactive element must be reachable with Tab and operable without a pointer (Enter/Space to activate, arrows for sliders). Do not add mouse-only controls or drag-only interactions.
- **Keep the focus indicator.** Do not suppress the platform focus rectangle. If a custom style is introduced, provide a visible focus state of equivalent contrast.
- **System colours, never hard-coded low-contrast text.** Use the platform palette (or `QStyle` standard colours) so the window follows the user's theme and high-contrast settings. Text on any background must hold WCAG 1.4.3 contrast (4.5:1 for normal text).
- **Not by colour alone (WCAG 1.4.1).** States that differ only by colour (enabled/disabled, warnings) must also differ by text, icon, or state.
- **Every new field gets a `TIPS` entry** (in `gui_data.py`) written plain-English-first, so the Help-panel help stays complete — a test fails if any field is left without one.
- **Announce state changes** through `system._notify(...)` — a user who cannot watch the window must still hear about start, stop, and errors.
- **Give non-obvious widgets accessible names** (`setAccessibleName`) when their label does not already describe them.
- **No loss of content at larger text.** Keep text in scrollable or resizable containers rather than fixed-size labels that clip when the user enlarges system fonts.

## Known limitations

- **The target application is out of scope.** Dictation types into whatever window you have focused; whether *that* app announces the incoming text, or is otherwise accessible, is that app's responsibility, not this one's.
- **Replace-at-end rides on the target app's accessibility.** The end-of-session replacement ([configuration](text-processing.md#replace-at-end)) locates and verifies the dictated span through the desktop accessibility interface (AT-SPI). It works only where the target app exposes its text there — the same interface assistive technologies use. Where it cannot read or verify the field, nothing is replaced: the typed words stay and a desktop notification says the final text is in the capture panel, so the outcome is announced rather than silent. The app itself adds no barrier — it consumes the platform's accessibility infrastructure and fails safe.
- **The transcript is visual-only.** The monitor window (and the applet's **Monitor** button) shows what was heard as a visual transcript plus a waveform, but that transcript is not announced to a screen reader. A user who cannot watch the window still gets the state — start, stop, and errors — through the desktop notifications and the activity log. The opt-in [speech readback](history-and-feedback.md#speech-readback) (#441) adds a spoken confirmation of the last delivered segment after each session — what was just captured, read aloud through the desktop's local speech stack — but the full transcript stays visual-only.

## Documentation website

The site targets WCAG 2.2 AA with keyboard navigation, a skip link, labelled theme/search controls, underlined links within text, focusable scrolling tables and diagrams expressed as Mermaid code blocks that the site renders to SVG. Reading text and code inherit the browser's base font size; headings retain a separate hierarchy. Use the Developing page outlines and previous/next links to navigate longer guides.

Check built pages in both themes at desktop and narrow widths using an accessibility engine such as axe-core. Also exercise keyboard navigation, search, theme switching, enlarged text, table scrolling and diagram reading order. An automated pass is useful evidence, but [W3C explains that tools alone cannot determine accessibility conformance](https://www.w3.org/WAI/test-evaluate/). Screen-reader/assistive-technology acceptance and recorded evaluation limits remain tracked in [#30](https://github.com/iller7/type-as-you-speak/issues/30). Site translations and a language selector are tracked in [#182](https://github.com/iller7/type-as-you-speak/issues/182).

## Reporting an accessibility issue

Open an issue on the repository with the assistive technology you use (screen reader, keyboard-only setup, high-contrast theme, …), the app version, and what was blocked or mis-announced. Accessibility reports are triaged like any other bug — and a confirmed barrier gets fixed or tracked, not waved through.
