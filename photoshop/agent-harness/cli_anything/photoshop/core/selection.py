"""Selection operations: all/none/rect/invert/info."""

from __future__ import annotations

from cli_anything.photoshop.utils.photoshop_backend import run_jsx

SELECTION_MODES = {
    "replace": "REPLACE",
    "add": "EXTEND",
    "subtract": "DIMINISH",
    "intersect": "INTERSECT",
}

# Returns {"has_selection": bool, "bounds": [l,t,r,b] | null} for document d.
_SEL_INFO_JSX = """
function __selInfo(d){ var b=null;
  try { b=__bounds(d.selection.bounds); } catch(e) { b=null; }
  return {doc:d.name, doc_id:d.id, has_selection:(b!==null), bounds:b}; }
"""


def info(doc=None) -> dict:
    return run_jsx(_SEL_INFO_JSX + "return __selInfo(__doc(ARGS.doc));", {"doc": doc})


def select_all(doc=None) -> dict:
    return run_jsx(_SEL_INFO_JSX + """
        var d=__doc(ARGS.doc); d.selection.selectAll(); return __selInfo(d);""", {"doc": doc})


def select_none(doc=None) -> dict:
    return run_jsx(_SEL_INFO_JSX + """
        var d=__doc(ARGS.doc); d.selection.deselect(); return __selInfo(d);""", {"doc": doc})


def select_rect(x, y, width, height, doc=None, feather=0, mode: str = "replace") -> dict:
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    if feather < 0:
        raise ValueError("feather must be >= 0")
    key = str(mode).strip().lower()
    if key not in SELECTION_MODES:
        raise ValueError(f"Unknown selection mode '{mode}'. Choose from: {', '.join(SELECTION_MODES)}")
    return run_jsx(_SEL_INFO_JSX + """
        var d=__doc(ARGS.doc);
        var x=ARGS.x, y=ARGS.y, r=ARGS.x+ARGS.w, b=ARGS.y+ARGS.h;
        d.selection.select([[x,y],[r,y],[r,b],[x,b]], SelectionType[ARGS.mode], ARGS.feather, false);
        var o=__selInfo(d);
        if(!o.has_selection && ARGS.mode==="REPLACE"){
          throw new Error("Rectangle ["+x+","+y+","+r+","+b+"] lies outside the canvas; nothing was selected."); }
        if(!o.has_selection){ o.warning="The selection is now empty."; }
        return o;""",
        {"doc": doc, "x": float(x), "y": float(y), "w": float(width), "h": float(height),
         "feather": float(feather), "mode": SELECTION_MODES[key]})


def invert(doc=None) -> dict:
    return run_jsx(_SEL_INFO_JSX + """
        var d=__doc(ARGS.doc); d.selection.invert(); return __selInfo(d);""", {"doc": doc})
