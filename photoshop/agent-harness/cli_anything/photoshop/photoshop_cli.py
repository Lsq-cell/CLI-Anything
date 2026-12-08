#!/usr/bin/env python3
"""Photoshop CLI — drive the real Adobe Photoshop from the command line.

Every command runs inside the running Photoshop (via AppleScript
``do javascript``), so edits land in Photoshop's own documents and history.

Usage:
    cli-anything-photoshop doc new --width 1200 --height 800 --name poster
    cli-anything-photoshop layer text "Hello" --x 100 --y 200 --size 72 --color "#ff3300"
    cli-anything-photoshop filter apply gaussian-blur -p radius=4
    cli-anything-photoshop --json doc export ~/Desktop/poster.png --overwrite
    cli-anything-photoshop            # interactive REPL
"""

from __future__ import annotations

import functools
import json
import shlex
import sys

import click

from cli_anything.photoshop import __version__
from cli_anything.photoshop.core import document as doc_mod
from cli_anything.photoshop.core import preview as preview_mod
from cli_anything.photoshop.core.colors import parse_color
from cli_anything.photoshop.utils import photoshop_backend as backend
from cli_anything.photoshop.utils.photoshop_backend import PhotoshopError

_json_output = False
_repl_mode = False


# ── Output helpers ───────────────────────────────────────────────

def output(data, message: str = ""):
    if _json_output:
        click.echo(json.dumps(data, indent=2, ensure_ascii=False, default=str))
        return
    if message:
        click.echo(message)
    if isinstance(data, dict):
        _print_dict(data)
    elif isinstance(data, list):
        _print_list(data)
    elif data is not None:
        click.echo(str(data))


def _print_dict(d: dict, indent: int = 0):
    prefix = "  " * indent
    for k, v in d.items():
        if isinstance(v, dict):
            click.echo(f"{prefix}{k}:")
            _print_dict(v, indent + 1)
        elif isinstance(v, list) and v and isinstance(v[0], (dict, list)):
            click.echo(f"{prefix}{k}:")
            _print_list(v, indent + 1)
        else:
            click.echo(f"{prefix}{k}: {v}")


def _print_list(items: list, indent: int = 0):
    prefix = "  " * indent
    if not items:
        click.echo(f"{prefix}(none)")
    for i, item in enumerate(items):
        if isinstance(item, dict):
            click.echo(f"{prefix}[{i}]")
            _print_dict(item, indent + 1)
        else:
            click.echo(f"{prefix}- {item}")


def handle_error(func):
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        try:
            return func(*args, **kwargs)
        except (PhotoshopError, ValueError, OSError, RuntimeError, KeyError) as exc:
            msg = str(exc.args[0]) if isinstance(exc, KeyError) and exc.args else str(exc)
            if _json_output:
                click.echo(json.dumps({"error": msg, "type": type(exc).__name__}, ensure_ascii=False))
            else:
                click.echo(f"Error: {msg}", err=True)
            if not _repl_mode:
                sys.exit(1)
    return wrapper


def _doc(ctx) -> str | None:
    return ctx.obj.get("doc") if ctx.obj else None


def _parse_params(pairs) -> dict:
    out = {}
    for p in pairs:
        if "=" not in p:
            raise ValueError(f"Parameter '{p}' must look like key=value")
        k, v = p.split("=", 1)
        out[k.strip()] = v.strip()
    return out


# Let negative numbers ("layer move -5 3") be read as arguments, not options.
NUMERIC_ARGS = {"ignore_unknown_options": True}


# ── Main group ───────────────────────────────────────────────────

@click.group(invoke_without_command=True)
@click.option("--json", "use_json", is_flag=True, help="Machine-readable JSON output.")
@click.option("--doc", "doc", default=None,
              help="Target document (id or name). Default: Photoshop's active document.")
@click.version_option(__version__, prog_name="cli-anything-photoshop")
@click.pass_context
def cli(ctx, use_json, doc):
    """Command-line interface to the running Adobe Photoshop.

    Run with no subcommand to enter the interactive REPL.
    """
    global _json_output
    ctx.ensure_object(dict)
    # Inside the REPL, ctx.obj carries the --doc/--json given when the REPL started.
    _json_output = use_json or bool(ctx.obj.get("json"))
    if doc is not None:
        if doc.strip() == "":
            raise click.BadParameter("must not be empty (omit --doc to use the active document)",
                                     param_hint="--doc")
        ctx.obj["doc"] = doc
    else:
        ctx.obj.setdefault("doc", None)
    if ctx.invoked_subcommand is None:
        ctx.invoke(repl)


# ── app ──────────────────────────────────────────────────────────

@cli.group()
def app():
    """Photoshop application status."""


@app.command("info")
@handle_error
def app_info():
    """Photoshop version, open documents, colors."""
    data = backend.run_jsx("""
        var docs=[]; for(var i=0;i<app.documents.length;i++){ docs.push({id:app.documents[i].id, name:app.documents[i].name}); }
        var fg=app.foregroundColor.rgb, bg=app.backgroundColor.rgb;
        return {name:app.name, version:app.version, documents:docs,
                active_document:(app.documents.length? app.activeDocument.name : null),
                foreground:[Math.round(fg.red),Math.round(fg.green),Math.round(fg.blue)],
                background:[Math.round(bg.red),Math.round(bg.green),Math.round(bg.blue)]};""")
    data.update(backend.backend_info())
    output(data)


@app.command("status")
@handle_error
def app_status():
    """Cheap connectivity check: is Photoshop reachable?"""
    info = backend.backend_info()
    res = backend.run_jsx("return {version:app.version, documents:app.documents.length};")
    output({"connected": True, **res, **info})


# ── doc ──────────────────────────────────────────────────────────

@cli.group()
def doc():
    """Documents: create, open, save, export, resize, crop..."""


@doc.command("list")
@handle_error
def doc_list():
    """List open documents."""
    output(doc_mod.list_documents())


@doc.command("info")
@click.pass_context
@handle_error
def doc_info(ctx):
    """Show the target document."""
    output(doc_mod.info(_doc(ctx)))


@doc.command("new")
@click.option("--width", "-w", type=int, required=True)
@click.option("--height", "-h", type=int, required=True)
@click.option("--name", "-n", default="Untitled")
@click.option("--resolution", "-r", type=float, default=72.0, show_default=True)
@click.option("--mode", type=click.Choice(["rgb", "gray", "cmyk", "lab"]), default="rgb", show_default=True)
@click.option("--fill", type=click.Choice(list(doc_mod.FILLS)), default="white", show_default=True)
@handle_error
def doc_new(width, height, name, resolution, mode, fill):
    """Create a new document."""
    output(doc_mod.new_document(width, height, name=name, resolution=resolution, mode=mode, fill=fill),
           "Created document:")


@doc.command("open")
@click.argument("path")
@handle_error
def doc_open(path):
    """Open an image/PSD file."""
    output(doc_mod.open_document(path), "Opened:")


@doc.command("use")
@click.argument("ref")
@handle_error
def doc_use(ref):
    """Make a document active (by id or name)."""
    output(doc_mod.activate(ref), "Active document:")


@doc.command("save")
@click.pass_context
@handle_error
def doc_save(ctx):
    """Save the document to its existing file."""
    output(doc_mod.save(_doc(ctx)), "Saved:")


@doc.command("save-as")
@click.argument("path")
@click.option("--overwrite", is_flag=True)
@click.option("--quality", "-q", type=int, default=10, show_default=True, help="JPEG quality 0-12")
@click.pass_context
@handle_error
def doc_save_as(ctx, path, overwrite, quality):
    """Save to a new file; the document now points at that file."""
    output(doc_mod.save_as(path, doc=_doc(ctx), overwrite=overwrite, quality=quality), "Saved as:")


@doc.command("export")
@click.argument("path")
@click.option("--overwrite", is_flag=True)
@click.option("--quality", "-q", type=int, default=10, show_default=True, help="JPEG quality 0-12")
@click.pass_context
@handle_error
def doc_export(ctx, path, overwrite, quality):
    """Export a copy (.png .jpg .psd .tif .pdf .bmp .gif); the document stays as is."""
    output(doc_mod.export(path, doc=_doc(ctx), overwrite=overwrite, quality=quality), "Exported:")


@doc.command("close")
@click.option("--save", "save_changes", is_flag=True, help="Save before closing.")
@click.pass_context
@handle_error
def doc_close(ctx, save_changes):
    """Close the document (discards unsaved changes unless --save)."""
    output(doc_mod.close(_doc(ctx), save_changes=save_changes), "Closed:")


@doc.command("resize")
@click.option("--width", "-w", type=int)
@click.option("--height", "-h", type=int)
@click.option("--resolution", "-r", type=float)
@click.option("--resample", type=click.Choice(list(doc_mod.RESAMPLE)), default="auto", show_default=True)
@click.pass_context
@handle_error
def doc_resize(ctx, width, height, resolution, resample):
    """Resize the image (one side keeps the aspect ratio)."""
    output(doc_mod.resize(width, height, doc=_doc(ctx), resample=resample, resolution=resolution), "Resized:")


@doc.command("canvas")
@click.option("--width", "-w", type=int, required=True)
@click.option("--height", "-h", type=int, required=True)
@click.option("--anchor", type=click.Choice(list(doc_mod.ANCHORS)), default="center", show_default=True)
@click.pass_context
@handle_error
def doc_canvas(ctx, width, height, anchor):
    """Change canvas size without scaling pixels."""
    output(doc_mod.canvas_size(width, height, doc=_doc(ctx), anchor=anchor), "Canvas:")


@doc.command("crop", context_settings=NUMERIC_ARGS)
@click.argument("left", type=int)
@click.argument("top", type=int)
@click.argument("right", type=int)
@click.argument("bottom", type=int)
@click.pass_context
@handle_error
def doc_crop(ctx, left, top, right, bottom):
    """Crop to the box LEFT TOP RIGHT BOTTOM (pixels)."""
    output(doc_mod.crop(left, top, right, bottom, doc=_doc(ctx)), "Cropped:")


@doc.command("trim")
@click.option("--based-on", type=click.Choice(["transparent", "top-left", "bottom-right"]),
              default="transparent", show_default=True)
@click.pass_context
@handle_error
def doc_trim(ctx, based_on):
    """Trim transparent or uniform-color edges."""
    output(doc_mod.trim(_doc(ctx), based_on=based_on), "Trimmed:")


@doc.command("rotate", context_settings=NUMERIC_ARGS)
@click.argument("angle", type=float)
@click.pass_context
@handle_error
def doc_rotate(ctx, angle):
    """Rotate the canvas by ANGLE degrees (clockwise)."""
    output(doc_mod.rotate(angle, doc=_doc(ctx)), "Rotated:")


@doc.command("flatten")
@click.pass_context
@handle_error
def doc_flatten(ctx):
    """Flatten all layers."""
    output(doc_mod.flatten(_doc(ctx)), "Flattened:")


@doc.command("mode")
@click.argument("mode", type=click.Choice(["rgb", "gray", "cmyk", "lab"]))
@click.pass_context
@handle_error
def doc_mode(ctx, mode):
    """Change color mode."""
    output(doc_mod.change_mode(mode, doc=_doc(ctx)), "Mode changed:")


@doc.command("duplicate")
@click.option("--name", "-n")
@click.option("--merged", is_flag=True, help="Merge layers in the copy.")
@click.pass_context
@handle_error
def doc_duplicate(ctx, name, merged):
    """Duplicate the document."""
    output(doc_mod.duplicate(name, doc=_doc(ctx), merged=merged), "Duplicated:")


# ── layer ────────────────────────────────────────────────────────

def _layers():
    from cli_anything.photoshop.core import layers
    return layers


@cli.group()
def layer():
    """Layers: list, add text/images, fill, move, opacity, blend..."""


LAYER_OPT = click.option("--layer", "-l", default=None, help="Layer id or exact name (default: active layer).")


@layer.command("list")
@click.pass_context
@handle_error
def layer_list(ctx):
    """List layers top to bottom."""
    output(_layers().list_layers(doc=_doc(ctx)))


@layer.command("info")
@LAYER_OPT
@click.pass_context
@handle_error
def layer_info(ctx, layer):
    """Show one layer."""
    output(_layers().layer_info(layer, doc=_doc(ctx)))


@layer.command("new")
@click.option("--name", "-n")
@click.option("--group", is_flag=True, help="Create a layer group instead.")
@click.pass_context
@handle_error
def layer_new(ctx, name, group):
    """Add an empty layer (or group)."""
    output(_layers().new_layer(name=name, doc=_doc(ctx), group=group), "Created layer:")


@layer.command("text")
@click.argument("text")
@click.option("--x", type=float, required=True, help="Baseline x (px)")
@click.option("--y", type=float, required=True, help="Baseline y (px)")
@click.option("--size", type=float, default=48, show_default=True, help="Font size (px)")
@click.option("--color", default="#000000", show_default=True)
@click.option("--font", default=None, help="PostScript font name, e.g. ArialMT")
@click.option("--name", "-n")
@click.pass_context
@handle_error
def layer_text(ctx, text, x, y, size, color, font, name):
    """Add a text layer."""
    output(_layers().add_text(text, x, y, size=size, color=parse_color(color), font=font,
                              name=name, doc=_doc(ctx)), "Text layer:")


@layer.command("fill")
@click.argument("color")
@LAYER_OPT
@click.option("--opacity", type=float, default=100, show_default=True)
@click.pass_context
@handle_error
def layer_fill(ctx, color, layer, opacity):
    """Fill the selection (or whole layer if none) with COLOR."""
    output(_layers().fill(parse_color(color), layer=layer, doc=_doc(ctx), opacity=opacity), "Filled:")


@layer.command("rect", context_settings=NUMERIC_ARGS)
@click.argument("x", type=int)
@click.argument("y", type=int)
@click.argument("width", type=int)
@click.argument("height", type=int)
@click.option("--color", default="#000000", show_default=True)
@LAYER_OPT
@click.pass_context
@handle_error
def layer_rect(ctx, x, y, width, height, color, layer):
    """Paint a filled rectangle X Y WIDTH HEIGHT on a layer."""
    output(_layers().draw_rect(x, y, width, height, parse_color(color), layer=layer, doc=_doc(ctx)),
           "Rectangle drawn:")


@layer.command("place")
@click.argument("path")
@click.option("--x", type=float, default=None, help="Left edge (px)")
@click.option("--y", type=float, default=None, help="Top edge (px)")
@click.option("--name", "-n")
@click.pass_context
@handle_error
def layer_place(ctx, path, x, y, name):
    """Place an image file as a new smart-object layer."""
    output(_layers().place_image(path, x=x, y=y, name=name, doc=_doc(ctx)), "Placed:")


@layer.command("duplicate")
@LAYER_OPT
@click.option("--name", "-n")
@click.pass_context
@handle_error
def layer_duplicate(ctx, layer, name):
    """Duplicate a layer."""
    output(_layers().duplicate_layer(layer, doc=_doc(ctx), name=name), "Duplicated:")


@layer.command("delete")
@click.argument("layer")
@click.pass_context
@handle_error
def layer_delete(ctx, layer):
    """Delete LAYER (id or name)."""
    output(_layers().delete_layer(layer, doc=_doc(ctx)), "Deleted:")


@layer.command("set")
@LAYER_OPT
@click.option("--name", "-n", help="Rename")
@click.option("--opacity", type=float)
@click.option("--fill-opacity", type=float)
@click.option("--blend", "blend_mode", help="Blend mode, e.g. multiply, screen, overlay")
@click.option("--visible/--hidden", default=None)
@click.pass_context
@handle_error
def layer_set(ctx, layer, name, opacity, fill_opacity, blend_mode, visible):
    """Change layer name/opacity/blend mode/visibility."""
    output(_layers().set_props(layer, doc=_doc(ctx), name=name, opacity=opacity,
                               fill_opacity=fill_opacity, blend_mode=blend_mode, visible=visible),
           "Updated:")


@layer.command("move", context_settings=NUMERIC_ARGS)
@click.argument("dx", type=float)
@click.argument("dy", type=float)
@LAYER_OPT
@click.pass_context
@handle_error
def layer_move(ctx, dx, dy, layer):
    """Shift a layer by DX DY pixels."""
    output(_layers().translate(dx, dy, layer=layer, doc=_doc(ctx)), "Moved:")


@layer.command("arrange")
@click.argument("position", type=click.Choice(["front", "back", "forward", "backward"]))
@LAYER_OPT
@click.pass_context
@handle_error
def layer_arrange(ctx, position, layer):
    """Change stacking order."""
    output(_layers().arrange(position, layer=layer, doc=_doc(ctx)), "Arranged:")


@layer.command("merge-down")
@LAYER_OPT
@click.pass_context
@handle_error
def layer_merge_down(ctx, layer):
    """Merge a layer into the one below."""
    output(_layers().merge_down(layer, doc=_doc(ctx)), "Merged:")


@layer.command("rasterize")
@LAYER_OPT
@click.pass_context
@handle_error
def layer_rasterize(ctx, layer):
    """Rasterize a text/smart-object layer so filters can run on it."""
    output(_layers().rasterize(layer, doc=_doc(ctx)), "Rasterized:")


@layer.command("select")
@click.argument("layer")
@click.pass_context
@handle_error
def layer_select(ctx, layer):
    """Make LAYER the active layer."""
    output(_layers().select_layer(layer, doc=_doc(ctx)), "Active layer:")


# ── select ───────────────────────────────────────────────────────

def _sel():
    from cli_anything.photoshop.core import selection
    return selection


@cli.group("select")
def select_grp():
    """Pixel selection."""


@select_grp.command("all")
@click.pass_context
@handle_error
def select_all(ctx):
    output(_sel().select_all(doc=_doc(ctx)), "Selected all:")


@select_grp.command("none")
@click.pass_context
@handle_error
def select_none(ctx):
    output(_sel().select_none(doc=_doc(ctx)), "Deselected:")


@select_grp.command("rect", context_settings=NUMERIC_ARGS)
@click.argument("x", type=int)
@click.argument("y", type=int)
@click.argument("width", type=int)
@click.argument("height", type=int)
@click.option("--feather", type=float, default=0)
@click.option("--mode", type=click.Choice(["replace", "add", "subtract", "intersect"]), default="replace")
@click.pass_context
@handle_error
def select_rect(ctx, x, y, width, height, feather, mode):
    """Select rectangle X Y WIDTH HEIGHT."""
    output(_sel().select_rect(x, y, width, height, doc=_doc(ctx), feather=feather, mode=mode), "Selected:")


@select_grp.command("invert")
@click.pass_context
@handle_error
def select_invert(ctx):
    output(_sel().invert(doc=_doc(ctx)), "Inverted:")


@select_grp.command("info")
@click.pass_context
@handle_error
def select_info(ctx):
    output(_sel().info(doc=_doc(ctx)))


# ── filter ───────────────────────────────────────────────────────

def _filters():
    from cli_anything.photoshop.core import filters
    return filters


@cli.group("filter")
def filter_grp():
    """Filters and adjustments (blur, sharpen, hue/saturation, levels...)."""


@filter_grp.command("list")
@handle_error
def filter_list():
    """List available filters and their parameters."""
    output(_filters().list_filters())


@filter_grp.command("apply")
@click.argument("name")
@click.option("--param", "-p", multiple=True, help="key=value (repeatable)")
@LAYER_OPT
@click.pass_context
@handle_error
def filter_apply(ctx, name, param, layer):
    """Apply filter NAME to a pixel layer."""
    output(_filters().apply_filter(name, _parse_params(param), layer=layer, doc=_doc(ctx)),
           f"Applied {name}:")


# ── history ──────────────────────────────────────────────────────

def _hist():
    from cli_anything.photoshop.core import history
    return history


@cli.group()
def history():
    """Photoshop history: list, undo, redo."""


@history.command("list")
@click.pass_context
@handle_error
def history_list(ctx):
    output(_hist().list_history(doc=_doc(ctx)))


@history.command("undo")
@click.option("--steps", "-n", type=int, default=1, show_default=True)
@click.pass_context
@handle_error
def history_undo(ctx, steps):
    output(_hist().undo(steps, doc=_doc(ctx)), "Undone:")


@history.command("redo")
@click.option("--steps", "-n", type=int, default=1, show_default=True)
@click.pass_context
@handle_error
def history_redo(ctx, steps):
    output(_hist().redo(steps, doc=_doc(ctx)), "Redone:")


@history.command("goto")
@click.argument("index", type=int)
@click.pass_context
@handle_error
def history_goto(ctx, index):
    output(_hist().goto(index, doc=_doc(ctx)), "History state:")


# ── action / script ──────────────────────────────────────────────

def _actions():
    from cli_anything.photoshop.core import actions
    return actions


@cli.group()
def action():
    """Recorded Photoshop actions."""


@action.command("list")
@handle_error
def action_list():
    output(_actions().list_actions())


@action.command("play")
@click.argument("name")
@click.option("--set", "action_set", required=True, help="Action set name")
@click.pass_context
@handle_error
def action_play(ctx, name, action_set):
    """Play action NAME from --set."""
    output(_actions().play_action(name, action_set, doc=_doc(ctx)), "Played:")


@cli.group()
def script():
    """Run raw ExtendScript (JSX) inside Photoshop."""


@script.command("run")
@click.argument("path")
@click.pass_context
@handle_error
def script_run(ctx, path):
    """Run a .jsx file (with --doc, that document is made active first)."""
    output(_actions().run_script_file(path, doc=_doc(ctx)))


@script.command("eval")
@click.argument("code")
@click.pass_context
@handle_error
def script_eval(ctx, code):
    """Evaluate a JSX snippet; prints the value of its last expression."""
    output(_actions().eval_script(code, doc=_doc(ctx)))


# ── preview ──────────────────────────────────────────────────────

@cli.group()
def preview():
    """Preview bundles rendered by Photoshop (preview-bundle/v1)."""


@preview.command("recipes")
@handle_error
def preview_recipes():
    output(preview_mod.list_recipes())


@preview.command("capture")
@click.option("--recipe", default="quick", type=click.Choice(list(preview_mod.RECIPES)), show_default=True)
@click.pass_context
@handle_error
def preview_capture(ctx, recipe):
    """Render the merged composite to a PNG preview bundle."""
    command = "cli-anything-photoshop " + " ".join(shlex.quote(a) for a in sys.argv[1:])
    output(preview_mod.capture(recipe, doc=_doc(ctx), command=command), "Preview captured:")


@preview.command("latest")
@click.option("--recipe", default=None, type=click.Choice(list(preview_mod.RECIPES)))
@handle_error
def preview_latest(recipe):
    """Show the newest existing preview bundle (no rendering)."""
    output(preview_mod.latest(recipe))


# ── REPL ─────────────────────────────────────────────────────────

@cli.command()
@click.pass_context
def repl(ctx):
    """Interactive REPL (default when no command is given)."""
    from cli_anything.photoshop.utils.repl_skin import ReplSkin

    global _repl_mode
    _repl_mode = True
    session_obj = {"doc": _doc(ctx), "json": _json_output}
    skin = ReplSkin("photoshop", version=__version__)
    skin.print_banner()
    try:
        st = backend.run_jsx("return {v:app.version, d:app.documents.length};")
        skin.info(f"Connected to Photoshop {st['v']} — {st['d']} open document(s)")
    except Exception as exc:  # still allow help/quit
        skin.warning(f"Photoshop not reachable yet: {exc}")
    pt_session = skin.create_prompt_session()
    commands = {
        "app": "info|status",
        "doc": "list|info|new|open|use|save|save-as|export|close|resize|canvas|crop|trim|rotate|flatten|mode|duplicate",
        "layer": "list|info|new|text|fill|rect|place|duplicate|delete|set|move|arrange|merge-down|rasterize|select",
        "select": "all|none|rect|invert|info",
        "filter": "list|apply",
        "history": "list|undo|redo|goto",
        "action": "list|play",
        "script": "run|eval",
        "preview": "recipes|capture|latest",
        "help": "Show this help",
        "quit": "Exit REPL",
    }
    while True:
        try:
            try:
                name = backend.run_jsx("return app.documents.length ? app.activeDocument.name : '';", timeout=10)
            except Exception:
                name = ""
            line = skin.get_input(pt_session, project_name=name, modified=False)
            if not line:
                continue
            if line.lower() in ("quit", "exit", "q"):
                skin.print_goodbye()
                break
            if line.lower() == "help":
                skin.help(commands)
                continue
            try:
                args = shlex.split(line)
            except ValueError:
                args = line.split()
            try:
                cli.main(args, standalone_mode=False, obj=dict(session_obj))
            except SystemExit:
                pass
            except click.exceptions.UsageError as exc:
                skin.warning(f"Usage error: {exc}")
            except Exception as exc:
                skin.error(str(exc))
        except (EOFError, KeyboardInterrupt):
            skin.print_goodbye()
            break
    _repl_mode = False


def main():
    wants_json = "--json" in sys.argv[1:]
    try:
        rv = cli.main(standalone_mode=False, obj={})
    except click.exceptions.Abort:
        click.echo("Aborted!", err=True)
        sys.exit(1)
    except click.ClickException as exc:
        if wants_json:
            click.echo(json.dumps({"error": exc.format_message(), "type": type(exc).__name__},
                                  ensure_ascii=False))
        else:
            exc.show()
        sys.exit(exc.exit_code)
    sys.exit(rv if isinstance(rv, int) else 0)


if __name__ == "__main__":
    main()
