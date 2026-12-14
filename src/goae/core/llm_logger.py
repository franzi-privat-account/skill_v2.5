"""Protokolliert jeden Claude-Aufruf (Prompt, Tool-Use, Tokens, Kosten, Thinking-Zusammenfassung)
als JSON-Zeile in logs/llm_calls.jsonl. Der API-Key wird nie protokolliert."""
from __future__ import annotations

import contextlib
import contextvars
import json
import re
import threading
import time
import traceback
import uuid
from datetime import datetime
from pathlib import Path

import anthropic

from goae.config import LOG_DIR

LOG_FILE = LOG_DIR / "llm_calls.jsonl"

# display="summarized": die API liefert eine lesbare Zusammenfassung des Denkprozesses (nie den Rohtext).
_ADAPTIVE = {"type": "adaptive", "display": "summarized"}

# Live getestet (2026-10-08): Bei erzwungenem Tool (tool_choice "tool") denkt kein Modell sichtbar nach;
# Sonnet 5.5 / Opus 5.5 lehnen erzwungene Tools ab (400), Haiku 4.5 erlaubt dabei kein Thinking.
# Modelle mit Thinking laufen daher mit tool_choice "auto" + Anweisung, das Tool zu nutzen.
# Preise: USD je 1 Mio. Tokens (Anthropic-Listenpreise); Thinking-Tokens zählen als Output.
MODELS = {
    "claude-sonnet-4-6": {"label": "Claude Sonnet 4.6", "thinking": _ADAPTIVE, "forced_tool_allowed": True,
                          "pricing": {"input": 3.00, "output": 15.00, "cache_write": 3.75, "cache_read": 0.30}},
    "claude-sonnet-5": {"label": "Claude Sonnet 5", "thinking": _ADAPTIVE, "forced_tool_allowed": True,
                        "pricing": {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.20}},
    "claude-sonnet-5-5": {"label": "Claude Sonnet 5.5", "thinking": _ADAPTIVE, "forced_tool_allowed": False,
                          "pricing": {"input": 2.00, "output": 10.00, "cache_write": 2.50, "cache_read": 0.20}},
    "claude-opus-5-5": {"label": "Claude Opus 5.5", "thinking": _ADAPTIVE, "forced_tool_allowed": False,
                        "pricing": {"input": 4.00, "output": 20.00, "cache_write": 5.00, "cache_read": 0.20}},
    "claude-haiku-4-5": {"label": "Claude Haiku 4.5 (schnell, ohne Thinking)", "thinking": None,
                         "forced_tool_allowed": True,
                         "pricing": {"input": 1.00, "output": 5.00, "cache_write": 1.25, "cache_read": 0.10}},
}
DEFAULT_MODEL = "claude-sonnet-4-6"
PRICING_PER_MTOK = {model: profile["pricing"] for model, profile in MODELS.items()}

_write_lock = threading.Lock()
_current_run: contextvars.ContextVar[dict | None] = contextvars.ContextVar("llm_run", default=None)
_current_model: contextvars.ContextVar[str] = contextvars.ContextVar("llm_model", default=DEFAULT_MODEL)


def set_model(model: str) -> None:
    """Wird von der UI pro Streamlit-Lauf gesetzt (Auswahl im Sidepanel)."""
    _current_model.set(model if model in MODELS else DEFAULT_MODEL)


def current_model() -> str:
    return _current_model.get()


def estimate_cost_usd(usage: dict, model: str) -> float:
    pricing = PRICING_PER_MTOK.get(model)
    if not pricing:
        return 0.0
    return (
        usage.get("input_tokens", 0) * pricing["input"]
        + usage.get("output_tokens", 0) * pricing["output"]
        + (usage.get("cache_creation_input_tokens") or 0) * pricing["cache_write"]
        + (usage.get("cache_read_input_tokens") or 0) * pricing["cache_read"]
    ) / 1_000_000


@contextlib.contextmanager
def run(name: str, **context):
    """Gruppiert alle Aufrufe/Ereignisse eines Laufs (z.B. eine GoÄ-Analyse eines Dokuments)."""
    token = _current_run.set({"run_id": uuid.uuid4().hex[:12], "run_name": name, "run_context": context})
    try:
        yield
    finally:
        _current_run.reset(token)


def _write(record: dict) -> None:
    record = {"ts": datetime.now().isoformat(timespec="seconds"), **(_current_run.get() or {}), **record}
    LOG_DIR.mkdir(exist_ok=True)
    line = json.dumps(record, ensure_ascii=False, default=str)
    with _write_lock, LOG_FILE.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def log_event(component: str, event: str, data: dict) -> None:
    """Deterministische Zwischenschritte (z.B. zusammengestellter GoÄ-Kontext, Validierung)."""
    _write({"type": "event", "component": component, "event": event, "data": data})


def _system_text(system) -> str:
    if isinstance(system, str):
        return system
    return "\n\n---\n\n".join(b.get("text", "") for b in system or [])


def _response_blocks(response) -> dict:
    thinking, text, tool_uses = [], [], []
    for block in response.content:
        if block.type == "thinking":
            thinking.append(block.thinking)
        elif block.type == "redacted_thinking":
            thinking.append("[redacted]")
        elif block.type == "text":
            text.append(block.text)
        elif block.type == "tool_use":
            tool_uses.append({"name": block.name, "input": block.input})
    return {"thinking": [t for t in thinking if t], "text": text, "tool_uses": tool_uses}


def logged_create(client, component: str, **kwargs):
    """Ersatz für client.messages.create(...): ruft die API auf und protokolliert den Aufruf."""
    request = {
        "model": kwargs.get("model"),
        "max_tokens": kwargs.get("max_tokens"),
        "thinking": kwargs.get("thinking"),
        "tool_choice": kwargs.get("tool_choice"),
        "tools": [t.get("name") for t in kwargs.get("tools", [])],
        "system": _system_text(kwargs.get("system")),
        "messages": kwargs.get("messages"),
    }
    start = time.perf_counter()
    try:
        # Streaming: lange Antworten laufen nicht in HTTP-Timeouts; read-Timeout = max. Funkstille zwischen
        # zwei Datenpaketen, damit ein abgerissenes Netz nach 3 statt nach bis zu 30 Minuten auffällt.
        streaming_client = client.with_options(
            timeout=anthropic.Timeout(180.0, connect=15.0), max_retries=1
        )
        with streaming_client.messages.stream(**kwargs) as stream:
            response = stream.get_final_message()
    except Exception as e:
        _write({
            "type": "llm_call", "component": component, "status": "error",
            "duration_s": round(time.perf_counter() - start, 2),
            "error": f"{type(e).__name__}: {e}", "traceback": traceback.format_exc(limit=3),
            "request": request,
        })
        raise

    usage = response.usage.model_dump() if hasattr(response.usage, "model_dump") else dict(response.usage)
    _write({
        "type": "llm_call", "component": component, "status": "ok",
        "request_id": getattr(response, "_request_id", None),
        "duration_s": round(time.perf_counter() - start, 2),
        "stop_reason": response.stop_reason,
        "usage": {k: usage.get(k) for k in (
            "input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")},
        "cost_usd": round(estimate_cost_usd(usage, kwargs.get("model")), 6),
        "request": request,
        "response": _response_blocks(response),
    })
    return response


def parse_tool_input(block, tool: dict) -> dict:
    """Manche Modelle (z.B. Sonnet 4.6) liefern Listen/Objekte als JSON-Text statt als echte Struktur.
    Repariert die Felder der obersten Ebene anhand des Tool-Schemas; Listen enthalten danach nur Objekte,
    wenn das Schema Objekte verlangt."""
    data = dict(block.input) if isinstance(block.input, dict) else {}
    properties = tool.get("input_schema", {}).get("properties", {})
    for name, schema in properties.items():
        value = data.get(name)
        if isinstance(value, str) and schema.get("type") in ("array", "object"):
            # Häufigster Fehler: deutsches „Zitat" mit geradem Schlusszeichen bricht den JSON-Text.
            repaired = re.sub(r'„([^"„“\n]*)"', "„\\1“", value)
            try:
                value = json.loads(repaired, strict=False)
            except json.JSONDecodeError:
                value = [] if schema.get("type") == "array" else {}
        if schema.get("type") == "array":
            if isinstance(value, dict):
                value = [value]
            if not isinstance(value, list):
                value = []
            if schema.get("items", {}).get("type") == "object":
                value = [v for v in value if isinstance(v, dict)]
        data[name] = value
    if data != block.input:
        log_event("Tool-Ausgabe repariert", "normalized_tool_input", {"tool": tool.get("name")})
    return data


def _tool_block(response, tool_name: str):
    return next((b for b in response.content if b.type == "tool_use" and b.name == tool_name), None)


def _with_instruction(system, instruction: str):
    if isinstance(system, list):
        return [*system, {"type": "text", "text": instruction}]
    return f"{system}\n\n{instruction}" if system else instruction


class TruncatedResponseError(RuntimeError):
    """Die Antwort wurde am max_tokens-Limit abgeschnitten (meist: Thinking hat das Budget aufgebraucht)."""


def call_tool(client, component: str, *, tool: dict, system, messages: list, max_tokens: int,
              model: str | None = None, effort: str | None = None):
    """Ein Tool-Aufruf mit dem gewählten Modell, passend zu dessen Profil (siehe MODELS).
    Liefert (response, tool_use-Block oder None).

    effort: Denktiefe (output_config.effort). Ohne Angabe denkt z.B. Sonnet 4.6 auf 'high' - live
    beobachtet (2026-11-12): bei AVB + Kundenvorgaben verbrauchte das Thinking alle 32k Tokens, die
    Tool-Antwort fehlte (stop_reason max_tokens) und das UI zeigte still '0 Vorschläge'. Deshalb:
    bei Abbruch am Limit einmal mit effort 'low' wiederholen, danach klarer Fehler statt leerer Liste."""
    model = model or current_model()
    profile = MODELS.get(model, MODELS[DEFAULT_MODEL])
    base = dict(model=model, max_tokens=max_tokens, messages=messages, tools=[tool])
    forced = {"type": "tool", "name": tool["name"]}

    if profile["thinking"]:
        thinking_system = _with_instruction(system, (
            f"Antworte ausschließlich, indem du das Tool '{tool['name']}' genau einmal aufrufst. "
            "Denke auf Deutsch nach, damit die Fachabteilung deine Überlegungen nachvollziehen kann. "
            "Halte deine Überlegungen knapp und fokussiert - der Tool-Aufruf selbst ist das Ergebnis."
        ))

        def _attempt(label: str, eff: str | None):
            extra = {"output_config": {"effort": eff}} if eff else {}
            resp = logged_create(client, label, **base, thinking=profile["thinking"],
                                 tool_choice={"type": "auto"}, system=thinking_system, **extra)
            return resp, _tool_block(resp, tool["name"])

        response, block = _attempt(component, effort)
        if response.stop_reason == "max_tokens":
            log_event(component, "retry_after_max_tokens", {"effort": effort, "retry_effort": "low"})
            response, block = _attempt(f"{component} (Wiederholung, effort low)", "low")
        if response.stop_reason == "max_tokens":
            raise TruncatedResponseError(
                f"{component}: Antwort am Token-Limit ({max_tokens}) abgeschnitten, auch nach Wiederholung "
                "mit geringerer Denktiefe. Bitte erneut starten oder ein anderes Modell wählen."
            )
        if block is None and profile["forced_tool_allowed"]:
            response = logged_create(client, f"{component} (Wiederholung, Tool erzwungen)",
                                     **base, system=system, tool_choice=forced)
            block = _tool_block(response, tool["name"])
        return response, block

    response = logged_create(client, component, **base, system=system, tool_choice=forced)
    if response.stop_reason == "max_tokens":
        raise TruncatedResponseError(f"{component}: Antwort am Token-Limit ({max_tokens}) abgeschnitten.")
    return response, _tool_block(response, tool["name"])


def read_log() -> list[dict]:
    if not LOG_FILE.exists():
        return []
    records = []
    with LOG_FILE.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    pass
    return records
