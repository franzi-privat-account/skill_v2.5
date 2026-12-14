"""KI-Protokoll-Ansicht: Kosten, Tokens, Prompts, Tool-Use und Thinking-Zusammenfassungen aus logs/llm_calls.jsonl."""
from __future__ import annotations

import json
from collections import OrderedDict

import streamlit as st

from goae.core import llm_logger

_USD_TO_EUR_HINT = "Kosten in USD nach Anthropic-Listenpreis (Schätzung aus den Token-Zahlen der API)."


def _tokens(r: dict) -> tuple[int, int]:
    u = r.get("usage") or {}
    inp = (u.get("input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
    return inp, u.get("output_tokens") or 0


def _group_runs(records: list[dict]) -> "OrderedDict[str, list[dict]]":
    runs: OrderedDict[str, list[dict]] = OrderedDict()
    for r in records:
        runs.setdefault(r.get("run_id") or f"einzeln-{r['ts']}", []).append(r)
    return runs


def _render_call(r: dict) -> None:
    calls_ok = r.get("status") == "ok"
    inp, out = _tokens(r)
    c1, c2, c3, c4, c5 = st.columns(5)
    c1.metric("Kosten (USD)", f"{r.get('cost_usd', 0):.4f}")
    c2.metric("Input-Tokens", f"{inp:,}".replace(",", "."))
    c3.metric("Output-Tokens", f"{out:,}".replace(",", "."), help="Inkl. Thinking-Tokens")
    c4.metric("Dauer", f"{r.get('duration_s', 0):.1f} s")
    c5.metric("Stop-Grund", r.get("stop_reason") or ("Fehler" if not calls_ok else "—"))

    usage = r.get("usage") or {}
    if usage.get("cache_read_input_tokens") or usage.get("cache_creation_input_tokens"):
        st.caption(
            f"Prompt-Cache: {usage.get('cache_read_input_tokens') or 0} Tokens gelesen, "
            f"{usage.get('cache_creation_input_tokens') or 0} geschrieben."
        )
    if r.get("stop_reason") == "max_tokens":
        st.warning("Antwort wurde am Token-Limit abgeschnitten (max_tokens).")
    if not calls_ok:
        st.error(r.get("error", "Unbekannter Fehler"))

    resp = r.get("response") or {}
    tabs = st.tabs(["💭 Gedankengang", "🛠️ Tool-Ausgabe", "📜 System-Prompt", "📨 Nachricht an KI"])
    with tabs[0]:
        if resp.get("thinking"):
            for t in resp["thinking"]:
                st.markdown(t)
            st.caption("Zusammenfassung des Denkprozesses durch die API (der vollständige Gedankengang wird nie ausgegeben).")
        else:
            st.caption("Keine Thinking-Zusammenfassung vorhanden (das Modell hat für diesen Aufruf nicht oder nur kurz nachgedacht).")
    with tabs[1]:
        for tu in resp.get("tool_uses", []):
            st.markdown(f"**Tool:** `{tu['name']}`")
            st.json(tu["input"], expanded=2)
        for txt in resp.get("text", []):
            st.markdown(txt)
    req = r.get("request") or {}
    with tabs[2]:
        st.caption(f"Modell `{req.get('model')}` · max_tokens {req.get('max_tokens')} · Tools {req.get('tools')} · tool_choice {req.get('tool_choice')}")
        st.code(req.get("system") or "", language="markdown", wrap_lines=True)
    with tabs[3]:
        for m in req.get("messages") or []:
            content = m.get("content")
            text = content if isinstance(content, str) else json.dumps(content, ensure_ascii=False, indent=1)
            st.caption(f"Rolle: {m.get('role')} · {len(text):,} Zeichen".replace(",", "."))
            st.code(text, language="markdown", wrap_lines=True, height=350)


def _render_event(r: dict) -> None:
    data = r.get("data") or {}
    if r.get("event") == "dynamic_context":
        st.markdown(f"**Erkannte Ziffern:** {', '.join(data.get('codes') or []) or '—'}")
        st.markdown(f"**Erkannte Konzepte:** {', '.join(data.get('concepts') or []) or '—'}")
        st.caption("Daraus deterministisch zusammengestellter GoÄ-Kontext (geht als Input an Agent 2):")
        st.code(data.get("context", ""), language="markdown", wrap_lines=True, height=300)
    elif r.get("event") == "validation":
        rows = data.get("proposals", [])
        st.markdown(f"**{sum(p['valid'] for p in rows)} von {len(rows)} Vorschlägen gültig** (Zitat im Dokument gefunden, echte Änderung).")
        st.dataframe(rows, use_container_width=True, hide_index=True)
    else:
        st.json(data)


def render_llm_log() -> None:
    st.markdown(
        "Jeder KI-Aufruf wird in `logs/llm_calls.jsonl` im Projektordner protokolliert: "
        "Prompt, Tool-Use, Token, Kosten, Dauer und die Zusammenfassung des Gedankengangs. "
        "Bei der GoÄ-Analyse sind auch die deterministischen Zwischenschritte (Kontext, Validierung) dabei."
    )
    records = llm_logger.read_log()
    if not records:
        st.info("Noch keine KI-Aufrufe protokolliert.")
        return

    calls = [r for r in records if r.get("type") == "llm_call"]
    total_in = sum(_tokens(r)[0] for r in calls)
    total_out = sum(_tokens(r)[1] for r in calls)
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("KI-Aufrufe gesamt", len(calls))
    m2.metric("Kosten gesamt (USD)", f"{sum(r.get('cost_usd', 0) for r in calls):.2f}", help=_USD_TO_EUR_HINT)
    m3.metric("Input-Tokens gesamt", f"{total_in:,}".replace(",", "."))
    m4.metric("Output-Tokens gesamt", f"{total_out:,}".replace(",", "."))

    runs = _group_runs(records)
    overview = []
    for run_id, recs in runs.items():
        run_calls = [r for r in recs if r.get("type") == "llm_call"]
        ctx = recs[0].get("run_context") or {}
        overview.append({
            "Zeit": recs[0]["ts"].replace("T", " "),
            "Lauf": recs[0].get("run_name") or recs[0].get("component"),
            "Dokument": ctx.get("document", "—"),
            "KI-Aufrufe": len(run_calls),
            "Fehler": sum(r.get("status") == "error" for r in run_calls),
            "Kosten (USD)": round(sum(r.get("cost_usd", 0) for r in run_calls), 4),
            "Tokens in/out": "{} / {}".format(sum(_tokens(r)[0] for r in run_calls), sum(_tokens(r)[1] for r in run_calls)),
            "Dauer (s)": round(sum(r.get("duration_s", 0) for r in run_calls), 1),
            "_id": run_id,
        })
    overview.reverse()

    st.subheader("Läufe")
    run_names = sorted({o["Lauf"] for o in overview if o["Lauf"]})
    selected_types = st.multiselect("Filter nach Lauf-Typ", run_names, default=run_names)
    shown = [o for o in overview if o["Lauf"] in selected_types]
    st.dataframe([{k: v for k, v in o.items() if k != "_id"} for o in shown], use_container_width=True, hide_index=True)

    if not shown:
        return
    labels = {o["_id"]: f"{o['Zeit']} · {o['Lauf']} · {o['Dokument']} · {o['Kosten (USD)']:.4f} USD" for o in shown}
    run_id = st.selectbox("Lauf im Detail ansehen", list(labels), format_func=labels.get)

    for r in runs[run_id]:
        if r.get("type") == "llm_call":
            icon = "🤖" if r.get("status") == "ok" else "❌"
            title = f"{icon} {r['ts'][11:]} · {r.get('component')} · {r.get('cost_usd', 0):.4f} USD"
        else:
            title = f"⚙️ {r['ts'][11:]} · {r.get('component')}"
        with st.expander(title, expanded=False):
            _render_call(r) if r.get("type") == "llm_call" else _render_event(r)

    st.download_button(
        "📥 Komplettes Protokoll herunterladen (JSONL)",
        data=llm_logger.LOG_FILE.read_bytes(),
        file_name="llm_calls.jsonl",
        mime="application/json",
    )
