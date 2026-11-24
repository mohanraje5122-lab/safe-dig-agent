"""Manual upload: order number check, duplicate check, owner, delete and pipeline entry."""
import io
from pathlib import Path
from types import SimpleNamespace

import pymupdf
import pytest

from app.agents.validator import Facts, SchemeMatchesOrder, order_comes_from_pdf
from app.services.manual_upload import ManualUploadRejected, ManualUploadRequest, ManualUploadService, Person, sender_label
from app.services.order_number import PdfOrderNumberReader, normalise_order_no, order_like

ME = Person(id="u-1", full_name="Mohan Raj", user_code="MR01")
OTHER_USER = Person(id="u-2", full_name="Priya K", user_code="PK02")


def _pdf(path: Path, pages: list[str]) -> Path:
    document = pymupdf.open()
    for text in pages:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    document.save(path)
    return path


class FakeFiles:
    def __init__(self, tmp: Path, valid=True, pages=2):
        self.tmp, self.valid, self.pages = tmp, valid, pages
        self.discarded = []

    def quarantine(self, stream, original_name, max_bytes):
        data = stream.read()
        if len(data) > max_bytes:
            raise ManualUploadRejected("TOO_LARGE", "too large")
        path = self.tmp / "q.pdf"
        path.write_bytes(data)
        return path, len(data)

    def inspect(self, path): return {"valid": self.valid, "reason": "PDF is password protected.", "pages": self.pages}
    def sha256(self, path): return "abc"
    def store(self, path, original_name, order_no): return str(path)
    def discard(self, path): self.discarded.append(path)


class FakeReader:
    def __init__(self, printed): self.printed = printed
    def read(self, path): return self.printed


class FakeLog:
    def __init__(self): self.ok, self.refused, self.removed = [], [], []
    def accepted(self, request, size, result): self.ok.append(result)
    def rejected(self, request, size, rejection): self.refused.append(rejection.code)
    def deleted(self, actor, document): self.removed.append(document["id"])


def _service(tmp_path, printed=None, duplicate=False, valid=True, max_mb=60, deletable=None):
    created = []
    repos = SimpleNamespace(
        settings=SimpleNamespace(get=lambda key: {"max_attachment_mb": max_mb}),
        documents=SimpleNamespace(is_duplicate=lambda sha, order: duplicate, create=lambda **kw: created.append(kw) or "doc-1"),
        manual_uploads=SimpleNamespace(delete_document=lambda **kw: deletable),
    )
    files, log = FakeFiles(tmp_path, valid=valid), FakeLog()
    return ManualUploadService(repos, files=files, reader=FakeReader(printed), log=log), files, log, created


def _request(order_no="5003659058", name="water.pdf", owner=ME):
    return ManualUploadRequest(original_name=name, order_no=order_no, document_name=None, owner=owner, actor=ME)


def test_no_printed_number_uses_the_entered_one(tmp_path):
    service, _, log, created = _service(tmp_path, printed=None)
    result = service.upload(_request(), io.BytesIO(b"%PDF-1"))
    assert result.order_no == "5003659058" and result.printed_order_no is None
    assert created[0]["source_type"] == "MANUAL" and created[0]["owner_user_id"] == "u-1" and len(log.ok) == 1
    assert "doc_type" not in created[0]  # the Classifier decides the type


def test_matching_printed_number_continues(tmp_path):
    service, _, log, created = _service(tmp_path, printed=" 5003659058 ")
    service.upload(_request(), io.BytesIO(b"%PDF-1"))
    assert created and log.ok


def test_different_printed_number_is_refused_and_reported(tmp_path):
    service, files, log, created = _service(tmp_path, printed="5003658625")
    with pytest.raises(ManualUploadRejected) as caught:
        service.upload(_request(order_no="5003502928"), io.BytesIO(b"%PDF-1"))
    assert caught.value.code == "ORDER_MISMATCH" and caught.value.printed_order_no == "5003658625"
    assert "5003658625" in caught.value.message and "5003502928" in caught.value.message
    assert not created and log.refused == ["ORDER_MISMATCH"] and files.discarded


def test_duplicate_file_for_the_order_is_refused(tmp_path):
    service, _, _, created = _service(tmp_path, duplicate=True)
    with pytest.raises(ManualUploadRejected) as caught:
        service.upload(_request(), io.BytesIO(b"%PDF-1"))
    assert caught.value.code == "DUPLICATE" and caught.value.outcome == "DUPLICATE" and not created


@pytest.mark.parametrize("request_args, code", [({"order_no": "a b"}, "INVALID_ORDER_NO"), ({"name": "plan.docx"}, "NOT_PDF")])
def test_bad_requests_are_refused_and_logged(tmp_path, request_args, code):
    service, _, log, created = _service(tmp_path)
    with pytest.raises(ManualUploadRejected):
        service.upload(_request(**request_args), io.BytesIO(b"%PDF-1"))
    assert log.refused == [code] and not created


def test_invalid_pdf_and_size_limit_are_refused(tmp_path):
    service, files, log, _ = _service(tmp_path, valid=False)
    with pytest.raises(ManualUploadRejected):
        service.upload(_request(), io.BytesIO(b"%PDF-1"))
    assert log.refused == ["INVALID_PDF"] and files.discarded
    service, _, log, _ = _service(tmp_path, max_mb=0)
    with pytest.raises(ManualUploadRejected):
        service.upload(_request(), io.BytesIO(b"%PDF-1"))
    assert log.refused == ["TOO_LARGE"]


def test_upload_for_another_user_records_both(tmp_path):
    service, _, _, created = _service(tmp_path)
    request = _request(owner=OTHER_USER)
    service.upload(request, io.BytesIO(b"%PDF-1"))
    assert created[0]["owner_user_id"] == "u-2" and created[0]["receiver"] == "PK02"
    assert sender_label(request) == "Manual upload: Priya K (by Mohan Raj)"
    assert sender_label(_request()) == "Manual upload: Mohan Raj"


def test_delete_removes_the_file_and_logs(tmp_path):
    stored = tmp_path / "stored.pdf"
    stored.write_bytes(b"x")
    service, _, log, _ = _service(tmp_path, deletable={"id": "doc-1", "order_no": "1", "original_name": "a.pdf", "temp_path": str(stored)})
    service.delete("doc-1", ME, None)
    assert not stored.exists() and log.removed == ["doc-1"]


def test_delete_is_refused_when_not_allowed(tmp_path):
    service, _, log, _ = _service(tmp_path, deletable=None)
    with pytest.raises(ManualUploadRejected) as caught:
        service.delete("doc-1", ME, "u-1")
    assert caught.value.code == "NOT_DELETABLE" and not log.removed


def test_reader_finds_a_reference_beyond_the_first_pages(tmp_path):
    """The reported case: pages 1-3 are scans, the reference is in page 4's text layer."""
    path = _pdf(tmp_path / "water.pdf", ["", "", "", "Your plan  Scheme/Reference: 5003658625", ""])
    assert PdfOrderNumberReader().read(str(path)) == "5003658625"


def test_reader_ignores_the_label_inside_a_sentence(tmp_path):
    """The reported case: "Scheme/Reference of ..." gave "of" as the order number."""
    path = _pdf(tmp_path / "letter.pdf", ["Please quote the Scheme/Reference of this letter", "Scheme/Reference: 5003658625"])
    assert PdfOrderNumberReader().read(str(path)) == "5003658625"
    only_sentence = _pdf(tmp_path / "sentence.pdf", ["Please quote the Scheme/Reference of this letter"])
    assert PdfOrderNumberReader().read(str(only_sentence)) is None


def test_order_like_accepts_only_numbers_with_digits():
    assert order_like("5003658625 extra") == "5003658625" and order_like("of this") is None and order_like("AB-12") == "AB-12" and order_like("") is None


def test_reader_returns_none_without_a_reference(tmp_path):
    assert PdfOrderNumberReader().read(str(_pdf(tmp_path / "b.pdf", ["Water plan with no reference"]))) is None


def test_order_numbers_compare_without_case_or_spaces():
    assert normalise_order_no(" ab-12 34 ") == normalise_order_no("AB-1234")


def _scheme_issues(document):
    facts = Facts({"order_assigned": False, **document}, {"check_scheme_matches_order": True}, {}, [], [])
    return SchemeMatchesOrder().check(facts)


def test_validator_flags_a_manual_upload_whose_plan_has_another_order():
    assert _scheme_issues({"source_type": "MANUAL", "scheme_ref": "5003658625", "order_no": "5003502928"})
    assert not _scheme_issues({"source_type": "MANUAL", "scheme_ref": "5003502928", "order_no": "5003502928"})
    assert not _scheme_issues({"source_type": "FOLDER", "scheme_ref": "5003658625", "order_no": "5003502928"})


def test_manual_upload_order_is_not_expected_in_the_pdf():
    assert not order_comes_from_pdf({"source_type": "MANUAL", "order_assigned": False})
    assert order_comes_from_pdf({"source_type": "EMAIL", "order_assigned": False})
