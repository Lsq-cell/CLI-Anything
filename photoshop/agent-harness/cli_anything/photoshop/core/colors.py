"""Color parsing: '#ff8800', '#f80', 'ff8800', '255,136,0', or a named color."""

from __future__ import annotations

NAMED = {
    "black": (0, 0, 0), "white": (255, 255, 255), "red": (255, 0, 0),
    "green": (0, 128, 0), "lime": (0, 255, 0), "blue": (0, 0, 255),
    "yellow": (255, 255, 0), "cyan": (0, 255, 255), "magenta": (255, 0, 255),
    "gray": (128, 128, 128), "grey": (128, 128, 128), "orange": (255, 165, 0),
    "purple": (128, 0, 128), "pink": (255, 192, 203), "brown": (165, 42, 42),
    "navy": (0, 0, 128), "teal": (0, 128, 128),
}


def parse_color(value: str) -> list[int]:
    """Return [r, g, b] (0-255) or raise ValueError."""
    if value is None:
        raise ValueError("Color is required.")
    s = str(value).strip().lower()
    if s in NAMED:
        return list(NAMED[s])
    if "," in s:
        parts = [p.strip() for p in s.split(",")]
        if len(parts) != 3:
            raise ValueError(f"Color '{value}' must have 3 components: R,G,B")
        try:
            rgb = [int(p) for p in parts]
        except ValueError as exc:
            raise ValueError(f"Color '{value}' has non-integer components") from exc
        if any(c < 0 or c > 255 for c in rgb):
            raise ValueError(f"Color '{value}' components must be 0-255")
        return rgb
    h = s[1:] if s.startswith("#") else s
    if len(h) == 3:
        h = "".join(ch * 2 for ch in h)
    if len(h) != 6 or any(ch not in "0123456789abcdef" for ch in h):
        raise ValueError(
            f"Unrecognised color '{value}'. Use #rrggbb, #rgb, R,G,B, or a name "
            f"({', '.join(sorted(NAMED))})."
        )
    return [int(h[i:i + 2], 16) for i in (0, 2, 4)]


def to_hex(rgb) -> str:
    return "#" + "".join(f"{int(c):02x}" for c in rgb)
