"""Mailbox access. IMAP and Microsoft Graph share one small interface."""
from __future__ import annotations

import base64
import email
import html
import imaplib
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from email.header import decode_header, make_header
from email.message import Message
from email.utils import getaddresses, parseaddr, parsedate_to_datetime

import httpx

LOOKBACK_DAYS = 0
_HTML_TAG = re.compile(r"<[^>]+>")
_HTML_HIDDEN = re.compile(r"<(style|script|head)\b.*?</\1\s*>", re.I | re.S)
_HTML_BREAK = re.compile(r"<(?:br|/p|/div|/tr|/li)\b[^>]*>", re.I)


@dataclass
class Attachment:
    name: str
    content: bytes


@dataclass
class MailMessage:
    ref: str
    subject: str
    sender: str
    recipients: list[str]
    body: str
    auth_results: str
    spam_flag: str
    attachments: list[Attachment] = field(default_factory=list)
    sent_at: str | None = None


def subject_filter(pattern: str | None):
    """``wanted(subject)`` for the configured Safe Dig subject pattern. No pattern takes every subject."""
    if not pattern:
        return lambda subject: True
    compiled = re.compile(pattern, re.I)
    return lambda subject: bool(compiled.search(subject or ""))


class MailProvider(ABC):
    @abstractmethod
    def fetch_recent(self, limit: int, skip, wanted=None) -> list[MailMessage]:
        """Return recent messages. ``skip(ref)`` avoids downloading seen mail.

        ``wanted(subject)`` is checked before a message is downloaded, so mail with another
        subject is never fetched, never stored and never logged.
        """

    @abstractmethod
    def test(self) -> str: ...


def _decode(value: str | None) -> str:
    return str(make_header(decode_header(value))) if value else ""


def _clean(text: str) -> str:
    """PostgreSQL text cannot hold NUL characters."""
    return text.replace("\x00", "")


def html_to_text(content: str) -> str:
    """Readable text from an HTML email. The result is only ever shown as plain text."""
    text = _HTML_HIDDEN.sub(" ", content)
    text = _HTML_BREAK.sub("\n", text)
    text = html.unescape(_HTML_TAG.sub(" ", text))
    lines = [re.sub(r"[ \t\xa0]+", " ", line).strip() for line in text.splitlines()]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def _sent_at(value: str | None) -> str | None:
    try:
        return parsedate_to_datetime(value).isoformat() if value else None
    except (TypeError, ValueError):
        return None


def parse_message(raw: bytes, ref: str) -> MailMessage:
    message: Message = email.message_from_bytes(raw)
    body_plain, body_html, attachments = "", "", []
    for part in message.walk():
        if part.is_multipart():
            continue
        filename = part.get_filename()
        payload = part.get_payload(decode=True) or b""
        if filename:
            attachments.append(Attachment(_decode(filename), payload))
        elif part.get_content_type() == "text/plain" and not body_plain:
            body_plain = payload.decode(part.get_content_charset() or "utf-8", "replace")
        elif part.get_content_type() == "text/html" and not body_html:
            body_html = payload.decode(part.get_content_charset() or "utf-8", "replace")
    recipients = [addr for _, addr in getaddresses(message.get_all("To", []) + message.get_all("Cc", [])) if addr]
    return MailMessage(
        ref=ref,
        subject=_clean(_decode(message.get("Subject"))),
        sender=parseaddr(_decode(message.get("From")))[1],
        recipients=recipients,
        body=_clean(body_plain or html_to_text(body_html)),
        auth_results=message.get("Authentication-Results", ""),
        spam_flag=message.get("X-Spam-Flag", ""),
        attachments=attachments,
        sent_at=_sent_at(message.get("Date")),
    )


class ImapProvider(MailProvider):
    def __init__(self, host: str, port: int, use_ssl: bool, username: str, password: str, folder: str):
        self.host, self.port, self.use_ssl = host, port or (993 if use_ssl else 143), use_ssl
        self.username, self.password, self.folder = username, password, folder or "INBOX"

    def _connect(self) -> imaplib.IMAP4:
        client = imaplib.IMAP4_SSL(self.host, self.port) if self.use_ssl else imaplib.IMAP4(self.host, self.port)
        client.login(self.username, self.password)
        # Read-only: reading here never changes the user's unread state.
        status, _ = client.select(f'"{self.folder}"', readonly=True)
        if status != "OK":
            raise RuntimeError(f"Cannot open mail folder {self.folder}")
        return client

    def test(self) -> str:
        client = self._connect()
        client.logout()
        return f"Connected to {self.host} and opened {self.folder}."

    def fetch_recent(self, limit: int, skip, wanted=None) -> list[MailMessage]:
        wanted = wanted or (lambda subject: True)
        client = self._connect()
        try:
            since = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%d-%b-%Y")
            _, data = client.uid("SEARCH", None, f"(SINCE {since})")
            uids = (data[0] or b"").split()
            messages: list[MailMessage] = []
            for uid in reversed(uids):
                ref = f"imap:{uid.decode()}"
                if skip(ref) or not wanted(self._subject(client, uid)):
                    continue
                _, parts = client.uid("FETCH", uid, "(BODY.PEEK[])")
                raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
                if raw:
                    messages.append(parse_message(raw, ref))
                if len(messages) >= limit:
                    break
            return messages
        finally:
            client.logout()

    @staticmethod
    def _subject(client: imaplib.IMAP4, uid: bytes) -> str:
        """Only the Subject header: cheap, and it leaves the message unread."""
        _, parts = client.uid("FETCH", uid, "(BODY.PEEK[HEADER.FIELDS (SUBJECT)])")
        raw = next((p[1] for p in parts if isinstance(p, tuple)), b"")
        return _clean(_decode(email.message_from_bytes(raw).get("Subject")))


class GraphProvider(MailProvider):
    """Microsoft 365 through Graph, using application credentials."""

    _GRAPH = "https://graph.microsoft.com/v1.0"

    def __init__(self, tenant_id: str, client_id: str, client_secret: str, mailbox: str, folder: str):
        self.tenant_id, self.client_id, self.client_secret = tenant_id, client_id, client_secret
        self.mailbox = mailbox
        self.folder = (folder or "inbox").lower()

    def _token(self, http: httpx.Client) -> str:
        response = http.post(
            f"https://login.microsoftonline.com/{self.tenant_id}/oauth2/v2.0/token",
            data={"grant_type": "client_credentials", "client_id": self.client_id, "client_secret": self.client_secret,
                  "scope": "https://graph.microsoft.com/.default"},
        )
        response.raise_for_status()
        return response.json()["access_token"]

    def test(self) -> str:
        with httpx.Client(timeout=30) as http:
            token = self._token(http)
            response = http.get(f"{self._GRAPH}/users/{self.mailbox}/mailFolders/{self.folder}", headers={"Authorization": f"Bearer {token}"})
            response.raise_for_status()
            return f"Connected to {self.mailbox}, folder {response.json().get('displayName')}."

    def fetch_recent(self, limit: int, skip, wanted=None) -> list[MailMessage]:
        wanted = wanted or (lambda subject: True)
        since = (datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
        with httpx.Client(timeout=120) as http:
            headers = {"Authorization": f"Bearer {self._token(http)}"}
            url = f"{self._GRAPH}/users/{self.mailbox}/mailFolders/{self.folder}/messages"
            params = {"$filter": f"receivedDateTime ge {since}", "$top": "50", "$orderby": "receivedDateTime desc",
                      "$select": "id,subject,from,toRecipients,ccRecipients,body,internetMessageHeaders,hasAttachments,receivedDateTime"}
            messages: list[MailMessage] = []
            while url and len(messages) < limit:
                response = http.get(url, headers=headers, params=params)
                response.raise_for_status()
                payload = response.json()
                for item in payload.get("value", []):
                    ref = f"graph:{item['id']}"
                    if skip(ref) or not wanted(item.get("subject") or ""):
                        continue
                    messages.append(self._convert(http, headers, item, ref))
                    if len(messages) >= limit:
                        break
                url, params = payload.get("@odata.nextLink"), None
            return messages

    def _convert(self, http: httpx.Client, headers: dict, item: dict, ref: str) -> MailMessage:
        internet = {h["name"].lower(): h["value"] for h in item.get("internetMessageHeaders") or []}
        attachments: list[Attachment] = []
        if item.get("hasAttachments"):
            response = http.get(f"{self._GRAPH}/users/{self.mailbox}/messages/{item['id']}/attachments", headers=headers)
            response.raise_for_status()
            for entry in response.json().get("value", []):
                if entry.get("contentBytes"):
                    attachments.append(Attachment(entry["name"], base64.b64decode(entry["contentBytes"])))
        body = item.get("body", {}).get("content", "")
        recipients = [r["emailAddress"]["address"] for r in (item.get("toRecipients") or []) + (item.get("ccRecipients") or [])]
        return MailMessage(
            ref=ref,
            subject=_clean(item.get("subject") or ""),
            sender=(item.get("from") or {}).get("emailAddress", {}).get("address", ""),
            recipients=recipients,
            body=_clean(html_to_text(body)),
            auth_results=internet.get("authentication-results", ""),
            spam_flag=internet.get("x-spam-flag", ""),
            attachments=attachments,
            sent_at=item.get("receivedDateTime"),
        )
