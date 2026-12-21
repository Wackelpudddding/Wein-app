"""Etikett-Erkennung mit Claude.

Liest ein Foto vom Etikett aus und gibt Vorschläge für das Formular zurück.
Optional recherchiert Claude im Web (Trinkfenster, Rebsorten-Anteile, Verschluss).
Läuft nur, wenn ANTHROPIC_API_KEY gesetzt ist.
"""

from __future__ import annotations

import base64
import json
import os

MODEL = os.environ.get("CLAUDE_MODEL", "claude-opus-5-5")

LABEL_SCHEMA = {
    "type": "object",
    "properties": {
        "name": {"type": "string", "description": "Name des Weins ohne Weingut"},
        "producer": {"type": "string"},
        "vintage": {"type": ["integer", "null"]},
        "country": {"type": "string"},
        "region": {"type": "string"},
        "appellation": {"type": "string"},
        "color": {
            "type": "string",
            "enum": ["Rot", "Weiß", "Rosé", "Schaumwein", "Süßwein", "Orange", ""],
        },
        "sweetness": {
            "type": "string",
            "enum": ["trocken", "halbtrocken", "feinherb", "lieblich", "süß", ""],
        },
        "alcohol": {"type": ["number", "null"]},
        "size_ml": {"type": ["integer", "null"]},
        "closure": {
            "type": "string",
            "enum": [
                "Naturkorken", "Presskorken", "Kunststoffkorken",
                "Schraubverschluss", "Glasverschluss", "Kronkorken", "",
            ],
        },
        "grapes": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "name": {"type": "string"},
                    "percent": {"type": ["number", "null"]},
                },
                "required": ["name", "percent"],
                "additionalProperties": False,
            },
        },
        "drink_from": {"type": ["integer", "null"]},
        "drink_until": {"type": ["integer", "null"]},
        "notes": {
            "type": "string",
            "description": "Kurze Info zum Wein auf Deutsch, höchstens drei Sätze, mit Quelle falls recherchiert",
        },
        "confidence": {"type": "string", "enum": ["hoch", "mittel", "niedrig"]},
    },
    "required": [
        "name", "producer", "vintage", "country", "region", "appellation", "color",
        "sweetness", "alcohol", "size_ml", "closure", "grapes", "drink_from",
        "drink_until", "notes", "confidence",
    ],
    "additionalProperties": False,
}

PROMPT = """Du hilfst, einen Wein in eine private Kellerverwaltung einzutragen.
Lies das Etikett auf dem Foto aus. Trage nur ein, was du auf dem Etikett erkennst{research}.
Felder, die du nicht weißt, bleiben leer ("" oder null).
Rebsorten mit deutschem Namen, wenn es einen gibt (z. B. Spätburgunder statt Pinot Noir bei deutschen Weinen).
Gib Prozentanteile nur an, wenn sie belegt sind.
Trinkfenster als Jahreszahlen."""

RESEARCH_HINT = (
    " oder in maximal drei Websuchen zu genau diesem Wein und Jahrgang belegt findest"
    " (Rebsorten-Anteile, Verschluss, Trinkfenster)"
)


class LabelError(Exception):
    pass


def is_enabled() -> bool:
    return bool(os.environ.get("ANTHROPIC_API_KEY"))


def recognize(image_bytes: bytes, media_type: str, research: bool = False) -> dict:
    if not is_enabled():
        raise LabelError("Kein ANTHROPIC_API_KEY gesetzt.")

    import anthropic

    client = anthropic.Anthropic()
    image_b64 = base64.standard_b64encode(image_bytes).decode("utf-8")
    messages: list = [
        {
            "role": "user",
            "content": [
                {
                    "type": "image",
                    "source": {"type": "base64", "media_type": media_type, "data": image_b64},
                },
                {"type": "text", "text": PROMPT.format(research=RESEARCH_HINT if research else "")},
            ],
        }
    ]
    tools = (
        [{"type": "web_search_20260318", "name": "web_search", "max_uses": 3}]
        if research
        else []
    )

    try:
        for _ in range(4):
            response = client.beta.messages.create(
                model=MODEL,
                max_tokens=16000,
                betas=["server-side-fallback-2026-07-01"],
                fallbacks="default",
                output_config={
                    "effort": "low",
                    "format": {"type": "json_schema", "schema": LABEL_SCHEMA},
                },
                messages=messages,
                **({"tools": tools} if tools else {}),
            )
            if response.stop_reason == "pause_turn":
                messages = messages[:1] + [{"role": "assistant", "content": response.content}]
                continue
            break
    except anthropic.AuthenticationError as exc:
        raise LabelError("API-Schlüssel ungültig.") from exc
    except anthropic.RateLimitError as exc:
        raise LabelError("Zu viele Anfragen, bitte kurz warten.") from exc
    except anthropic.APIStatusError as exc:
        raise LabelError(f"Claude-API meldet Fehler {exc.status_code}.") from exc
    except anthropic.APIConnectionError as exc:
        raise LabelError("Claude-API nicht erreichbar.") from exc

    if response.stop_reason == "refusal":
        raise LabelError("Claude hat die Anfrage abgelehnt.")
    if response.stop_reason == "max_tokens":
        raise LabelError("Antwort war zu lang, bitte erneut versuchen.")

    texts = [b.text for b in response.content if b.type == "text"]
    if not texts:
        raise LabelError("Keine Antwort erhalten.")
    try:
        return json.loads(texts[-1])
    except json.JSONDecodeError as exc:
        raise LabelError("Antwort konnte nicht gelesen werden.") from exc
