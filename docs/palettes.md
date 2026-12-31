# Color palettes

The dashboard's shapes, type and spacing are shared. Its colors come from a palette, which each person picks in Settings, General, Preferences, under Appearance. The choice is saved per browser.

| File | Role |
|------|------|
| `dashboard/ui-tokens.css` | Shared tokens, plus the default palette (Harbor) in `:root` and its dark blocks |
| `dashboard/palettes.css` | Every other palette, one section each |
| `dashboard/palette.js` | The list of palettes. Applies the saved one in `<head>`, before first paint |

## Add a palette

1. Add a line to `LEOBOT_PALETTES` in `dashboard/palette.js`: `["<id>", "<Label shown in Settings>"]`. The id is lower case letters, digits and `-`. Keep the default first.
2. Add a section to `dashboard/palettes.css` with four blocks. Copy Graphite's and change the values:
   - `:root[data-palette="<id>"]`: light colors.
   - `:root[data-palette="<id>"]:not([data-theme="light"])`, inside `@media (prefers-color-scheme: dark)`: dark colors when the system is dark.
   - `:root[data-palette="<id>"][data-theme="dark"]`: the same dark colors, when dark is forced.
3. Run `python3 -m unittest tests.test_ui_tokens`.

## Rules for a palette

- Set every `--ui-color-*` token the default sets for that theme. The test lists any you missed.
- Set the shadow tints too, so shadows match the palette.
- Set the lamp: `--ui-color-lamp`, `-lamp-soft`, `-lamp-ink` and `--ui-color-on-lamp`. It marks live work and things waiting on you (a bot's current step, badges, the send button, mentions, the current place in the sidebar), so pick a color that stands apart from the accent. `-lamp-ink` needs 4.5:1 on `-lamp-soft` and on the surface, and `--ui-color-on-lamp` 4.5:1 on the lamp.
- Leave shapes, type and spacing alone. Those are shared by every palette.
- Glass is the one exception: its panes are see-through, so it also sets a page backdrop (`--ui-glass-backdrop`) and a blur on panes, menus, dialogs, sticky bars and the toast. A new floating or sticky element that sits on `--ui-color-surface` or `--ui-color-canvas` goes in that list in `palettes.css`, or Glass shows the content behind it unblurred. Panes float as clear rounded sheets with no fill, edged by a bright rim and a soft shadow. They sit over the palette's own backdrop (white with soft glows in light, warm glows on black in dark), in the browser and the Mac app alike: the app never shows the desktop, since windows behind it would tint it. Menus, dialogs, the toast and a side pane floating over the chat keep a tinted frost (`--gl-float`) so their text stays readable over other text.
- Glass also bends light over the picked option of one-choice groups (`.seg`, `.filters`, `.cal-filters`): `dashboard/glass-lens.js` lays an `aria-hidden` copy of the group over it, every option drawn as picked, and an SVG filter shows that copy only inside a lens on the real picked option, bent at the rim and lit along its edge. The real buttons stay underneath for clicks, focus and screen readers. A new one-choice group joins by using one of those classes, with its options as direct `<button>` children marked `.on`. Filter rules that keep every engine drawing: primitives in `objectBoundingBox` units, `sRGB` filter colors, a displacement scale per engine, a new filter id after each change, and nothing drawn outside the copy (some engines size the filter by its children's shadows). Off under `prefers-reduced-transparency`; no spring under `prefers-reduced-motion`.
- Text tokens (`--ui-color-text`, `-secondary`, `-muted`) need 4.5:1 contrast on the canvas and surface colors (WCAG AA).
