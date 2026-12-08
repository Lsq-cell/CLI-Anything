"""Filters and tonal adjustments applied destructively to one pixel layer.

Every entry of ``FILTERS`` is data: a description, a typed parameter table and
a JSX snippet. The snippet runs with ``d`` (the document), ``L`` (the target
pixel layer, already active) and ``P`` (the validated parameters).

Parameter ranges were measured against Photoshop 2025 (26.11): the DOM and
Action Manager silently clamp out-of-range values instead of failing, so the
ranges below are the points where the result stops changing. Validating them
here turns a silent clamp into a clear error.
"""

from __future__ import annotations

import math

from cli_anything.photoshop.utils.photoshop_backend import run_jsx

_TRUE = {"true", "1", "yes", "y", "on"}
_FALSE = {"false", "0", "no", "n", "off"}


def _check_levels(p: dict) -> None:
    if p["input_white"] - p["input_black"] < 2:
        raise ValueError(
            "levels: input_white must be at least input_black + 2 "
            f"(got input_black={p['input_black']}, input_white={p['input_white']})"
        )


def _check_brightness_contrast(p: dict) -> None:
    if p["legacy"]:
        if not -100 <= p["brightness"] <= 100:
            raise ValueError(
                f"brightness-contrast: with legacy=true brightness must be between -100 and 100 (got {p['brightness']})"
            )
    elif p["contrast"] < -50:
        raise ValueError(
            f"brightness-contrast: contrast must be between -50 and 100 unless legacy=true (got {p['contrast']})"
        )


_HUE_SATURATION_JSX = """
var hd=new ActionDescriptor();
hd.putEnumerated(stringIDToTypeID("presetKind"), stringIDToTypeID("presetKindType"), stringIDToTypeID("presetKindCustom"));
hd.putBoolean(charIDToTypeID("Clrz"), false);
var hl=new ActionList(), ha=new ActionDescriptor();
ha.putInteger(charIDToTypeID("H   "), P.hue);
ha.putInteger(charIDToTypeID("Strt"), P.saturation);
ha.putInteger(charIDToTypeID("Lght"), P.lightness);
hl.putObject(charIDToTypeID("Hst2"), ha);
hd.putList(charIDToTypeID("Adjs"), hl);
executeAction(charIDToTypeID("HStr"), hd, DialogModes.NO);
"""

_BRIGHTNESS_CONTRAST_JSX = """
var bd=new ActionDescriptor();
bd.putInteger(charIDToTypeID("Brgh"), P.brightness);
bd.putInteger(charIDToTypeID("Cntr"), P.contrast);
bd.putBoolean(stringIDToTypeID("useLegacy"), P.legacy);
executeAction(charIDToTypeID("BrgC"), bd, DialogModes.NO);
"""

FILTERS = {
    "gaussian-blur": {
        "description": "Gaussian blur; radius in pixels.",
        "params": {"radius": {"type": "float", "default": 2.0, "min": 0.1, "max": 1000.0}},
        "jsx": "L.applyGaussianBlur(P.radius);",
    },
    "motion-blur": {
        "description": "Directional blur; angle in degrees (Photoshop clamps scripted angles to -90..90), "
                       "distance in pixels.",
        "params": {
            "angle": {"type": "int", "default": 0, "min": -90, "max": 90},
            "distance": {"type": "int", "default": 10, "min": 1, "max": 2000},
        },
        "jsx": "L.applyMotionBlur(P.angle, P.distance);",
    },
    "unsharp-mask": {
        "description": "Sharpen with Unsharp Mask; amount in percent, radius in pixels, threshold in levels.",
        "params": {
            "amount": {"type": "int", "default": 50, "min": 1, "max": 500},
            "radius": {"type": "float", "default": 1.0, "min": 0.1, "max": 1000.0},
            "threshold": {"type": "int", "default": 0, "min": 0, "max": 255},
        },
        "jsx": "L.applyUnSharpMask(P.amount, P.radius, P.threshold);",
    },
    "add-noise": {
        "description": "Add random noise; amount in percent.",
        "params": {
            "amount": {"type": "float", "default": 10.0, "min": 0.1, "max": 400.0},
            "distribution": {"type": "choice", "default": "uniform", "choices": ["uniform", "gaussian"]},
            "monochromatic": {"type": "bool", "default": False},
        },
        "jsx": "L.applyAddNoise(P.amount, P.distribution===\"gaussian\" ? NoiseDistribution.GAUSSIAN : "
               "NoiseDistribution.UNIFORM, P.monochromatic);",
    },
    "median": {
        "description": "Median noise reduction; radius in whole pixels.",
        "params": {"radius": {"type": "int", "default": 1, "min": 1, "max": 500}},
        "jsx": "L.applyMedianNoise(P.radius);",
    },
    "high-pass": {
        "description": "High Pass: keep edge detail within the radius (pixels), flatten the rest to gray.",
        "params": {"radius": {"type": "float", "default": 10.0, "min": 0.1, "max": 1000.0}},
        "jsx": "L.applyHighPass(P.radius);",
    },
    "desaturate": {
        "description": "Remove colour, keeping the document's colour mode.",
        "params": {},
        "jsx": "L.desaturate();",
    },
    "invert": {
        "description": "Invert colours.",
        "params": {},
        "jsx": "L.invert();",
    },
    "auto-levels": {
        "description": "Auto Tone: stretch each channel to the full range.",
        "params": {},
        "jsx": "L.autoLevels();",
    },
    "auto-contrast": {
        "description": "Auto Contrast: stretch the tonal range without shifting colours.",
        "params": {},
        "jsx": "L.autoContrast();",
    },
    "equalize": {
        "description": "Equalize: redistribute brightness values evenly.",
        "params": {},
        "jsx": "L.equalize();",
    },
    "posterize": {
        "description": "Reduce each channel to a number of tonal levels.",
        "params": {"levels": {"type": "int", "default": 4, "min": 2, "max": 255}},
        "jsx": "L.posterize(P.levels);",
    },
    "threshold": {
        "description": "Convert to pure black and white; pixels at or above the level become white.",
        "params": {"level": {"type": "int", "default": 128, "min": 1, "max": 255}},
        "jsx": "L.threshold(P.level);",
    },
    "brightness-contrast": {
        "description": "Brightness/Contrast as in the dialog. Default algorithm: brightness -150..150, "
                       "contrast -50..100. With legacy=true (the old linear algorithm, which is also what "
                       "ArtLayer.adjustBrightnessContrast uses): both -100..100.",
        "params": {
            "brightness": {"type": "int", "default": 0, "min": -150, "max": 150},
            "contrast": {"type": "int", "default": 0, "min": -100, "max": 100},
            "legacy": {"type": "bool", "default": False},
        },
        "jsx": _BRIGHTNESS_CONTRAST_JSX,
        "check": _check_brightness_contrast,
    },
    "hue-saturation": {
        "description": "Hue/Saturation on the master range; hue in degrees, saturation and lightness in percent.",
        "params": {
            "hue": {"type": "int", "default": 0, "min": -180, "max": 180},
            "saturation": {"type": "int", "default": 0, "min": -100, "max": 100},
            "lightness": {"type": "int", "default": 0, "min": -100, "max": 100},
        },
        "jsx": _HUE_SATURATION_JSX,
    },
    "levels": {
        "description": "Levels on the composite channel; input_white must be at least input_black + 2.",
        "params": {
            "input_black": {"type": "int", "default": 0, "min": 0, "max": 253},
            "input_white": {"type": "int", "default": 255, "min": 2, "max": 255},
            "gamma": {"type": "float", "default": 1.0, "min": 0.01, "max": 9.99},
            "output_black": {"type": "int", "default": 0, "min": 0, "max": 255},
            "output_white": {"type": "int", "default": 255, "min": 0, "max": 255},
        },
        "jsx": "L.adjustLevels(P.input_black, P.input_white, P.gamma, P.output_black, P.output_white);",
        "check": _check_levels,
    },
}


def list_filters() -> list:
    return [
        {"name": name, "description": spec["description"],
         "params": {p: dict(meta) for p, meta in spec["params"].items()}}
        for name, spec in FILTERS.items()
    ]


def _spec(name: str) -> dict:
    key = str(name).strip().lower().replace("_", "-")
    if key not in FILTERS:
        raise ValueError(f"Unknown filter '{name}'. Available: {', '.join(FILTERS)}")
    return {"name": key, **FILTERS[key]}


def _convert(filter_name: str, pname: str, meta: dict, value):
    kind = meta["type"]
    where = f"{filter_name}: {pname}"
    if kind == "bool":
        if isinstance(value, bool):
            return value
        if isinstance(value, int) and value in (0, 1):
            return bool(value)
        if isinstance(value, str) and value.strip().lower() in _TRUE | _FALSE:
            return value.strip().lower() in _TRUE
        raise ValueError(f"{where} must be true or false (got {value!r})")
    if kind == "choice":
        text = str(value).strip().lower()
        if text not in meta["choices"]:
            raise ValueError(f"{where} must be one of {', '.join(meta['choices'])} (got {value!r})")
        return text
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"{where} must be a number (got {value!r})")
    try:
        number = float(value.strip()) if isinstance(value, str) else float(value)
    except ValueError:
        raise ValueError(f"{where} must be a number (got {value!r})") from None
    if not math.isfinite(number):
        raise ValueError(f"{where} must be a finite number (got {value!r})")
    if kind == "int":
        if number != int(number):
            raise ValueError(f"{where} must be a whole number (got {value!r})")
        number = int(number)
    if not meta["min"] <= number <= meta["max"]:
        raise ValueError(f"{where} must be between {meta['min']} and {meta['max']} (got {number})")
    return number


def validate_params(name: str, raw: dict | None = None) -> dict:
    """Return typed parameters for filter ``name`` with defaults filled in.

    ``raw`` maps parameter names to strings or numbers (``input-black`` and
    ``input_black`` are the same parameter; ``None`` values mean "not given").
    Raises ``ValueError`` for an unknown filter or parameter, a value of the
    wrong type, or a value outside the range Photoshop accepts.
    """
    spec = _spec(name)
    params = spec["params"]
    given = {}
    for key, value in (raw or {}).items():
        pname = str(key).strip().lower().replace("-", "_")
        if pname not in params:
            valid = ", ".join(params) if params else "(none)"
            raise ValueError(f"{spec['name']}: unknown parameter '{key}'. Parameters: {valid}")
        if value is not None:
            given[pname] = value
    typed = {
        pname: _convert(spec["name"], pname, meta, given[pname]) if pname in given else meta["default"]
        for pname, meta in params.items()
    }
    if "check" in spec:
        spec["check"](typed)
    return typed


def apply_filter(name: str, params: dict | None = None, layer=None, doc=None) -> dict:
    """Apply a filter to a pixel layer (the active layer of the active document by default).

    Only the current selection is affected when the document has one. The
    composite channels are targeted first, so a layer whose mask happens to be
    selected still gets its pixels filtered, not its mask.
    """
    spec = _spec(name)
    typed = validate_params(spec["name"], params)
    res = run_jsx("""
        var d=__doc(ARGS.doc);
        var L=__pixelLayer(d, ARGS.layer), P=ARGS.params;
        d.activeChannels=d.componentChannels;  // never filter a targeted mask/single channel
        try {
          __oneStep(d, "CLI: " + ARGS.name, function(){
            if(!L.visible){ L.visible=true; }  // Photoshop refuses to filter hidden layers; restored afterwards
        """ + spec["jsx"] + """
          });
        } catch(e) {
          throw new Error("Filter '"+ARGS.name+"' failed on layer '"+L.name+"': "+e.message);
        }
        return {layer:__layerInfo(L), doc:d.name, doc_id:d.id};""",
        {"doc": doc, "layer": layer, "params": typed, "name": spec["name"]})
    return {"filter": spec["name"], "params": typed, **res}
