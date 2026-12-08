"""Layer operations: list/info/new/text/fill/rect/place/duplicate/delete/props/move/etc.

Every function takes ``doc`` (document id or name; None = active document) and,
where relevant, ``layer`` (numeric layer id or exact layer name; None = the
active layer). Each operation is one JSX round-trip that returns a dict built
by ``__layerInfo`` so callers always see the resulting layer state.
"""

from __future__ import annotations

import os

from cli_anything.photoshop.utils.photoshop_backend import run_jsx

# cli name -> Photoshop BlendMode enum name (all verified to exist in PS 2025).
BLEND_MODES = {
    "normal": "NORMAL",
    "multiply": "MULTIPLY",
    "screen": "SCREEN",
    "overlay": "OVERLAY",
    "soft-light": "SOFTLIGHT",
    "hard-light": "HARDLIGHT",
    "darken": "DARKEN",
    "lighten": "LIGHTEN",
    "color-dodge": "COLORDODGE",
    "color-burn": "COLORBURN",
    "difference": "DIFFERENCE",
    "exclusion": "EXCLUSION",
    "hue": "HUE",
    "saturation": "SATURATION",
    "color": "COLORBLEND",
    "luminosity": "LUMINOSITY",
    "linear-burn": "LINEARBURN",
    "linear-dodge": "LINEARDODGE",
    "vivid-light": "VIVIDLIGHT",
    "linear-light": "LINEARLIGHT",
    "pin-light": "PINLIGHT",
    "hard-mix": "HARDMIX",
    "dissolve": "DISSOLVE",
    "darker-color": "DARKERCOLOR",
    "lighter-color": "LIGHTERCOLOR",
    "subtract": "SUBTRACT",
    "divide": "DIVIDE",
    "pass-through": "PASSTHROUGH",  # groups only
}

ARRANGE_POSITIONS = {"front": "Frnt", "back": "Back", "forward": "Nxt ", "backward": "Prvs"}

# Shared JSX: does the document currently have a selection?
_HAS_SEL_JSX = """
function __hasSel(d){ try { var b=d.selection.bounds; return b!==undefined && b!==null; } catch(e) { return false; } }
"""

# Setting doc.activeLayer to a hidden layer makes Photoshop show it; this
# activates a layer while keeping its visibility as it was.
_ACTIVATE_JSX = """
function __activate(d,l){ var v=l.visible; d.activeLayer=l; if(l.visible!==v){ l.visible=v; } return l; }
"""


def _percent(value, what: str) -> float:
    try:
        v = float(value)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{what} must be a number 0-100, got {value!r}") from exc
    if not 0 <= v <= 100:
        raise ValueError(f"{what} must be between 0 and 100, got {value}")
    return v


def _rgb(color) -> list[int]:
    if isinstance(color, str):
        from cli_anything.photoshop.core.colors import parse_color
        return parse_color(color)
    try:
        rgb = [int(c) for c in color]
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Color must be [r, g, b] with integers 0-255, got {color!r}") from exc
    if len(rgb) != 3 or any(c < 0 or c > 255 for c in rgb):
        raise ValueError(f"Color must be [r, g, b] with integers 0-255, got {color!r}")
    return rgb


def _blend(name: str) -> str:
    key = str(name).strip().lower()
    if key not in BLEND_MODES:
        raise ValueError(f"Unknown blend mode '{name}'. Choose from: {', '.join(BLEND_MODES)}")
    return BLEND_MODES[key]


def _depth_of(js_layer_var: str) -> str:
    """JSX expression giving the nesting depth of a layer variable."""
    return f"(function(x){{var n=0,p=x.parent; while(p && p.typename==='LayerSet'){{n++; p=p.parent;}} return n;}})({js_layer_var})"


def list_layers(doc=None) -> list:
    return run_jsx("""
        var d=__doc(ARGS.doc), all=__allLayers(d,[],0), out=[];
        for(var i=0;i<all.length;i++){ out.push(__layerInfo(all[i].layer, all[i].depth)); }
        return out;""", {"doc": doc})


def layer_info(layer=None, doc=None) -> dict:
    return run_jsx(f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        var o=__layerInfo(l, {_depth_of('l')});
        o.active=(d.activeLayer.id===l.id);
        try {{ o.parent=(l.parent.typename==='LayerSet') ? l.parent.name : null; }} catch(e) {{ o.parent=null; }}
        if(l.typename==='LayerSet'){{ o.children=l.layers.length; }}
        if(l.typename==='ArtLayer' && l.kind===LayerKind.TEXT){{
          var t=l.textItem;
          try {{ o.font=t.font; }} catch(e) {{}}
          try {{ o.size=__px(t.size); }} catch(e) {{}}
          try {{ o.color=[Math.round(t.color.rgb.red),Math.round(t.color.rgb.green),Math.round(t.color.rgb.blue)]; }} catch(e) {{}}
          try {{ o.position=[__px(t.position[0]),__px(t.position[1])]; }} catch(e) {{}}
        }}
        return o;""", {"doc": doc, "layer": layer})


def new_layer(name=None, doc=None, group: bool = False) -> dict:
    return run_jsx("""
        var d=__doc(ARGS.doc);
        var l = ARGS.group ? d.layerSets.add() : d.artLayers.add();
        if(ARGS.name!==null){ l.name=ARGS.name; }
        return __layerInfo(l);""", {"doc": doc, "name": name, "group": bool(group)})


def add_text(text, x, y, size=48, color=(0, 0, 0), font=None, name=None, doc=None) -> dict:
    """Add a point-text layer. (x, y) is the baseline origin in px; font is a PostScript name."""
    if text is None or str(text) == "":
        raise ValueError("Text must not be empty")
    try:
        size = float(size)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Font size must be a number, got {size!r}") from exc
    if size <= 0:
        raise ValueError("Font size must be positive")
    rgb = _rgb(color)
    return run_jsx("""
        var d=__doc(ARGS.doc);
        if(ARGS.font!==null){
          var ok=false; try { app.fonts.getByName(ARGS.font); ok=true; } catch(e) {}
          if(!ok){ throw new Error("Font not found: "+ARGS.font+" (use the PostScript name, e.g. ArialMT)"); }
        }
        var l=__oneStep(d, "CLI: Text", function(){
          var l=d.artLayers.add(); l.kind=LayerKind.TEXT;
          var t=l.textItem;
          t.kind=TextType.POINTTEXT;
          t.contents=ARGS.text;
          if(ARGS.font!==null){ t.font=ARGS.font; }
          // textItem.size is stored in points; convert so the glyphs are ARGS.size px at any resolution.
          t.size=new UnitValue(ARGS.size*72/d.resolution,"pt");
          t.color=__color(ARGS.rgb);
          t.position=[new UnitValue(ARGS.x,"px"), new UnitValue(ARGS.y,"px")];
          if(ARGS.name!==null){ l.name=ARGS.name; }
          return l; });
        var t=l.textItem;
        var o=__layerInfo(l);
        try { o.font=t.font; } catch(e) {}
        try { o.size=__px(t.size); } catch(e) {}
        return o;""",
        {"doc": doc, "text": str(text), "x": float(x), "y": float(y), "size": size,
         "rgb": rgb, "font": font, "name": name})


def fill(color, layer=None, doc=None, opacity=100) -> dict:
    """Fill the current selection on the layer, or the whole layer if nothing is selected."""
    rgb = _rgb(color)
    op = _percent(opacity, "Opacity")
    return run_jsx(_HAS_SEL_JSX + """
        var d=__doc(ARGS.doc), l=__pixelLayer(d, ARGS.layer);
        var had=__hasSel(d);
        __oneStep(d, "CLI: Fill", function(){
          if(!l.visible){ l.visible=true; }  // Photoshop refuses to fill a hidden layer (restored afterwards)
          try {
            if(!had){ d.selection.selectAll(); }
            d.selection.fill(__color(ARGS.rgb), ColorBlendMode.NORMAL, ARGS.op, false);
          } finally {
            if(!had){ d.selection.deselect(); }
          }
        });
        var o=__layerInfo(l); o.filled=(had ? "selection" : "layer");
        return o;""", {"doc": doc, "layer": layer, "rgb": rgb, "op": op})


def draw_rect(x, y, width, height, color, layer=None, doc=None) -> dict:
    """Fill the rectangle (x, y, width, height) on the layer; no selection remains afterwards."""
    if width <= 0 or height <= 0:
        raise ValueError("width and height must be positive")
    rgb = _rgb(color)
    return run_jsx("""
        var d=__doc(ARGS.doc), l=__pixelLayer(d, ARGS.layer);
        var x=ARGS.x, y=ARGS.y, r=ARGS.x+ARGS.w, b=ARGS.y+ARGS.h;
        var W=__px(d.width), H=__px(d.height);
        if(r<=0 || b<=0 || x>=W || y>=H){
          throw new Error("Rectangle ["+x+","+y+","+r+","+b+"] lies entirely outside the "+W+"x"+H+" canvas."); }
        __oneStep(d, "CLI: Rectangle", function(){
          if(!l.visible){ l.visible=true; }  // Photoshop refuses to fill a hidden layer (restored afterwards)
          try {
            d.selection.select([[x,y],[r,y],[r,b],[x,b]], SelectionType.REPLACE, 0, false);
            d.selection.fill(__color(ARGS.rgb), ColorBlendMode.NORMAL, 100, false);
          } finally {
            d.selection.deselect();
          }
        });
        var o=__layerInfo(l); o.rect=[x,y,r,b];
        return o;""",
        {"doc": doc, "layer": layer, "x": float(x), "y": float(y),
         "w": float(width), "h": float(height), "rgb": rgb})


def _image_geometry(path: str):
    """(width, height, [l, t, r, b] of non-transparent pixels) via Pillow, or None."""
    try:
        from PIL import Image
        from PIL import ImageOps
        with Image.open(path) as raw:
            im = ImageOps.exif_transpose(raw)  # Photoshop honours EXIF orientation
            w, h = im.size
            bbox = None
            if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
                bbox = im.convert("RGBA").getchannel("A").getbbox()
                if bbox is None:
                    return None  # fully transparent: nothing to measure
            return w, h, list(bbox or (0, 0, w, h))
    except Exception:
        return None


def place_image(path, x=None, y=None, name=None, doc=None) -> dict:
    """Place an image file as a new smart-object layer at its native pixel size.

    Photoshop centres a placed file and may scale it (to fit the canvas, or by
    resolution); for files Pillow can read, the layer is scaled back to 100% of
    the file's pixel size. If x/y are given, the image's top-left corner is moved
    to (x, y).
    """
    p = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"No such file: {p}")
    if (x is None) != (y is None):
        raise ValueError("Give both x and y, or neither")
    geo = _image_geometry(p)
    return run_jsx("""
        var d=__doc(ARGS.doc);
        function c(s){ return charIDToTypeID(s); }
        var desc=new ActionDescriptor();
        desc.putPath(c("null"), new File(ARGS.p));
        desc.putEnumerated(c("FTcs"), c("QCSt"), c("Qcsa"));
        var off=new ActionDescriptor();
        off.putUnitDouble(c("Hrzn"), c("#Pxl"), 0);
        off.putUnitDouble(c("Vrtc"), c("#Pxl"), 0);
        desc.putObject(c("Ofst"), c("Ofst"), off);
        var g=ARGS.geo, scaled=null;
        var l=__oneStep(d, "CLI: Place", function(){
          executeAction(c("Plc "), desc, DialogModes.NO);
          var l=d.activeLayer, b=__bounds(l.bounds);
          if(g!==null){
            // g = [fileW, fileH, [visible l,t,r,b]] (EXIF-rotated): undo any automatic scaling.
            // Bounds are whole pixels, so re-measure and correct a couple of times.
            var want=g[2][2]-g[2][0], first=null;
            for(var k=0;k<4;k++){
              var have=b[2]-b[0]; if(have<=0 || have===want){ break; }
              var pct=100*want/have; if(first===null){ first=pct; }
              l.resize(pct, pct, AnchorPosition.MIDDLECENTER); b=__bounds(l.bounds);
            }
            if(first!==null){ scaled=Math.round(1000000/first)/100; }
          }
          if(ARGS.x!==null){
            var ox=(g!==null)?g[2][0]:0, oy=(g!==null)?g[2][1]:0;
            l.translate(ARGS.x+ox-b[0], ARGS.y+oy-b[1]);
          }
          if(ARGS.name!==null){ l.name=ARGS.name; }
          return l; });
        var o=__layerInfo(l); o.source=ARGS.p;
        if(g!==null){ o.native_size=[g[0],g[1]]; }
        o.photoshop_autoscale_percent=scaled;
        return o;""",
        {"doc": doc, "p": p, "x": None if x is None else float(x),
         "y": None if y is None else float(y), "name": name, "geo": geo})


def duplicate_layer(layer=None, doc=None, name=None) -> dict:
    return run_jsx(_ACTIVATE_JSX + f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer), v0=l.visible;
        var n=l.duplicate();
        if(ARGS.name!==null){{ n.name=ARGS.name; }}
        __activate(d, n);
        if(n.visible!==v0){{ n.visible=v0; }}
        return __layerInfo(n, {_depth_of('n')});""", {"doc": doc, "layer": layer, "name": name})


def delete_layer(layer, doc=None) -> dict:
    if layer is None or str(layer) == "":
        raise ValueError("Specify the layer to delete (id or exact name)")
    return run_jsx("""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        if(d.layers.length===1 && d.layers[0].id===l.id){
          throw new Error("Refusing to delete '"+l.name+"': a document must keep at least one layer.");
        }
        var info={deleted:l.name, id:l.id, type:(l.typename==="LayerSet"?"group":"layer")};
        l.remove();
        info.remaining=__allLayers(d,[],0).length;
        return info;""", {"doc": doc, "layer": layer})


def set_props(layer=None, doc=None, name=None, opacity=None, fill_opacity=None,
              blend_mode=None, visible=None) -> dict:
    """Change layer properties. A background layer is converted to a normal layer
    first when name/opacity/fill/blend changes require it (as Photoshop's UI does)."""
    if all(v is None for v in (name, opacity, fill_opacity, blend_mode, visible)):
        raise ValueError("Nothing to change: give name, opacity, fill_opacity, blend_mode or visible")
    if name is not None and str(name) == "":
        raise ValueError("Layer name must not be empty")
    args = {
        "doc": doc, "layer": layer,
        "name": None if name is None else str(name),
        "op": None if opacity is None else _percent(opacity, "Opacity"),
        "fop": None if fill_opacity is None else _percent(fill_opacity, "Fill opacity"),
        "bm": None if blend_mode is None else _blend(blend_mode),
        "vis": None if visible is None else bool(visible),
    }
    return run_jsx(f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer), converted=false;
        var isGroup=(l.typename==="LayerSet");
        if(ARGS.bm==="PASSTHROUGH" && !isGroup){{ throw new Error("pass-through blend mode applies to groups only"); }}
        if(ARGS.fop!==null && isGroup){{ throw new Error("Fill opacity applies to layers, not groups"); }}
        __oneStep(d, "CLI: Layer properties", function(){{
          // Photoshop refuses property changes on hidden layers; visibility is restored afterwards.
          if(!l.visible && (ARGS.name!==null||ARGS.op!==null||ARGS.fop!==null||ARGS.bm!==null)){{ l.visible=true; }}
          if(!isGroup && l.isBackgroundLayer && (ARGS.name!==null||ARGS.op!==null||ARGS.fop!==null||ARGS.bm!==null)){{
            l.isBackgroundLayer=false; converted=true;
          }}
          if(ARGS.name!==null){{ l.name=ARGS.name; }}
          if(ARGS.op!==null){{ l.opacity=ARGS.op; }}
          if(ARGS.fop!==null){{ l.fillOpacity=ARGS.fop; }}
          if(ARGS.bm!==null){{ l.blendMode=BlendMode[ARGS.bm]; }}
          if(ARGS.vis!==null){{ __visSet(l, ARGS.vis); }}
        }});
        var o=__layerInfo(l, {_depth_of('l')});
        if(converted){{ o.converted_from_background=true; }}
        return o;""", args)


def translate(dx, dy, layer=None, doc=None) -> dict:
    return run_jsx(f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        if(l.typename==="ArtLayer" && l.isBackgroundLayer){{
          throw new Error("The background layer is locked; convert it first (e.g. 'layer set --name ...').");
        }}
        __oneStep(d, "CLI: Move", function(){{
          if(!l.visible){{ l.visible=true; }}  // Photoshop cannot transform a hidden layer; restored afterwards
          l.translate(ARGS.dx, ARGS.dy);
        }});
        return __layerInfo(l, {_depth_of('l')});""",
        {"doc": doc, "layer": layer, "dx": float(dx), "dy": float(dy)})


def arrange(position, layer=None, doc=None) -> dict:
    key = str(position).strip().lower()
    if key not in ARRANGE_POSITIONS:
        raise ValueError(f"Unknown position '{position}'. Choose from: {', '.join(ARRANGE_POSITIONS)}")
    return run_jsx(_ACTIVATE_JSX + f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        if(l.typename==="ArtLayer" && l.isBackgroundLayer){{
          throw new Error("The background layer cannot be rearranged.");
        }}
        __activate(d, l);
        function c(s){{ return charIDToTypeID(s); }}
        var desc=new ActionDescriptor(), r=new ActionReference();
        r.putEnumerated(c("Lyr "), c("Ordn"), c("Trgt"));
        desc.putReference(c("null"), r);
        var t=new ActionReference();
        t.putEnumerated(c("Lyr "), c("Ordn"), c(ARGS.pos));
        desc.putReference(c("T   "), t);
        executeAction(c("move"), desc, DialogModes.NO);
        var m=__layer(d, l.id);
        var o=__layerInfo(m, {_depth_of('m')});
        var sib=m.parent.layers;
        for(var i=0;i<sib.length;i++){{ if(sib[i].id===m.id){{ o.index=i; break; }} }}
        o.siblings=sib.length;
        return o;""", {"doc": doc, "layer": layer, "pos": ARRANGE_POSITIONS[key]})


def merge_down(layer=None, doc=None) -> dict:
    return run_jsx(f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        if(l.typename==="LayerSet"){{ throw new Error("'"+l.name+"' is a group; merge-down works on layers (Photoshop would merge the group's own contents instead)."); }}
        var sib=l.parent.layers, idx=-1;
        for(var i=0;i<sib.length;i++){{ if(sib[i].id===l.id){{ idx=i; break; }} }}
        if(idx<0 || idx===sib.length-1){{ throw new Error("Layer '"+l.name+"' has no layer below it to merge into."); }}
        var below=sib[idx+1];
        if(!below.visible){{ throw new Error("The layer below ('"+below.name+"') is hidden; Photoshop cannot merge into it."); }}
        var m=l.merge();
        return __layerInfo(m, {_depth_of('m')});""", {"doc": doc, "layer": layer})


def rasterize(layer=None, doc=None) -> dict:
    return run_jsx(f"""
        var d=__doc(ARGS.doc), l=__artLayer(d, ARGS.layer);
        __oneStep(d, "CLI: Rasterize", function(){{
          if(!l.visible){{ l.visible=true; }}  // restored afterwards
          l.rasterize(RasterizeType.ENTIRELAYER);
        }});
        return __layerInfo(l, {_depth_of('l')});""", {"doc": doc, "layer": layer})


def select_layer(layer, doc=None) -> dict:
    if layer is None or str(layer) == "":
        raise ValueError("Specify the layer to select (id or exact name)")
    return run_jsx(_ACTIVATE_JSX + f"""
        var d=__doc(ARGS.doc), l=__layer(d, ARGS.layer);
        __activate(d, l);
        var o=__layerInfo(l, {_depth_of('l')}); o.active=(d.activeLayer.id===l.id);
        return o;""", {"doc": doc, "layer": layer})
