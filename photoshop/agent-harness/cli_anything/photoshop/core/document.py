"""Document operations: new/open/list/info/save/export/close/resize/crop/etc."""

from __future__ import annotations

import os

from cli_anything.photoshop.utils.photoshop_backend import run_jsx

# extension -> (format key, default options)
EXPORT_FORMATS = {
    ".psd": "psd",
    ".png": "png",
    ".jpg": "jpg",
    ".jpeg": "jpg",
    ".tif": "tif",
    ".tiff": "tif",
    ".pdf": "pdf",
    ".bmp": "bmp",
    ".gif": "gif",
}

FILLS = {"white": "WHITE", "transparent": "TRANSPARENT", "background": "BACKGROUNDCOLOR"}
MODES = {"rgb": "RGB", "gray": "GRAYSCALE", "grayscale": "GRAYSCALE", "cmyk": "CMYK", "lab": "LAB"}
ANCHORS = {
    "top-left": "TOPLEFT", "top": "TOPCENTER", "top-right": "TOPRIGHT",
    "left": "MIDDLELEFT", "center": "MIDDLECENTER", "right": "MIDDLERIGHT",
    "bottom-left": "BOTTOMLEFT", "bottom": "BOTTOMCENTER", "bottom-right": "BOTTOMRIGHT",
}
RESAMPLE = {
    "auto": "AUTOMATIC", "bicubic": "BICUBIC", "bilinear": "BILINEAR",
    "nearest": "NEARESTNEIGHBOR", "sharper": "BICUBICSHARPER",
    "smoother": "BICUBICSMOOTHER", "preserve": "PRESERVEDETAILS",
}


def export_format(path: str) -> str:
    ext = os.path.splitext(path)[1].lower()
    if ext not in EXPORT_FORMATS:
        raise ValueError(
            f"Unsupported export extension '{ext or '(none)'}'. "
            f"Supported: {', '.join(sorted(EXPORT_FORMATS))}"
        )
    return EXPORT_FORMATS[ext]


def _choice(table: dict, value: str, what: str) -> str:
    key = str(value).lower()
    if key not in table:
        raise ValueError(f"Unknown {what} '{value}'. Choose from: {', '.join(table)}")
    return table[key]


def _out_path(path: str, overwrite: bool) -> str:
    out = os.path.abspath(os.path.expanduser(path))
    if os.path.exists(out) and not overwrite:
        raise FileExistsError(f"{out} already exists (pass --overwrite)")
    os.makedirs(os.path.dirname(out), exist_ok=True)
    return out


def list_documents() -> list:
    return run_jsx("""
        var out=[]; for(var i=0;i<app.documents.length;i++){ out.push(__docInfo(app.documents[i])); }
        return out;""")


def info(doc=None) -> dict:
    return run_jsx("return __docInfo(__doc(ARGS.doc));", {"doc": doc})


def new_document(width: int, height: int, name: str = "Untitled", resolution: float = 72,
                 mode: str = "rgb", fill: str = "white") -> dict:
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    args = {
        "w": int(width), "h": int(height), "name": name, "res": float(resolution),
        "mode": _choice(MODES, mode, "mode"),
        "fill": _choice(FILLS, fill, "fill"),
    }
    return run_jsx("""
        var d=app.documents.add(ARGS.w, ARGS.h, ARGS.res, ARGS.name,
            NewDocumentMode[ARGS.mode], DocumentFill[ARGS.fill]);
        return __docInfo(d);""", args, keep_active=True)


def open_document(path: str) -> dict:
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"No such file: {p}")
    return run_jsx("var d=app.open(new File(ARGS.p)); return __docInfo(d);", {"p": p}, keep_active=True)


def activate(doc: str) -> dict:
    if doc is None or str(doc) == "":
        raise ValueError("Specify the document to activate (id or name)")
    return run_jsx("return __docInfo(__doc(ARGS.doc));", {"doc": doc}, keep_active=True)


def save(doc=None) -> dict:
    return run_jsx("""
        var d=__doc(ARGS.doc);
        try { d.fullName; } catch(e) { throw new Error("Document has never been saved; use 'doc save-as PATH'."); }
        d.save(); return __docInfo(d);""", {"doc": doc})


_SAVE_OPTS_JSX = """
function __saveOpts(fmt, q){
  var o;
  if(fmt==="psd"){ o=new PhotoshopSaveOptions(); o.layers=true; o.embedColorProfile=true; }
  else if(fmt==="png"){ o=new PNGSaveOptions(); o.compression=6; o.interlaced=false; }
  else if(fmt==="jpg"){ o=new JPEGSaveOptions(); o.quality=q; o.embedColorProfile=true; o.formatOptions=FormatOptions.STANDARDBASELINE; o.matte=MatteType.WHITE; }
  else if(fmt==="tif"){ o=new TiffSaveOptions(); o.imageCompression=TIFFEncoding.TIFFLZW; o.layers=false; }
  else if(fmt==="pdf"){ o=new PDFSaveOptions(); o.layers=false; }
  else if(fmt==="bmp"){ o=new BMPSaveOptions(); }
  else if(fmt==="gif"){ o=new GIFSaveOptions(); }
  else { throw new Error("Unsupported format "+fmt); }
  return o; }
"""


# Photoshop picks the extension itself (Extension.LOWERCASE): .jpeg -> .jpg, .tiff -> .tif.
CANONICAL_EXT = {"psd": ".psd", "png": ".png", "jpg": ".jpg", "tif": ".tif",
                 "pdf": ".pdf", "bmp": ".bmp", "gif": ".gif"}

_SAVE_JSX = _SAVE_OPTS_JSX + """
    var d=__doc(ARGS.doc), t=null;
    try {
      if(ARGS.fmt==="jpg" && d.bitsPerChannel!==BitsPerChannelType.EIGHT && ARGS.copy){
        t=d.duplicate("__export_tmp", true); t.bitsPerChannel=BitsPerChannelType.EIGHT;
        t.saveAs(new File(ARGS.p), __saveOpts(ARGS.fmt, ARGS.q), true, Extension.LOWERCASE);
      } else {
        d.saveAs(new File(ARGS.p), __saveOpts(ARGS.fmt, ARGS.q), ARGS.copy, Extension.LOWERCASE);
      }
    } finally {
      if(t!==null){ try { t.close(SaveOptions.DONOTSAVECHANGES); } catch(e) {} }
    }
    return __docInfo(d);"""


def save_as(path: str, doc=None, overwrite: bool = False, as_copy: bool = False,
            quality: int = 10) -> dict:
    """Save to a new path. ``as_copy`` keeps the open document bound to its old file."""
    import uuid

    fmt = export_format(path)
    if not 0 <= int(quality) <= 12:
        raise ValueError("JPEG quality must be 0-12")
    out = _out_path(path, overwrite)
    canon = CANONICAL_EXT[fmt]
    if not as_copy and os.path.splitext(out)[1].lower() != canon:
        raise ValueError(f"Photoshop names {fmt.upper()} files '*{canon}'; use that extension for save-as")
    if as_copy:
        # Write to a temp name Photoshop will not rename, then move into place.
        target = os.path.join(os.path.dirname(out), f".cli-anything-{uuid.uuid4().hex}{canon}")
    else:
        target = out
    try:
        info = run_jsx(_SAVE_JSX, {"doc": doc, "p": target, "fmt": fmt, "q": int(quality),
                                   "copy": bool(as_copy)})
        if not os.path.isfile(target):
            raise RuntimeError(f"Photoshop reported success but {target} was not written")
        if as_copy:
            if overwrite:
                os.replace(target, out)
            else:
                try:
                    os.link(target, out)  # atomic: fails if out appeared meanwhile
                except FileExistsError as exc:
                    raise FileExistsError(f"{out} already exists (pass --overwrite)") from exc
                os.unlink(target)
    finally:
        if as_copy and os.path.exists(target):
            os.unlink(target)
    res = {"doc": info["name"], "doc_id": info["id"], "output": out, "format": fmt,
           "file_size": os.path.getsize(out),
           "method": "photoshop-saveAs" + ("-copy" if as_copy else "")}
    if not as_copy:
        bound = bool(info.get("path")) and os.path.realpath(info["path"]) == os.path.realpath(out)
        res["document_path"] = info.get("path")
        res["bound_to_file"] = bound
        if not bound:
            res["warning"] = (f"Photoshop wrote {fmt.upper()} as a copy (the format cannot hold this "
                              "document as-is); the open document is still not saved. Use .psd to keep layers.")
    return res


def export(path: str, doc=None, overwrite: bool = False, quality: int = 10) -> dict:
    return save_as(path, doc=doc, overwrite=overwrite, as_copy=True, quality=quality)


def close(doc=None, save_changes: bool = False) -> dict:
    return run_jsx("""
        var d=__doc(ARGS.doc), n=d.name, id=d.id;
        d.close(ARGS.save ? SaveOptions.SAVECHANGES : SaveOptions.DONOTSAVECHANGES);
        return {closed:n, id:id, saved:ARGS.save, remaining:app.documents.length};""",
        {"doc": doc, "save": bool(save_changes)})


def resize(width=None, height=None, doc=None, resample: str = "auto", resolution=None) -> dict:
    if width is None and height is None and resolution is None:
        raise ValueError("Give --width and/or --height (or --resolution)")
    for v in (width, height):
        if v is not None and v <= 0:
            raise ValueError("width/height must be positive")
    return run_jsx("""
        var d=__doc(ARGS.doc), w=__px(d.width), h=__px(d.height);
        var nw=ARGS.w, nh=ARGS.h;
        if(nw!==null && nh===null){ nh=Math.max(1, Math.round(h*nw/w)); }
        if(nh!==null && nw===null){ nw=Math.max(1, Math.round(w*nh/h)); }
        if(nw===null){ nw=w; nh=h; }
        d.resizeImage(UnitValue(nw,"px"), UnitValue(nh,"px"), ARGS.res===null?undefined:ARGS.res, ResampleMethod[ARGS.rs]);
        return __docInfo(d);""",
        {"doc": doc, "w": width, "h": height, "res": resolution,
         "rs": _choice(RESAMPLE, resample, "resample method")})


def canvas_size(width: int, height: int, doc=None, anchor: str = "center") -> dict:
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    return run_jsx("""
        var d=__doc(ARGS.doc);
        d.resizeCanvas(UnitValue(ARGS.w,"px"), UnitValue(ARGS.h,"px"), AnchorPosition[ARGS.a]);
        return __docInfo(d);""",
        {"doc": doc, "w": int(width), "h": int(height), "a": _choice(ANCHORS, anchor, "anchor")})


def crop(left: int, top: int, right: int, bottom: int, doc=None) -> dict:
    if right <= left or bottom <= top:
        raise ValueError("crop box must satisfy right>left and bottom>top")
    return run_jsx("""
        var d=__doc(ARGS.doc);
        d.crop([UnitValue(ARGS.b[0],"px"),UnitValue(ARGS.b[1],"px"),UnitValue(ARGS.b[2],"px"),UnitValue(ARGS.b[3],"px")]);
        return __docInfo(d);""", {"doc": doc, "b": [left, top, right, bottom]})


def trim(doc=None, based_on: str = "transparent") -> dict:
    table = {"transparent": "TRANSPARENT", "top-left": "TOPLEFT", "bottom-right": "BOTTOMRIGHT"}
    return run_jsx("""
        var d=__doc(ARGS.doc); d.trim(TrimType[ARGS.t], true, true, true, true); return __docInfo(d);""",
        {"doc": doc, "t": _choice(table, based_on, "trim basis")})


def rotate(angle: float, doc=None) -> dict:
    return run_jsx("var d=__doc(ARGS.doc); d.rotateCanvas(ARGS.a); return __docInfo(d);",
                   {"doc": doc, "a": float(angle)})


def flatten(doc=None) -> dict:
    return run_jsx("var d=__doc(ARGS.doc); d.flatten(); return __docInfo(d);", {"doc": doc})


def change_mode(mode: str, doc=None) -> dict:
    target = _choice(MODES, mode, "mode")
    return run_jsx("var d=__doc(ARGS.doc); d.changeMode(ChangeMode[ARGS.m]); return __docInfo(d);",
                   {"doc": doc, "m": target})


def duplicate(name=None, doc=None, merged: bool = False) -> dict:
    return run_jsx("""
        var d=__doc(ARGS.doc); var n=d.duplicate(ARGS.name===null?(d.name+" copy"):ARGS.name, ARGS.merged);
        return __docInfo(n);""", {"doc": doc, "name": name, "merged": bool(merged)}, keep_active=True)
