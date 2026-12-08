"""Unit tests — pure Python, no Photoshop needed.

Photoshop calls are replaced by monkeypatching ``run_jsx`` so we can check the
arguments each core function sends and its Python-side validation.
"""

import json
import os

import pytest

from cli_anything.photoshop.core import colors, document, preview
from cli_anything.photoshop.utils import photoshop_backend as backend
from cli_anything.photoshop.utils.photoshop_backend import PhotoshopError


# ── colors ───────────────────────────────────────────────────────

class TestColors:
    @pytest.mark.parametrize("value,expected", [
        ("#ff8800", [255, 136, 0]), ("ff8800", [255, 136, 0]), ("#F80", [255, 136, 0]),
        ("12, 34, 56", [12, 34, 56]), ("red", [255, 0, 0]), ("WHITE", [255, 255, 255]),
        ("0,0,0", [0, 0, 0]),
    ])
    def test_parse_valid(self, value, expected):
        assert colors.parse_color(value) == expected

    @pytest.mark.parametrize("value", ["#ff88", "zzzzzz", "1,2", "256,0,0", "-1,0,0", "a,b,c", "", None])
    def test_parse_invalid(self, value):
        with pytest.raises(ValueError):
            colors.parse_color(value)

    def test_to_hex_roundtrip(self):
        assert colors.to_hex(colors.parse_color("#0a0b0c")) == "#0a0b0c"


# ── backend script building / response parsing ───────────────────

class TestBackend:
    def test_build_script_embeds_args_as_json(self):
        s = backend.build_script("return ARGS.x;", {"x": "中文\"quote", "n": 3})
        assert '"\\u4e2d\\u6587\\"quote"' in s  # ensure_ascii escaping
        assert "return ARGS.x;" in s
        assert "function __J" in s  # prelude present
        assert "DialogModes.NO" in s

    def test_build_script_default_args(self):
        assert "})({});" in backend.build_script("return 1;")

    def test_build_script_restores_prefs(self):
        s = backend.build_script("return 1;")
        assert "app.preferences.rulerUnits=__ru" in s
        assert s.index("app.displayDialogs=DialogModes.NO") < s.index("app.preferences.rulerUnits=Units.PIXELS")

    def test_parse_ok(self):
        assert backend.parse_response('{"ok":true,"result":{"a":[1,2]}}\n') == {"a": [1, 2]}

    def test_parse_ok_null(self):
        assert backend.parse_response('{"ok":true,"result":null}') is None

    def test_parse_error(self):
        with pytest.raises(PhotoshopError) as ei:
            backend.parse_response('{"ok":false,"error":"boom","line":7}')
        assert "boom" in str(ei.value) and ei.value.line == 7

    @pytest.mark.parametrize("raw", ["", "   ", "not json", "[1,2]", '{"x":1}'])
    def test_parse_garbage(self, raw):
        with pytest.raises(PhotoshopError):
            backend.parse_response(raw)

    def test_find_photoshop_env_override_missing(self, monkeypatch):
        monkeypatch.setenv("PHOTOSHOP_APP", "/nonexistent/Photoshop.app")
        with pytest.raises(PhotoshopError):
            backend.find_photoshop()

    def test_find_photoshop_env_override_ok(self, monkeypatch, tmp_path):
        monkeypatch.setenv("PHOTOSHOP_APP", str(tmp_path))
        assert backend.find_photoshop() == str(tmp_path)


# ── document (validation + argument shaping) ─────────────────────

@pytest.fixture
def fake_jsx(monkeypatch):
    calls = []

    def fake(body, args=None, timeout=None, **kw):
        calls.append({"body": body, "args": args})
        return {"name": "fake", "id": 1}

    monkeypatch.setattr(document, "run_jsx", fake)
    return calls


class TestDocument:
    @pytest.mark.parametrize("path,fmt", [
        ("a.png", "png"), ("a.JPG", "jpg"), ("a.jpeg", "jpg"), ("a.psd", "psd"),
        ("a.tiff", "tif"), ("a.tif", "tif"), ("a.pdf", "pdf"), ("a.bmp", "bmp"), ("a.gif", "gif"),
    ])
    def test_export_format(self, path, fmt):
        assert document.export_format(path) == fmt

    @pytest.mark.parametrize("path", ["a.webp", "a", "a.svg"])
    def test_export_format_bad(self, path):
        with pytest.raises(ValueError):
            document.export_format(path)

    def test_new_document_args(self, fake_jsx):
        document.new_document(100, 50, name="x", mode="gray", fill="transparent")
        a = fake_jsx[0]["args"]
        assert a == {"w": 100, "h": 50, "name": "x", "res": 72.0, "mode": "GRAYSCALE", "fill": "TRANSPARENT"}

    @pytest.mark.parametrize("w,h", [(0, 10), (10, -1)])
    def test_new_document_bad_size(self, fake_jsx, w, h):
        with pytest.raises(ValueError):
            document.new_document(w, h)
        assert fake_jsx == []

    def test_new_document_bad_mode(self, fake_jsx):
        with pytest.raises(ValueError):
            document.new_document(10, 10, mode="hsv")

    def test_open_missing_file(self, fake_jsx, tmp_path):
        with pytest.raises(FileNotFoundError):
            document.open_document(str(tmp_path / "nope.psd"))
        assert fake_jsx == []

    def test_open_passes_absolute_path(self, fake_jsx, tmp_path):
        f = tmp_path / "x.png"
        f.write_bytes(b"x")
        document.open_document(str(f))
        assert fake_jsx[0]["args"]["p"] == str(f)

    def test_export_refuses_overwrite(self, fake_jsx, tmp_path):
        f = tmp_path / "out.png"
        f.write_bytes(b"x")
        with pytest.raises(FileExistsError):
            document.export(str(f))
        assert fake_jsx == []

    def test_export_bad_quality(self, fake_jsx, tmp_path):
        with pytest.raises(ValueError):
            document.export(str(tmp_path / "o.jpg"), quality=13)

    def test_export_detects_missing_output(self, fake_jsx, tmp_path):
        with pytest.raises(RuntimeError):
            document.export(str(tmp_path / "sub" / "o.png"))
        assert fake_jsx[0]["args"]["copy"] is True
        assert os.path.isdir(tmp_path / "sub")  # parent dir created

    def test_resize_needs_something(self, fake_jsx):
        with pytest.raises(ValueError):
            document.resize()

    def test_resize_args(self, fake_jsx):
        document.resize(width=300, resample="nearest")
        a = fake_jsx[0]["args"]
        assert a["w"] == 300 and a["h"] is None and a["rs"] == "NEARESTNEIGHBOR"

    def test_canvas_anchor(self, fake_jsx):
        document.canvas_size(10, 10, anchor="bottom-right")
        assert fake_jsx[0]["args"]["a"] == "BOTTOMRIGHT"
        with pytest.raises(ValueError):
            document.canvas_size(10, 10, anchor="middle")

    @pytest.mark.parametrize("box", [(10, 0, 10, 5), (0, 5, 4, 5), (5, 0, 1, 9)])
    def test_crop_bad_box(self, fake_jsx, box):
        with pytest.raises(ValueError):
            document.crop(*box)

    def test_close_args(self, fake_jsx):
        document.close(doc="7", save_changes=True)
        assert fake_jsx[0]["args"] == {"doc": "7", "save": True}


# ── preview (bundle discovery, no rendering) ─────────────────────

def _fake_bundle(root, recipe, bundle_id, doc_name):
    d = root / recipe / bundle_id
    (d / "artifacts").mkdir(parents=True)
    (d / "artifacts" / "hero.png").write_bytes(b"\x89PNG")
    (d / "manifest.json").write_text(json.dumps({
        "bundle_id": bundle_id, "created_at": "2026-01-01T00:00:00Z",
        "source": {"document_name": doc_name},
        "artifacts": [{"path": "artifacts/hero.png"}],
    }))
    return d


class TestPreview:
    def test_recipes(self):
        names = [r["name"] for r in preview.list_recipes()]
        assert "quick" in names and "full" in names

    def test_capture_unknown_recipe(self):
        with pytest.raises(ValueError):
            preview.capture("huge")

    def test_latest_empty(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CLI_ANYTHING_PHOTOSHOP_PREVIEW_ROOT", str(tmp_path))
        with pytest.raises(FileNotFoundError):
            preview.latest()

    def test_latest_picks_newest_and_skips_tmp(self, monkeypatch, tmp_path):
        monkeypatch.setenv("CLI_ANYTHING_PHOTOSHOP_PREVIEW_ROOT", str(tmp_path))
        old = _fake_bundle(tmp_path, "quick", "a_old", "old")
        new = _fake_bundle(tmp_path, "full", "b_new", "new")
        _fake_bundle(tmp_path, "quick", ".tmp_x", "tmp")
        os.utime(old / "manifest.json", (1, 1))
        res = preview.latest()
        assert res["bundle_id"] == "b_new" and res["document"] == "new"
        assert res["image"].endswith("artifacts/hero.png")
        assert preview.latest("quick")["bundle_id"] == "a_old"
        assert new.exists()


# ── CLI helpers ──────────────────────────────────────────────────

class TestCliHelpers:
    def test_parse_params(self):
        from cli_anything.photoshop.photoshop_cli import _parse_params
        assert _parse_params(["radius=4", " amount = 1.5 ", "x=a=b"]) == {
            "radius": "4", "amount": "1.5", "x": "a=b"}
        with pytest.raises(ValueError):
            _parse_params(["oops"])

    def test_help_lists_groups(self):
        from click.testing import CliRunner
        from cli_anything.photoshop.photoshop_cli import cli
        res = CliRunner().invoke(cli, ["--help"])
        assert res.exit_code == 0
        for g in ["doc", "layer", "filter", "history", "action", "script", "preview", "select"]:
            assert g in res.output

    def test_json_error_shape(self):
        from click.testing import CliRunner
        from cli_anything.photoshop.photoshop_cli import cli
        res = CliRunner().invoke(cli, ["--json", "doc", "export", "/tmp/x.unknownext"])
        assert res.exit_code == 1
        assert json.loads(res.output)["type"] == "ValueError"


# ── filters / history / actions / layers validation (no Photoshop) ──

class TestFilterValidation:
    def test_registry_and_listing(self):
        from cli_anything.photoshop.core import filters
        listed = {f["name"] for f in filters.list_filters()}
        assert listed == set(filters.FILTERS)
        for name in ["gaussian-blur", "hue-saturation", "levels", "invert", "unsharp-mask"]:
            assert name in listed
        json.dumps(filters.list_filters())  # JSON-serialisable

    def test_defaults_filled_and_typed(self):
        from cli_anything.photoshop.core import filters
        p = filters.validate_params("gaussian-blur", {"radius": "4.5"})
        assert p == {"radius": 4.5}
        p = filters.validate_params("add-noise", {})
        assert p["distribution"] == "uniform" and p["monochromatic"] is False

    def test_name_normalisation(self):
        from cli_anything.photoshop.core import filters
        assert filters.validate_params("Gaussian_Blur", {"radius": 2})["radius"] == 2.0
        assert filters.validate_params("levels", {"input-black": "10"})["input_black"] == 10

    @pytest.mark.parametrize("name,raw", [
        ("no-such-filter", {}),
        ("gaussian-blur", {"radius": "abc"}),
        ("gaussian-blur", {"radius": "0"}),
        ("gaussian-blur", {"radius": "nan"}),
        ("gaussian-blur", {"sigma": "2"}),
        ("median", {"radius": "1.5"}),
        ("hue-saturation", {"hue": "181"}),
        ("add-noise", {"distribution": "poisson"}),
        ("add-noise", {"monochromatic": "maybe"}),
        ("levels", {"input_black": "100", "input_white": "101"}),
        ("brightness-contrast", {"contrast": "-80"}),
    ])
    def test_rejects_bad_params(self, name, raw):
        from cli_anything.photoshop.core import filters
        with pytest.raises(ValueError):
            filters.validate_params(name, raw)


class TestHistoryActionsValidation:
    @pytest.mark.parametrize("call", [
        lambda h: h.undo(0), lambda h: h.undo(-2), lambda h: h.redo("x"), lambda h: h.goto(-1),
        lambda h: h.goto(1.5),
    ])
    def test_history_bad_args(self, call, monkeypatch):
        from cli_anything.photoshop.core import history
        monkeypatch.setattr(history, "run_jsx", lambda *a, **k: pytest.fail("Photoshop called"))
        with pytest.raises(ValueError):
            call(history)

    def test_run_script_missing_file(self, tmp_path):
        from cli_anything.photoshop.core import actions
        with pytest.raises(FileNotFoundError):
            actions.run_script_file(str(tmp_path / "nope.jsx"))


class TestLayerValidation:
    @pytest.mark.parametrize("kwargs", [
        {"opacity": 101}, {"fill_opacity": -1}, {"blend_mode": "sparkle"}, {},
    ])
    def test_set_props_rejects(self, kwargs, monkeypatch):
        from cli_anything.photoshop.core import layers
        monkeypatch.setattr(layers, "run_jsx", lambda *a, **k: pytest.fail("Photoshop called"))
        with pytest.raises(ValueError):
            layers.set_props(**kwargs)

    def test_blend_modes_cover_common(self):
        from cli_anything.photoshop.core import layers
        for m in ["normal", "multiply", "screen", "overlay", "soft-light", "color"]:
            assert m in layers.BLEND_MODES

    def test_arrange_rejects(self, monkeypatch):
        from cli_anything.photoshop.core import layers
        monkeypatch.setattr(layers, "run_jsx", lambda *a, **k: pytest.fail("Photoshop called"))
        with pytest.raises(ValueError):
            layers.arrange("up")

    def test_place_missing_file(self, tmp_path):
        from cli_anything.photoshop.core import layers
        with pytest.raises(FileNotFoundError):
            layers.place_image(str(tmp_path / "nope.png"))

    def test_selection_mode_rejects(self, monkeypatch):
        from cli_anything.photoshop.core import selection
        monkeypatch.setattr(selection, "run_jsx", lambda *a, **k: pytest.fail("Photoshop called"))
        with pytest.raises(ValueError):
            selection.select_rect(0, 0, 10, 10, mode="xor")


# ── regressions from review ──────────────────────────────────────

class TestReviewRegressions:
    def test_nan_and_inf_rejected_before_photoshop(self):
        for bad in (float("nan"), float("inf")):
            with pytest.raises(ValueError, match="finite"):
                backend.build_script("return 1;", {"x": bad})

    def test_save_as_requires_canonical_extension(self, fake_jsx, tmp_path):
        with pytest.raises(ValueError, match=r"\.jpg"):
            document.save_as(str(tmp_path / "a.jpeg"))
        assert fake_jsx == []

    def test_large_script_goes_through_temp_file(self, monkeypatch):
        sent = []

        class P:
            returncode, stdout, stderr = 0, '{"ok":true,"result":1}', ""

        def fake_run(cmd, **kw):
            sent.append(cmd[-1])
            return P()

        monkeypatch.setattr(backend.subprocess, "run", fake_run)
        monkeypatch.setattr(backend, "find_photoshop", lambda: "/Applications/X.app")
        assert backend.run_jsx("return 1;", {"t": "中" * 100000}) == 1
        assert sent[0].startswith("$.evalFile(") and len(sent[0]) < 500

    def test_eval_script_activates_doc_first(self, monkeypatch):
        from cli_anything.photoshop.core import actions
        sent = []
        monkeypatch.setattr(actions, "run_raw", lambda s, timeout=None: sent.append(s) or "x\n")
        actions.eval_script("app.activeDocument.name", doc="42")
        assert '__doc("42");' in sent[0] and sent[0].rstrip().endswith("app.activeDocument.name")
        actions.eval_script("1")
        assert sent[1] == "1"

    def _invoke(self, args, monkeypatch, record):
        from click.testing import CliRunner
        from cli_anything.photoshop import photoshop_cli as m
        from cli_anything.photoshop.core import layers
        monkeypatch.setattr(layers, "translate",
                            lambda dx, dy, layer=None, doc=None: record.append((dx, dy, layer, doc)) or {"ok": 1})
        return CliRunner().invoke(m.cli, args, obj={})

    def test_negative_positional_numbers(self, monkeypatch):
        rec = []
        res = self._invoke(["--json", "layer", "move", "-5", "-3.5", "-l", "paint"], monkeypatch, rec)
        assert res.exit_code == 0, res.output
        assert rec == [(-5.0, -3.5, "paint", None)]

    def test_empty_doc_rejected(self, monkeypatch):
        rec = []
        res = self._invoke(["--doc", "", "layer", "move", "1", "1"], monkeypatch, rec)
        assert res.exit_code != 0 and rec == []

    def test_repl_keeps_doc_and_json(self, monkeypatch):
        from click.testing import CliRunner
        from cli_anything.photoshop import photoshop_cli as m
        from cli_anything.photoshop.core import layers
        rec = []
        monkeypatch.setattr(layers, "translate",
                            lambda dx, dy, layer=None, doc=None: rec.append(doc) or {"moved": True})
        monkeypatch.setattr(m.backend, "run_jsx", lambda *a, **k: "" if "activeDocument.name" in a[0] else {"v": "x", "d": 0})

        class FakeSkin:
            def __init__(self, *a, **k): self.lines = ["layer move 1 2", "quit"]
            def print_banner(self): pass
            def info(self, *a): pass
            def warning(self, *a): pass
            def error(self, msg): rec.append(("error", msg))
            def create_prompt_session(self): return None
            def get_input(self, *a, **k): return self.lines.pop(0)
            def print_goodbye(self): pass
            def help(self, *a): pass

        import cli_anything.photoshop.utils.repl_skin as rs
        monkeypatch.setattr(rs, "ReplSkin", FakeSkin)
        res = CliRunner().invoke(m.cli, ["--json", "--doc", "77", "repl"], obj={})
        assert res.exit_code == 0, res.output
        assert rec == ["77"]
        assert '"moved": true' in res.output  # JSON output survived into the REPL
