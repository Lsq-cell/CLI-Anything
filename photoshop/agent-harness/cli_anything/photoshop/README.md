# cli-anything-photoshop

Command-line interface to the **running Adobe Photoshop** (macOS). Every
command executes inside Photoshop through its ExtendScript engine, so edits
appear live in the Photoshop window and in its History panel, and every
export is rendered by Photoshop itself.

## Requirements

- macOS with **Adobe Photoshop** installed (tested with Photoshop 2025 / 26.11).
  Photoshop is a hard dependency: without it every command fails with an
  install hint. If Photoshop lives somewhere unusual, set
  `PHOTOSHOP_APP=/path/to/Adobe Photoshop 20xx.app`.
- Python 3.10+
- The first command triggers macOS's *"… wants to control Adobe Photoshop"*
  prompt — click **Allow** (or enable it in System Settings › Privacy &
  Security › Automation).

## Install

```bash
cd photoshop/agent-harness
pip install -e .            # add [dev] for tests: pip install -e '.[dev]'
which cli-anything-photoshop
```

## Usage

```bash
cli-anything-photoshop                       # interactive REPL
cli-anything-photoshop app status            # is Photoshop reachable?

# create, draw, type, filter, export
cli-anything-photoshop doc new -w 1080 -h 1080 -n poster
cli-anything-photoshop layer new -n band
cli-anything-photoshop layer rect 0 700 1080 380 --color "#ffcc00" -l band
cli-anything-photoshop layer text "SUMMER SALE" --x 80 --y 400 --size 120 --color white -n title
cli-anything-photoshop filter apply gaussian-blur -p radius=3 -l band
cli-anything-photoshop layer set -l band --opacity 85 --blend multiply
cli-anything-photoshop doc export ~/Desktop/poster.jpg -q 11 --overwrite

# work on an existing file
cli-anything-photoshop doc open ~/Pictures/photo.jpg
cli-anything-photoshop doc resize -w 1600
cli-anything-photoshop filter apply hue-saturation -p saturation=-30
cli-anything-photoshop doc save-as ~/Pictures/photo-edit.psd

# machine-readable output for agents
cli-anything-photoshop --json layer list
cli-anything-photoshop --json --doc poster doc info
```

Targets: `--doc <id|name>` picks a document (default: the active one; an id
always wins over a document *named* like a number); `-l/--layer <id|exact name>`
picks a layer (default: the active one). Layer ids come from `layer list` and
stay stable while the document is open. Commands never change which document
is in front in Photoshop, except `doc new/open/use/duplicate`. Hidden layers
stay hidden. Each editing command is exactly one step in Photoshop's History,
so `history undo` reverses one command.

### Command groups

| Group | Commands |
|---|---|
| `app` | `info`, `status` |
| `doc` | `list`, `info`, `new`, `open`, `use`, `save`, `save-as`, `export`, `close`, `resize`, `canvas`, `crop`, `trim`, `rotate`, `flatten`, `mode`, `duplicate` |
| `layer` | `list`, `info`, `new`, `text`, `fill`, `rect`, `place`, `duplicate`, `delete`, `set`, `move`, `arrange`, `merge-down`, `rasterize`, `select` |
| `select` | `all`, `none`, `rect`, `invert`, `info` |
| `filter` | `list`, `apply NAME -p key=value …` |
| `history` | `list`, `undo`, `redo`, `goto` |
| `action` | `list`, `play NAME --set SET` |
| `script` | `run FILE.jsx`, `eval CODE` |
| `preview` | `recipes`, `capture`, `latest` |

Filters (`filter list` shows parameters and ranges): gaussian-blur,
motion-blur, unsharp-mask, add-noise, median, high-pass, desaturate, invert,
auto-levels, auto-contrast, equalize, posterize, threshold,
brightness-contrast, hue-saturation, levels. Photoshop silently clamps
out-of-range values, so the CLI validates ranges up front and errors instead.

Export formats (from the file extension): `.png .jpg/.jpeg .psd .tif/.tiff .pdf .bmp .gif`.
`doc export` writes a copy and leaves the document untouched; `doc save-as`
re-binds the document to the new file.

### State and saving

Photoshop holds all state. Commands change the open document immediately;
nothing is written to disk until `doc save`, `doc save-as` or `doc export`.
`doc close` discards unsaved changes unless you pass `--save`.

### Previews

Producer (this CLI, rendered by Photoshop):

```bash
cli-anything-photoshop --json preview capture            # quick: long edge ≤ 800 px
cli-anything-photoshop --json preview capture --recipe full
cli-anything-photoshop --json preview latest             # newest bundle, no render
```

Bundles follow `preview-bundle/v1` and live in
`~/.cli-anything/previews/photoshop/<recipe>/<bundle_id>/` (override with
`CLI_ANYTHING_PHOTOSHOP_PREVIEW_ROOT`). Consumer: `cli-hub previews inspect <bundle_dir>`.
The image is Photoshop's own merged composite (duplicate → merge → resize →
save PNG), never a screenshot. No live/diff preview modes.

## Tests

```bash
pip install -e '.[dev]'
python -m pytest cli_anything/photoshop/tests/ -v -s
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/photoshop/tests/ -v -s
```

The E2E tests drive the real Photoshop. They create their own uniquely named
documents and close them without saving; your other open documents are not
touched.

## Limits

- macOS only (AppleScript transport).
- Filters run on pixel layers; rasterize text/smart-object layers first.
- `doc list` reports `history_states: null` for documents that are not frontmost
  (Photoshop only exposes history for the frontmost document).
- `doc save-as` to a flat format (PNG/JPG…) of a layered document writes a copy;
  the result says `bound_to_file: false` and the document stays unsaved.
- Two processes exporting to the same path at the same moment with `--overwrite`
  race for the final name (without `--overwrite` the final step is atomic).
- With Photoshop's "display dialogs" preference set to ALL, commands still run
  silently: dialogs are suppressed before any preference is touched.
