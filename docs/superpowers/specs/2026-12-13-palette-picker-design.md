# Palette picker: new shapes for everyone, two color palettes

## Intent

Refresh the dashboard's look without touching layout, markup or behavior. Shapes and type change for everyone; colors become a choice between two palettes.

## Goals

- New shared shape and type tokens: pill controls, rounder cards and panels, soft blue-tinted shadows, Bricolage Grotesque as the text font.
- Two palettes, each with a light and a dark set:
  - **Harbor** (new default): navy rail, sand surfaces, sky canvas, navy text and buttons, cerulean focus ring.
  - **Graphite**: today's colors, kept as they are.
- A palette dropdown in Settings, General. Light and dark still follow the system, as today.

## Non-goals

- No layout, markup or component changes.
- No new light/dark switch.
- No per-workspace palettes.

## Approaches considered

1. **Shapes shared, palettes as token blocks, picked in Settings (chosen).** One `data-palette` attribute on `<html>` selects a color block in `ui-tokens.css`. This is the smallest change that gives both looks.
2. **Replace the colors outright.** Cheapest, but it drops the current look.
3. **Separate stylesheets per palette.** Duplicates every token and drifts over time.

## Design

- `ui-tokens.css`:
  - Shape, type and shadow tokens move to the new values in `:root`.
  - Harbor colors become the default `:root` block, plus a dark set.
  - Graphite's current light and dark blocks move under `:root[data-palette="graphite"]`.
- `app.css`: one rule keeps bot icons in rail avatars at the avatar's own color. The rail is dark in both palettes.
- Fonts: Bricolage Grotesque is added to `vendor/fonts/`, self-hosted and under the SIL OFL. The dashboard CSP loads fonts from `'self'` only.
- Picker:
  - The palette is stored per browser in `localStorage` under the key `leobot-palette`.
  - A small script in `<head>` sets `data-palette` before first paint, so the page does not flash.
  - The CSP allows only `'self'` scripts, so this is a file, not inline.
  - Settings, General gets an "Appearance" row with a dropdown, Harbor or Graphite, applied at once.

## Left to the builder

- The exact Harbor dark values. They must meet WCAG AA for text on primary surfaces, as the current tokens do.
- Spot fixes for any component that hard-codes a color or radius instead of a token.
