# TEST.md — cli-anything-photoshop

## Part 1: Test plan

### Inventory

| File | Tests | Needs Photoshop |
|---|---|---|
| `test_core.py` | 99 unit tests | No (Photoshop calls are monkeypatched) |
| `test_full_e2e.py` | 60 E2E + CLI subprocess tests | **Yes** (real Photoshop 2025, no skipping) |

### Unit tests (`test_core.py`)

- **colors** — hex/short-hex/`R,G,B`/named parsing; rejects bad lengths, out-of-range, non-integers, empty.
- **backend** — `build_script` embeds args as ASCII-escaped JSON, includes the prelude, disables dialogs
  *before* touching preferences and restores them; `parse_response` success/error/garbage; `PHOTOSHOP_APP`
  override; NaN/inf rejected; scripts over the argv limit go through a temp file (`$.evalFile`).
- **document** — extension→format mapping; argument shaping for new/resize/canvas/close; validation of
  sizes, modes, anchors, crop boxes, JPEG quality; missing files; refuses overwrite; detects a missing
  output; save-as requires Photoshop's canonical extension.
- **preview** — recipes; unknown recipe; `latest` picks the newest manifest and skips temp dirs.
- **filters** — registry listing is JSON-serialisable; defaults/typing; name normalisation; 11 kinds of bad
  params (type, range, NaN, unknown key, bad choice/bool, cross-parameter rules).
- **history/actions/layers/selection** — argument validation never reaches Photoshop.
- **CLI** — `key=value` parsing; help lists every group; `--json` errors are JSON with exit 1; negative
  positional numbers; `--doc ""` rejected; the REPL keeps the `--doc`/`--json` it was started with;
  `script eval --doc` activates the document first.

### E2E tests (`test_full_e2e.py`) — real Photoshop

Every test creates uniquely named documents, addresses them by id, and closes them unsaved.

- **Documents** — new/info/list; export to all 7 formats with magic-byte checks; resize/canvas/crop/rotate with
  pixel-size checks on the exported PNG; save-as → edit → save → close → reopen; flatten, grayscale, duplicate.
- **Layers** — rectangle paints exact pixels (inside red, outside white, no stray selection); text layer renders
  dark glyph pixels; set opacity/blend/name/visibility; move; duplicate/delete; bad blend mode and missing layer;
  place a PNG at an exact position and check its pixels; selection + fill.
- **Filters** — every registered filter runs with defaults; Gaussian blur softens a hard edge (unique values across
  the edge); invert gives exact complements; hue/saturation −100 makes R=G=B.
- **History** — goto/undo/redo move the history pointer and restore pixels exactly.
- **Preview** — `preview-bundle/v1` manifest, Photoshop-rendered composite at the right size and colours, `latest`.
- **CLI subprocess** (`_resolve_cli("cli-anything-photoshop")`, run with `CLI_ANYTHING_FORCE_INSTALLED=1`) —
  help, status, JSON errors, and a full poster workflow (new → layers → fill → rectangle → blur → text → opacity →
  JPEG export) verified by pixel colours.
- **Review regressions** (each reproduced on live Photoshop before the fix) — hidden layers stay hidden through
  fill/rect/move/props/filter/duplicate, also when the operation fails; rectangle/selection outside the canvas is an
  error instead of filling the whole layer; each CLI mutation is exactly one history step and undo leaves no
  selection; `.jpeg`/`.tiff` export to the requested path without touching `x.jpg`; read-only queries and edits
  keep the user's frontmost document; a document id wins over a document *named* like that id; merge-down rejects
  groups; proportional resize never rounds to 0 px; save-as PNG reports when Photoshop did not rebind; place
  honours EXIF orientation and 300-dpi files at native pixel size; `script eval --doc`; negative CLI numbers; usage
  errors, OS errors and NaN are JSON under `--json`.

### Realistic workflow scenarios

| Workflow | Simulates | Operations | Verified |
|---|---|---|---|
| Poster | Social-media sale banner | doc new → layer new ×2 → fill → rect → gaussian-blur → text → opacity → export JPEG | JPEG magic, 800×600, navy background pixel, yellow band pixel |
| Photo touch-up | Resize + save a layered master | new → rect → save-as PSD → edit → save → close → reopen | PSD written and reopens at the right size |
| Review loop | Agent checks its work visually | draw → preview capture → latest | bundle manifest + exact composite pixels |
| Undo stress | Agent backs out mistakes | four kinds of edits, each undone | one step per command, pixels back to white, no selection |

## Part 2: Test results

Command:

```
CLI_ANYTHING_FORCE_INSTALLED=1 python -m pytest cli_anything/photoshop/tests/ -v --tb=no
```

Environment: macOS 15 (Darwin 24.6), Adobe Photoshop 2025 (26.11.0, Chinese UI), Python 3.12.15.

```
============================= test session starts ==============================
platform darwin -- Python 3.12.15, pytest-9.2.0, pluggy-1.7.0 -- .venv/bin/python
cachedir: .pytest_cache
rootdir: photoshop/agent-harness
collecting ... collected 159 items

cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[#ff8800-expected0] PASSED [  0%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[ff8800-expected1] PASSED [  1%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[#F80-expected2] PASSED [  1%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[12, 34, 56-expected3] PASSED [  2%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[red-expected4] PASSED [  3%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[WHITE-expected5] PASSED [  3%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_valid[0,0,0-expected6] PASSED [  4%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[#ff88] PASSED [  5%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[zzzzzz] PASSED [  5%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[1,2] PASSED [  6%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[256,0,0] PASSED [  6%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[-1,0,0] PASSED [  7%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[a,b,c] PASSED [  8%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[] PASSED [  8%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_parse_invalid[None] PASSED [  9%]
cli_anything/photoshop/tests/test_core.py::TestColors::test_to_hex_roundtrip PASSED [ 10%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_build_script_embeds_args_as_json PASSED [ 10%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_build_script_default_args PASSED [ 11%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_build_script_restores_prefs PASSED [ 11%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_ok PASSED [ 12%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_ok_null PASSED [ 13%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_error PASSED [ 13%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_garbage[] PASSED [ 14%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_garbage[   ] PASSED [ 15%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_garbage[not json] PASSED [ 15%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_garbage[[1,2]] PASSED [ 16%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_parse_garbage[{"x":1}] PASSED [ 16%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_find_photoshop_env_override_missing PASSED [ 17%]
cli_anything/photoshop/tests/test_core.py::TestBackend::test_find_photoshop_env_override_ok PASSED [ 18%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.png-png] PASSED [ 18%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.JPG-jpg] PASSED [ 19%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.jpeg-jpg] PASSED [ 20%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.psd-psd] PASSED [ 20%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.tiff-tif] PASSED [ 21%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.tif-tif] PASSED [ 22%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.pdf-pdf] PASSED [ 22%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.bmp-bmp] PASSED [ 23%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format[a.gif-gif] PASSED [ 23%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format_bad[a.webp] PASSED [ 24%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format_bad[a] PASSED [ 25%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_format_bad[a.svg] PASSED [ 25%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_new_document_args PASSED [ 26%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_new_document_bad_size[0-10] PASSED [ 27%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_new_document_bad_size[10--1] PASSED [ 27%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_new_document_bad_mode PASSED [ 28%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_open_missing_file PASSED [ 28%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_open_passes_absolute_path PASSED [ 29%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_refuses_overwrite PASSED [ 30%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_bad_quality PASSED [ 30%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_export_detects_missing_output PASSED [ 31%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_resize_needs_something PASSED [ 32%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_resize_args PASSED [ 32%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_canvas_anchor PASSED [ 33%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_crop_bad_box[box0] PASSED [ 33%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_crop_bad_box[box1] PASSED [ 34%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_crop_bad_box[box2] PASSED [ 35%]
cli_anything/photoshop/tests/test_core.py::TestDocument::test_close_args PASSED [ 35%]
cli_anything/photoshop/tests/test_core.py::TestPreview::test_recipes PASSED [ 36%]
cli_anything/photoshop/tests/test_core.py::TestPreview::test_capture_unknown_recipe PASSED [ 37%]
cli_anything/photoshop/tests/test_core.py::TestPreview::test_latest_empty PASSED [ 37%]
cli_anything/photoshop/tests/test_core.py::TestPreview::test_latest_picks_newest_and_skips_tmp PASSED [ 38%]
cli_anything/photoshop/tests/test_core.py::TestCliHelpers::test_parse_params PASSED [ 38%]
cli_anything/photoshop/tests/test_core.py::TestCliHelpers::test_help_lists_groups PASSED [ 39%]
cli_anything/photoshop/tests/test_core.py::TestCliHelpers::test_json_error_shape PASSED [ 40%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_registry_and_listing PASSED [ 40%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_defaults_filled_and_typed PASSED [ 41%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_name_normalisation PASSED [ 42%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[no-such-filter-raw0] PASSED [ 42%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[gaussian-blur-raw1] PASSED [ 43%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[gaussian-blur-raw2] PASSED [ 44%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[gaussian-blur-raw3] PASSED [ 44%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[gaussian-blur-raw4] PASSED [ 45%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[median-raw5] PASSED [ 45%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[hue-saturation-raw6] PASSED [ 46%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[add-noise-raw7] PASSED [ 47%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[add-noise-raw8] PASSED [ 47%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[levels-raw9] PASSED [ 48%]
cli_anything/photoshop/tests/test_core.py::TestFilterValidation::test_rejects_bad_params[brightness-contrast-raw10] PASSED [ 49%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_history_bad_args[<lambda>0] PASSED [ 49%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_history_bad_args[<lambda>1] PASSED [ 50%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_history_bad_args[<lambda>2] PASSED [ 50%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_history_bad_args[<lambda>3] PASSED [ 51%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_history_bad_args[<lambda>4] PASSED [ 52%]
cli_anything/photoshop/tests/test_core.py::TestHistoryActionsValidation::test_run_script_missing_file PASSED [ 52%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_set_props_rejects[kwargs0] PASSED [ 53%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_set_props_rejects[kwargs1] PASSED [ 54%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_set_props_rejects[kwargs2] PASSED [ 54%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_set_props_rejects[kwargs3] PASSED [ 55%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_blend_modes_cover_common PASSED [ 55%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_arrange_rejects PASSED [ 56%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_place_missing_file PASSED [ 57%]
cli_anything/photoshop/tests/test_core.py::TestLayerValidation::test_selection_mode_rejects PASSED [ 57%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_nan_and_inf_rejected_before_photoshop PASSED [ 58%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_save_as_requires_canonical_extension PASSED [ 59%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_large_script_goes_through_temp_file PASSED [ 59%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_eval_script_activates_doc_first PASSED [ 60%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_negative_positional_numbers PASSED [ 61%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_empty_doc_rejected PASSED [ 61%]
cli_anything/photoshop/tests/test_core.py::TestReviewRegressions::test_repl_keeps_doc_and_json PASSED [ 62%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_new_info_and_list PASSED [ 62%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[png] PASSED [ 63%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[jpg] PASSED [ 64%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[psd] PASSED [ 64%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[pdf] PASSED [ 65%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[gif] PASSED [ 66%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[bmp] PASSED [ 66%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_export_every_format[tif] PASSED [ 67%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_resize_canvas_crop_rotate PASSED [ 67%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_save_as_then_save_and_reopen PASSED [ 68%]
cli_anything/photoshop/tests/test_full_e2e.py::TestDocumentE2E::test_mode_flatten_duplicate PASSED [ 69%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_rect_paints_exact_pixels PASSED [ 69%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_text_layer PASSED [ 70%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_list_set_move_duplicate_delete PASSED [ 71%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_bad_blend_mode_and_missing_layer PASSED [ 71%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_place_image PASSED [ 72%]
cli_anything/photoshop/tests/test_full_e2e.py::TestLayersE2E::test_selection_fill PASSED [ 72%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[add-noise] PASSED [ 73%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[auto-contrast] PASSED [ 74%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[auto-levels] PASSED [ 74%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[brightness-contrast] PASSED [ 75%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[desaturate] PASSED [ 76%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[equalize] PASSED [ 76%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[gaussian-blur] PASSED [ 77%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[high-pass] PASSED [ 77%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[hue-saturation] PASSED [ 78%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[invert] PASSED [ 79%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[levels] PASSED [ 79%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[median] PASSED [ 80%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[motion-blur] PASSED [ 81%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[posterize] PASSED [ 81%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[threshold] PASSED [ 82%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_every_filter_runs_with_defaults[unsharp-mask] PASSED [ 83%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_blur_softens_edges PASSED [ 83%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_invert_and_hue_saturation PASSED [ 84%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_undo_redo PASSED [ 84%]
cli_anything/photoshop/tests/test_full_e2e.py::TestFiltersE2E::test_eval_and_actions_list PASSED [ 85%]
cli_anything/photoshop/tests/test_full_e2e.py::TestPreviewE2E::test_capture_bundle PASSED [ 86%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLISubprocess::test_help PASSED [ 86%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLISubprocess::test_status PASSED [ 87%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLISubprocess::test_error_is_json_and_nonzero PASSED [ 88%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLISubprocess::test_full_poster_workflow PASSED [ 88%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_hidden_layer_stays_hidden PASSED [ 89%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_failed_filter_on_hidden_text_keeps_it_hidden PASSED [ 89%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_rect_outside_canvas_is_an_error PASSED [ 90%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_one_cli_command_is_one_undo_step PASSED [ 91%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_long_extensions_export_to_requested_path[x.jpeg-\xff\xd8\xff] PASSED [ 91%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_long_extensions_export_to_requested_path[x.tiff-MM\x00*] PASSED [ 92%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_readonly_queries_keep_frontmost_document PASSED [ 93%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_doc_id_beats_numeric_name PASSED [ 93%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_merge_down_rejects_groups PASSED [ 94%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_resize_never_zero PASSED [ 94%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_save_as_png_reports_unbound PASSED [ 95%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_place_exif_rotated_jpeg_native_size PASSED [ 96%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_place_high_dpi_png_native_size PASSED [ 96%]
cli_anything/photoshop/tests/test_full_e2e.py::TestReviewRegressionsE2E::test_script_eval_respects_doc PASSED [ 97%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLIRegressions::test_negative_move PASSED [ 98%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLIRegressions::test_usage_error_is_json PASSED [ 98%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLIRegressions::test_oserror_is_json PASSED [ 99%]
cli_anything/photoshop/tests/test_full_e2e.py::TestCLIRegressions::test_nan_rejected PASSED [100%]

============================= 159 passed in 49.71s =============================
```

### Summary

- **159 / 159 passed (100 %)**, about 50 s wall time (99 unit, 60 E2E against live Photoshop).
- `[_resolve_cli]` used the installed `cli-anything-photoshop` command (force-installed mode).

### Coverage notes / known gaps

- macOS only; Windows (COM/VBScript transport) is not implemented.
- Two processes exporting to the *same* path at the same moment can still race for the final name only when
  `--overwrite` is given; without it the final link is atomic and the loser gets "already exists".
- Not exercised: `doc mode cmyk/lab` on layered documents, 32-bit documents, `action play` in the automated suite
  (verified manually on a private document during development), live/diff preview modes (not implemented).
- Restoring a hidden layer's visibility happens inside the same history step for commands that run as one
  step (fill, rect, move, props, filter, rasterize, place, text); `layer duplicate` of a hidden layer may add a
  visibility step.
