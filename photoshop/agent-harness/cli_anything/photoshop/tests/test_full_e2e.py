"""End-to-end tests against the real, running Adobe Photoshop.

No graceful degradation: if Photoshop is not installed/reachable these fail.
Every test creates its own uniquely named documents, always addresses them by
id, and closes them without saving, so other open documents are untouched.
"""

import json
import os
import shutil
import subprocess
import sys
import uuid

import numpy as np
import pytest
from PIL import Image

from cli_anything.photoshop.core import document, filters, history, layers, preview, selection
from cli_anything.photoshop.core import actions


def _resolve_cli(name):
    """Resolve installed CLI command; falls back to python -m for dev.

    Set env CLI_ANYTHING_FORCE_INSTALLED=1 to require the installed command.
    """
    force = os.environ.get("CLI_ANYTHING_FORCE_INSTALLED", "").strip() == "1"
    path = shutil.which(name)
    if path:
        print(f"[_resolve_cli] Using installed command: {path}")
        return [path]
    if force:
        raise RuntimeError(f"{name} not found in PATH. Install with: pip install -e .")
    module = "cli_anything.photoshop"
    print(f"[_resolve_cli] Falling back to: {sys.executable} -m {module}")
    return [sys.executable, "-m", module]


@pytest.fixture
def tmp_dir(tmp_path):
    return str(tmp_path)


@pytest.fixture
def new_doc():
    """Factory: create a test document; all are closed (unsaved) at teardown."""
    created = []

    def make(w=400, h=300, fill="white", **kw):
        info = document.new_document(w, h, name=f"e2e-{uuid.uuid4().hex[:8]}", fill=fill, **kw)
        created.append(str(info["id"]))
        return str(info["id"])

    yield make
    for doc_id in created:
        try:
            document.close(doc=doc_id)
        except Exception:
            pass


def _png(path):
    with open(path, "rb") as f:
        assert f.read(8) == b"\x89PNG\r\n\x1a\n"
    return np.asarray(Image.open(path).convert("RGB")).astype(int)


def _export_png(doc_id, tmp_dir, name="out.png"):
    res = document.export(os.path.join(tmp_dir, name), doc=doc_id, overwrite=True)
    print(f"\n  PNG: {res['output']} ({res['file_size']:,} bytes)")
    return _png(res["output"])


# ── documents & export ───────────────────────────────────────────

MAGIC = {
    "png": b"\x89PNG", "jpg": b"\xff\xd8\xff", "psd": b"8BPS", "pdf": b"%PDF-",
    "gif": b"GIF8", "bmp": b"BM",
}


class TestDocumentE2E:
    def test_new_info_and_list(self, new_doc):
        d = new_doc(321, 123)
        info = document.info(d)
        assert (info["width"], info["height"], info["mode"]) == (321, 123, "RGB")
        assert d in [str(x["id"]) for x in document.list_documents()]

    @pytest.mark.parametrize("ext", ["png", "jpg", "psd", "pdf", "gif", "bmp", "tif"])
    def test_export_every_format(self, new_doc, tmp_dir, ext):
        d = new_doc(120, 80)
        layers.draw_rect(10, 10, 50, 30, [255, 0, 0], doc=d)
        res = document.export(os.path.join(tmp_dir, f"o.{ext}"), doc=d)
        assert res["file_size"] > 0
        with open(res["output"], "rb") as f:
            head = f.read(8)
        if ext == "tif":
            assert head[:4] in (b"MM\x00*", b"II*\x00")
        else:
            assert head.startswith(MAGIC[ext])
        print(f"\n  {ext.upper()}: {res['output']} ({res['file_size']:,} bytes)")
        assert document.info(d)["path"] is None  # export is a copy

    def test_resize_canvas_crop_rotate(self, new_doc, tmp_dir):
        d = new_doc(400, 200)
        assert document.resize(width=200, doc=d)["height"] == 100
        assert (document.canvas_size(300, 150, doc=d, anchor="top-left")["width"]) == 300
        c = document.crop(0, 0, 100, 50, doc=d)
        assert (c["width"], c["height"]) == (100, 50)
        r = document.rotate(90, doc=d)
        assert (r["width"], r["height"]) == (50, 100)
        assert _export_png(d, tmp_dir).shape == (100, 50, 3)

    def test_save_as_then_save_and_reopen(self, new_doc, tmp_dir):
        d = new_doc(64, 64)
        psd = os.path.join(tmp_dir, "keep.psd")
        res = document.save_as(psd, doc=d)
        assert res["file_size"] > 0
        layers.draw_rect(0, 0, 32, 32, [0, 0, 255], doc=d)
        document.save(doc=d)
        document.close(doc=d)
        reopened = document.open_document(psd)
        try:
            assert reopened["width"] == 64
        finally:
            document.close(doc=str(reopened["id"]))

    def test_mode_flatten_duplicate(self, new_doc):
        d = new_doc(50, 50)
        layers.new_layer(name="extra", doc=d)
        assert document.flatten(doc=d)["layer_count"] == 1
        assert document.change_mode("gray", doc=d)["mode"] == "GRAYSCALE"
        dup = document.duplicate("dup-e2e", doc=d)
        document.close(doc=str(dup["id"]))


# ── layers & selection ───────────────────────────────────────────

class TestLayersE2E:
    def test_rect_paints_exact_pixels(self, new_doc, tmp_dir):
        d = new_doc(200, 100)
        layers.draw_rect(20, 10, 60, 40, [255, 0, 0], doc=d)
        px = _export_png(d, tmp_dir)
        assert tuple(px[30, 50]) == (255, 0, 0)  # inside
        assert tuple(px[80, 150]) == (255, 255, 255)  # outside
        assert selection.info(doc=d)["has_selection"] is False

    def test_text_layer(self, new_doc, tmp_dir):
        d = new_doc(400, 200)
        info = layers.add_text("Hello 你好", 20, 120, size=80, color=[0, 0, 0], name="title", doc=d)
        assert info["kind"] == "TEXT" and info["name"] == "title"
        px = _export_png(d, tmp_dir)
        assert (px.sum(axis=2) < 200).sum() > 200  # real dark glyph pixels rendered

    def test_list_set_move_duplicate_delete(self, new_doc):
        d = new_doc(200, 200)
        a = layers.new_layer(name="A", doc=d)
        layers.draw_rect(0, 0, 50, 50, [0, 255, 0], layer=str(a["id"]), doc=d)
        s = layers.set_props(str(a["id"]), doc=d, opacity=40, blend_mode="multiply", name="A2")
        assert (s["opacity"], s["blend_mode"], s["name"]) == (40, "MULTIPLY", "A2")
        m = layers.translate(30, 20, layer="A2", doc=d)
        assert m["bounds"][:2] == [30, 20]
        dup = layers.duplicate_layer("A2", doc=d, name="A3")
        names = [x["name"] for x in layers.list_layers(doc=d)]
        assert "A2" in names and "A3" in names
        layers.delete_layer(str(dup["id"]), doc=d)
        assert "A3" not in [x["name"] for x in layers.list_layers(doc=d)]
        assert layers.set_props("A2", doc=d, visible=False)["visible"] is False

    def test_bad_blend_mode_and_missing_layer(self, new_doc):
        d = new_doc(50, 50)
        with pytest.raises(ValueError):
            layers.set_props(doc=d, blend_mode="sparkle")
        with pytest.raises(Exception, match="not found"):
            layers.layer_info("no-such-layer", doc=d)

    def test_place_image(self, new_doc, tmp_dir):
        src = os.path.join(tmp_dir, "src.png")
        Image.new("RGB", (40, 30), (0, 0, 255)).save(src)
        d = new_doc(200, 100)
        info = layers.place_image(src, x=100, y=50, name="logo", doc=d)
        assert info["name"] == "logo"
        assert info["bounds"][:2] == [100, 50]
        px = _export_png(d, tmp_dir)
        assert tuple(px[60, 115]) == (0, 0, 255)

    def test_selection_fill(self, new_doc, tmp_dir):
        d = new_doc(100, 100)
        selection.select_rect(50, 0, 50, 100, doc=d)
        assert selection.info(doc=d)["bounds"] == [50, 0, 100, 100]
        layers.fill([0, 0, 0], doc=d)
        selection.select_none(doc=d)
        px = _export_png(d, tmp_dir)
        assert tuple(px[50, 75]) == (0, 0, 0) and tuple(px[50, 25]) == (255, 255, 255)


# ── filters & history ────────────────────────────────────────────

class TestFiltersE2E:
    @pytest.mark.parametrize("name", sorted(filters.FILTERS))
    def test_every_filter_runs_with_defaults(self, new_doc, name):
        d = new_doc(80, 80)
        layers.draw_rect(20, 20, 40, 40, [200, 50, 50], doc=d)
        res = filters.apply_filter(name, {}, doc=d)
        assert res is not None

    def test_blur_softens_edges(self, new_doc, tmp_dir):
        d = new_doc(100, 100)
        layers.draw_rect(0, 0, 50, 100, [0, 0, 0], doc=d)
        before = _export_png(d, tmp_dir, "before.png")
        filters.apply_filter("gaussian-blur", {"radius": "6"}, doc=d)
        after = _export_png(d, tmp_dir, "after.png")
        uniq_before = len(np.unique(before[50, 40:60, 0]))
        uniq_after = len(np.unique(after[50, 40:60, 0]))
        assert uniq_before <= 2 and uniq_after > 5

    def test_invert_and_hue_saturation(self, new_doc, tmp_dir):
        d = new_doc(40, 40)
        layers.draw_rect(0, 0, 40, 40, [255, 0, 0], doc=d)
        filters.apply_filter("invert", {}, doc=d)
        assert tuple(_export_png(d, tmp_dir, "inv.png")[20, 20]) == (0, 255, 255)
        filters.apply_filter("hue-saturation", {"saturation": "-100"}, doc=d)
        r, g, b = _export_png(d, tmp_dir, "hs.png")[20, 20]
        assert abs(r - g) < 3 and abs(g - b) < 3  # fully desaturated

    def test_undo_redo(self, new_doc, tmp_dir):
        d = new_doc(40, 40)
        layers.new_layer(name="paint", doc=d)
        base = history.list_history(doc=d)["current"]
        layers.fill([0, 0, 0], layer="paint", doc=d)
        top = history.list_history(doc=d)["current"]
        assert top > base
        assert tuple(_export_png(d, tmp_dir, "a.png")[5, 5]) == (0, 0, 0)
        history.goto(base, doc=d)
        assert tuple(_export_png(d, tmp_dir, "b.png")[5, 5]) == (255, 255, 255)
        history.goto(top, doc=d)
        assert tuple(_export_png(d, tmp_dir, "c.png")[5, 5]) == (0, 0, 0)
        history.undo(1, doc=d)
        assert history.list_history(doc=d)["current"] == top - 1
        history.redo(1, doc=d)
        assert history.list_history(doc=d)["current"] == top

    def test_eval_and_actions_list(self):
        assert actions.eval_script("1+2")["result"] == "3"
        sets = actions.list_actions()
        assert isinstance(sets, list)


# ── preview ──────────────────────────────────────────────────────

class TestPreviewE2E:
    def test_capture_bundle(self, new_doc, tmp_dir, monkeypatch):
        monkeypatch.setenv("CLI_ANYTHING_PHOTOSHOP_PREVIEW_ROOT", tmp_dir)
        d = new_doc(1600, 400)
        layers.draw_rect(0, 0, 800, 400, [0, 128, 0], doc=d)
        res = preview.capture("quick", doc=d)
        with open(res["_manifest_path"]) as f:
            m = json.load(f)
        assert m["protocol_version"] == "preview-bundle/v1" and m["status"] == "ok"
        px = _png(res["image"])
        assert px.shape == (200, 800, 3)
        assert tuple(px[100, 100]) == (0, 128, 0) and tuple(px[100, 700]) == (255, 255, 255)
        assert preview.latest()["bundle_id"] == res["bundle_id"]
        print(f"\n  Preview: {res['image']}")


# ── installed CLI via subprocess ─────────────────────────────────

class TestCLISubprocess:
    CLI_BASE = _resolve_cli("cli-anything-photoshop")

    def _run(self, args, check=True):
        return subprocess.run(self.CLI_BASE + args, capture_output=True, text=True, check=check)

    def _json(self, args):
        return json.loads(self._run(["--json"] + args).stdout)

    def test_help(self):
        assert self._run(["--help"]).returncode == 0

    def test_status(self):
        assert self._json(["app", "status"])["connected"] is True

    def test_error_is_json_and_nonzero(self, new_doc):
        new_doc(10, 10)  # ensure a document exists so the lookup itself fails
        r = self._run(["--json", "--doc", "no-such-doc-xyz", "doc", "info"], check=False)
        assert r.returncode == 1 and "not found" in json.loads(r.stdout)["error"]

    def test_full_poster_workflow(self, tmp_dir):
        """Simulates making a social-media poster end to end through the CLI."""
        name = f"e2e-cli-{uuid.uuid4().hex[:8]}"
        d = str(self._json(["doc", "new", "-w", "800", "-h", "600", "-n", name])["id"])
        try:
            D = ["--doc", d]
            self._json(D + ["layer", "new", "-n", "bg"])
            self._json(D + ["layer", "fill", "#1e3a8a", "-l", "bg"])
            self._json(D + ["layer", "new", "-n", "band"])
            self._json(D + ["layer", "rect", "0", "400", "800", "200", "--color", "255,200,0", "-l", "band"])
            self._json(D + ["filter", "apply", "gaussian-blur", "-p", "radius=2", "-l", "band"])
            self._json(D + ["layer", "text", "SUMMER SALE", "--x", "60", "--y", "250",
                            "--size", "96", "--color", "white", "-n", "headline"])
            self._json(D + ["layer", "set", "-l", "band", "--opacity", "90"])
            names = [x["name"] for x in self._json(D + ["layer", "list"])]
            assert names[:3] == ["headline", "band", "bg"]
            out = os.path.join(tmp_dir, "poster.jpg")
            res = self._json(D + ["doc", "export", out, "-q", "11"])
            with open(out, "rb") as f:
                assert f.read(3) == b"\xff\xd8\xff"
            px = np.asarray(Image.open(out).convert("RGB")).astype(int)
            assert px.shape == (600, 800, 3)
            r, g, b = px[100, 700]
            assert b > 100 and r < 60  # navy background
            r, g, b = px[550, 400]
            assert r > 200 and g > 150 and b < 80  # yellow band
            print(f"\n  Poster: {out} ({res['file_size']:,} bytes)")
        finally:
            self._run(["--doc", d, "doc", "close"], check=False)


# ── regressions found in review (each reproduced before fixing) ──

class TestReviewRegressionsE2E:
    def test_hidden_layer_stays_hidden(self, new_doc):
        d = new_doc(60, 60)
        hid = str(layers.new_layer(name="hid", doc=d)["id"])
        layers.set_props(hid, doc=d, visible=False)
        layers.new_layer(name="top", doc=d)  # a different active layer
        assert layers.fill([0, 0, 255], layer=hid, doc=d)["visible"] is False
        assert layers.draw_rect(0, 0, 10, 10, [0, 255, 0], layer=hid, doc=d)["visible"] is False
        assert layers.translate(1, 1, layer=hid, doc=d)["visible"] is False
        assert layers.set_props(hid, doc=d, opacity=40)["visible"] is False
        filters.apply_filter("invert", {}, layer=hid, doc=d)
        assert layers.duplicate_layer(hid, doc=d)["visible"] is False
        assert layers.layer_info(hid, doc=d)["visible"] is False

    def test_failed_filter_on_hidden_text_keeps_it_hidden(self, new_doc):
        d = new_doc(100, 60)
        t = str(layers.add_text("T", 5, 40, size=30, doc=d)["id"])
        layers.set_props(t, doc=d, visible=False)
        with pytest.raises(Exception, match="rasterize"):
            filters.apply_filter("invert", {}, layer=t, doc=d)
        assert layers.layer_info(t, doc=d)["visible"] is False

    def test_rect_outside_canvas_is_an_error(self, new_doc, tmp_dir):
        d = new_doc(100, 100)
        p = str(layers.new_layer(name="p", doc=d)["id"])
        with pytest.raises(Exception, match="outside"):
            layers.draw_rect(500, 500, 10, 10, [255, 0, 0], layer=p, doc=d)
        with pytest.raises(Exception, match="outside"):
            selection.select_rect(500, 500, 10, 10, doc=d)
        assert tuple(_export_png(d, tmp_dir)[50, 50]) == (255, 255, 255)

    def test_one_cli_command_is_one_undo_step(self, new_doc, tmp_dir):
        d = new_doc(40, 40)
        p = str(layers.new_layer(name="p", doc=d)["id"])
        for op in (lambda: layers.fill([0, 0, 0], layer=p, doc=d),
                   lambda: layers.draw_rect(0, 0, 40, 40, [0, 0, 0], layer=p, doc=d),
                   lambda: filters.apply_filter("invert", {}, layer="背景", doc=d),
                   lambda: layers.set_props(p, doc=d, opacity=50, blend_mode="multiply")):
            before = history.list_history(doc=d)["current"]
            op()
            assert history.list_history(doc=d)["current"] == before + 1
            history.undo(1, doc=d)
            assert selection.info(doc=d)["has_selection"] is False
        assert tuple(_export_png(d, tmp_dir)[5, 5]) == (255, 255, 255)

    @pytest.mark.parametrize("name,magic", [("x.jpeg", b"\xff\xd8\xff"), ("x.tiff", b"MM\x00*")])
    def test_long_extensions_export_to_requested_path(self, new_doc, tmp_dir, name, magic):
        d = new_doc(20, 20)
        sib = os.path.join(tmp_dir, "x.jpg")
        with open(sib, "wb") as f:
            f.write(b"keep")
        res = document.export(os.path.join(tmp_dir, name), doc=d)
        with open(res["output"], "rb") as f:
            assert f.read(4)[:len(magic)] == magic[:4]
        with open(sib, "rb") as f:
            assert f.read() == b"keep"  # sibling untouched
        assert sorted(os.listdir(tmp_dir)) == sorted(["x.jpg", name])  # no temp files left

    def test_readonly_queries_keep_frontmost_document(self, new_doc):
        a = new_doc(30, 30)
        b = new_doc(30, 30)  # b is frontmost now
        document.info(a)
        layers.list_layers(doc=a)
        history.list_history(doc=a)
        layers.fill([1, 2, 3], doc=a)
        front = [x for x in document.list_documents() if x["active"]]
        assert [str(x["id"]) for x in front] == [b]

    def test_doc_id_beats_numeric_name(self, new_doc):
        target = new_doc(30, 30)
        decoy = document.new_document(30, 30, name=target)  # a document NAMED like the other's id
        try:
            assert str(document.info(target)["id"]) == target
        finally:
            document.close(doc=str(decoy["id"]))

    def test_merge_down_rejects_groups(self, new_doc):
        d = new_doc(30, 30)
        g = layers.new_layer(name="G", group=True, doc=d)
        with pytest.raises(Exception, match="group"):
            layers.merge_down(str(g["id"]), doc=d)

    def test_resize_never_zero(self, new_doc):
        d = new_doc(100, 1)
        r = document.resize(width=1, doc=d)
        assert (r["width"], r["height"]) == (1, 1)

    def test_save_as_png_reports_unbound(self, new_doc, tmp_dir):
        d = new_doc(20, 20)
        layers.new_layer(name="extra", doc=d)
        res = document.save_as(os.path.join(tmp_dir, "s.png"), doc=d)
        assert res["file_size"] > 0
        if not res["bound_to_file"]:
            assert "warning" in res

    def test_place_exif_rotated_jpeg_native_size(self, new_doc, tmp_dir):
        src = os.path.join(tmp_dir, "rot.jpg")
        im = Image.new("RGB", (60, 30), (0, 0, 255))
        exif = Image.Exif()
        exif[0x0112] = 6  # rotate 90° on display -> 30x60
        im.save(src, exif=exif)
        d = new_doc(200, 200)
        info = layers.place_image(src, x=10, y=20, doc=d)
        b = info["bounds"]
        assert (b[2] - b[0], b[3] - b[1]) == (30, 60) and b[:2] == [10, 20]

    def test_place_high_dpi_png_native_size(self, new_doc, tmp_dir):
        src = os.path.join(tmp_dir, "dpi.png")
        Image.new("RGB", (60, 30), (255, 0, 0)).save(src, dpi=(300, 300))
        d = new_doc(200, 200)
        b = layers.place_image(src, x=0, y=0, doc=d)["bounds"]
        assert (b[2] - b[0], b[3] - b[1]) == (60, 30)

    def test_script_eval_respects_doc(self, new_doc):
        a = new_doc(30, 30)
        new_doc(30, 30)
        name = document.info(a)["name"]
        assert actions.eval_script("app.activeDocument.name", doc=a)["result"] == name


class TestCLIRegressions:
    CLI_BASE = _resolve_cli("cli-anything-photoshop")

    def _run(self, args):
        return subprocess.run(self.CLI_BASE + args, capture_output=True, text=True)

    def test_negative_move(self, new_doc):
        d = new_doc(50, 50)
        lid = str(layers.new_layer(name="p", doc=d)["id"])
        layers.draw_rect(20, 20, 10, 10, [0, 0, 0], layer=lid, doc=d)
        r = self._run(["--json", "--doc", d, "layer", "move", "-5", "-5", "-l", lid])
        assert r.returncode == 0, r.stdout + r.stderr
        assert json.loads(r.stdout)["bounds"][:2] == [15, 15]

    def test_usage_error_is_json(self):
        r = self._run(["--json", "doc", "new", "-w", "abc", "-h", "1"])
        assert r.returncode == 2 and "error" in json.loads(r.stdout)

    def test_oserror_is_json(self, new_doc):
        d = new_doc(10, 10)
        r = self._run(["--json", "--doc", d, "doc", "export", "/dev/null/sub/x.png"])
        assert r.returncode == 1 and "error" in json.loads(r.stdout)

    def test_nan_rejected(self, new_doc):
        d = new_doc(10, 10)
        r = self._run(["--json", "--doc", d, "layer", "move", "nan", "inf"])
        assert r.returncode == 1 and "finite" in json.loads(r.stdout)["error"]
