"""Turns scanner evidence and model opinions into one answer per question."""
from __future__ import annotations

from dataclasses import dataclass, field

_SIGNAL_CONFIDENCE = {
    "gas_lp_red": 0.93, "gas_mp_cyan": 0.93, "gas_ip_green": 0.93, "gas_hp_amber": 0.93, "gas_nhp_purple": 0.9, "elec_hv_purple": 0.9,
    "gas_private_pink": 0.9, "gas_red_box": 0.92, "gas_warning_text": 0.85, "gas_private_owner_text": 0.85,
    "elec_hv_label": 0.88, "elec_embedded_text": 0.88, "elec_grey_shared": 0.72, "gas_golden_triangle": 0.75,
    "gas_built_up_no_pipes": 0.72,
}
_SIGNAL_LABEL = {
    "gas_lp_red": "red low pressure pipeline", "gas_ip_green": "green intermediate pressure pipeline", "gas_hp_amber": "amber high pressure pipeline",
    "gas_nhp_purple": "purple pipeline", "elec_hv_purple": "purple cable", "gas_private_pink": "pink shaded private gas area", "gas_red_box": "red warning box",
    "gas_warning_text": "warning wording", "gas_private_owner_text": "private gas transporter named on the map", "elec_hv_label": "voltage label above 11kV",
    "elec_embedded_text": "embedded network wording", "elec_grey_shared": "grey shaded shared area", "gas_golden_triangle": "golden triangle symbol",
    "gas_built_up_no_pipes": "built-up area with no gas pipelines shown",
}
NO_CONFIDENT = 0.9
NO_PARTIAL = 0.55
NO_MODEL_CONFIRMED = 0.82


@dataclass
class Opinion:
    """One page's model answer for one question."""

    answer: str
    confidence: float
    reason: str
    page: int
    region: list[float] = field(default_factory=list)


def resolve_question(definition: dict, evidence: list[dict], opinions: list[Opinion], *, has_map: bool, model_used: bool, min_model_confidence: float) -> dict:
    """Any positive finding gives Yes: a missed asset is the costlier mistake."""
    signals = set(definition["signals"])
    relevant = [e for e in evidence if e["signal"] in signals]
    positive = [o for o in opinions if o.answer == "Yes" and o.confidence >= min_model_confidence]

    result = {
        "question_key": definition["question_key"], "question": definition["question"], "triggers_htp": definition["triggers_htp"], "sort_order": definition["sort_order"],
    }
    if not has_map:
        return {**result, "scan_answer": "Unknown", "confidence": 0.0, "source": "NONE", "reason": "No map page was found in this document.", "evidence": []}

    if relevant:
        strongest = max(_SIGNAL_CONFIDENCE.get(e["signal"], 0.7) for e in relevant)
        agreeing = bool(positive)
        confidence = min(0.99, strongest + 0.05) if agreeing else strongest
        return {**result, "scan_answer": "Yes", "confidence": confidence, "source": "SCAN+AI" if agreeing else "SCAN", "reason": _describe(relevant), "evidence": relevant + _opinion_evidence(positive)}

    if positive:
        best = max(positive, key=lambda o: o.confidence)
        return {**result, "scan_answer": "Yes", "confidence": round(best.confidence * 0.9, 3), "source": "AI", "reason": f"AI vision on page {best.page}: {best.reason}", "evidence": _opinion_evidence(positive)}

    if model_used:
        return {**result, "scan_answer": "No", "confidence": NO_CONFIDENT if not definition["needs_vision"] else NO_MODEL_CONFIRMED, "source": "SCAN+AI", "reason": "Neither the map scan nor AI vision found this on any map page.", "evidence": []}

    if definition["needs_vision"]:
        return {**result, "scan_answer": "No", "confidence": NO_PARTIAL, "source": "SCAN", "reason": "Map scan found nothing, but part of this check (symbols, line ends) needs AI vision, which is not enabled. Please review.", "evidence": []}
    return {**result, "scan_answer": "No", "confidence": NO_CONFIDENT, "source": "SCAN", "reason": "Map scan found this on no map page.", "evidence": []}


def _describe(evidence: list[dict]) -> str:
    grouped: dict[str, list[int]] = {}
    details: list[str] = []
    for item in evidence:
        grouped.setdefault(item["signal"], []).append(item["page"])
        if item.get("detail"):
            details.append(item["detail"])
    parts = [f"{_SIGNAL_LABEL.get(s, s)} on page {', '.join(map(str, sorted(set(p))))}" for s, p in grouped.items()]
    suffix = f" ({'; '.join(sorted(set(details)))})" if details else ""
    return "Found " + "; ".join(parts) + suffix + "."


def _opinion_evidence(opinions: list[Opinion]) -> list[dict]:
    return [{"signal": "ai_vision", "page": o.page, "bbox": o.region, "detail": o.reason} for o in opinions]
