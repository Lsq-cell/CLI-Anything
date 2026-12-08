"""ExtendScript helpers prepended to every script sent to Photoshop.

ExtendScript is ES3: no JSON object, no Array.indexOf, no let/const.
"""

PRELUDE = r"""
var __VIS=[];
function __Q(s){ s=String(s); var o='"';
  for(var i=0;i<s.length;i++){ var c=s.charAt(i), n=s.charCodeAt(i);
    if(c=='"'||c=='\\'){ o+='\\'+c; }
    else if(n<32||n>126){ var h=n.toString(16); while(h.length<4){h='0'+h;} o+='\\u'+h; }
    else { o+=c; } }
  return o+'"'; }
function __J(v){ if(v===null||v===undefined){return "null";} var t=typeof v;
  if(t==="number"){ return isFinite(v)?String(v):"null"; }
  if(t==="boolean"){ return v?"true":"false"; }
  if(t==="string"){ return __Q(v); }
  if(v instanceof UnitValue){ return String(v.as("px")); }
  if(v instanceof Array){ var a=[]; for(var i=0;i<v.length;i++){a.push(__J(v[i]));} return "["+a.join(",")+"]"; }
  if(t==="object"){ var b=[]; for(var k in v){ if(v.hasOwnProperty(k)){ b.push(__Q(k)+":"+__J(v[k])); } } return "{"+b.join(",")+"}"; }
  return __Q(String(v)); }
function __px(v){ return (typeof v==="number") ? v : Number(v.as("px")); }
function __enum(e){ var s=String(e); var i=s.indexOf("."); return i>=0 ? s.substring(i+1) : s; }
function __docs(){ if(app.documents.length===0){ throw new Error("No open document in Photoshop. Use 'doc new' or 'doc open' first."); } }
/* Resolve a document: exact id first (across all documents), then exact name. */
function __doc(ref){ __docs();
  if(ref===null||ref===undefined){ return app.activeDocument; }
  var s=String(ref), i, d;
  if(s===""){ throw new Error("Empty document reference."); }
  if(/^\d+$/.test(s)){ for(i=0;i<app.documents.length;i++){ d=app.documents[i]; if(String(d.id)===s){ app.activeDocument=d; return d; } } }
  for(i=0;i<app.documents.length;i++){ d=app.documents[i]; if(d.name===s){ app.activeDocument=d; return d; } }
  throw new Error("Document not found: "+ref+" (use 'doc list')"); }
function __allLayers(c,out,depth){ for(var i=0;i<c.layers.length;i++){ var l=c.layers[i];
    out.push({layer:l, depth:depth}); if(l.typename==="LayerSet"){ __allLayers(l,out,depth+1); } } return out; }
/* Every resolved layer's visibility is recorded; the wrapper restores it after the
   operation because Photoshop shows hidden layers when scripts target them. */
function __layer(doc,ref){ var l=null;
  if(ref===null||ref===undefined){ l=doc.activeLayer; }
  else { var all=__allLayers(doc,[],0), s=String(ref), i;
    if(s===""){ throw new Error("Empty layer reference."); }
    if(/^\d+$/.test(s)){ for(i=0;i<all.length;i++){ if(String(all[i].layer.id)===s){ l=all[i].layer; break; } } }
    if(l===null){ for(i=0;i<all.length;i++){ if(all[i].layer.name===s){ l=all[i].layer; break; } } }
    if(l===null){ throw new Error("Layer not found: "+ref+" (use 'layer list'; refer by id or exact name)"); } }
  __VIS.push({l:l, id:l.id, v:l.visible});
  return l; }
function __visSet(l,v){ l.visible=v; for(var i=0;i<__VIS.length;i++){ if(__VIS[i].id===l.id){ __VIS[i].v=v; } } }
function __patchVis(r,id,v){ if(r===null||typeof r!=="object"){ return; }
  if(r.id===id && r.visible!==undefined){ r.visible=v; }
  if(r.layer && typeof r.layer==="object"){ __patchVis(r.layer,id,v); } }
function __restoreVis(r){ for(var i=0;i<__VIS.length;i++){ var e=__VIS[i];
    try{ if(e.l.visible!==e.v){ e.l.visible=e.v; } }catch(x){}
    __patchVis(r,e.id,e.v); } }
function __activateKeep(doc,l){ var v=l.visible; doc.activeLayer=l; if(l.visible!==v){ l.visible=v; } return l; }
function __artLayer(doc,ref){ var l=__layer(doc,ref);
  if(l.typename!=="ArtLayer"){ throw new Error("Layer '"+l.name+"' is a group; pick a pixel layer."); }
  return __activateKeep(doc,l); }
function __pixelLayer(doc,ref){ var l=__layer(doc,ref);
  if(l.typename!=="ArtLayer"){ throw new Error("Layer '"+l.name+"' is a group; pick a pixel layer."); }
  if(l.kind!==LayerKind.NORMAL && !l.isBackgroundLayer){
    throw new Error("Layer '"+l.name+"' is a "+__enum(l.kind)+" layer; run 'layer rasterize' first."); }
  return __activateKeep(doc,l); }
/* Run fn as ONE history state so a single CLI command is a single undo step. */
function __oneStep(d,name,fn){ $.global.__cliFn=fn; $.global.__cliRes=undefined; $.global.__cliErr=null;
  d.suspendHistory(name, "try{ __cliRes=__cliFn(); }catch(e){ __cliErr=e; } try{ __restoreVis(null); }catch(e){}");
  var err=$.global.__cliErr, res=$.global.__cliRes; $.global.__cliFn=null; $.global.__cliErr=null;
  if(err){ throw err; } return res; }
function __color(rgb){ var c=new SolidColor(); c.rgb.red=rgb[0]; c.rgb.green=rgb[1]; c.rgb.blue=rgb[2]; return c; }
function __bounds(b){ return [__px(b[0]),__px(b[1]),__px(b[2]),__px(b[3])]; }
function __depth(l){ var n=0, p=l.parent; while(p && p.typename==="LayerSet"){ n++; p=p.parent; } return n; }
function __layerInfo(l){ var o={id:l.id, name:l.name, type:(l.typename==="LayerSet"?"group":"layer"),
    visible:l.visible, opacity:Math.round(l.opacity*100)/100, blend_mode:__enum(l.blendMode), depth:__depth(l)};
  if(l.typename==="ArtLayer"){ o.kind=__enum(l.kind); o.is_background=l.isBackgroundLayer;
    try{ o.fill_opacity=Math.round(l.fillOpacity*100)/100; }catch(e){}
    if(l.kind===LayerKind.TEXT){ try{ o.text=l.textItem.contents; }catch(e){} } }
  try{ o.bounds=__bounds(l.bounds); }catch(e){}
  return o; }
function __docInfo(d){ var o={id:d.id, name:d.name, width:__px(d.width), height:__px(d.height),
    resolution:d.resolution, mode:__enum(d.mode), bits:__enum(d.bitsPerChannel),
    saved:d.saved, layer_count:__allLayers(d,[],0).length, history_states:null,
    active:(app.activeDocument===d)};
  try{ o.history_states=d.historyStates.length; }catch(e){}  /* only readable on the frontmost document */
  try{ o.path=d.fullName.fsName; }catch(e){ o.path=null; }
  try{ o.active_layer=d.activeLayer.name; o.active_layer_id=d.activeLayer.id; }catch(e){}
  return o; }
"""
