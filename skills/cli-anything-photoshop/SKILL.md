---
name: "cli-anything-photoshop"
description: >-
  Drive the running Adobe Photoshop (macOS) from the command line: create/open documents,
  add text, shapes and images as layers, apply filters and adjustments, undo/redo, run actions
  and JSX, and export PNG/JPG/PSD/TIFF/PDF rendered by Photoshop itself. Use when a task needs
  real Photoshop output or editing of PSD files.
---

# cli-anything-photoshop

Command-line interface to the running Adobe Photoshop. Commands run inside Photoshop via
ExtendScript, so changes appear live and land in Photoshop's History panel.

## Prerequisites

- macOS with Adobe Photoshop installed (Photoshop is required; it is the renderer).
- `pip install -e photoshop/agent-harness` (Python 3.10+), then `cli-anything-photoshop app status`.
- First use asks macOS for Automation permission to control Photoshop — allow it.

## Agent rules

- Always pass `--json`; parse stdout. Errors print `{"error": ..., "type": ...}` and exit 1.
- Address documents by **id** (`--doc <id>`), taken from `doc new`/`doc open`/`doc list`. Commands do not change the frontmost document (except `doc new/open/use/duplicate`); each edit is one History step, so `history undo` reverses exactly one command.
  The user may switch the active document at any time; ids are stable, "active" is not.
- Address layers by **id** (`-l <id>`) from `layer list`; names can repeat.
- Nothing is saved until `doc save` / `doc save-as` / `doc export`. `doc close` discards
  changes unless `--save`. Never close documents you did not create without asking.
- Filters need a pixel layer: run `layer rasterize -l <id>` on text/smart-object layers first.
- Check parameters with `filter list` before `filter apply`; out-of-range values are rejected.
- Verify visually with `preview capture` (returns a PNG path) rather than assuming.

## Command groups

| Group | Commands |
|---|---|
| `app` | `info`, `status` |
| `doc` | `list`, `info`, `new -w -h -n`, `open PATH`, `use REF`, `save`, `save-as PATH`, `export PATH [-q 0-12] [--overwrite]`, `close [--save]`, `resize [-w] [-h]`, `canvas -w -h [--anchor]`, `crop L T R B`, `trim`, `rotate DEG`, `flatten`, `mode rgb/gray/cmyk/lab`, `duplicate` |
| `layer` | `list`, `info`, `new [-n] [--group]`, `text TEXT --x --y [--size] [--color] [--font]`, `fill COLOR`, `rect X Y W H --color`, `place PATH [--x --y]`, `duplicate`, `delete LAYER`, `set [--opacity] [--fill-opacity] [--blend] [--visible/--hidden] [-n]`, `move DX DY`, `arrange front/back/forward/backward`, `merge-down`, `rasterize`, `select LAYER` |
| `select` | `all`, `none`, `rect X Y W H [--feather] [--mode replace/add/subtract/intersect]`, `invert`, `info` |
| `filter` | `list`, `apply NAME -p key=value ...` |
| `history` | `list`, `undo [-n]`, `redo [-n]`, `goto INDEX` |
| `action` | `list`, `play NAME --set SET` |
| `script` | `run FILE.jsx`, `eval CODE` |
| `preview` | `recipes`, `capture [--recipe quick/full]`, `latest` |

Colors: `#rrggbb`, `#rgb`, `R,G,B`, or names (white, black, red, ...). `layer fill` fills the
current selection if there is one, else the whole layer. Text x/y is the baseline position in px.

Filters: gaussian-blur(radius), motion-blur(angle -90..90, distance), unsharp-mask(amount, radius,
threshold), add-noise(amount, distribution, monochromatic), median(radius), high-pass(radius),
desaturate, invert, auto-levels, auto-contrast, equalize, posterize(levels), threshold(level),
brightness-contrast(brightness, contrast, legacy), hue-saturation(hue, saturation, lightness),
levels(input_black, input_white, gamma, output_black, output_white).

## Example: poster from scratch

```bash
P="cli-anything-photoshop --json"
D=$($P doc new -w 1080 -h 1080 -n poster | jq -r .id)
$P --doc $D layer fill "#1e3a8a"
B=$($P --doc $D layer new -n band | jq -r .id)
$P --doc $D layer rect 0 700 1080 380 --color "#ffcc00" -l $B
$P --doc $D layer text "SUMMER SALE" --x 80 --y 400 --size 120 --color white
$P --doc $D filter apply gaussian-blur -p radius=3 -l $B
$P --doc $D preview capture            # -> .image is a PNG of the composite
$P --doc $D doc export ~/Desktop/poster.jpg -q 11 --overwrite
```

## Previews

Producer: `cli-anything-photoshop --json preview capture` writes a `preview-bundle/v1` bundle
(`manifest.json`, `summary.json`, `artifacts/hero.png`) under
`~/.cli-anything/previews/photoshop/`; `preview latest` returns the newest one without rendering.
Consumer (read-only): `cli-hub previews inspect <bundle_dir>`. The image is Photoshop's own merged
composite, not a screenshot.
