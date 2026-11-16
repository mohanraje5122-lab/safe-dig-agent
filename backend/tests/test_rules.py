"""Unit tests for the pure decision logic. No database or sample files are needed."""
from __future__ import annotations

from email.message import EmailMessage

from app.agents.classifier import decide, definitive_type, score_by_content, score_by_name
from app.agents.intake import MailScreen
from app.analysis.fields import parse_affected_members, parse_date, plan_header
from app.analysis.resolver import Opinion, resolve_question
from app.core.defaults import DEFAULTS
from app.mcp_servers.mail_providers import html_to_text, parse_message

RULES = DEFAULTS["intake_rules"]
CLASSIFIER = DEFAULTS["classifier_rules"]
DEFINITION = {"question_key": "q", "question": "Q?", "signals": ["gas_hp_amber"], "needs_vision": False, "triggers_htp": True, "sort_order": 1}
VISION_DEFINITION = {**DEFINITION, "needs_vision": True}


def mail(**overrides):
    base = {"subject": "Safe Dig plan", "body": "Your ref: 5003659058", "sender": "plans@lsbud.co.uk", "attachments": [{"name": "a.pdf"}], "auth_results": "", "spam_flag": "", "recipients": []}
    return {**base, **overrides}


def resolve(definition=DEFINITION, evidence=(), opinions=(), has_map=True, model_used=False):
    return resolve_question(definition, list(evidence), list(opinions), has_map=has_map, model_used=model_used, min_model_confidence=0.6)


def test_subject_accepts_both_spellings():
    screen = MailScreen(RULES)
    assert screen.relevant(mail(subject="SafeDig response")).accepted
    assert screen.relevant(mail(subject="RE: safe dig")).accepted
    assert not screen.relevant(mail(subject="Team lunch")).accepted


def test_mail_without_attachments_is_ignored():
    assert not MailScreen(RULES).relevant(mail(attachments=[])).accepted


def test_failed_dmarc_is_spam():
    assert not MailScreen(RULES).spam(mail(auth_results="spf=pass; dmarc=fail")).accepted


def test_blocked_phrase_is_spam():
    assert not MailScreen(RULES).spam(mail(body="You have won a prize")).accepted


def test_html_email_becomes_readable_text():
    text = html_to_text("<html><head><style>p{color:red}</style></head><body><p>Hello&nbsp;team</p><script>x()</script><p>Plan <b>attached</b></p></body></html>")
    assert "color" not in text and "x()" not in text
    assert text.split("\n") == ["Hello team", "Plan attached"]


def test_mail_date_is_captured_and_a_bad_one_is_ignored():
    def raw(date):
        message = EmailMessage()
        message["Subject"] = "SafeDig"
        message["Date"] = date
        message.set_content("Body")
        return message.as_bytes()
    assert parse_message(raw("Mon, 09 Nov 2026 10:30:00 +0000"), "r").sent_at.startswith("2026-11-09T10:30:00")
    assert parse_message(raw("not a date"), "r").sent_at is None


def test_mime_message_parsing():
    message = EmailMessage()
    message["Subject"] = "SafeDig"
    message["From"] = "Line Search <plans@lsbud.co.uk>"
    message["To"] = "kajal@telent.com"
    message.set_content("Your ref: 5003659058")
    message.add_attachment(b"%PDF-1.4", maintype="application", subtype="pdf", filename="Gas.pdf")
    parsed = parse_message(message.as_bytes(), "imap:1")
    assert parsed.sender == "plans@lsbud.co.uk" and parsed.recipients == ["kajal@telent.com"]
    assert parsed.attachments[0].name == "Gas.pdf" and parsed.attachments[0].content == b"%PDF-1.4"


def test_classifier_reads_camel_case_names():
    assert score_by_name("CadentGas.pdf", CLASSIFIER)["GAS"] > 0


def test_classifier_does_not_match_gas_inside_other_words():
    assert score_by_name("Pegasus report.pdf", CLASSIFIER)["GAS"] == 0


def test_name_and_content_agreeing_is_confident():
    names = score_by_name("Water.pdf", CLASSIFIER)
    content = score_by_content("Clean Water Plan with a Trunk Main", CLASSIFIER)
    assert decide(names, content)[:2] == ("WATER", 0.97)


def test_lsbud_wording_beats_lists_of_other_companies():
    text = "Enquiry Confirmation. Affected LSBUD members. UK Power Networks, Electricity North West, electricity transmission, electric power distribution"
    assert definitive_type(text, CLASSIFIER)[0] == "LSBUD"


def test_label_word_is_not_a_reference():
    assert plan_header("Scheme/Reference Search location XY=1")["scheme_ref"] is None


def test_uncertain_conflict_has_low_confidence():
    names = score_by_name("Gas.pdf", CLASSIFIER)
    content = score_by_content("clean water plan, trunk main", CLASSIFIER)
    doc_type, confidence, _ = decide(names, content)
    assert doc_type == "WATER" and confidence < CLASSIFIER["min_confidence"]


def test_plan_header_with_ocr_spacing():
    header = plan_header("Date Requested: 29/09/2026\nJob Reference: 1\nYour Scheme/Reference:\n5003658625")
    assert header["scheme_ref"] == "5003658625" and header["date_requested"].isoformat() == "2026-09-29"


def _line(y, *cells):
    return [[x, y, x + 20, y + 8, text] for x, text in cells]


def _table(*body):
    heading = _line(90, (40, "Affected"), (90, "LSBUD"), (140, "members"))
    header = _line(100, (40, "Asset"), (70, "Owner"), (200, "Phone/Email"), (300, "Emergency"), (350, "Only"), (420, "Status"))
    return [[word for line in (heading, header, *body) for word in line]]


def test_wrapped_owner_joins_nearest_row_when_status_is_on_last_line():
    rows = parse_affected_members(_table(
        _line(120, (40, "SSE"), (200, "0173"), (300, "0800"), (420, "Await")),
        _line(138, (40, "TfL"), (70, "Cables")),
        _line(146, (40, "Trackside"), (420, "Await")),
    ))
    assert [r["asset_owner"] for r in rows] == ["SSE", "TfL Cables Trackside"]


def test_wrapped_owner_joins_nearest_row_when_status_is_on_first_line():
    rows = parse_affected_members(_table(
        _line(120, (40, "Long"), (200, "0173"), (420, "Await")),
        _line(128, (40, "Name")),
        _line(146, (40, "Next"), (420, "Await")),
    ))
    assert [r["asset_owner"] for r in rows] == ["Long Name", "Next"]


def test_two_digit_year():
    assert parse_date("30/09/26").isoformat() == "2026-09-30"


def test_no_map_means_unknown():
    assert resolve(has_map=False)["scan_answer"] == "Unknown"


def test_scan_evidence_gives_yes():
    assert resolve(evidence=[{"signal": "gas_hp_amber", "page": 2, "detail": ""}])["scan_answer"] == "Yes"


def test_model_can_add_a_yes_the_scan_missed():
    result = resolve(opinions=[Opinion("Yes", 0.9, "amber line north", 1)], model_used=True)
    assert result["scan_answer"] == "Yes" and result["source"] == "AI"


def test_low_confidence_model_yes_is_not_enough():
    assert resolve(opinions=[Opinion("Yes", 0.3, "maybe", 1)], model_used=True)["scan_answer"] == "No"


def test_model_cannot_overturn_measured_evidence():
    result = resolve(evidence=[{"signal": "gas_hp_amber", "page": 1, "detail": ""}], opinions=[Opinion("No", 0.99, "none", 1)], model_used=True)
    assert result["scan_answer"] == "Yes"


def test_partial_check_without_vision_is_flagged_for_review():
    result = resolve(definition=VISION_DEFINITION)
    assert result["scan_answer"] == "No" and result["confidence"] < DEFAULTS["validation_rules"]["min_question_confidence"]
