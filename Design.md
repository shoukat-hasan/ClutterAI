# ClutterAI — Design.md

Design system and screen-by-screen UI spec for ClutterAI v1.0 (Windows desktop, PySide6).
Companion to `ClutterAI — Technical Architecture & Implementation Blueprint`.
Rule for anyone (or any AI) building UI from this file: **tokens in section 3 are the only source of colour, type and spacing. Do not invent new ones.**

---

## 1. Design thesis

ClutterAI does one risky thing: it moves people's real files. The interface must feel like **a careful archivist's desk**, not a chatbot and not a generic SaaS dashboard.

Three ideas drive everything:

1. **Look, then touch.** The blueprint splits the app into read-only stages (scan, classify, plan, preview) and one write stage (execute). The UI makes that split visible at all times through a persistent *Mode strip*.
2. **Ink and highlighter.** Documents are paper. Confident things are printed in ink. Things that need the user's eyes are *highlighted* with a citron marker. That single colour is reserved for "look here", nothing else.
3. **Approval is a physical act.** Approving a plan is a press-and-hold *Seal*, not a casual button. Undo is a rewindable timeline, not a buried menu.

The one memorable thing: **the Drift view**, a before/after screen where the messy original tree resolves into the proposed folder structure. Everything else stays quiet so this screen carries the product.

### What this design deliberately avoids

- Cream background + serif + terracotta accent.
- Near-black + single neon accent.
- Grid of identical rounded cards with soft grey shadows.
- Tracked-out ALL-CAPS eyebrow labels, `A · B · C` meta strings, `Label — fragment` patterns, `→` on buttons.
- Gradient washes, glassmorphism, sparkle icons for "AI".
- Monospace for decorative small labels (mono is used only for real paths and hashes).

---

## 2. Brand personality and voice

| Trait | Means |
|---|---|
| Careful | Always says what will and won't change. |
| Plain | Names things by what users understand: "Bank statements", not "classification cluster". |
| Calm | No exclamation marks, no celebration confetti, no apologising errors. |
| Local-first | Privacy is shown, not promised. The app never implies it sends things out. |

Voice rules: sentence case everywhere, active voice, one action keeps one name across the whole flow (button says "Apply plan", toast says "Plan applied", history says "Plan applied"). Errors say what happened and what to do.

---

## 3. Design tokens

### 3.1 Colour

Two themes, same names. Default follows Windows app mode.

**Daylight (light)**

| Token | Hex | Use |
|---|---|---|
| `bg` | `#E9E8F2` | Window background (cool lilac-grey, not cream) |
| `surface` | `#F6F5FB` | Panels, tables |
| `surface-raised` | `#FFFFFF` | Dialogs, menus, drag ghosts |
| `ink` | `#15133A` | Primary text, strong lines |
| `ink-soft` | `#5A5877` | Secondary text |
| `line` | `#D2D0E3` | Hairlines, row dividers |
| `primary` | `#3A33F2` | Primary actions, focus ring, links (ultramarine) |
| `primary-soft` | `#DCDAFD` | Selected row, active tab background |
| `marker` | `#E6F23C` | Highlighter: needs review / needs your eyes. Text on it is always `ink` |
| `ok` | `#17936F` | Completed, restored, verified |
| `danger` | `#D1306A` | Failed, destructive confirmation (raspberry, not red-orange) |

**Night desk (dark)**

| Token | Hex |
|---|---|
| `bg` | `#0E0D26` |
| `surface` | `#171635` |
| `surface-raised` | `#211F45` |
| `ink` | `#EEEBFF` |
| `ink-soft` | `#A19FC4` |
| `line` | `#2C2A55` |
| `primary` | `#8B85FF` |
| `primary-soft` | `#2A2766` |
| `marker` | `#E6F23C` (unchanged, text stays `#15133A`) |
| `ok` | `#3DCFA3` |
| `danger` | `#FF6B9E` |

Rules: `marker` never appears as a text colour on a light background and is never used decoratively. Pure black and pure white are not used for text.

### 3.2 Category index tabs

Each main category from the blueprint gets a fixed tab colour (same lightness and chroma so none shouts). Used only on the tab shape, folder-tree glyphs and plan-preview group headers. Never used as large fills.

| Category | Hex |
|---|---|
| Finance | `#0E8F8A` |
| Education | `#D98A1F` |
| Personal | `#C2477F` |
| Work | `#4F7A28` |
| Legal | `#8A3FC0` |
| Health | `#D2554B` |
| Travel | `#2E8FD0` |
| Business | `#3E5C76` |
| Other | `#8A89A6` |
| Needs Review | `marker` with `ink` outline |

### 3.3 Typography

Fonts are bundled in `resources/fonts/` and loaded with `QFontDatabase.addApplicationFont`. Do not rely on system fonts.
Confirmed: Bricolage Grotesque, Hanken Grotesk and JetBrains Mono are all SIL Open Font License (OFL), so they can ship inside the installer. Keep each font's `OFL.txt` next to its files and list them in the app's About/licences screen.
Confirmed: the default theme follows the Windows app mode (light = Daylight, dark = Night desk). The user can override it in Settings > Appearance.

| Role | Family | Notes |
|---|---|---|
| Display and headings | **Bricolage Grotesque** | Variable. Use width and weight to express hierarchy. Big numbers and screen titles only. |
| UI and body | **Hanken Grotesk** | 400 / 500 / 600. Tabular figures on for counts and sizes. |
| Paths, hashes, filenames in diff | **JetBrains Mono** | Only where text is literally a path or hash. |
| Urdu content (future OCR) | **Noto Nastaliq Urdu** for display, **Noto Naskh Arabic** for dense text | Layout must support RTL cells without breaking row height. |

Scale (px at 100% DPI, 1.25 ratio): 12 / 14 / 16 / 20 / 25 / 31 / 39.
Body is 14. Table rows are 14. Screen titles are 31 Bricolage 600. The hero numbers (files found, files to move) are 39+ Bricolage with condensed width.
Line length for prose is under 72 characters. Line height 1.45 for body, 1.2 for headings.

Do not accent a single word in a headline. Do not use ALL CAPS for labels.

### 3.4 Shape and surface

No drop shadows (Qt blur effects are slow on long lists). Depth comes from tonal layers and hairlines.

| Element | Radius |
|---|---|
| Table rows, inputs | 4 |
| Panels | 10 |
| Dialogs | 14 |
| Pills (status) | 999 |
| Index tab | custom: 8 top corners, 0 bottom, painted with `QPainterPath` |

Hairline = 1px `line`. Emphasis line = 1.5px `ink`.

### 3.5 Spacing

4px base: 4 / 8 / 12 / 16 / 24 / 32 / 48. Window padding 24. Row height 44 (compact mode 32, user setting).
Minimum window 1100 x 700. Must hold at 125% and 150% Windows scaling.

### 3.6 Motion

Only motion that answers a user action. No entrance animations on screens or cards.

| Motion | Spec |
|---|---|
| Seal hold | 1200 ms linear ring fill on press-and-hold; release early = ring drains in 200 ms, nothing happens |
| Drift resolve | When the Drift view opens, files slide into their folders over 600 ms, `OutCubic`, once. Later opens are instant |
| Row state change | 150 ms colour crossfade |
| Undo scrub | Timeline playhead moves with the mouse; affected rows reverse live |

Respect the Windows "animation effects" setting: when off, all durations become 0.

### 3.7 Iconography

Single stroke weight (1.5px), square caps, 20px grid. Custom set only for: folder-with-tab, document-with-dog-ear, seal, rewind, lock-on-device, highlighter. Everything else uses one consistent icon set. No sparkles or magic wands for AI. When AI is used, the UI says "Checked with Groq" in plain text.

---

## 4. Application shell

```
┌──────────────────────────────────────────────────────────────────────────┐
│ ClutterAI     Scan   Review   Plan   Apply          History   Settings   │  custom title bar + stage bar
├──────────────────────────────────────────────────────────────────────────┤
│                                                                          │
│                         active screen                                    │
│                                                                          │
├──────────────────────────────────────────────────────────────────────────┤
│ ▌Read-only. No files have been changed.        Cloud: off   1,284 files  │  Mode strip
└──────────────────────────────────────────────────────────────────────────┘
```

- **Frameless window** with a custom title bar (wordmark left, window controls right). Handle Windows snap layouts.
- **Stage bar** replaces a sidebar. The product is a real sequence (scan, review, plan, apply), so the stages are shown in order. Completed stages stay clickable, future stages are disabled until their input exists. The current stage has an `ink` 1.5px underline, not a filled pill.
- History and Settings sit apart on the right because they are not part of the sequence.
- **Mode strip** (bottom, 32px):
  - Read-only state: `primary-soft` background, text "Read-only. No files have been changed."
  - During execution: `marker` background, text "Moving files. Don't close ClutterAI." plus a live counter.
  - After completion: `ok` text "Done. 1,212 moved, 72 left for review." with an inline "Undo" button.
- Cloud status is always visible at the right of the strip: "Cloud: off" or "Cloud: on, sensitive files excluded".

Architecture rule reflected in UI: no widget performs filesystem work. Widgets emit signals to services; long work shows progress and a Cancel button.

---

## 5. Core components

### 5.1 Document row
Height 44. Left to right: type glyph (dog-eared doc, colour by extension family), filename (Hanken 500), small path in `ink-soft`, category index tab, confidence mark, size (tabular).
Hover shows a 1px `line` outline. Selected row uses `primary-soft`. No zebra striping.

### 5.2 Confidence mark
Three visual states instead of a percentage badge. The exact score appears in the tooltip and detail panel.

| Blueprint range | Mark | Meaning in UI |
|---|---|---|
| 0.90 to 1.00 | Solid `ink` dot | "Confident" |
| 0.70 to 0.89 | Dot with `marker` highlight behind row text | "Worth a look" |
| Below 0.70 | Dashed outline circle, row moves to Needs Review | "Needs your decision" |

Reminder shown in plan screen: confidence never skips approval.

### 5.3 Index tab (category chip)
Folder-tab shape painted in the category colour with `ink` or white text chosen for contrast. Clicking opens a menu to reassign category; subcategory is a second smaller tab attached to it.

### 5.4 On-device lock
Files whose type is sensitive (bank statements, identity documents) show a small lock-on-device glyph and the words "Stays on this PC". They are never offered for cloud checking unless the user opted in per file.

### 5.5 Path diff (mono)
Source and destination are shown as two lines with the changed segment on a `primary-soft` background. Filenames that would collide show a `danger` underline and the auto-suffix preview (`invoice (2).pdf`).

### 5.6 The Seal (approval control)
Circular press-and-hold control, 72px, label inside "Hold to apply". While held the ring fills with `primary`. On completion the ring becomes a stamped impression (slightly rotated 3 degrees, one-time 120 ms settle) and the plan status changes to approved. Keyboard: hold Space for the same duration. Screen readers get a normal "Apply plan" button with a confirm dialog fallback.

### 5.7 Buttons
- Primary: `primary` fill, white text, radius 4, sentence-case verb ("Start scan", "Apply plan").
- Secondary: 1.5px `ink` outline, transparent.
- Tertiary: text only, `primary`.
- Destructive: `danger` outline, only in confirmations (there are no deletions in v1.0, so it is rarely used).
- Focus ring: 2px `primary`, 2px offset, always visible on keyboard focus.

---

## 6. Screens

### 6.1 Home (dashboard)
Purpose: start a scan, resume work, see last result.
Layout is asymmetric, not a card grid:

```
┌───────────────────────────────┬──────────────────────────────┐
│ Pick a folder to tidy.        │  Last session                │
│ (31 Bricolage)                │  Downloads, 18 Dec           │
│                               │  1,212 files moved           │
│ ┌───────────────────────────┐ │  Undo available              │
│ │  Drop a folder here       │ │                              │
│ │  or  Browse…              │ │  Recent folders              │
│ └───────────────────────────┘ │  Documents / Desktop / …     │
│ Cloud checking is off.        │                              │
│ Change in Settings            │                              │
└───────────────────────────────┴──────────────────────────────┘
```
- Drag-and-drop folder target is the hero. It has a dashed `ink` outline and changes to `primary-soft` on drag-over.
- Left column 60%, right column 40%, both left-aligned.
- First run: a single sentence under the drop zone, "ClutterAI reads your files first and changes nothing until you approve."

### 6.2 Scan progress and results
While scanning: giant live count (Bricolage 39+, condensed) with the current folder name beneath in mono. Cancel button is always present. A thin 2px progress line sits on the title bar bottom edge.

Results table: sortable columns (name, type, size, modified, status). Left filter rail lists file types with counts ("PDF 412", "DOCX 96"), plus "Skipped 31" which opens the reasons (unsupported, locked, system). Empty folder state: "No supported documents here. ClutterAI reads PDF, Word, Excel, PowerPoint, text, CSV and document images."

### 6.3 Review (classification review)
Two-pane master/detail.

```
┌─────────────────────────────┬────────────────────────────────┐
│ Filter: Worth a look (86) ▾ │  electricity_dec.pdf           │
│ ───────────────────────────  │  ┌──────────────────────────┐  │
│ ▪ electricity_dec.pdf       │  │  document preview        │  │
│ ▪ scan0042.jpg              │  │  (text or image)         │  │
│ ▪ Untitled.docx             │  └──────────────────────────┘  │
│ …                           │  Looks like: Finance > Bills   │
│                             │  Because: contains "consumer   │
│                             │  number" and "meter reading"   │
│                             │  [Accept] [Change category]    │
└─────────────────────────────┴────────────────────────────────┘
```
- The "Because" line shows the classifier's reason in plain words, and which source produced it: "Matched on this PC" or "Checked with Groq".
- Keyboard first: arrow keys move, `Enter` accepts, `C` changes category, `Space` previews. Bulk accept for the "Confident" group with one action: "Accept all 1,126 confident files".
- Needs Review items have a `marker` left edge (4px) and cannot be bulk-accepted.

### 6.4 Plan preview (the Drift view)
The signature screen. Left: **Now** (original locations, grouped by source folder, intentionally dense and messy). Right: **After** (proposed `ClutterAI_Organized` tree with index tabs).

```
┌────────────────────────┬─┬─────────────────────────────────────┐
│ Now                    │ │ After                               │
│ Downloads/             │ │ ClutterAI_Organized/                │
│  ├ scan0042.jpg   ─────┼─┼─▶ Finance/Bills/                    │
│  ├ inv_final(2).pdf    │ │   Electricity_Bill_Dec_2026.pdf     │
│  └ …                   │ │ ▌Needs_Review/  (72)                │
└────────────────────────┴─┴─────────────────────────────────────┘
 1,284 files    1,212 will move    72 need review    0 overwritten
                                        [ Hold to apply ]  (Seal)
```
- Hovering or selecting a file draws a single curved 1.5px `primary` line between the two panes.
- Drag a file from the right tree to another folder to reassign. The change updates the plan item immediately.
- A summary bar states the facts: files total, will move, need review, and "0 will be overwritten" (always shown, always 0; conflicts get a numeric suffix).
- The Seal sits bottom right. "Cancel plan" sits beside it with text: "Nothing will be moved."
- Plans over 5,000 items virtualise both trees.

### 6.5 Execution progress
Replaces the body with a calm, single-purpose view: big counter "812 of 1,212", current file in mono, Pause and Stop buttons. Mode strip turns `marker`. No animation beyond the counter. On Stop, state is journaled and the screen says exactly what happened: "Stopped. 812 files moved, 400 not touched. You can undo or resume."
Completion: summary with three numbers (moved, left for review, failed) and "Undo all" as a visible secondary button. Failures list in a table with the error text.

### 6.6 History (Rewind)
Horizontal timeline of sessions on top, operation detail below.

```
 Oct ─────────●──────────────●───────────────●── Dec
            Scan 3         Scan 5          Scan 6 (latest)
┌──────────────────────────────────────────────────────────┐
│ Scan 6, Downloads, 1,212 moved, 18 Dec 2026              │
│ [Undo this plan]  [Undo selected files]                  │
│ original path  →  current path  (status: restored/moved) │
└──────────────────────────────────────────────────────────┘
```
- Dragging the playhead back previews which files would return to their original place before the user commits.
- Conflicts on undo (original spot now occupied) show on the row with a `danger` underline and the safe alternative: "Restore beside it as `report (restored).pdf`".
- Each operation item shows the hash check result: "Verified".

### 6.7 Settings
Left list of sections, right content; no nested cards.
1. **Privacy and cloud.** Master switch "Check uncertain documents with Groq" (off by default). When turned on, a plain-language dialog explains what text is sent (a short excerpt, never the full file), and a list shows which categories stay local by default: bank statements, identity documents. Per-category toggles live here.
2. **Categories.** Controlled list from the blueprint; users can add custom categories (with a colour from the index-tab set).
3. **Appearance.** Follow Windows, Daylight, Night desk. Compact rows. Language direction auto-detect for Urdu content.
4. **OCR.** Tesseract path check with status ("Found" or "Not found, Download guide").
5. **Data.** Location of the local database and logs, Clear history.

API key field is masked, never shown after save, never logged.

---

## 7. States, copy and errors

| Situation | Copy |
|---|---|
| Empty folder | "No supported documents here." |
| No scan yet | "Pick a folder to start. Nothing changes until you approve." |
| Password-protected PDF | "Can't read this PDF. It's password protected. It will go to Needs review." |
| Corrupted file | "Couldn't read `file.docx`. Other files were not affected." |
| OCR missing | "Scanned documents need Tesseract. Install it, then rescan." (with Settings link) |
| Offline with cloud on | "Can't reach Groq. Continuing on this PC only." |
| Rate limited | "Groq is busy. Retrying in 20 seconds. Local results are already saved." |
| File changed after scan | "This file changed since the scan. Review it before it moves." |
| Plan cancelled | "Plan cancelled. No files were moved." |
| Crash recovery on launch | "ClutterAI closed while moving files. 812 moved, 400 not touched. Resume or undo." |
| Undo conflict | "Something is already at the original location. Restore beside it?" |

Errors state what happened and the next step. They never apologise and never blame the user.

---

## 8. Accessibility and quality floor

- Text contrast at least 4.5:1 in both themes. `marker` always carries `ink` text.
- Status is never colour alone: confidence uses dot shape, status pills carry words, `danger` rows also get an underline.
- Full keyboard navigation, visible focus ring, logical tab order, Qt accessible names on every control.
- 125% and 150% Windows scaling tested. No fixed pixel layouts without DPI awareness.
- Table virtualisation required (1,000+ files must not freeze the UI).
- Right-to-left rendering for Urdu text inside cells.

---

## 9. PySide6 implementation notes

- `app/ui/theme.py` holds all tokens from section 3 as constants and generates the QSS string. Switching theme regenerates QSS and calls `QApplication.setStyleSheet`.
- Paint custom pieces with `QPainter` (index tab, confidence mark, Seal, Drift connector line). Do not fake them with images.
- Use `QAbstractItemModel` with a custom delegate for the document row; never a widget per row.
- Animations with `QPropertyAnimation`. Check the Windows animation setting once at start and on change.
- Frameless window: custom title bar widget, `Qt.FramelessWindowHint`, handle resize edges and snap layouts.
- No `QGraphicsDropShadowEffect` on list items. Keep depth tonal.
- Folder map to the blueprint UI files:

| File | Screen |
|---|---|
| `dashboard.py`, `folder_selector.py` | 6.1 Home |
| `scan_results.py` | 6.2 Scan |
| `classification_review.py` | 6.3 Review |
| `organization_preview.py` | 6.4 Drift view and Seal |
| `execution_progress.py` | 6.5 Execution |
| `activity_history.py` | 6.6 History |
| `settings.py` | 6.7 Settings |
| `main_window.py`, `sidebar.py` | Shell (sidebar.py becomes the stage bar) |

---

## 10. Build order for UI (matches blueprint sequence)

1. Theme tokens, fonts, frameless shell, stage bar and Mode strip.
2. Home and Scan results (Sprint 1).
3. Review screen with confidence marks and index tabs.
4. Plan preview with Drift view (static first, then drag and connector line).
5. The Seal and execution progress.
6. History and Rewind.
7. Settings and cloud consent flow.
8. Polish pass: states and copy from section 7, accessibility, DPI.