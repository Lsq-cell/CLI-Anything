"""History: list states, undo, redo, jump to a state.

Indexes are positions in ``Document.historyStates`` (0-based). Snapshots come
first in that list (index 0 is normally the snapshot Photoshop takes when the
document is created or opened); the editing steps follow.
"""

from __future__ import annotations

from cli_anything.photoshop.utils.photoshop_backend import run_jsx

_HISTORY_JSX = """
function __histIndex(d){ var a=d.activeHistoryState;
  for(var i=0;i<d.historyStates.length;i++){ if(d.historyStates[i]==a){ return i; } }
  return -1; }
function __histState(d,i,cur){ var h=d.historyStates[i];
  return {index:i, name:h.name, current:(i===cur), snapshot:h.snapshot}; }
function __histMove(d,from,to,action){ d.activeHistoryState=d.historyStates[to];
  var s=__histState(d,to,to);
  return {action:action, from:from, current:to, name:s.name, snapshot:s.snapshot,
          count:d.historyStates.length, doc:d.name, doc_id:d.id}; }
"""


def _whole(value, what: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        raise ValueError(f"{what} must be a whole number (got {value!r})")
    if value < minimum:
        raise ValueError(f"{what} must be at least {minimum} (got {value})")
    return value


def list_history(doc=None) -> dict:
    return run_jsx(_HISTORY_JSX + """
        var d=__doc(ARGS.doc), cur=__histIndex(d), states=[];
        for(var i=0;i<d.historyStates.length;i++){ states.push(__histState(d,i,cur)); }
        return {current:cur, states:states};""", {"doc": doc})


def _step(direction: int, steps, doc) -> dict:
    word = "undo" if direction < 0 else "redo"
    return run_jsx(_HISTORY_JSX + """
        var d=__doc(ARGS.doc), cur=__histIndex(d), n=d.historyStates.length;
        var here="state #"+cur+" '"+d.historyStates[cur].name+"'";
        if(d.historyStates[cur].snapshot){
          throw new Error("Cannot "+ARGS.word+": the current "+here+" is a snapshot; use 'history goto INDEX'."); }
        var first=0; while(first<n && d.historyStates[first].snapshot){ first++; }
        var room=(ARGS.dir<0) ? cur-first : n-1-cur;
        if(ARGS.steps>room){
          throw new Error("Cannot "+ARGS.word+" "+ARGS.steps+" step(s): only "+room+" available from "+here+" (use 'history list')."); }
        return __histMove(d, cur, cur+ARGS.dir*ARGS.steps, ARGS.word);""",
        {"doc": doc, "dir": direction, "steps": _whole(steps, "steps", 1), "word": word})


def undo(steps: int = 1, doc=None) -> dict:
    """Step back ``steps`` history states (never past the first editing step)."""
    return _step(-1, steps, doc)


def redo(steps: int = 1, doc=None) -> dict:
    """Step forward ``steps`` history states that were undone."""
    return _step(1, steps, doc)


def goto(index: int, doc=None) -> dict:
    """Make the history state at ``index`` (as shown by ``list_history``) current."""
    return run_jsx(_HISTORY_JSX + """
        var d=__doc(ARGS.doc), cur=__histIndex(d), n=d.historyStates.length;
        if(ARGS.index>=n){
          throw new Error("History index "+ARGS.index+" is out of range (0.."+(n-1)+"); use 'history list'."); }
        return __histMove(d, cur, ARGS.index, "goto");""",
        {"doc": doc, "index": _whole(index, "index", 0)})
