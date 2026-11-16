"""Document classifier agent: rules first, model only when rules are unsure."""
from __future__ import annotations

import re
from pathlib import Path

from app.agents.base import AgentContext, AgentResult, DocumentAgent
from app.agents.llm import image_part

TYPES = ("LSBUD", "GAS", "ELECTRIC", "WATER")
OTHER = "OTHER"
_PROMPT = (
    "Classify this UK utility document as one of LSBUD (LinesearchbeforeUdig enquiry confirmation), "
    "GAS (gas network plan), ELECTRIC (electricity network plan), WATER (water network plan) or OTHER. "
    'Reply with JSON: {"doc_type": "...", "confidence": 0.0-1.0}.'
)


def _hits(terms: list[str], text: str) -> int:
    count = 0
    for term in terms:
        pattern = rf"(?<![a-z]){re.escape(term)}(?![a-z])" if len(term) <= 3 else re.escape(term)
        count += bool(re.search(pattern, text))
    return count


def score_by_name(name: str, rules: dict) -> dict[str, int]:
    """Spaces replace separators, and CamelCase is split, so 'CadentGas' still reads as gas."""
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", Path(name).stem)
    clean = re.sub(r"[^a-z0-9]+", " ", spaced.lower())
    return {t: _hits(rules["filename"][t], clean) for t in TYPES}


def score_by_content(text: str, rules: dict) -> dict[str, int]:
    lowered = re.sub(r"\s+", " ", text.lower())
    return {t: _hits(rules["content"][t], lowered) for t in TYPES}


def definitive_type(text: str, rules: dict) -> tuple[str, float, str] | None:
    lowered = re.sub(r"\s+", " ", text.lower())
    for doc_type, phrases in rules.get("definitive", {}).items():
        if phrases and all(phrase in lowered for phrase in phrases):
            return doc_type, 0.99, "RULES_DEFINITIVE"
    return None


def decide(name_scores: dict[str, int], content_scores: dict[str, int]) -> tuple[str | None, float, str]:
    """Combine the two evidence sources. Returns (type, confidence, method)."""
    by_name = max(name_scores, key=name_scores.get) if any(name_scores.values()) else None
    by_content = max(content_scores, key=content_scores.get) if any(content_scores.values()) else None
    if by_name and by_content == by_name:
        return by_name, 0.97, "RULES_NAME_AND_CONTENT"
    if by_name and not by_content:
        return by_name, 0.75, "RULES_NAME"
    if by_name and by_content:
        # Content wins only with strong evidence. A generic word is not enough.
        if content_scores[by_content] >= 2:
            return by_content, 0.55, "RULES_CONFLICT_CONTENT"
        return by_name, 0.55, "RULES_CONFLICT_NAME"
    if by_content and content_scores[by_content] >= 2:
        return by_content, 0.8, "RULES_CONTENT"
    if by_content:
        return by_content, 0.5, "RULES_CONTENT_WEAK"
    return None, 0.0, "NONE"


class ClassifierAgent(DocumentAgent):
    name = "Document Classifier"
    handles_stage = "RECEIVED"

    def run(self, document: dict, context: AgentContext) -> AgentResult:
        rules = context.repos.settings.get("classifier_rules")
        path = document["temp_path"]
        name_scores = score_by_name(document["document_name"] or document["original_name"], rules)

        # A folder file's name states its type. An unrecognised name is an "other document" by design.
        if document["source_type"] == "FOLDER":
            final = max(name_scores, key=name_scores.get) if any(name_scores.values()) else OTHER
            context.repos.documents.set_classification(id=document["id"], doc_type=final, confidence=0.95, method="FILE_NAME")
            return AgentResult("CLASSIFIED", f"{final} from the file name.", {"name_scores": name_scores, "method": "FILE_NAME"})

        text = context.tools.call("pdf", "read_text_layer", path=path)["text"]
        doc_type, confidence, method = definitive_type(text, rules) or decide(name_scores, score_by_content(text, rules))

        if doc_type is None or confidence < rules["min_confidence"]:
            doc_type, confidence, method = self._second_opinion(document, context, rules, doc_type, confidence, method)

        final = doc_type or OTHER
        context.repos.documents.set_classification(id=document["id"], doc_type=final, confidence=confidence, method=method)
        return AgentResult("CLASSIFIED", f"{final} ({confidence:.0%}) by {method}.", {"name_scores": name_scores, "method": method})

    def _second_opinion(self, document, context: AgentContext, rules, doc_type, confidence, method):
        """Spend effort only here: OCR for scanned files, then the model."""
        triage = context.tools.call("pdf", "triage_pages", path=document["temp_path"], max_ocr_pages=2)
        text = "\n".join(p["text"] for p in triage["pages"][:3])
        ocr_type, ocr_confidence, ocr_method = decide({t: 0 for t in TYPES}, score_by_content(text, rules))
        if ocr_type and ocr_confidence > confidence:
            doc_type, confidence, method = ocr_type, ocr_confidence, f"OCR_{ocr_method}"
        if confidence >= rules["min_confidence"] or not context.llm.available:
            return doc_type, confidence, method
        page = context.tools.call("pdf", "render_full_page_image", path=document["temp_path"], page=1, dpi=90)
        user = [{"type": "text", "text": f"File name: {document['original_name']}\n\nExtracted text:\n{text[:3000]}"}, image_part(page["image_base64"], "low")]
        answer, tokens = context.llm.ask_json(_PROMPT, user)
        context.tokens_used += tokens
        if answer.get("doc_type") in (*TYPES, OTHER):
            return answer["doc_type"], float(answer.get("confidence", 0.6)), "LLM"
        return doc_type, confidence, method
