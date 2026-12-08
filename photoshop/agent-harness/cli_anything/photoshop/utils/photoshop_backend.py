"""Backend: drives the real Adobe Photoshop through its ExtendScript (JSX) engine.

Photoshop is closed source and has no headless CLI, but on macOS it exposes
``do javascript`` over AppleScript. Every CLI operation is a small JSX program
that this module wraps with a prelude (JSON encoder, document/layer lookup,
pixel units, no dialogs), sends via ``osascript``, and decodes the JSON reply.
"""

from __future__ import annotations

import glob
import json
import os
import platform
import shutil
import subprocess
from typing import Any

from cli_anything.photoshop.core.jsx_lib import PRELUDE

BUNDLE_ID = "com.adobe.Photoshop"
DEFAULT_TIMEOUT = 300

INSTALL_HELP = (
    "Adobe Photoshop was not found. Install Photoshop (Creative Cloud) on macOS, "
    "or set PHOTOSHOP_APP to the path of 'Adobe Photoshop <version>.app'."
)


class PhotoshopError(RuntimeError):
    """Raised when Photoshop is unavailable or a JSX script fails."""

    def __init__(self, message: str, line: int | None = None):
        super().__init__(message)
        self.line = line


def find_photoshop() -> str:
    """Return the path of the Photoshop .app bundle, or raise with install help."""
    if platform.system() != "Darwin":
        raise PhotoshopError(
            "cli-anything-photoshop currently supports macOS only "
            "(it drives Photoshop through AppleScript 'do javascript')."
        )
    if shutil.which("osascript") is None:
        raise PhotoshopError("osascript not found; it ships with macOS.")
    override = os.environ.get("PHOTOSHOP_APP", "").strip()
    if override:
        if not os.path.isdir(override):
            raise PhotoshopError(f"PHOTOSHOP_APP points to a missing path: {override}")
        return override
    candidates = sorted(
        glob.glob("/Applications/Adobe Photoshop*/Adobe Photoshop*.app")
        + glob.glob(os.path.expanduser("~/Applications/Adobe Photoshop*/Adobe Photoshop*.app")),
        reverse=True,  # newest year first
    )
    if not candidates:
        raise PhotoshopError(INSTALL_HELP)
    return candidates[0]


def _tell_target(app_path: str) -> str:
    if os.environ.get("PHOTOSHOP_APP", "").strip():
        return f'application "{app_path}"'
    return f'application id "{BUNDLE_ID}"'


def encode_args(args: Any) -> str:
    """JSON literal for the script arguments; NaN/Infinity are rejected."""
    try:
        return json.dumps(args if args is not None else {}, ensure_ascii=True, allow_nan=False)
    except ValueError as exc:
        raise ValueError("Numeric arguments must be finite numbers (got NaN or infinity)") from exc


def build_script(body: str, args: Any = None, keep_active: bool = False) -> str:
    """Wrap a JSX function body into a complete script that returns JSON.

    ``body`` runs inside ``function(ARGS){...}`` and may ``return`` any
    JSON-encodable value. ``args`` is embedded as a JSON literal.

    Dialogs are suppressed *before* any preference is touched (with dialogs
    enabled, assigning preferences can pop a modal dialog and block Photoshop)
    and re-enabled last. Layer visibility and, unless ``keep_active``, the
    user's frontmost document are restored afterwards.
    """
    args_literal = encode_args(args)
    return (
        PRELUDE
        + "\n(function(){\n"
        + "var __dd=app.displayDialogs; app.displayDialogs=DialogModes.NO;\n"
        + "var __ru=app.preferences.rulerUnits, __tu=app.preferences.typeUnits, __prev=null;\n"
        + "try { if(app.documents.length){ __prev=app.activeDocument; } } catch(e) {}\n"
        + "var __r=null, __err=null;\n"
        + "try {\n"
        + "  app.preferences.rulerUnits=Units.PIXELS; app.preferences.typeUnits=TypeUnits.PIXELS;\n"
        + "  __r=(function(ARGS){\n"
        + body
        + "\n  })(" + args_literal + ");\n"
        + "  if(__r===undefined){ __r=null; }\n"
        + "} catch(e) { __err=e; }\n"
        + "try { __restoreVis(__r); } catch(e) {}\n"
        + "try { app.preferences.rulerUnits=__ru; app.preferences.typeUnits=__tu; } catch(e) {}\n"
        + ("" if keep_active else
           "try { if(__prev!==null && app.activeDocument!==__prev){ app.activeDocument=__prev; } } catch(e) {}\n")
        + "try { var __a=app.documents.length?app.activeDocument.id:null, __xs=(__r instanceof Array)?__r:[__r];\n"
        + "  for(var __i=0;__i<__xs.length;__i++){ var __x=__xs[__i];\n"
        + "    if(__x!==null && typeof __x==='object' && __x.active!==undefined && __x.mode!==undefined){ __x.active=(__x.id===__a); } } } catch(e) {}\n"
        + "app.displayDialogs=__dd;\n"
        + "if(__err!==null){ return __J({ok:false, error:String(__err && __err.message ? __err.message : __err), line:(__err && __err.line) ? __err.line : null}); }\n"
        + "return __J({ok:true, result:__r});\n"
        + "})();\n"
    )


def parse_response(raw: str) -> Any:
    """Decode the JSON envelope a wrapped script returns."""
    text = (raw or "").strip()
    if not text:
        raise PhotoshopError("Photoshop returned an empty response.")
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise PhotoshopError(f"Photoshop returned non-JSON output: {text[:300]}") from exc
    if not isinstance(data, dict) or "ok" not in data:
        raise PhotoshopError(f"Unexpected response shape: {text[:300]}")
    if not data["ok"]:
        raise PhotoshopError(data.get("error") or "Unknown JSX error", data.get("line"))
    return data.get("result")


MAX_ARGV_SCRIPT = 200_000


def run_raw(script: str, timeout: int = DEFAULT_TIMEOUT) -> str:
    """Send a complete JSX script to Photoshop and return its string result.

    Large scripts go through a temporary .jsx file ($.evalFile) because a
    single argv entry is limited in size.
    """
    if len(script.encode("utf-8")) > MAX_ARGV_SCRIPT:
        import tempfile
        fd, path = tempfile.mkstemp(suffix=".jsx", prefix="cli-anything-ps-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(script)
            return run_raw(f"$.evalFile(new File({json.dumps(path)}));", timeout=timeout)
        finally:
            os.unlink(path)
    app_path = find_photoshop()
    applescript = [
        "on run argv",
        f"with timeout of {int(timeout)} seconds",
        f"tell {_tell_target(app_path)} to do javascript (item 1 of argv)",
        "end timeout",
        "end run",
    ]
    cmd = ["osascript"]
    for line in applescript:
        cmd += ["-e", line]
    cmd += ["--", script]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout + 15)
    except subprocess.TimeoutExpired as exc:
        raise PhotoshopError(f"Photoshop did not answer within {timeout}s.") from exc
    if proc.returncode != 0:
        err = proc.stderr.strip()
        if "-1743" in err or "Not authorized" in err:
            err += (
                "\nAllow your terminal to control Photoshop: System Settings > "
                "Privacy & Security > Automation."
            )
        raise PhotoshopError(f"osascript failed: {err}")
    return proc.stdout


def run_jsx(body: str, args: Any = None, timeout: int = DEFAULT_TIMEOUT,
            keep_active: bool = False) -> Any:
    """Run a JSX function body in Photoshop and return its decoded result.

    By default the user's frontmost document is restored afterwards; pass
    ``keep_active=True`` for operations whose purpose is to bring a document
    to the front (new/open/use/duplicate).
    """
    return parse_response(run_raw(build_script(body, args, keep_active=keep_active), timeout=timeout))


def backend_info() -> dict:
    app_path = find_photoshop()
    return {"app_path": app_path, "method": "osascript do javascript (ExtendScript)"}
