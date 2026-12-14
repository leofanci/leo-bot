# Settings scopes implementation plan

**Goal:** Keep all existing controls, with one place to edit each value.

**Spec:** Approved General / Projects / Bots organization. General owns preferences, automation, caps, connections and machine defaults. Projects owns overview, people, linked folders, account availability, defaults, usage and team assignments. Bots owns shared profiles, skills, reporting, defaults, history and links to assignments. An assignment owns its instructions, choices, grants, browser and memory. Keep HQ separate and preserve guest Team access. No changes to stored data or permission semantics.

**Architecture:** Reuse the dashboard hash router, renderers, token CSS and existing API contracts. Keep the selected settings workspace independent of the active chat. Use existing inheritance options to reset individual choices. The settings search links to pages, not duplicate forms.

**Tech stack:** Vanilla JavaScript, CSS, Python unittest, Node and isolated browser checks.

## Global constraints

No production data, external sends, commits or new runtime dependencies. Preserve legacy URLs and the update notice.

## Review focus

- Invalid or stale project URLs must not fall back to a different project's controls.
- Selecting a project in Settings must not redirect its edits to the current chat.
- Guests must see only the existing Team surface, including allowed people and runner actions.
- Global edits and local overrides must stay separate, including HQ defaults and private versus shared memory.
- Slow requests and redraws must not overwrite another page or erase unrelated drafts.

## Task 1: Settings navigation and project controls

Files: `dashboard/app.js`, `dashboard/app.css`, `tests/test_settings_screen.py`.

- [x] Run the existing suite. Add failing navigation checks, including invalid scopes and guest routing.
- [x] Route full-page settings, retain old links and isolate project selection. Reuse the project editor, folders and integration account picker.
- [x] Run `python3 -m unittest tests.test_settings_screen tests.test_people_ui` and `node --check dashboard/app.js`.

## Task 2: Separate bot profiles and assignments

Files: same dashboard and test files, plus relevant user documentation.

- [x] Pin shared and per-workspace choices with executable tests. Move machine defaults out of the bot index.
- [x] Reuse Team actions with an explicit target workspace and a local roster. Preserve active, inactive, locked, custom and invited views. Keep usage and chain limits accessible.
- [x] Exercise both scopes and stale navigation on isolated data. Check mobile and desktop, run `python3 -m unittest discover -t . -s tests`, `git diff --check` and review the uncommitted diff independently.
