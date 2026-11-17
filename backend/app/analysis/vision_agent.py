"""The agentic part of the analyst: a bounded tool loop over one map page.

The model sees the map (never the legend or letter pages), the scanner's
measurements and past reviewer corrections. It may zoom or OCR through MCP tools
up to a call limit, then must return JSON. File paths are bound here, so the
model can only act on the page it was given.
"""
from __future__ import annotations

import json
import logging

from app.agents.base import AgentContext
from app.agents.llm import assistant_turn, image_part
from app.analysis.resolver import Opinion

log = logging.getLogger(__name__)
_MODEL_TOOLS = {"zoom_map_region", "ocr_map_region"}
_BOUND_ARGUMENTS = {"path", "page", "dpi"}

_SYSTEM = """You inspect UK utility plans for an excavation safety team.
You are given one MAP image. Answer each question from what is drawn inside the map.
Rules:
- The magenta dashed circle or polygon is the dig site boundary. It is never a pipe or cable.
- Ignore legends, title blocks, notices and letters.
- Pale grey or brown lines are buildings, roads and boundaries, not assets.
- If a detail is too small to read, use a tool to zoom before answering.
- Answer "Unknown" only if the map is truly unreadable.
Finish with JSON only:
{"answers":[{"question_key":"...","answer":"Yes|No|Unknown","confidence":0.0-1.0,"reason":"what you saw and where","region":[x0,y0,x1,y1]}]}
region holds 0-1 fractions of the map image, or [] when the answer is No."""


class VisionAgent:
    name = "AI Vision Agent"

    def __init__(self, context: AgentContext):
        self.context = context
        self.settings = context.llm.settings

    def _tool_schemas(self) -> list[dict]:
        schemas = []
        for spec in self.context.tools.hub.tools("pdf"):
            if spec.name not in _MODEL_TOOLS:
                continue
            properties = {k: v for k, v in spec.input_schema.get("properties", {}).items() if k not in _BOUND_ARGUMENTS}
            required = [r for r in spec.input_schema.get("required", []) if r not in _BOUND_ARGUMENTS]
            schemas.append({"type": "function", "function": {"name": spec.name, "description": spec.description, "parameters": {"type": "object", "properties": properties, "required": required}}})
        return schemas

    def _question_block(self, definitions: list[dict], asset_owner: str | None) -> str:
        lines = []
        for definition in definitions:
            lines.append(f"- {definition['question_key']}: {definition['question']}\n  Look for: {definition['guidance']}")
            corrections = self.context.tools.call("knowledge", "recent_corrections", question_key=definition["question_key"], asset_owner=asset_owner, limit=self.settings["feedback_examples"])["corrections"]
            for item in corrections:
                lines.append(f"  Past reviewer correction: the scan said {item['scan_answer']}, the right answer was {item['correct_answer']}. Reviewer note: {item['comment']}")
        return "\n".join(lines)

    def assess_page(self, path: str, page: int, definitions: list[dict], scan: dict, asset_owner: str | None) -> list[tuple[str, Opinion]]:
        tools = self.context.tools
        image = tools.call("pdf", "render_map_image", path=path, page=page)["image_base64"]
        findings = [{"signal": e["signal"], "detail": e["detail"], "length_pt": e["length_pt"]} for e in scan["evidence"]] or "nothing detected"
        text = f"Asset owner: {asset_owner or 'unknown'}\nPage {page}.\nAutomatic colour scan of this map: {json.dumps(findings)}\n\nQuestions:\n{self._question_block(definitions, asset_owner)}"
        messages: list[dict] = [{"role": "system", "content": _SYSTEM}, {"role": "user", "content": [{"type": "text", "text": text}, image_part(image)]}]
        schemas = self._tool_schemas()
        limit = self.settings["max_tool_calls"]

        for used in range(limit + 1):
            tools.note(f"AI model is reading map page {page}")
            # On the last turn tools are withdrawn, which forces a final answer.
            reply = self.context.llm.chat(messages, tools=schemas if used < limit else None)
            self.context.tokens_used += reply.tokens
            message = reply.message
            if not message.tool_calls:
                return self._parse(message.content or "", page)
            messages.append(assistant_turn(message))
            follow_up: list[dict] = []
            for call in message.tool_calls:
                content, picture = self._run_tool(path, page, call.function.name, call.function.arguments)
                messages.append({"role": "tool", "tool_call_id": call.id, "content": content})
                if picture:
                    follow_up.append(image_part(picture))
            if follow_up:
                # Tool messages cannot carry images, so zoomed crops follow as a user turn.
                messages.append({"role": "user", "content": [{"type": "text", "text": "Requested zoomed view:"}, *follow_up]})
        return []

    def _run_tool(self, path: str, page: int, name: str, raw_arguments: str) -> tuple[str, str | None]:
        if name not in _MODEL_TOOLS:
            return f"Tool {name} is not available.", None
        try:
            arguments = {k: v for k, v in json.loads(raw_arguments or "{}").items() if k not in _BOUND_ARGUMENTS}
            result = self.context.tools.call("pdf", name, path=path, page=page, **arguments)
        except Exception as exc:  # the model can recover from a bad call, so tell it
            return f"Tool failed: {exc}", None
        if "image_base64" in result:
            return "Zoomed image follows.", result["image_base64"]
        return result.get("text", "") or "No text found.", None

    @staticmethod
    def _parse(content: str, page: int) -> list[tuple[str, Opinion]]:
        start, end = content.find("{"), content.rfind("}")
        if start < 0 or end <= start:
            log.warning("Vision agent returned no JSON on page %s", page)
            return []
        try:
            answers = json.loads(content[start: end + 1]).get("answers", [])
            return [
                (a["question_key"], Opinion(str(a.get("answer", "Unknown")), float(a.get("confidence", 0)), str(a.get("reason", ""))[:500], page, a.get("region") or []))
                for a in answers if a.get("question_key")
            ]
        except (ValueError, TypeError, KeyError):
            log.warning("Vision agent returned malformed JSON on page %s", page)
            return []
