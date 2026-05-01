from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Any

import httpx

from webwork_fh.models import RenderRequest, RenderResult, SubmitButton


class RendererUnavailable(RuntimeError):
    pass


@dataclass(slots=True)
class PGRenderer:
    endpoint: str = "http://localhost:3001/renderer/render-api"
    timeout: float = 15.0

    async def render(self, request: RenderRequest) -> RenderResult:
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(self.endpoint, data=request.form_fields())
                response.raise_for_status()
        except httpx.HTTPError as exc:
            return RenderResult(errors=[f"Renderer request failed: {exc}"])
        return normalize_renderer_response(response.json())


def normalize_renderer_response(data: dict[str, Any]) -> RenderResult:
    html = data.get("renderedHTML") or data.get("rendered_html") or {}
    resources = data.get("resources") or {}
    flags = data.get("flags") or {}

    buttons = []
    for button in html.get("submitButtons") or html.get("submit_buttons") or []:
        if isinstance(button, dict):
            buttons.append(SubmitButton(name=str(button.get("name", "")), value=str(button.get("value", ""))))

    errors: list[str] = []
    for key in ("error", "errors", "renderError", "render_error"):
        value = data.get(key)
        if isinstance(value, str) and value:
            errors.append(value)
        elif isinstance(value, list):
            errors.extend(str(item) for item in value if item)

    return RenderResult(
        problem_text=str(html.get("problemText") or html.get("problem_text") or ""),
        answer_template=str(html.get("answerTemplate") or html.get("answer_template") or ""),
        submit_buttons=buttons,
        score_summary=str(html.get("scoreSummary") or html.get("score_summary") or ""),
        flags=dict(flags),
        resources={
            "css": [str(src) for src in resources.get("css", [])],
            "js": [str(src) for src in resources.get("js", [])],
        },
        errors=errors,
    )


def score_from_result(result: RenderResult, default: float = 0.0) -> float:
    for key in ("score", "problem_score", "raw_score", "status"):
        if key in result.flags:
            return _clamped_float(result.flags[key], default)

    if result.score_summary:
        match = re.search(r"([0-9]+(?:\.[0-9]+)?)\s*/\s*([0-9]+(?:\.[0-9]+)?)", result.score_summary)
        if match:
            earned = float(match.group(1))
            possible = float(match.group(2))
            if possible > 0:
                return max(0.0, min(1.0, earned / possible))

    return default


def _clamped_float(value: Any, default: float) -> float:
    try:
        return max(0.0, min(1.0, float(value)))
    except (TypeError, ValueError):
        return default

