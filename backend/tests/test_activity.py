"""Live progress reporting and the rules for an order number a user assigned."""
from __future__ import annotations

from app.agents.activity import describe_tool, progress_reporter
from app.agents.base import ToolBelt
from app.agents.validator import Facts, RequiredFields, SchemeMatchesOrder
from app.api.routers.orders import _ORDER_NUMBER
from app.core.defaults import DEFAULTS

RULES = DEFAULTS["validation_rules"]


def facts(**overrides) -> Facts:
    document = {"doc_type": "WATER", "date_requested": "2026-11-09", "asset_owner": "Thames Water", "scheme_ref": None, "order_no": "5003659058", "source_type": "EMAIL", "order_assigned": False, **overrides}
    return Facts(document, {**RULES, "require_scheme_ref": True, "check_scheme_matches_order": True}, {}, [], [])


def test_email_plan_without_a_reference_fails():
    assert [i["severity"] for i in RequiredFields().check(facts())] == ["ERROR"]


def test_user_assigned_order_does_not_need_a_printed_reference():
    assert RequiredFields().check(facts(order_assigned=True)) == []


def test_user_assigned_order_is_not_compared_with_the_pdf():
    assert SchemeMatchesOrder().check(facts(order_assigned=True, scheme_ref="1234567")) == []
    assert SchemeMatchesOrder().check(facts(scheme_ref="1234567"))


def test_order_number_shape():
    assert _ORDER_NUMBER.match("5003659058") and _ORDER_NUMBER.match("AB-1234")
    assert not _ORDER_NUMBER.match("../../x") and not _ORDER_NUMBER.match("12") and not _ORDER_NUMBER.match("a/b")


def test_tool_is_described_in_plain_words():
    assert describe_tool("pdf", "scan_map_page", {"page": 3}) == "Scanning map page 3 for coloured pipes and cables"


def test_unknown_tool_falls_back_to_its_name():
    assert describe_tool("pdf", "new_tool", {}) == "pdf.new_tool"


def test_tool_belt_reports_each_call():
    class Hub:
        def call(self, server, tool, arguments):
            return {"ok": True}

    seen = []
    belt = ToolBelt(Hub())
    belt.watcher = lambda action, tool, calls: seen.append((tool, calls))
    belt.call("pdf", "inspect_pdf", path="a")
    belt.note("Waiting for the model")
    assert seen == [("pdf.inspect_pdf", 1), (None, 1)]


def test_a_reporting_failure_cannot_stop_the_agent():
    class Runs:
        def progress(self, *args):
            raise RuntimeError("database unavailable")

    class Repos:
        runs = Runs()

    progress_reporter(Repos(), [1])("Working", None, 1)  # must not raise
