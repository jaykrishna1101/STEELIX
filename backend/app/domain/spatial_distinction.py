"""Spatial side-of-road and distinct-spot detection for nearby grievance coordinates."""

from __future__ import annotations

import re

_OPPOSITE_MARKER_PAIRS: tuple[tuple[str, tuple[str, ...], tuple[str, ...]], ...] = (
    (
        "left_vs_right",
        (r"\bleft\b", r"\blhs\b", r"बाएं", r"बायां", r"डावी", r"डाव्या"),
        (r"\bright\b", r"\brhs\b", r"दाएं", r"दायां", r"उजवी", r"उजव्या"),
    ),
    (
        "north_vs_south",
        (r"\bnorth\b", r"\bnorthern\b", r"उत्तर"),
        (r"\bsouth\b", r"\bsouthern\b", r"दक्षिण"),
    ),
    (
        "east_vs_west",
        (r"\beast\b", r"\beastern\b", r"पूर्व"),
        (r"\bwest\b", r"\bwestern\b", r"पश्चिम"),
    ),
    (
        "front_vs_back",
        (r"\bfront\b", r"\bentrance\b", r"\bentry\b"),
        (r"\bback\b", r"\brear\b", r"\bexit\b"),
    ),
    (
        "incoming_vs_outgoing",
        (r"\bincoming\b", r"\binbound\b"),
        (r"\boutgoing\b", r"\boutbound\b"),
    ),
)

_NUMBERED_SPOT_RE = re.compile(
    r"\b(gate|lane|pole|pillar|sector|phase|block|ward|side)\s*(?:no\.?|number|#)?\s*([a-z0-9]+)\b",
    re.IGNORECASE,
)


def _matches_any(text: str, patterns: tuple[str, ...]) -> bool:
    return any(re.search(pat, text, re.IGNORECASE) for pat in patterns)


def detect_conflicting_spatial_side(source_text: str, candidate_text: str) -> str | None:
    """Return a conflict label when two nearby reports refer to opposite sides or distinct spots."""
    src = source_text or ""
    cand = candidate_text or ""

    for label, group_a, group_b in _OPPOSITE_MARKER_PAIRS:
        src_a = _matches_any(src, group_a)
        src_b = _matches_any(src, group_b)
        cand_a = _matches_any(cand, group_a)
        cand_b = _matches_any(cand, group_b)
        if (src_a and cand_b and not src_b and not cand_a) or (
            src_b and cand_a and not src_a and not cand_b
        ):
            return label

    src_spots = {(m.group(1).lower(), m.group(2).lower()) for m in _NUMBERED_SPOT_RE.finditer(src)}
    cand_spots = {
        (m.group(1).lower(), m.group(2).lower()) for m in _NUMBERED_SPOT_RE.finditer(cand)
    }
    if src_spots and cand_spots:
        for kind, val in src_spots:
            other_vals = {c_val for c_kind, c_val in cand_spots if c_kind == kind}
            if other_vals and val not in other_vals:
                return f"distinct_{kind}"

    return None
