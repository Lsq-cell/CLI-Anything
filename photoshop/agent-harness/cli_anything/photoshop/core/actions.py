"""Actions panel (list / play) and running arbitrary user JSX."""

from __future__ import annotations

import json
import os

from cli_anything.photoshop.utils.photoshop_backend import DEFAULT_TIMEOUT, run_jsx, run_raw

# The Actions panel has no DOM collection; walk it by index with Action Manager.
_ACTIONS_JSX = """
function __actionSets(){ var out=[];
  for(var i=1;;i++){ var r=new ActionReference(); r.putIndex(charIDToTypeID("ASet"), i);
    var ds; try{ ds=executeActionGet(r); }catch(e){ break; }
    var n=ds.getInteger(charIDToTypeID("NmbC")), names=[];
    for(var j=1;j<=n;j++){ var a=new ActionReference();
      a.putIndex(charIDToTypeID("Actn"), j); a.putIndex(charIDToTypeID("ASet"), i);
      names.push(executeActionGet(a).getString(charIDToTypeID("Nm  "))); }
    out.push({set:ds.getString(charIDToTypeID("Nm  ")), actions:names}); }
  return out; }
"""


def list_actions() -> list:
    """Every action set in the Actions panel with the names of its actions."""
    return run_jsx(_ACTIONS_JSX + "return __actionSets();")


def play_action(action: str, action_set: str, doc=None) -> dict:
    """Play ``action`` from ``action_set`` on a document (the active one by default).

    Names must match the Actions panel exactly. Steps recorded with their
    dialog toggle switched on can still open a dialog in Photoshop.
    """
    if not action or not action_set:
        raise ValueError("Both the action name and the action set name are required")
    return run_jsx(_ACTIONS_JSX + """
        var sets=__actionSets(), names=[], found=null;
        for(var i=0;i<sets.length;i++){ names.push("'"+sets[i].set+"'");
          if(found===null && sets[i].set===ARGS.set){ found=sets[i]; } }
        if(found===null){
          throw new Error("Action set not found: '"+ARGS.set+"'. Loaded sets: "+(names.length?names.join(", "):"(none)")); }
        var has=false; for(var j=0;j<found.actions.length;j++){ if(found.actions[j]===ARGS.action){ has=true; } }
        if(!has){
          throw new Error("Action '"+ARGS.action+"' not found in set '"+ARGS.set+"'. It contains: "
            +(found.actions.length?"'"+found.actions.join("', '")+"'":"(nothing)")); }
        if(ARGS.doc!==null || app.documents.length>0){ __doc(ARGS.doc); }
        app.doAction(ARGS.action, ARGS.set);
        return {action:ARGS.action, set:ARGS.set,
                document:(app.documents.length>0 ? __docInfo(app.activeDocument) : null)};""",
        {"action": str(action), "set": str(action_set), "doc": doc})


def _result(raw: str) -> dict:
    return {"result": raw[:-1] if raw.endswith("\n") else raw}


def _activate_prefix(doc) -> str:
    """JSX statement that makes ``doc`` frontmost (or fails clearly) before user code runs."""
    if doc is None:
        return ""
    from cli_anything.photoshop.core.jsx_lib import PRELUDE
    from cli_anything.photoshop.utils.photoshop_backend import encode_args
    return PRELUDE + f"\n__doc({encode_args(str(doc))});\n"


def eval_script(code: str, timeout: int = DEFAULT_TIMEOUT, doc=None) -> dict:
    """Run JSX source as-is (no wrapper); the value of its last expression comes back as a string.

    With ``doc``, that document is made the active document first.
    """
    if not code or not code.strip():
        raise ValueError("No JSX code given")
    return _result(run_raw(_activate_prefix(doc) + code, timeout=timeout))


def run_script_file(path: str, timeout: int = DEFAULT_TIMEOUT, doc=None) -> dict:
    """Run a .jsx/.js file as-is; ``#include`` and ``$.fileName`` resolve against the file itself."""
    p = os.path.abspath(os.path.expanduser(path))
    if not os.path.isfile(p):
        raise FileNotFoundError(f"No such script file: {p}")
    res = _result(run_raw(_activate_prefix(doc) + f"$.evalFile(new File({json.dumps(p)}));",
                          timeout=timeout))
    res["script"] = p
    return res
