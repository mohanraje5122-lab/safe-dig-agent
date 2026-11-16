"""Knowledge MCP server: asset-owner tables and reviewer corrections."""
from __future__ import annotations

import re

from mcp.server.fastmcp import FastMCP

from app.mcp_servers.runtime import repos

server = FastMCP("safedig-knowledge")
ASSET_TYPES = {"LSBUD": None, "GAS": "Gas", "ELECTRIC": "Electricity", "WATER": "Water"}


def _mentions(term: str, text: str) -> int:
    """Short aliases such as SGN must match exactly, in capitals, to avoid noise."""
    flags = 0 if len(term) <= 4 else re.I
    return len(re.findall(rf"(?<![A-Za-z]){re.escape(term)}(?![A-Za-z])", text, flags))


@server.tool()
def list_asset_owners(doc_type: str) -> dict:
    """List the known asset owners for LSBUD, GAS, ELECTRIC or WATER."""
    return {"owners": [{"name": o["name"], "aliases": o["aliases"], "asset_type": o["asset_type"]} for o in repos().owners.list(doc_type) if o["is_active"]]}


@server.tool()
def match_asset_owner(doc_type: str, text: str) -> dict:
    """Find which known owner a document's text refers to, by most mentions."""
    text = re.sub(r"\s+", " ", text)
    best, best_score = None, 0
    for owner in repos().owners.list(doc_type):
        if not owner["is_active"]:
            continue
        score = sum(_mentions(term, text) * max(len(term), 4) for term in [owner["name"], *owner["aliases"]])
        if score > best_score:
            best, best_score = owner["name"], score
    return {"owner": best, "score": best_score}


@server.tool()
def register_asset_owner(doc_type: str, name: str) -> dict:
    """Add an owner found in a document that is not yet in the meta table."""
    clean = re.sub(r"\s+", " ", name).strip(" .,:;")
    if len(clean) < 2 or len(clean) > 120:
        return {"inserted": False, "name": None}
    return {"inserted": repos().owners.learn(doc_type, clean, ASSET_TYPES.get(doc_type.upper())), "name": clean}


@server.tool()
def recent_corrections(question_key: str, asset_owner: str | None = None, limit: int = 8) -> dict:
    """Return reviewer corrections for a question, same owner first."""
    rows = repos().questions.feedback(question_key, asset_owner, limit)
    return {"corrections": [
        {"scan_answer": r["scan_answer"], "correct_answer": r["correct_answer"], "comment": r["comment"], "page": r["page"], "asset_owner": r["asset_owner"]}
        for r in rows
    ]}


if __name__ == "__main__":
    server.run()
