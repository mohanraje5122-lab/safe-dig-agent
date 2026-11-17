"""One extractor per document type.

To support a new document type, write a class and register it in ``EXTRACTORS``.
The analyst agent does not change.
"""
from __future__ import annotations

import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime

from app.agents.base import AgentContext, sub_agent_run
from app.analysis.fields import lsbud_fields, owner_from_statement, parse_affected_members, plan_header
from app.analysis.resolver import Opinion, resolve_question
from app.analysis.vision_agent import VisionAgent

log = logging.getLogger(__name__)

PIPE_SIGNALS = ["gas_lp_red", "gas_mp_cyan", "gas_ip_green", "gas_hp_amber", "gas_nhp_purple"]
BUILT_UP = "gas_built_up_no_pipes"


@dataclass
class Extraction:
    order_no: str | None = None
    asset_owner: str | None = None
    owner_is_new: bool = False
    date_requested: object = None
    scheme_ref: str | None = None
    extracted: dict = field(default_factory=dict)
    questions: list[dict] = field(default_factory=list)
    lsbud_rows: list[dict] | None = None
    owner_user_id: str | None = None
    notes: list[str] = field(default_factory=list)


class Extractor(ABC):
    @abstractmethod
    def extract(self, document: dict, pages: list[dict], context: AgentContext) -> Extraction: ...


def _json_safe(value):
    return value.isoformat() if hasattr(value, "isoformat") else value


class LsbudExtractor(Extractor):
    """Text only. The affected-members table goes to job_lsbud_asset_owner."""

    def extract(self, document, pages, context) -> Extraction:
        tools = context.tools
        path = document["temp_path"]
        word_pages = [tools.call("pdf", "page_words", path=path, page=p["page"])["words"] for p in pages]
        fields = lsbud_fields(word_pages[0])
        rows = parse_affected_members(word_pages)

        known = self._known_types(context)
        added = 0
        for row in rows:
            row["asset_type"] = row["asset_type"] or known.get(row["asset_owner"].lower())
            added += tools.call("knowledge", "register_asset_owner", doc_type="LSBUD", name=row["asset_owner"])["inserted"]

        enquiry = None
        if fields["date_of_enquiry_date"]:
            enquiry = datetime.combine(fields["date_of_enquiry_date"], datetime.min.time())
            if fields["time_of_enquiry"]:
                try:
                    enquiry = datetime.strptime(f"{fields['date_of_enquiry_date']:%d/%m/%Y} {fields['time_of_enquiry']}", "%d/%m/%Y %H:%M")
                except ValueError:
                    pass
        owner_user = context.repos.users.find_owner(email=fields["enquirer_email"]) if fields["enquirer_email"] else None
        summary = {
            "start_date": _json_safe(fields["start_date"]), "end_date": _json_safe(fields["end_date"]),
            "date_of_enquiry": enquiry.strftime("%d/%m/%Y %H:%M") if enquiry else None, "date_of_enquiry_date": _json_safe(fields["date_of_enquiry_date"]),
            "scheme_reference": fields["scheme_ref"], "lsbud_ref": fields["lsbud_ref"], "site_location": fields["site_location"],
            "enquirer_email": fields["enquirer_email"], "_enquiry_timestamp": enquiry.isoformat() if enquiry else None,
        }
        notes = [f"{len(rows)} affected members read, {added} new owner(s) added to the meta table."]
        return Extraction(order_no=fields["scheme_ref"], scheme_ref=fields["scheme_ref"], date_requested=fields["date_of_enquiry_date"],
                          asset_owner=", ".join(r["asset_owner"] for r in rows) or None, extracted=summary, lsbud_rows=rows, owner_user_id=owner_user, notes=notes)

    @staticmethod
    def _known_types(context: AgentContext) -> dict[str, str]:
        known: dict[str, str] = {}
        for doc_type in ("GAS", "ELECTRIC", "WATER"):
            for owner in context.tools.call("knowledge", "list_asset_owners", doc_type=doc_type)["owners"]:
                for name in [owner["name"], *owner["aliases"]]:
                    known[name.lower()] = owner["asset_type"]
        return known


class PlanExtractor(Extractor):
    """Shared by plan-style documents: title block fields and asset owner."""

    doc_type: str

    def _common(self, document, pages, context) -> Extraction:
        tools = context.tools
        path = document["temp_path"]
        map_pages = [p for p in pages if p["kind"] == "MAP"]
        readable = map_pages or pages
        header_text = "\n".join(p["text"] for p in readable)
        header = plan_header(header_text)
        if not header["date_requested"] or not header["scheme_ref"]:
            header = self._merge(header, plan_header("\n".join(p["text"] for p in pages)))

        # A file can bundle several prints. The plan issued for this enquiry is the
        # one with a "Date Requested" block, so its text decides the owner.
        issued = [p for p in map_pages if re.search(r"date\s*requested", p["text"], re.I)]
        owner_text = "\n".join(p["text"] for p in (issued or [p for p in pages if p["kind"] in ("MAP", "LETTER")]))
        match = tools.call("knowledge", "match_asset_owner", doc_type=self.doc_type, text=owner_text)
        owner, is_new = match["owner"], False
        panel_text = ""
        if not owner and map_pages:
            # Logos and legal notes are often pictures, so read the panel with OCR.
            panel_text = tools.call("pdf", "ocr_page_panel", path=path, page=(issued or map_pages)[0]["page"])["text"]
            owner = tools.call("knowledge", "match_asset_owner", doc_type=self.doc_type, text=panel_text)["owner"]
        if not owner:
            owner, is_new = self._discover_owner(owner_text + "\n" + panel_text, path, map_pages, context)

        return Extraction(order_no=header["scheme_ref"], asset_owner=owner, owner_is_new=is_new, date_requested=header["date_requested"], scheme_ref=header["scheme_ref"],
                          extracted={"date_requested": _json_safe(header["date_requested"]), "scheme_reference": header["scheme_ref"], "asset_owner": owner})

    @staticmethod
    def _merge(first: dict, second: dict) -> dict:
        return {k: first[k] or second[k] for k in first}

    def _discover_owner(self, text, path, map_pages, context: AgentContext):
        name = owner_from_statement(text)
        if not name and context.llm.available and map_pages:
            page = context.tools.call("pdf", "render_full_page_image", path=path, page=map_pages[0]["page"])
            from app.agents.llm import image_part  # local to keep the common path light
            answer, tokens = context.llm.ask_json(
                'Which company owns the network on this UK utility plan? Reply with JSON: {"owner": "name or null"}.',
                [{"type": "text", "text": text[:2500]}, image_part(page["image_base64"], "high")],
            )
            context.tokens_used += tokens
            name = answer.get("owner")
        if not name or re.fullmatch(r"null|none|unknown", str(name), re.I):
            return None, False
        result = context.tools.call("knowledge", "register_asset_owner", doc_type=self.doc_type, name=name)
        return result["name"], bool(result["inserted"])


class WaterExtractor(PlanExtractor):
    doc_type = "WATER"

    def extract(self, document, pages, context) -> Extraction:
        return self._common(document, pages, context)


class MapQuestionExtractor(PlanExtractor):
    """Adds the questionnaire: every map page is scanned, then answers are resolved."""

    ocr_map = False

    def extract(self, document, pages, context) -> Extraction:
        result = self._common(document, pages, context)
        definitions = context.repos.questions.definitions(doc_type=self.doc_type)
        map_pages = [p["page"] for p in pages if p["kind"] == "MAP"]
        signals = self._signals(definitions)
        tools = context.tools
        path = document["temp_path"]

        scans = [tools.call("pdf", "scan_map_page", path=path, page=page, signals=signals, ocr_map=self.ocr_map) for page in map_pages]
        evidence = [e for scan in scans for e in scan["evidence"]]
        evidence += self._derived_evidence(scans, context)

        opinions, model_used = self._model_opinions(document["id"], path, definitions, scans, result.asset_owner, context, result.notes)
        min_confidence = context.llm.settings["min_vision_confidence"]
        result.questions = [
            resolve_question(d, evidence, opinions.get(d["question_key"], []), has_map=bool(map_pages), model_used=model_used, min_model_confidence=min_confidence)
            for d in definitions
        ]
        result.extracted["map_pages"] = map_pages
        result.extracted["ai_vision_used"] = model_used
        result.notes.append(f"Scanned {len(map_pages)} map page(s) of {len(pages)}. AI vision {'used' if model_used else 'not used'}.")
        return result

    def _signals(self, definitions: list[dict]) -> list[str]:
        wanted = {s for d in definitions for s in d["signals"]}
        wanted.discard(BUILT_UP)
        return sorted(wanted | self._extra_signals())

    def _extra_signals(self) -> set[str]:
        return set()

    def _derived_evidence(self, scans: list[dict], context: AgentContext) -> list[dict]:
        return []

    @staticmethod
    def _model_opinions(document_id, path, definitions, scans, owner, context: AgentContext, notes):
        opinions: dict[str, list[Opinion]] = {}
        if not (scans and context.llm.can_see_images):
            return opinions, False
        agent = VisionAgent(context)
        pages = scans[: context.llm.settings["max_vision_pages"]]
        completed = 0
        with sub_agent_run(context, document_id, VisionAgent.name) as run:
            for scan in pages:
                try:
                    for key, opinion in agent.assess_page(path, scan["page"], definitions, scan, owner):
                        opinions.setdefault(key, []).append(opinion)
                    completed += 1
                except Exception as exc:  # the scan result still stands if the model fails
                    log.warning("Vision failed on page %s: %s", scan["page"], exc)
                    notes.append(f"AI vision failed on page {scan['page']}: {exc}")
            run.summary = f"Assessed {completed} of {len(pages)} map page(s)."
            run.status = "SUCCESS" if completed else "FAILED"
        return opinions, completed > 0


class GasExtractor(MapQuestionExtractor):
    doc_type = "GAS"

    def _extra_signals(self) -> set[str]:
        return set(PIPE_SIGNALS)

    def _derived_evidence(self, scans, context) -> list[dict]:
        """A built-up map page showing no gas pipelines suggests private gas."""
        minimum = context.repos.settings.get("scan_profile")["built_up"]["min_ink_ratio"]
        derived = []
        for scan in scans:
            has_pipe = any(e["signal"] in PIPE_SIGNALS for e in scan["evidence"])
            if not has_pipe and scan["ink_ratio"] >= minimum:
                derived.append({"signal": BUILT_UP, "page": scan["page"], "length_pt": 0, "area_ratio": 0, "count": 1, "bbox": scan["map_box"], "detail": ""})
        return derived


class ElectricExtractor(MapQuestionExtractor):
    doc_type = "ELECTRIC"
    ocr_map = True  # voltage labels and embedded-network notes are often pictures


EXTRACTORS: dict[str, Extractor] = {
    "LSBUD": LsbudExtractor(),
    "GAS": GasExtractor(),
    "ELECTRIC": ElectricExtractor(),
    "WATER": WaterExtractor(),
}
