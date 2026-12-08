# Photoshop: Project-Specific Analysis & SOP

## Backend analysis

Adobe Photoshop is closed source, so there is no codebase to scan and no
headless renderer. What it does ship is a complete scripting engine:

| Surface | What it gives | Used here |
|---|---|---|
| ExtendScript DOM (`app`, `Document`, `ArtLayer`, `Selection`, `SaveOptions`) | Documents, layers, text, filters, history, save/export | Yes — main backend |
| Action Manager (`executeAction`, `ActionDescriptor`) | Everything the DOM lacks (place, hue/saturation, action enumeration) | Yes — for the gaps |
| AppleScript `do javascript` | Runs a JSX string inside the running Photoshop and returns a string | Yes — the transport |
| UXP plugins / batchPlay | Modern API, but needs an installed plugin and the UI | No |

**Transport:** `osascript -e 'tell application id "com.adobe.Photoshop" to do javascript (item 1 of argv)' -- <jsx>`.
The script is passed as an argv item, so no quoting/escaping problems.

**Envelope:** every operation is a JSX function body wrapped by
`utils/photoshop_backend.build_script`:

1. prelude (`core/jsx_lib.py`): ES3 JSON encoder (`__J`), document/layer lookup, info helpers;
2. sets `displayDialogs=NO` *first* (assigning preferences with dialogs enabled pops a modal dialog that
   blocks Photoshop), then `rulerUnits/typeUnits=PIXELS`; restores units, then dialogs last;
3. returns `{"ok":true,"result":...}` or `{"ok":false,"error":...,"line":...}`; Python raises `PhotoshopError` on the latter.

Arguments travel as a JSON literal (`ensure_ascii=True`), so names with
Chinese characters or quotes are safe.

## State model

Photoshop *is* the state. There is no separate project JSON: documents,
layers and undo history live in the running Photoshop. Consequences:

- Mutations are immediately visible in the Photoshop window and recorded in
  its History panel; `history undo/redo/goto` drive that same history.
- Nothing is written to disk until `doc save`, `doc save-as`, or `doc export`.
  (This is why the harness has no auto-save/`--dry-run` pair: a one-shot
  command never loses work, because the work is in Photoshop.)
- Target selection: `--doc <id|name>` on any command, otherwise the active
  document. The wrapper puts the user's frontmost document back afterwards
  (except `doc new/open/use/duplicate`), restores every touched layer's
  visibility, and runs each edit through `suspendHistory` so one command is one
  undo step. Layers: `--layer <id|exact name>`, otherwise the active layer.
  Layer ids are stable for a document's lifetime; names may repeat.

## Command map (GUI → CLI)

| GUI | CLI |
|---|---|
| File > New / Open / Save / Save As / Close | `doc new/open/save/save-as/close` |
| File > Export (copy) | `doc export PATH` (format from extension) |
| Image > Image Size / Canvas Size / Crop / Trim / Rotate / Mode | `doc resize/canvas/crop/trim/rotate/mode` |
| Layer > New / Duplicate / Delete / Merge Down / Rasterize / Arrange | `layer new/duplicate/delete/merge-down/rasterize/arrange` |
| Type tool | `layer text` |
| Edit > Fill, Rectangle selection + fill | `layer fill`, `layer rect` |
| File > Place Embedded | `layer place` |
| Layers panel opacity/blend/visibility/name | `layer set` |
| Select > All / Deselect / Inverse, Marquee | `select all/none/invert/rect` |
| Filter / Image > Adjustments | `filter apply NAME -p k=v` |
| History panel | `history list/undo/redo/goto` |
| Actions panel | `action list/play` |
| File > Scripts | `script run/eval` |

## Rendering

All pixels — exports and previews — come from Photoshop's own
`Document.saveAs` (export uses `asCopy=true`). Preview capture duplicates the
document merged, downsizes in Photoshop, saves a PNG, and closes the
duplicate. Nothing is re-implemented in Python.

## Platform

macOS only (AppleScript transport). The first run triggers the macOS
Automation prompt "… wants to control Adobe Photoshop"; allow it, or enable
it in System Settings > Privacy & Security > Automation.
