"""Preview bundles (preview-bundle/v1) rendered by Photoshop itself.

``capture`` asks Photoshop to duplicate the document merged, downscale it and
save a PNG — the pixels come from Photoshop's own compositor, not Python.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import time
from datetime import datetime, timezone

from cli_anything.photoshop import __version__
from cli_anything.photoshop.utils.photoshop_backend import run_jsx

PROTOCOL = "preview-bundle/v1"
RECIPES = {
    "quick": {"max_size": 800, "description": "Merged composite, long edge <= 800 px"},
    "full": {"max_size": 0, "description": "Merged composite at full document size"},
}


def preview_root() -> str:
    root = os.environ.get("CLI_ANYTHING_PHOTOSHOP_PREVIEW_ROOT") or "~/.cli-anything/previews/photoshop"
    return os.path.abspath(os.path.expanduser(root))  # Photoshop resolves paths from its own cwd


def list_recipes() -> list:
    return [{"name": k, **v} for k, v in RECIPES.items()]


def _write_json(path: str, data) -> None:
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def capture(recipe: str = "quick", doc=None, command: str = "") -> dict:
    if recipe not in RECIPES:
        raise ValueError(f"Unknown recipe '{recipe}'. Choose from: {', '.join(RECIPES)}")
    max_size = RECIPES[recipe]["max_size"]
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    tmp_dir = os.path.join(preview_root(), recipe, f".tmp_{stamp}")
    os.makedirs(os.path.join(tmp_dir, "artifacts"), exist_ok=True)
    png = os.path.join(tmp_dir, "artifacts", "hero.png")
    try:
        meta = run_jsx("""
            var d=__doc(ARGS.doc), info=__docInfo(d);
            var t=d.duplicate("__cli_preview", true);
            try {
              if(t.mode!==DocumentMode.RGB){ t.changeMode(ChangeMode.RGB); }
              if(t.bitsPerChannel!==BitsPerChannelType.EIGHT){ t.bitsPerChannel=BitsPerChannelType.EIGHT; }
              var w=__px(t.width), h=__px(t.height), m=ARGS.max;
              if(m>0 && Math.max(w,h)>m){ var s=m/Math.max(w,h);
                t.resizeImage(UnitValue(Math.max(1,Math.round(w*s)),"px"), UnitValue(Math.max(1,Math.round(h*s)),"px"), undefined, ResampleMethod.BICUBIC); }
              var o=new PNGSaveOptions(); o.compression=6;
              t.saveAs(new File(ARGS.p), o, true, Extension.LOWERCASE);
              info.preview_width=__px(t.width); info.preview_height=__px(t.height);
            } finally { t.close(SaveOptions.DONOTSAVECHANGES); }
            return info;""", {"doc": doc, "p": png, "max": max_size})
        with open(png, "rb") as f:
            digest = hashlib.sha256(f.read()).hexdigest()
        bundle_id = f"{stamp}_{digest[:8]}_{recipe}"
        bundle_dir = os.path.join(preview_root(), recipe, bundle_id)
        created = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        manifest = {
            "protocol_version": PROTOCOL,
            "bundle_id": bundle_id,
            "bundle_kind": "capture",
            "software": "photoshop",
            "recipe": recipe,
            "status": "ok",
            "created_at": created,
            "generator": {"entry_point": "cli-anything-photoshop", "harness_version": __version__,
                          "command": command, "backend": "Adobe Photoshop (ExtendScript saveAs PNG)"},
            "source": {"document_name": meta["name"], "document_id": meta["id"],
                       "project_path": meta.get("path"), "history_states": meta["history_states"],
                       "image_fingerprint": f"sha256:{digest}"},
            "context": {"document_width": meta["width"], "document_height": meta["height"],
                        "mode": meta["mode"], "layer_count": meta["layer_count"]},
            "summary_path": "summary.json",
            "artifacts": [{
                "artifact_id": "hero", "role": "hero", "kind": "image",
                "label": "Merged composite (rendered by Photoshop)", "media_type": "image/png",
                "path": "artifacts/hero.png", "width": meta["preview_width"],
                "height": meta["preview_height"], "bytes": os.path.getsize(png),
            }],
        }
        summary = {
            "headline": f"Preview of '{meta['name']}' ({meta['width']}x{meta['height']}, {meta['layer_count']} layers)",
            "facts": {"recipe": recipe, "resolution": f"{meta['preview_width']}x{meta['preview_height']}",
                      "history_states": meta["history_states"]},
            "warnings": [],
            "next_actions": ["Open artifacts/hero.png to inspect the composite"],
        }
        _write_json(os.path.join(tmp_dir, "manifest.json"), manifest)
        _write_json(os.path.join(tmp_dir, "summary.json"), summary)
        os.replace(tmp_dir, bundle_dir)
    except Exception:
        shutil.rmtree(tmp_dir, ignore_errors=True)
        raise
    return {
        "_bundle_dir": bundle_dir,
        "_manifest_path": os.path.join(bundle_dir, "manifest.json"),
        "summary_path": os.path.join(bundle_dir, "summary.json"),
        "image": os.path.join(bundle_dir, "artifacts", "hero.png"),
        "bundle_id": bundle_id,
        "width": meta["preview_width"],
        "height": meta["preview_height"],
        "document": meta["name"],
    }


def latest(recipe=None) -> dict:
    root = preview_root()
    best = None
    for rec in ([recipe] if recipe else list(RECIPES)):
        rdir = os.path.join(root, rec)
        if not os.path.isdir(rdir):
            continue
        for name in os.listdir(rdir):
            mpath = os.path.join(rdir, name, "manifest.json")
            if name.startswith(".") or not os.path.isfile(mpath):
                continue
            mtime = os.path.getmtime(mpath)
            if best is None or mtime > best[0]:
                best = (mtime, mpath)
    if best is None:
        raise FileNotFoundError("No preview bundles yet; run 'preview capture' first.")
    with open(best[1], encoding="utf-8") as f:
        manifest = json.load(f)
    bundle_dir = os.path.dirname(best[1])
    return {
        "_bundle_dir": bundle_dir,
        "_manifest_path": best[1],
        "summary_path": os.path.join(bundle_dir, "summary.json"),
        "image": os.path.join(bundle_dir, manifest["artifacts"][0]["path"]),
        "bundle_id": manifest["bundle_id"],
        "created_at": manifest["created_at"],
        "document": manifest["source"]["document_name"],
        "age_s": round(time.time() - best[0], 1),
    }
