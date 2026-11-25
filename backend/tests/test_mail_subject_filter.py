"""Only mail with the Safe Dig subject is downloaded; other mail is never fetched or logged."""
from app.core.defaults import DEFAULTS
from app.mcp_servers.mail_providers import GraphProvider, subject_filter

SAFE_DIG = DEFAULTS["intake_rules"]["subject_regex"]


def test_subject_filter_uses_the_configured_pattern():
    wanted = subject_filter(SAFE_DIG)
    assert wanted("RE: Safe Dig plans for 5003658625") and wanted("SAFEDIG request")
    assert not wanted("Team lunch on Friday") and not wanted("")


def test_no_pattern_takes_every_subject():
    assert subject_filter(None)("anything") and subject_filter("")("anything")


class _Response:
    def __init__(self, payload): self.payload = payload
    def raise_for_status(self): pass
    def json(self): return self.payload


class _Http:
    """Graph lists two messages; only the Safe Dig one may be opened."""
    def __init__(self): self.opened = []
    def __enter__(self): return self
    def __exit__(self, *exc): pass
    def post(self, *args, **kwargs): return _Response({"access_token": "t"})

    def get(self, url, headers=None, params=None):
        if url.endswith("/attachments"):
            self.opened.append(url)
            return _Response({"value": []})
        return _Response({"value": [
            {"id": "1", "subject": "Safe Dig plans", "hasAttachments": True, "from": {"emailAddress": {"address": "a@x.com"}}},
            {"id": "2", "subject": "Newsletter", "hasAttachments": True, "from": {"emailAddress": {"address": "b@x.com"}}},
        ]})


def test_graph_skips_other_subjects_before_downloading(monkeypatch):
    http = _Http()
    monkeypatch.setattr("app.mcp_servers.mail_providers.httpx.Client", lambda **kw: http)
    messages = GraphProvider("t", "c", "s", "box@x.com", "inbox").fetch_recent(25, lambda ref: False, subject_filter(SAFE_DIG))
    assert [m.subject for m in messages] == ["Safe Dig plans"]
    assert len(http.opened) == 1 and "/messages/1/" in http.opened[0]
