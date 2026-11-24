"""Validator agent: independent rules decide whether a document can move on.

Each rule is a small class. Adding a validation means adding a class to ``RULES``.
"""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from datetime import date

from app.agents.base import AgentContext, AgentResult, DocumentAgent

PLAN_TYPES = ("GAS", "ELECTRIC", "WATER")
QUESTION_TYPES = ("GAS", "ELECTRIC")
ERROR, WARNING, INFO = "ERROR", "WARNING", "INFO"


@dataclass
class Facts:
    document: dict
    rules: dict
    upload: dict
    questions: list[dict]
    lsbud_owners: list[dict]


ORDER_GIVEN_BY_SOURCE = {"FOLDER", "MANUAL"}  # file name, or typed on the Upload Documents screen


def order_comes_from_pdf(document: dict) -> bool:
    """Folder and manual uploads arrive with an order number, and a user can assign one by hand."""
    return document["source_type"] not in ORDER_GIVEN_BY_SOURCE and not document["order_assigned"]


class Rule(ABC):
    @abstractmethod
    def check(self, facts: Facts) -> list[dict]: ...

    def issue(self, severity: str, message: str) -> dict:
        return {"rule": type(self).__name__, "severity": severity, "message": message}


class ClassificationConfidence(Rule):
    def check(self, facts):
        confidence = float(facts.document["classification_confidence"] or 0)
        if confidence < facts.rules["min_classification_confidence"]:
            return [self.issue(WARNING, f"Document type is uncertain ({confidence:.0%}). Please confirm it is a {facts.document['doc_type']} document.")]
        return []


class OrderNumberPresent(Rule):
    def check(self, facts):
        return [] if facts.document["order_no"] else [self.issue(ERROR, "No order number: Scheme/Reference was not found in this PDF. Assign one from the Dashboard.")]


class RequiredFields(Rule):
    def check(self, facts):
        document, rules = facts.document, facts.rules
        if document["doc_type"] not in PLAN_TYPES:
            return []
        issues = []
        if rules["require_date_requested"] and not document["date_requested"]:
            issues.append(self.issue(ERROR, "Date Requested was not found on the plan."))
        if rules["require_asset_owner"] and not document["asset_owner"]:
            issues.append(self.issue(ERROR, "Asset owner could not be identified."))
        if rules["require_scheme_ref"] and not document["scheme_ref"] and order_comes_from_pdf(document):
            issues.append(self.issue(ERROR, "Scheme/Reference is not printed on this plan."))
        return issues


class NewAssetOwner(Rule):
    def check(self, facts):
        if facts.document["asset_owner_is_new"]:
            return [self.issue(INFO, f"New asset owner added to the meta table: {facts.document['asset_owner']}.")]
        return []


class SchemeMatchesOrder(Rule):
    def check(self, facts):
        document = facts.document
        manual = document["source_type"] == "MANUAL"  # the user typed the order, so it must agree with the plan
        if not (order_comes_from_pdf(document) or manual):
            return []
        if facts.rules["check_scheme_matches_order"] and document["scheme_ref"] and document["order_no"] and document["scheme_ref"] != document["order_no"]:
            entered = " entered at manual upload. Delete it and upload the right document" if manual else ""
            return [self.issue(ERROR, f"Plan reference {document['scheme_ref']} does not match order {document['order_no']}{entered}.")]
        return []


class PlanAge(Rule):
    def check(self, facts):
        requested, limit = facts.document["date_requested"], facts.rules["max_plan_age_days"]
        if facts.document["doc_type"] in PLAN_TYPES and requested and (date.today() - requested).days > limit:
            return [self.issue(WARNING, f"Plan was requested {(date.today() - requested).days} days ago, beyond the {limit}-day validity.")]
        return []


def _comparable(name: str) -> str:
    return name.lower().replace("&", "and")


class OwnerListedInLsbud(Rule):
    def check(self, facts):
        document = facts.document
        if not (facts.rules["check_owner_in_lsbud"] and document["doc_type"] in PLAN_TYPES and document["asset_owner"] and facts.lsbud_owners):
            return []
        owner = _comparable(document["asset_owner"])
        listed = [_comparable(row["asset_owner"]) for row in facts.lsbud_owners]
        if any(owner in name or name in owner for name in listed):
            return []
        return [self.issue(INFO, f"{document['asset_owner']} is not in this order's list of affected LSBUD members.")]


class MapPagePresent(Rule):
    def check(self, facts):
        if facts.rules["require_map_page"] and facts.document["doc_type"] in QUESTION_TYPES and not any(p["kind"] == "MAP" for p in facts.document["page_map"]):
            return [self.issue(ERROR, "No map page was found, so the questions could not be answered.")]
        return []


class QuestionConfidence(Rule):
    def check(self, facts):
        minimum = facts.rules["min_question_confidence"]
        unsure = [q for q in facts.questions if q["scan_answer"] == "Unknown" or float(q["confidence"]) < minimum]
        if not unsure:
            return []
        # Without a reviewer in the loop, an uncertain answer has to stop the document.
        severity = WARNING if facts.upload["require_confirmation"] else ERROR
        return [self.issue(severity, f"Needs review: {q['question']} ({float(q['confidence']):.0%} confidence)") for q in unsure]


RULES: list[Rule] = [
    ClassificationConfidence(), OrderNumberPresent(), RequiredFields(), NewAssetOwner(), SchemeMatchesOrder(),
    PlanAge(), OwnerListedInLsbud(), MapPagePresent(), QuestionConfidence(),
]


class ValidatorAgent(DocumentAgent):
    name = "Validator"
    handles_stage = "ANALYZED"

    def run(self, document: dict, context: AgentContext) -> AgentResult:
        repos = context.repos
        context.tools.note("Running the validation rules")
        document = repos.documents.get(document["id"])
        rules = repos.settings.get("validation_rules")
        upload = repos.settings.get("upload_settings")
        questions = repos.questions.for_document(document["id"])
        owners = repos.orders.lsbud_owners(document["order_no"]) if document["order_no"] else []
        facts = Facts(document, rules, upload, questions, owners)

        issues = [issue for rule in RULES for issue in rule.check(facts)]
        errors = sum(i["severity"] == ERROR for i in issues)
        warnings = sum(i["severity"] == WARNING for i in issues)
        status = "FAILED" if errors else "WARNING" if warnings else "PASSED"
        confirmation, upload_status = self._next_states(status, questions, upload)
        repos.documents.set_validation(document_id=document["id"], rows=issues, status=status, confirmation=confirmation, upload=upload_status)
        return AgentResult("DONE", f"{status}: {errors} error(s), {warnings} warning(s). Confirmation {confirmation}, upload {upload_status}.", {"issues": issues}, "FAILED" if errors else "SUCCESS")

    @staticmethod
    def _next_states(status: str, questions: list[dict], upload: dict) -> tuple[str, str]:
        if not questions:
            return "NOT_REQUIRED", "NOT_READY" if status == "FAILED" else "READY"
        if all(q["user_decision"] for q in questions):
            return "CONFIRMED", "NOT_READY" if status == "FAILED" else "READY"
        if upload["require_confirmation"]:
            return "PENDING", "NOT_READY"
        return "NOT_REQUIRED", "NOT_READY" if status == "FAILED" else "READY"
