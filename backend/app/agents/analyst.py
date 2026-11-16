"""PDF analyst agent: reads every page and fills in the document's facts."""
from __future__ import annotations

from app.agents.base import AgentContext, AgentResult, DocumentAgent, file_under_order, remove_if_already_received
from app.analysis.extractors import EXTRACTORS, Extraction
from app.analysis.fields import plan_header


class PdfAnalystAgent(DocumentAgent):
    name = "PDF Analyst"
    handles_stage = "CLASSIFIED"

    def run(self, document: dict, context: AgentContext) -> AgentResult:
        extractor = EXTRACTORS.get(document["doc_type"])
        document_id = document["id"]
        if extractor is None:
            return self._other_document(document, context)

        context.repos.documents.set_ocr_status(document_id, "PROCESSING")
        triage = context.tools.call("pdf", "triage_pages", path=document["temp_path"], stop_ocr_after_plan=document["doc_type"] == "WATER")
        pages = triage["pages"]
        result = extractor.extract(document, pages, context)

        page_map = [{"page": p["page"], "kind": p["kind"], "text_source": p["text_source"]} for p in pages]
        order_no = document["order_no"] or result.order_no
        if order_no and not document["order_no"] and remove_if_already_received(document, order_no, context):
            return AgentResult("DONE", f"Already received for order {order_no}. Removed as a duplicate.")
        context.repos.documents.set_analysis(
            id=document_id, order_no=order_no, asset_owner=result.asset_owner, owner_is_new=result.owner_is_new, date_requested=result.date_requested,
            scheme_ref=result.scheme_ref, extracted=result.extracted, page_map=page_map, ocr_status="COMPLETED", page_count=len(pages), owner_user_id=result.owner_user_id,
        )
        if order_no and not document["order_no"]:  # arrived without one, so it was filed under NoOrder
            file_under_order(document, order_no, context)
        self._save_details(document_id, order_no, result, context)

        kinds = ", ".join(f"{k}:{sum(p['kind'] == k for p in pages)}" for k in sorted({p["kind"] for p in pages}))
        yes = [q["question_key"] for q in result.questions if q["scan_answer"] == "Yes"]
        summary = f"Pages {kinds}. Owner: {result.asset_owner or 'not found'}. Ref: {result.scheme_ref or 'not found'}. {' '.join(result.notes)}"
        return AgentResult("ANALYZED", summary, {"yes_answers": yes, "ocr_pages": triage.get("ocr_pages", 0)})

    @staticmethod
    def _other_document(document: dict, context: AgentContext) -> AgentResult:
        """Not analysed, by design. An emailed one is only searched for the order number it must carry."""
        repos = context.repos
        repos.documents.set_ocr_status(document["id"], "NOT_REQUIRED")
        if document["order_no"]:
            return AgentResult("ANALYZED", "Other document: not read or scanned, by design.")
        triage = context.tools.call("pdf", "triage_pages", path=document["temp_path"], max_ocr_pages=2)
        order_no = plan_header("\n".join(p["text"] for p in triage["pages"]))["scheme_ref"]
        if not order_no:
            return AgentResult("ANALYZED", "Other document: no Scheme/Reference found.")
        if remove_if_already_received(document, order_no, context):
            return AgentResult("DONE", f"Already received for order {order_no}. Removed as a duplicate.")
        repos.documents.set_order(id=document["id"], order_no=order_no)
        file_under_order(document, order_no, context)
        return AgentResult("ANALYZED", f"Other document: read only for its order number, {order_no}.")

    @staticmethod
    def _save_details(document_id, order_no, result: Extraction, context: AgentContext) -> None:
        repos = context.repos
        if result.questions:
            repos.questions.replace(document_id, [{**q, "evidence": q["evidence"]} for q in result.questions])
            repos.questions.recompute_htp(document_id)
        if result.lsbud_rows is not None:
            repos.orders.replace_lsbud_owners(document_id, order_no, result.lsbud_rows)
            if order_no:
                repos.orders.record_lsbud_enquiry(order_no, result.extracted)
