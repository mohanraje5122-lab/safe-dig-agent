"""Default map-scan profile.

Everything an operator may need to tune lives here as plain data. The dictionary
is seeded into ``app_settings`` (key ``scan_profile``) and is editable from
Admin > Validation Settings, so a new colour or threshold needs no code change.

HSV values use OpenCV's scale: H 0-179, S 0-255, V 0-255.
Lengths are in PDF points (1 pt = 0.35 mm), so they do not depend on render DPI.
"""
from __future__ import annotations

DEFAULT_SCAN_PROFILE: dict = {
    "render_dpi": 150,
    # The dashed dig-site boundary is #cd00cd on every LSBUD plan. It is removed
    # first so it can never be mistaken for a purple pipeline or cable.
    "dig_site_hsv": [[[146, 70, 60], [154, 255, 255]]],
    "lines": {
        "gas_lp_red": {
            "hsv": [[[0, 170, 170], [6, 255, 255]], [[174, 170, 170], [179, 255, 255]]],
            "min_segment_pt": 28, "max_gap_pt": 5, "min_total_pt": 45,
        },
        "gas_mp_cyan": {
            "hsv": [[[92, 170, 190], [104, 255, 255]]],
            "min_segment_pt": 22, "max_gap_pt": 12, "min_total_pt": 40,
        },
        "gas_ip_green": {
            "hsv": [[[38, 170, 180], [62, 255, 255]]],
            "min_segment_pt": 22, "max_gap_pt": 12, "min_total_pt": 30,
        },
        "gas_hp_amber": {
            "hsv": [[[13, 190, 225], [24, 255, 255]]],
            "min_segment_pt": 22, "max_gap_pt": 12, "min_total_pt": 30,
        },
        "gas_nhp_purple": {
            "hsv": [[[125, 90, 90], [145, 255, 255]]],
            "min_segment_pt": 22, "max_gap_pt": 8, "min_total_pt": 30,
        },
        "elec_hv_purple": {
            "hsv": [[[125, 90, 90], [145, 255, 255]]],
            "min_segment_pt": 22, "max_gap_pt": 8, "min_total_pt": 30,
        },
    },
    "areas": {
        # Licensed GT (private gas) shading, e.g. #ffc2cc. Hue excludes the
        # red-tinted company watermark some plans carry.
        "gas_private_pink": {"hsv": [[[165, 20, 235], [179, 95, 255]]], "min_area_ratio": 0.02, "open_px": 3},
        # Grey shaded shared area on electric plans.
        "elec_grey_shared": {"hsv": [[[0, 0, 195], [179, 14, 238]]], "min_area_ratio": 0.03, "open_px": 11},
    },
    "symbols": {
        "gas_golden_triangle": {"hsv": [[[18, 120, 170], [34, 255, 255]]], "min_area_pt2": 18, "max_area_pt2": 900},
    },
    "red_box": {
        "hsv": [[[0, 170, 150], [8, 255, 255]], [[172, 170, 150], [179, 255, 255]]],
        "min_width_pt": 60, "min_height_pt": 10, "min_fill": 0.6,
    },
    # A voltage above this on a map label means High Voltage (business rule).
    "hv_threshold_kv": 11,
    "built_up": {"min_ink_ratio": 0.018},
    "private_electric_text": ["embedded network", "idno", "independent distribution", "private network"],
    "gas_warning_text": ["extreme caution", "warning!", "high pressure gas main", "operating at high pressure"],
    "private_gas_owner_text": [
        "fulcrum pipelines", "indigo pipelines", "gtc", "gas transportation company",
        "energy assets pipelines", "esp pipelines", "last mile gas", "independent pipelines",
        "squire energy", "murphy gas",
    ],
}
