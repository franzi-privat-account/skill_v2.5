"""
GoÄ Intelligence Layer — GoÄ Diff Checker, AVB-Update-Assistent und KI-Protokoll.
Start: scripts/start.bat   (oder: streamlit run src/goae/ui/app.py mit PYTHONPATH=src)
"""
import streamlit as st

st.set_page_config(
    page_title="GoÄ Intelligence Layer",
    layout="wide",
    initial_sidebar_state="expanded",
)

import io
import base64
import json
import os
from pathlib import Path
import sys

# Entry-Point: src/ auf den Importpfad legen, damit die App auch ohne start.bat
# (PyCharm, direktes "streamlit run") ohne PYTHONPATH bzw. "pip install -e ." startet.
_SRC_DIR = str(Path(__file__).resolve().parents[2])
if _SRC_DIR not in sys.path:
    sys.path.insert(0, _SRC_DIR)

from goae.config import ASSETS_DIR, GOLDEN_TEST_PATH, ROOT, load_env

load_env()  # nächstgelegene .env, bei jedem Lauf neu (Änderungen ohne Neustart)


from dataclasses import replace as dataclass_replace

from goae.core import llm_logger
from goae.ui.llm_log_view import render_llm_log
from goae.core.doc_convert import convert_doc_to_docx
from goae.ui.diff_viewer import build_diff_html, build_document_view_html, build_highlighted_document_html
from goae.core.db import list_versions, get_chunk, list_codes, list_codes_by_chapter, search_fulltext, get_review_items, compare_versions, update_chunk
from goae.avb.avb_coverage_check import check_coverage
from goae.avb.avb_updater import (
    analyze_avb_agentic,
    validate_avb_updates,
    build_goae_reform_summary,
    extract_docx_text,
    get_provision_by_topic,
    apply_updates_docx_inplace,
    build_change_protocol_docx,
    goae_basis_labels,
)
from goae.avb.avb_requirements import (
    STATUS_LABELS,
    ORIGIN_LABELS,
    REVIEW_STATUS_LABELS,
    extract_requirements_text,
    parse_requirements,
    merge_requirement_sets,
    format_requirements_block,
    check_requirement_refs,
    make_new_requirement,
    static_checks,
    review_requirements_llm,
    build_requirements_docx,
)
from dataclasses import replace as _dc_replace


# ---------- Capgemini Invent Brand Tokens (Dark theme, exakt aus design-system/tokens) ----------
# WICHTIG: Alle Hex-Werte hier sind 1:1 aus der offiziellen Palette kopiert
# (context/Capgemini Invent Brand Guidelines/invent-html-template/design-system/tokens/colors.css).
# Der Brand-Guide verbietet ausdrücklich "erfundene" Hex-Werte ("never invent colour values") -
# deshalb wird hier NUR die Rollen-Zuordnung (welcher Text bekommt welchen Ton) angepasst,
# nie ein neuer Farbwert. Hintergrund: Grey-4 ist laut Guide zwar offiziell "Fließtext auf
# Dunkelblau", war in der Praxis (Streamlit-Rendering) aber zu kontrastarm - deshalb rutscht
# Grey-3 (heller, ebenfalls offizieller Token) eine Stufe hoch zum neuen Standard-Fließtext.
COLOR_DARK_BLUE   = "#121a38"  # --color-dark-blue, Haupt-Hintergrund (dunkel)
COLOR_BLUE        = "#0058ab"  # --color-blue, Buttons
COLOR_BLUE_HOVER  = "#004a8f"  # --color-blue-hover
COLOR_LIGHT_BLUE  = "#1db8f2"  # --color-light-blue, EIN Akzent: Titel-Wort, Eyebrow-Tags, Metrik-Werte
COLOR_WHITE       = "#ffffff"  # --color-white, für Überschriften (--heading-Token)
COLOR_GREY_3      = "#cad1d8"  # --color-grey-3, NEU: Standard-Fließtext (besser lesbar als Grey-4)
COLOR_GREY_4      = "#adb8c2"  # --color-grey-4, offizieller Body-Text-Token -> hier Sekundärtext
COLOR_GREY_5      = "#738597"  # --color-grey-5, offizieller Legal/Muted-Token -> hier Captions
COLOR_DIVIDER     = "rgba(255, 255, 255, 0.10)"
COLOR_HAIRLINE    = "rgba(255, 255, 255, 0.08)"

def _load_logo_b64() -> str:
    """Lädt das Capgemini-Invent-Logo als Base64, falls im Projektordner vorhanden.
    Fällt auf ein leeres Ergebnis zurück, statt die App abstürzen zu lassen, wenn die
    Logo-Datei lokal nicht mitgeliefert wurde (z.B. bei Teil-Kopien des Repos)."""
    candidates = [
        ASSETS_DIR / "capgemini_invent_logo.svg",
    ]
    for c in candidates:
        if c.exists():
            return base64.b64encode(c.read_bytes()).decode()
    return ""


_logo_b64 = _load_logo_b64()

# ---------- Globales CSS: setzt die Streamlit-Standardfarben auf die Invent-Palette um ----------
# Warum Überschriften jetzt WEISS sind (statt vorher überall Light-Blue): der Brand-Guide sieht
# Light-Blue nur als EINEN Akzent pro Bereich vor (Eyebrow-Label, einzelnes Wort im Titel),
# nicht als generelle Überschriftenfarbe. Light-Blue bleibt daher exklusiv für: das Akzentwort
# im App-Titel, Metrik-Werte (st.metric) und kleine Uppercase-Tags ("ZIFFER 11").
# Warum Emojis (✅⚠️🔴🟢) im Rest des Codes bleiben: das sind funktionale Status-Icons in einem
# internen Fachtool (Ampel-Status, Freigabe-Häkchen), kein Marketing-Text - das Emoji-Verbot aus
# dem Brand-Guide zielt auf Kunden-Content, nicht auf Dashboard-Statusanzeigen.
st.markdown(
    f"""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Ubuntu:wght@300;400;700&display=swap');

        html, body, [class*="css"] {{
            font-family: 'Ubuntu', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif !important;
        }}

        .stApp {{
            background-color: {COLOR_DARK_BLUE};
            color: {COLOR_GREY_3};
        }}

        h1, h2, h3 {{
            color: {COLOR_WHITE} !important;
            font-weight: 300 !important;
            letter-spacing: -0.02em;
        }}

        /* Standard-Fließtext: Grey-3 statt Grey-4 - besserer Kontrast, gleiche offizielle Palette */
        p, .stMarkdown p, label, .stText {{
            color: {COLOR_GREY_3};
            font-weight: 300;
        }}

        /* Captions/Meta-Infos bewusst eine Stufe gedämpfter als Fließtext (Grey-5 = Legal/Muted-Token) */
        .stCaption, [data-testid="stCaptionContainer"] {{
            color: {COLOR_GREY_5};
        }}

        .stButton>button {{
            background-color: {COLOR_BLUE};
            color: #ffffff;
            font-weight: 400;
            letter-spacing: 0.03em;
            text-transform: uppercase;
            font-size: 12px;
            border-radius: 3px;
            padding: 0.75em 1.5em;
            border: none;
            width: 100%;
            transition: background-color 0.15s ease;
        }}
        .stButton>button:hover {{
            background-color: {COLOR_BLUE_HOVER};
            color: #ffffff;
        }}

        textarea, .stTextArea textarea, input, .stTextInput input {{
            background-color: #0d1226 !important;
            color: {COLOR_GREY_3} !important;
            border: 1px solid {COLOR_DIVIDER} !important;
            border-radius: 4px !important;
        }}

        /* Expander-Hintergrund dunkel halten - Streamlit setzt teils weißen Default */
        .stExpander,
        div[data-testid="stExpander"],
        div[data-testid="stExpander"] > details,
        div[data-testid="stExpander"] > details > summary,
        div[data-testid="stExpander"] > details > div {{
            background-color: #0d1226 !important;
            border: 1px solid {COLOR_HAIRLINE} !important;
            border-radius: 8px !important;
            color: {COLOR_GREY_3} !important;
        }}
        /* Container mit border=True ebenfalls dunkel */
        div[data-testid="stVerticalBlockBorderWrapper"] {{
            background-color: #0d1226 !important;
            border-color: {COLOR_HAIRLINE} !important;
        }}

        [data-testid="stMetricValue"] {{ color: {COLOR_LIGHT_BLUE}; font-weight: 300; }}
        [data-testid="stMetricLabel"] {{ color: {COLOR_GREY_5}; }}

        div[role="radiogroup"] {{ gap: 8px; }}
        div[role="radiogroup"] label {{
            background: #0d1226;
            padding: 8px 16px;
            border-radius: 4px;
            border: 1px solid {COLOR_HAIRLINE};
        }}

        [data-testid="stFileUploader"] {{
            background: #0d1226;
            border: 1px dashed {COLOR_DIVIDER};
            border-radius: 8px;
            padding: 8px;
        }}

        .cgi-header {{
            display: flex; align-items: center; gap: 16px;
            padding-bottom: 12px; margin-bottom: 8px;
            border-bottom: 1px solid {COLOR_HAIRLINE};
        }}
        .cgi-header img {{ height: 28px; }}
        .cgi-header .cgi-title {{ font-size: 20px; color: #ffffff; font-weight: 300; }}
        .cgi-header .cgi-title b {{ color: {COLOR_LIGHT_BLUE}; font-weight: 300; }}
    </style>
    """,
    unsafe_allow_html=True,
)

if _logo_b64:
    st.markdown(
        f"""
        <div class="cgi-header">
            <img src="data:image/svg+xml;base64,{_logo_b64}" />
            <div class="cgi-title"><b>GoÄ Intelligence</b> Layer</div>
        </div>
        """,
        unsafe_allow_html=True,
    )
else:
    st.title("GoÄ Intelligence Layer")

st.caption("Prompt Caching + Structured Tool Output + Chunked GoÄ-DB · Demo-Prototyp — kein Ersatz für Rechts-/Compliance-Prüfung")


def render_model_picker() -> str:
    """Modellauswahl für alle KI-Aufrufe dieses Laufs."""
    options = list(llm_logger.MODELS)
    saved = st.session_state.get("llm_model", llm_logger.DEFAULT_MODEL)
    choice = st.selectbox(
        "KI-Modell",
        options,
        index=options.index(saved) if saved in options else 0,
        format_func=lambda m: llm_logger.MODELS[m]["label"] + (" · Standard" if m == llm_logger.DEFAULT_MODEL else ""),
        help="Gilt für die GoÄ-Analyse. Kosten und Tokens stehen im KI-Protokoll.",
    )
    st.session_state["llm_model"] = choice
    llm_logger.set_model(choice)
    p = llm_logger.MODELS[choice]["pricing"]
    st.caption(f"`{choice}` · {p['input']:.2f} / {p['output']:.2f} USD je 1 Mio. Input-/Output-Tokens")

    env_file = load_env()
    if env_file and os.environ.get("ANTHROPIC_API_KEY", "").strip():
        st.caption(f"🔑 Key aus `{env_file.parent.name}\\.env`")
    elif not st.session_state.get("anthropic_api_key"):
        st.caption("⚠️ Keine .env mit ANTHROPIC_API_KEY gefunden.")
    return choice


with st.sidebar:
    st.subheader("API Zugang")
    _env_key_present = bool(os.environ.get("ANTHROPIC_API_KEY", "").strip())
    st.session_state["anthropic_api_key"] = st.text_input(
        "Anthropic API Key",
        value=st.session_state.get("anthropic_api_key", ""),
        type="password",
        help=(
            "Feld für den Anthropic / Claude API-Key. Wird nur im aktuellen Browser-Session "
            "gespeichert. Leer lassen, wenn ANTHROPIC_API_KEY bereits über eine lokale .env-Datei "
            "gesetzt ist."
        ),
    )
    if _env_key_present and not st.session_state["anthropic_api_key"]:
        st.caption("✅ ANTHROPIC_API_KEY aus .env gefunden — wird automatisch verwendet.")
    render_model_picker()


# Sidebar-Eingabe hat Vorrang vor der .env-Datei: so kann man im selben Server-Prozess kurz
# einen anderen/eigenen Key zum Testen eintragen, ohne die .env zu ändern und neu zu starten.
def get_active_api_key() -> str:
    from_sidebar = st.session_state.get("anthropic_api_key", "").strip()
    return from_sidebar or os.environ.get("ANTHROPIC_API_KEY", "").strip()


# =========================================================================
# TAB 1: GoÄ Diff Checker (Alt vs. Neu) — chunked DB, kein Volltext-Upload
# =========================================================================
# Aufbau bewusst so gewählt (Nutzer-Feedback): die Ziffer-Suche steht JETZT ganz oben, direkt
# nach der Versionsauswahl - vorher musste man erst durch die komplette "Geändert"-Liste
# scrollen, um überhaupt an das Suchfeld zu kommen. Erst danach kommt die Gesamtübersicht mit
# den drei Tabs (Geändert/Gestrichen/Neu).
def render_diff_tab():
    import re as _re

    # PDF-Auszüge aus der GoÄ-DB enthalten oft Tabs/Mehrfach-Leerzeichen aus dem Spaltenlayout
    # der Original-PDF (z. B. Text links, Gebührenbetrag rechtsbündig in derselben Zeile). Beim
    # reinen Textblock-Rendering (white-space: pre-wrap) sieht das dann "versetzt"/zerissen aus.
    # _normalize() zieht solche Whitespace-Ketten auf ein einzelnes Leerzeichen zusammen, rein
    # für die Anzeige - der Originaltext in der DB bleibt unverändert.
    def _normalize(text: str) -> str:
        return _re.sub(r"[ \t]+", " ", text).strip()

    versions = list_versions()

    if len(versions) < 2:
        st.warning(
            "Es sind weniger als 2 GoÄ-Versionen in der Datenbank. "
            "Bitte zuerst über `ingest_goae.py` mindestens zwei Versionen einlesen "
            "(siehe README, Abschnitt 'Chunk Uploader')."
        )
        return

    col_a, col_b = st.columns(2)
    with col_a:
        version_old = st.selectbox("Basis-Version (alt)", versions, index=0, key="version_old")
    with col_b:
        default_new_idx = 1 if len(versions) > 1 else 0
        version_new = st.selectbox("Vergleichs-Version (neu)", versions, index=default_new_idx, key="version_new")

    # ---------------- Einzelziffer-Suche: oben platziert vor der Übersicht ----------------
    st.divider()
    st.subheader("🔍 Ziffer-Suche")
    search_col, code_col = st.columns([2, 1])
    with search_col:
        search_query = st.text_input(
            "Volltextsuche — z. B. 'Ultraschall', 'Telemedizin'",
            placeholder="Suchbegriff eingeben, falls die Ziffer nicht bekannt ist …",
        )
    with code_col:
        # "or ''" statt nur ".get(..., '')": seit dem Toggle-Fix kann diff_selected_code im
        # Session-State explizit auf None stehen (Ziffer wurde zugeklappt) - der Key EXISTIERT
        # dann, ".get(key, '')" liefert also None statt des Default-Strings zurück. Ohne "or ''"
        # würde value=None an st.text_input gehen und der spätere .strip()-Aufruf crashen.
        manual_code = st.text_input(
            "Oder direkt Ziffer eingeben",
            value=st.session_state.get("diff_selected_code") or "",
            placeholder="z. B. 1",
        )

    selected_code = manual_code.strip()

    if search_query and not selected_code:
        hits = search_fulltext(version_new, search_query)
        if hits:
            st.caption(f"{len(hits)} Treffer in Version '{version_new}':")
            options = {f"Ziffer {h['code']} — {h['snippet']}": h["code"] for h in hits}
            picked = st.selectbox("Treffer auswählen", list(options.keys()))
            selected_code = options[picked]
        else:
            st.info("Keine Treffer für diesen Suchbegriff.")

    if selected_code:
        old_chunk = get_chunk(version_old, selected_code)
        new_chunk = get_chunk(version_new, selected_code)

        st.markdown(f"#### Ziffer {selected_code}")

        if not old_chunk and not new_chunk:
            st.error("Ziffer in keiner der beiden Versionen gefunden.")
        elif not old_chunk:
            st.warning(f"Ziffer {selected_code} existiert nur in '{version_new}' — vermutlich eine neue Leistung.")
            st.text_area("Neuer Text", new_chunk["raw_text"], height=200)
        elif not new_chunk:
            st.warning(f"Ziffer {selected_code} existiert nur in '{version_old}' — vermutlich entfallen/umnummeriert.")
            st.text_area("Alter Text", old_chunk["raw_text"], height=200)
        else:
            fee_old = f"{old_chunk['fee_value']:.2f} {old_chunk['fee_currency']}" if old_chunk["fee_value"] else "n/a"
            fee_new = f"{new_chunk['fee_value']:.2f} {new_chunk['fee_currency']}" if new_chunk["fee_value"] else "n/a"
            fm1, fm2 = st.columns(2)
            fm1.metric(f"Gebühr ({version_old})", fee_old)
            fm2.metric(f"Gebühr ({version_new})", fee_new)

            st.caption(f"Kapitel (neu): {new_chunk['chapter']}")
            st.markdown(build_diff_html(old_chunk["raw_text"], new_chunk["raw_text"]), unsafe_allow_html=True)

    with st.expander("Alle Ziffern der neuen Version durchsuchen"):
        codes = list_codes(version_new)
        st.write(f"{len(codes)} Ziffern in '{version_new}' vorhanden.")
        st.dataframe(codes, height=200, use_container_width=True)

    st.divider()

    # ---------------- Gesamtübersicht: gestrichen / neu / geändert / unverändert ----------------
    comparison = compare_versions(version_old, version_new)

    st.subheader("📊 Gesamtübersicht der Reform")
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("🔴 Gestrichen", len(comparison["removed"]), help=f"Nur in '{version_old}' vorhanden")
    m2.metric("🟢 Neu eingeführt", len(comparison["added"]), help=f"Nur in '{version_new}' vorhanden")
    m3.metric("🟡 Geändert", len(comparison["changed"]), help="Ziffer in beiden Versionen, aber Text und/oder Gebühr unterschiedlich")
    m4.metric("⚪ Unverändert", comparison["unchanged_count"], help="Ziffer in beiden Versionen, identisch")

    if comparison["changed"] and comparison["unchanged_count"] == 0:
        st.caption(
            "ℹ️ Keine der gemeinsamen Ziffern ist textlich und preislich identisch geblieben — "
            "die Reform überarbeitet praktisch jede fortbestehende Leistungsziffer."
        )

    tab_changed, tab_removed, tab_added = st.tabs([
        f"🟡 Geändert ({len(comparison['changed'])})",
        f"🔴 Gestrichen ({len(comparison['removed'])})",
        f"🟢 Neu ({len(comparison['added'])})",
    ])

    with tab_changed:
        st.caption("Klick auf eine Ziffer öffnet den Detailvergleich — nochmaliger Klick klappt ihn wieder ein.")
        # Toggle-Pattern (vorher: nur auf-, nie zuklappbar): wir merken uns in st.session_state,
        # WELCHE Ziffer gerade offen ist. Klickt man dieselbe Ziffer erneut an, setzen wir den
        # State auf None zurück -> der Detailblock verschwindet wieder. Klickt man eine andere
        # Ziffer an, wird diese zur neuen offenen Ziffer - es kann also immer nur eine
        # gleichzeitig offen sein.
        #
        # WICHTIG zu on_click: Streamlit führt bei einem Klick zuerst den on_click-Callback aus
        # und rendert DANACH das Skript neu von oben. Würden wir den Session-State stattdessen
        # erst NACH st.button(...) per "if st.button(...):" umschalten (wie ursprünglich gebaut),
        # wäre der Pfeil (▶/▼) beim Neuzeichnen des Buttons noch auf dem ALTEN Stand, weil das
        # Label schon VOR der Zustandsänderung berechnet wurde - der Pfeil würde also immer genau
        # das Gegenteil vom tatsächlich sichtbaren Inhalt anzeigen. Mit on_click ist der State beim
        # Neuzeichnen bereits aktuell, Pfeil und Inhalt bleiben synchron.
        def _toggle_changed(code: str) -> None:
            current = st.session_state.get("diff_selected_code")
            st.session_state["diff_selected_code"] = None if current == code else code

        for item in comparison["changed"][:200]:
            old_fee = f"{item['old_fee']:.2f} €" if item["old_fee"] is not None else "n/a"
            new_fee = f"{item['new_fee']:.2f} €" if item["new_fee"] is not None else "n/a"
            fee_note = f" · {old_fee} → {new_fee}" if item["fee_changed"] else ""
            is_open = st.session_state.get("diff_selected_code") == item["code"]
            arrow = "▼" if is_open else "▶"
            button_label = f"{arrow} Ziffer {item['code']}{fee_note}"
            st.button(
                button_label, key=f"changed_{item['code']}", use_container_width=True,
                on_click=_toggle_changed, args=(item["code"],),
            )

            if st.session_state.get("diff_selected_code") == item["code"]:
                old_chunk = get_chunk(version_old, item["code"])
                new_chunk = get_chunk(version_new, item["code"])
                old_text = _normalize(old_chunk["raw_text"]) if old_chunk else "Ziffer nur in neuer Version vorhanden."
                new_text = _normalize(new_chunk["raw_text"]) if new_chunk else "Ziffer nur in alter Version vorhanden."

                with st.container(border=True):
                    st.markdown(f"#### Ziffer {item['code']} — genauer Vergleich")
                    st.markdown(
                        build_document_view_html(
                            f"Alt ({version_old})",
                            f"Neu ({version_new})",
                            old_text,
                            new_text,
                            str(item["code"]),
                        ),
                        unsafe_allow_html=True,
                    )

        if len(comparison["changed"]) > 200:
            st.caption(f"… und {len(comparison['changed']) - 200} weitere. Über die Suche oben gezielt aufrufen.")

    with tab_removed:
        st.caption(f"Nur in '{version_old}' — vermutlich gestrichen oder umnummeriert.")
        st.dataframe(comparison["removed"], height=250, use_container_width=True)

    with tab_added:
        st.caption(f"Nur in '{version_new}' — neu eingeführte Leistungen. Klick öffnet Inhalt.")
        # Gleiches Toggle-Pattern wie oben bei "Geändert" (inkl. on_click-Callback, damit Pfeil
        # und Inhalt synchron bleiben - Begründung siehe Kommentar im "Geändert"-Tab). Zusätzlich:
        # vorher zeigte dieser Tab nur eine nackte Tabelle mit Ziffer-Nummern (Spalte "value")
        # ohne jeden Inhalt. Jetzt lädt ein Klick den echten Ziffer-Text per get_chunk() nach -
        # gleiche Darstellung wie bei "Geändert".
        def _toggle_added(code: str) -> None:
            current = st.session_state.get("diff_added_code")
            st.session_state["diff_added_code"] = None if current == code else code

        for code in comparison["added"][:200]:
            is_open = st.session_state.get("diff_added_code") == code
            arrow = "▼" if is_open else "▶"
            st.button(
                f"{arrow} Ziffer {code} (neu)", key=f"added_{code}", use_container_width=True,
                on_click=_toggle_added, args=(code,),
            )

            if st.session_state.get("diff_added_code") == code:
                new_chunk = get_chunk(version_new, code)
                if new_chunk:
                    with st.container(border=True):
                        st.markdown(f"#### Ziffer {code} — neu in {version_new}")
                        fee_str = (
                            f"{new_chunk['fee_value']:.2f} {new_chunk['fee_currency']}"
                            if new_chunk["fee_value"] else "n/a"
                        )
                        nc1, nc2 = st.columns(2)
                        nc1.metric("Gebühr (neu)", fee_str)
                        nc2.metric("Kapitel", new_chunk["chapter"] or "—")
                        st.text_area(
                            "Inhalt",
                            _normalize(new_chunk["raw_text"]),
                            height=200,
                            key=f"added_text_{code}",
                            disabled=True,
                        )

        if len(comparison["added"]) > 200:
            st.caption(f"… und {len(comparison['added']) - 200} weitere. Über die Suche oben gezielt aufrufen.")

    # ---- GoÄ Datenbank-Editor (Demo-Mockup) ----
    # Zeigt nur die Ziffern mit den größten Gebührenverschiebungen (relevant für KV-AVBs).
    # Editierbar pro Session - zeigt dem Demo-Publikum, wie ein DB-Update-Workflow aussieht,
    # ohne echte DB-Schreiboperationen durchzuführen.
    st.divider()
    st.subheader("🗄️ GoÄ Datenbank — Ziffer-Editor")
    st.caption(
        "Kuratierte Ansicht der Ziffern mit den größten Gebührenverschiebungen. "
        "Änderungen gelten für diese Session (kein permanenter DB-Write im Demo-Modus)."
    )

    relevant_changed = sorted(
        [c for c in comparison["changed"] if c.get("fee_changed") and c.get("old_fee") and c.get("new_fee")],
        key=lambda x: abs((x.get("implied_factor_shift") or 1.0) - 1.0),
        reverse=True,
    )
    demo_codes = [c["code"] for c in relevant_changed[:6]]

    if not demo_codes:
        st.caption("Keine Ziffern mit Gebührenänderung in der DB — bitte GoÄ-Versionen einlesen.")
    else:
        for code in demo_codes:
            old_chunk = get_chunk(version_old, code)
            new_chunk = get_chunk(version_new, code)
            if not old_chunk or not new_chunk:
                continue

            edit_key = f"db_edit_{code}"
            saved_key = f"db_saved_{code}"
            if edit_key not in st.session_state:
                st.session_state[edit_key] = new_chunk["raw_text"]

            old_fee = f"{old_chunk['fee_value']:.2f} €" if old_chunk["fee_value"] else "—"
            new_fee = f"{new_chunk['fee_value']:.2f} €" if new_chunk["fee_value"] else "—"
            is_saved = st.session_state.get(saved_key, False)
            badge = "✅ Aktualisiert" if is_saved else "🔵 DB-Stand"

            with st.expander(f"Ziffer {code} · {old_fee} → {new_fee}  [{badge}]", expanded=False):
                c1, c2 = st.columns(2)
                with c1:
                    st.markdown(f"**Alt ({version_old})**")
                    st.text_area(
                        "Alt-Text", value=old_chunk["raw_text"], height=130,
                        disabled=True, key=f"db_old_{code}",
                        label_visibility="collapsed",
                    )
                with c2:
                    st.markdown(f"**Neu ({version_new}) — bearbeitbar**")
                    st.text_area(
                        "Neu-Text", height=130, key=edit_key,
                        label_visibility="collapsed",
                    )

                if st.button("💾 In Datenbank speichern", key=f"db_save_{code}"):
                    new_text = st.session_state.get(edit_key, new_chunk["raw_text"])
                    update_chunk(version_new, code, new_text)
                    st.session_state[saved_key] = True
                    st.success(f"Ziffer {code} aktualisiert — wird beim nächsten AVB-Analyse-Call verwendet.")

    review_items = get_review_items(version_old) + get_review_items(version_new)
    if review_items:
        with st.expander(f"⚠️ {len(review_items)} Ziffern in Prüf-Queue (Parser-Duplikate, nicht automatisch übernommen)"):
            for r in review_items:
                st.markdown(f"- Version `{r['version']}`, Ziffer `{r['code']}` — Grund: {r['reason']}")
            st.caption(
                "Diese Ziffern wurden NICHT automatisch in die Vergleichs-DB übernommen "
                "(Vermeidung von 'last write wins' bei mehrdeutigem Parsing). Bitte fachlich "
                "durch den Fachbereich klären und ggf. manuell nachpflegen."
            )


# =========================================================================
# TAB 2: Richtlinien — Kundenvorgaben hochladen, prüfen, ergänzen
# =========================================================================
# Die Richtlinien leben in st.session_state["requirements"] (nicht im Upload-Widget): die
# Navigation rendert immer nur EINEN Reiter, ein nicht gerenderter file_uploader verliert seinen
# Inhalt. So bleiben Richtlinien, Überarbeitungen und aus der Gap-Analyse übernommene Ergänzungen
# über Reiterwechsel hinweg erhalten und werden im AVB-Reiter automatisch verwendet.
def get_requirements() -> list:
    return st.session_state.setdefault("requirements", [])


def add_requirement(title: str, text: str, origin: str, note: str):
    reqs = get_requirements()
    new_req = make_new_requirement(reqs, title, text, origin=origin, note=note)
    reqs.append(new_req)
    return new_req


def render_requirements_tab():
    st.markdown(
        "Laden Sie hier die fachlichen Vorgaben aus Fachbereich und Rechtsabteilung hoch. Sie werden "
        "auf Richtigkeit gegen die neue GoÄ geprüft und bei der AVB-Anpassung verbindlich angewendet. "
        "Ergänzungen aus der Gap-Analyse erscheinen ebenfalls hier."
    )
    files = st.file_uploader(
        "Richtlinien / fachliche Vorgaben hochladen (.docx, .txt, .md, .pdf – mehrere möglich)",
        type=["docx", "txt", "md", "pdf"],
        accept_multiple_files=True,
        key="requirement_files",
        help="Vorgaben mit IDs (z. B. 'VG-01 Titel') werden direkt übernommen, sonst wird jeder Absatz als V-01, V-02 … nummeriert.",
    )
    if files:
        sig = tuple((f.name, len(f.getvalue())) for f in files)
        if sig != st.session_state.get("requirement_upload_sig"):
            sets, sources = [], []
            for f in files:
                try:
                    sets.append(parse_requirements(extract_requirements_text(f.name, f.getvalue()), f.name))
                    sources.append(f.name)
                except Exception as e:
                    st.error(f"'{f.name}' konnte nicht gelesen werden: {e}")
            # Bereits aus der Gap-Analyse übernommene Ergänzungen bleiben beim Neu-Upload erhalten.
            extras = [r for r in get_requirements() if r.origin in ("gap", "review")]
            base = merge_requirement_sets(sets)
            st.session_state["requirements"] = merge_requirement_sets([base, extras])
            st.session_state["requirement_sources"] = sources
            st.session_state["requirement_upload_sig"] = sig
            st.session_state.pop("requirement_review", None)

    reqs = get_requirements()
    if not reqs:
        st.caption("Noch keine Richtlinien hinterlegt. Die AVB-Analyse funktioniert auch ohne – dann rein auf Basis der GoÄ.")
        return

    sources = st.session_state.get("requirement_sources") or []
    review = st.session_state.get("requirement_review")
    hints = static_checks(reqs)
    n_added = sum(1 for r in reqs if r.origin in ("gap", "review"))

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Richtlinien", len(reqs))
    m2.metric("Regelbasierte Hinweise", len(hints))
    m3.metric(
        "KI: Widersprüche / unklar",
        sum(1 for rv in review["reviews"].values() if rv["status"] != "konsistent") if review else "–",
    )
    m4.metric("Ergänzt (Gap-Analyse)", n_added)
    if sources:
        st.caption("Quelle(n): " + ", ".join(sources))

    api_key = get_active_api_key()
    c1, c2 = st.columns(2)
    with c1:
        if st.button("🔍 Richtlinien gegen neue GoÄ prüfen (KI)", key="req_review_btn"):
            if not api_key:
                st.warning("Bitte zuerst einen Anthropic API-Key in der Seitenleiste eintragen.")
            else:
                with st.spinner("KI prüft die Richtlinien gegen die neue GoÄ …"):
                    try:
                        st.session_state["requirement_review"] = review_requirements_llm(reqs, api_key=api_key)
                        st.session_state["requirement_review_error"] = None
                    except Exception as e:
                        st.session_state["requirement_review_error"] = str(e)
                st.rerun()
    with c2:
        st.download_button(
            "⬇️ Aktualisierte Richtlinien (.docx)",
            data=build_requirements_docx(reqs),
            file_name="Richtlinien_GOAE_aktualisiert.docx",
            mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
            key="dl_requirements",
        )
    if st.session_state.get("requirement_review_error"):
        st.error(f"Fehler bei der KI-Prüfung: {st.session_state['requirement_review_error']}")
    st.caption(
        "Regelbasierte Hinweise prüfen ohne KI auf Begriffe der alten GoÄ-Mechanik (außerhalb von Zitaten), "
        "zu kurze Vorgaben und ID-Probleme. Die KI-Prüfung bewertet zusätzlich den fachlichen Gehalt und "
        "Widersprüche zwischen Richtlinien."
    )

    st.markdown("#### 📏 Richtlinien")
    for idx, r in enumerate(reqs):
        rv = review["reviews"].get(r.id) if review else None
        with st.container(border=True):
            badge = ORIGIN_LABELS.get(r.origin, "")
            status = REVIEW_STATUS_LABELS.get(rv["status"], rv["status"]) if rv else ""
            head = f"**{r.id}** · {r.title}"
            if badge:
                head += f"  ·  _{badge}_"
            if status:
                head += f"  ·  {status}"
            st.markdown(head)
            st.markdown(r.text)
            if r.note:
                st.caption(r.note)
            for h in hints.get(r.id, []):
                st.caption(f"⚠️ Regelbasiert: {h}")
            if rv and rv["status"] != "konsistent":
                st.markdown(f"**KI-Befund:** {rv['finding']}")
                if rv.get("suggested_revision"):
                    rev_key = f"req_rev_{r.id}"
                    st.text_area("Vorgeschlagene Neufassung (bearbeitbar)", value=rv["suggested_revision"],
                                 key=rev_key, height=90)
                    if st.button(f"✏️ Neufassung für {r.id} übernehmen", key=f"req_rev_btn_{r.id}"):
                        new_text = st.session_state.get(rev_key, rv["suggested_revision"]).strip()
                        reqs[idx] = _dc_replace(r, text=new_text, origin="revised",
                                                note=f"Überarbeitet nach KI-Prüfung (vorher: {r.text})")
                        rv["status"] = "konsistent"
                        rv["finding"] = "Neufassung übernommen."
                        st.rerun()
            elif rv:
                st.caption(f"KI: {rv['finding']}")

    if review and review.get("missing_topics"):
        st.markdown(f"#### 🧩 Nicht abgedeckte Reform-Themen ({len(review['missing_topics'])})")
        for j, t in enumerate(review["missing_topics"]):
            with st.container(border=True):
                st.markdown(f"**{t['topic']}**")
                st.markdown(t.get("reason", ""))
                if t.get("accepted_as"):
                    st.success(f"✅ Als {t['accepted_as']} in die Richtlinien übernommen.")
                    continue
                key = f"req_missing_{j}"
                st.text_area("Vorgeschlagene neue Richtlinie (bearbeitbar)", value=t["suggested_requirement_text"],
                             key=key, height=90)
                if st.button("➕ Als neue Richtlinie übernehmen", key=f"req_missing_btn_{j}"):
                    new_req = add_requirement(t["topic"], st.session_state.get(key, t["suggested_requirement_text"]),
                                              origin="review", note="Aus der KI-Prüfung der Richtlinien (nicht abgedecktes Reform-Thema)")
                    t["accepted_as"] = new_req.id
                    st.rerun()
    if review and review.get("unreviewed"):
        st.caption("Nicht von der KI bewertet: " + ", ".join(review["unreviewed"]))


# =========================================================================
# TAB 3: AVB Update Assistant — GoÄ-Reform-Analyse für Versicherungsbedingungen
# =========================================================================
def _avb_upload_and_analyze(uploaded_files, requirements, requirement_sources):
    """Liest die hochgeladenen AVB-Dokumente, zeigt Versionsauswahl und startet die Analyse.
    Liefert (version_old, version_new) oder None, wenn nicht weiter gerendert werden soll."""
    api_key = get_active_api_key()

    if not api_key:
        st.warning("Bitte in der Seitenleiste einen Anthropic API-Key eintragen, bevor die Analyse startet.")

    parsed_docs = []
    for uploaded in uploaded_files:
        try:
            raw_bytes = uploaded.getvalue()
            name = uploaded.name
            if name.lower().endswith(".doc"):
                cache = st.session_state.setdefault("avb_doc_conversions", {})
                cache_key = (name, len(raw_bytes))
                if cache_key not in cache:
                    with st.spinner(f"Word konvertiert {name} → .docx …"):
                        cache[cache_key] = convert_doc_to_docx(raw_bytes)
                raw_bytes = cache[cache_key]
                name = name[:-4] + ".docx"
            avb_text = extract_docx_text(io.BytesIO(raw_bytes))
            parsed_docs.append({"name": name, "text": avb_text, "raw_bytes": raw_bytes})
        except Exception as e:
            st.error(f"Dokument '{uploaded.name}' konnte nicht gelesen werden: {e}")

    if not parsed_docs:
        return

    total_chars = sum(len(doc["text"]) for doc in parsed_docs)
    st.caption(f"{len(parsed_docs)} Dokument(e) hochgeladen · {total_chars:,} Zeichen extrahiert.")

    versions = list_versions()
    if len(versions) < 2:
        st.warning("Für die Reform-Zusammenfassung werden zwei GoÄ-Versionen in der DB benötigt (siehe Diff-Checker-Tab).")
        return

    col_a, col_b = st.columns(2)
    with col_a:
        version_old = st.selectbox("GoÄ-Basisversion", versions, index=0, key="avb_version_old")
    with col_b:
        version_new = st.selectbox("GoÄ-Reform-Version", versions, index=min(1, len(versions) - 1), key="avb_version_new")

    if st.button("🔍 GoÄ-Reform-Analyse starten"):
        if not api_key:
            st.warning("Bitte zuerst einen Anthropic API-Key in der Seitenleiste eingeben.")
            return

        comparison = compare_versions(version_old, version_new)
        reform_summary = build_goae_reform_summary(comparison)

        st.session_state["avb_docs"] = parsed_docs
        st.session_state["avb_results"] = []
        requirements_block = format_requirements_block(requirements) if requirements else None

        n_docs = len(parsed_docs)
        progress_bar = st.progress(0, text="Start …")

        def _set_progress(fraction: float, text: str) -> None:
            progress_bar.progress(min(max(fraction, 0.0), 1.0), text=text)

        try:
            for i, doc in enumerate(parsed_docs):
                base = i / n_docs
                step = 1 / n_docs
                profiler_usage = None
                updater_usage = None
                profiled_codes = None
                profiled_concepts = None

                _set_progress(base, f"Dokument {i + 1}/{n_docs} ({doc['name']}): Agent 1 (Profiler) läuft …")

                def _on_profiler_done(codes, concepts, _base=base, _step=step, _i=i, _name=doc["name"]):
                    _set_progress(
                        _base + 0.5 * _step,
                        f"Dokument {_i + 1}/{n_docs} ({_name}): Agent 2 (Updater) läuft "
                        f"[{len(codes)} Ziffer(n), {len(concepts)} Konzept(e) erkannt] …",
                    )

                with llm_logger.run("GoÄ-Analyse", document=doc["name"],
                                    version_old=version_old, version_new=version_new,
                                    requirements=", ".join(requirement_sources) or "keine"):
                    response = analyze_avb_agentic(
                        doc["text"], version_old, version_new, api_key=api_key,
                        on_profiler_done=_on_profiler_done,
                        requirements_block=requirements_block,
                    )
                    llm_logger.log_event("GoÄ Validierung (deterministisch)", "validation", {
                        "proposals": [
                            {"clause": u.clause_reference, "section": u.document_section, "valid": u.valid,
                             "found_in_document": u.found_in_document, "is_noop": u.is_noop, "note": u.note}
                            for u in validate_avb_updates(doc["text"], response["updates"])
                        ],
                    })
                updates = response["updates"]
                usage = response.get("usage", {})
                profiler_usage = response.get("profiler_usage")
                updater_usage = response.get("updater_usage")
                profiled_codes = response.get("profiled_codes")
                profiled_concepts = response.get("profiled_concepts")

                st.session_state["avb_results"].append({
                    "name": doc["name"],
                    "text": doc["text"],
                    "updates": updates,
                    "usage": usage,
                    "profiler_usage": profiler_usage,
                    "updater_usage": updater_usage,
                    "profiled_codes": profiled_codes,
                    "profiled_concepts": profiled_concepts,
                    "raw_bytes": doc["raw_bytes"],
                    "requirements": requirements,
                    "requirement_sources": requirement_sources,
                    "requirement_gaps": response.get("requirement_gaps", []) if requirements else [],
                    "requirement_assessment": response.get("requirement_assessment", []) if requirements else [],
                    "version_old": version_old,
                    "version_new": version_new,
                    "model": llm_logger.current_model(),
                })
                _set_progress((i + 1) / n_docs, f"Dokument {i + 1}/{n_docs} ({doc['name']}): fertig.")
            st.session_state["avb_error"] = None
        except Exception as e:
            st.session_state["avb_error"] = str(e)
        finally:
            progress_bar.empty()

    return version_old, version_new


def render_avb_tab():
    st.info(
        "⚠️ Entwurfswerkzeug für die Fachabteilung (Recht/Produkt). Kein rechtsverbindliches "
        "Ergebnis. Jeder Vorschlag muss vor Verwendung geprüft werden."
    )

    # Bewusst nur noch .docx: PDF-Upload + PDF-Export wurden entfernt (Nutzer-Feedback).
    # Grund: Word laesst sich zuverlaessig UND stiltreu bearbeiten (python-docx haelt
    # Absatz-/Font-Struktur), bei PDF war der stiltreue Pfad immer nur "Best-Effort"
    # (Text-Suche/Redaction ist layoutabhaengig, siehe altes apply_updates_pdf_inplace) -
    # unnoetige Komplexitaet fuer ein Format, das in der Praxis eh meist als Word vorliegt.
    uploaded_files = st.file_uploader(
        "AVB-Dokumente hochladen (Word .docx oder .doc, mehrere möglich)",
        type=["docx", "doc"],
        accept_multiple_files=True,
    )

    # Kundenvorgaben kommen aus dem Reiter "Richtlinien" (gemeinsame Liste in session_state).
    # Snapshot zum Analysezeitpunkt - später übernommene Gaps verändern laufende Ergebnisse nicht.
    requirements = list(get_requirements())
    requirement_sources = list(st.session_state.get("requirement_sources") or [])
    if any(r.origin != "upload" for r in requirements):
        requirement_sources.append("Ergänzungen/Überarbeitungen (GoÄ Intelligence Layer)")
    if requirements:
        with st.expander(f"📏 {len(requirements)} Richtlinien aktiv – werden bei der Umformulierung verbindlich angewendet (Pflege im Reiter „Richtlinien“)"):
            for r in requirements:
                badge = ORIGIN_LABELS.get(r.origin, "")
                st.markdown(f"**{r.id}** · {r.title}" + (f"  ·  _{badge}_" if badge else ""))
                if r.text:
                    st.caption(r.text)
    else:
        st.caption("ℹ️ Keine Richtlinien hinterlegt – optional im Reiter „📏 Richtlinien“. Die Analyse läuft dann rein auf Basis der GoÄ.")

    if not uploaded_files:
        # Ergebnisse bleiben nach einem Reiterwechsel sichtbar (Upload-Widget verliert dabei
        # seinen Inhalt) - z.B. nach dem Übernehmen von Gaps in den Reiter 'Richtlinien'.
        if not st.session_state.get("avb_results"):
            st.caption("Noch kein Dokument hochgeladen.")
            return
        st.caption("ℹ️ Ergebnisse der letzten Analyse. Für eine neue Analyse das Dokument erneut hochladen.")
        version_old = st.session_state["avb_results"][0].get("version_old")
        version_new = st.session_state["avb_results"][0].get("version_new")
    else:
        chosen = _avb_upload_and_analyze(uploaded_files, requirements, requirement_sources)
        if chosen is None:
            return
        version_old, version_new = chosen

    if st.session_state.get("avb_error"):
        st.error(f"Fehler beim API-Call: {st.session_state['avb_error']}")

    if "avb_results" not in st.session_state or not st.session_state["avb_results"]:
        return

    for result in st.session_state["avb_results"]:
        validated = validate_avb_updates(result["text"], result["updates"])
        valid_updates = [u for u in validated if u.valid]
        invalid_updates = [u for u in validated if not u.valid]

        # Chronologisch nach Abschnittsnummer sortieren. Primaer document_section
        # (strukturiertes Feld von Claude), Fallback auf clause_reference fuer
        # Faelle ohne document_section (z.B. Altdaten).
        def _clause_sort_key(u):
            import re as _re
            m = _re.search(r"(\d+(?:\.\d+)*)", getattr(u, "document_section", "") or "") \
                or _re.search(r"(\d+(?:\.\d+)*)", u.clause_reference)
            if not m:
                return (999,)
            return tuple(int(p) for p in m.group(1).split("."))

        valid_updates.sort(key=_clause_sort_key)

        st.divider()
        st.subheader(f"📄 {result['name']}")
        m1, m2 = st.columns(2)
        m1.metric("✅ Validiert, freigebbar", len(valid_updates))
        m2.metric("🚫 Verworfen (Quality Check)", len(invalid_updates))

        usage = result.get("usage") or {}
        if usage:
            elapsed = usage.get("elapsed_seconds")
            cache_read = usage.get("cache_read_input_tokens", 0)
            cache_total = usage.get("input_tokens", 0) + usage.get("cache_creation_input_tokens", 0) + cache_read
            cache_pct = (cache_read / cache_total * 100) if cache_total else 0
            c1, c2 = st.columns(2)
            c1.metric("⏱️ Dauer", f"{elapsed:.1f}s" if elapsed is not None else "n/a")
            c2.metric("📦 Aus Cache gelesen", f"{cache_pct:.0f}%")

        if result.get("profiler_usage") and result.get("updater_usage"):
            pu, uu = result["profiler_usage"], result["updater_usage"]
            with st.expander("🧩 2-Step-Aufschlüsselung (Profiler vs. Updater)"):
                b1, b2 = st.columns(2)
                b1.metric("Agent 1 (Profiler)", f"{pu.get('elapsed_seconds', 0):.1f}s")
                b2.metric("Agent 2 (Updater)", f"{uu.get('elapsed_seconds', 0):.1f}s")
                codes = result.get("profiled_codes") or []
                concepts = result.get("profiled_concepts") or []
                st.caption(
                    f"Vom Profiler erkannt — Ziffern: {', '.join(codes) if codes else '—'} · "
                    f"Konzepte: {', '.join(concepts) if concepts else '—'}"
                )

        coverage = check_coverage(result["text"], result["updates"], version_old, version_new)
        if coverage.mentioned_codes:
            if not coverage.missed_codes and not coverage.factual_errors:
                st.success(
                    f"✅ Deterministischer Coverage-Check: alle {len(coverage.mentioned_codes)} im Text explizit "
                    f"genannten Ziffer(n) wurden adressiert. Keine Faktenwidersprüche gegen die GoÄ-DB gefunden."
                )
            else:
                msg = []
                if coverage.missed_codes:
                    msg.append(f"{len(coverage.missed_codes)} genannte Ziffer(n) nicht adressiert: {', '.join(sorted(coverage.missed_codes))}")
                if coverage.factual_errors:
                    msg.append(f"{len(coverage.factual_errors)} Faktenwidersprüche gefunden")
                st.warning(f"⚠️ Deterministischer Coverage-Check: {'; '.join(msg)}.")
                if coverage.factual_errors:
                    with st.expander("Details zu den Faktenwidersprüchen"):
                        for err in coverage.factual_errors:
                            st.caption(f"- {err}")
        else:
            st.caption("ℹ️ Coverage-Check: keine expliziten Ziffer-Erwähnungen im Dokument gefunden (Recall-Floor nicht anwendbar).")

        result_requirements = result.get("requirements") or []
        req_check = (
            check_requirement_refs(result_requirements, valid_updates, result.get("requirement_assessment"))
            if result_requirements else None
        )
        if req_check:
            checks = req_check["checks"]
            n_used = sum(1 for c in checks if c.used_in)
            n_conflict = sum(1 for c in checks if c.status == "widerspruch_zur_neuen_goae")
            gaps = result.get("requirement_gaps") or []

            st.markdown("#### 🧭 Abdeckung Ihrer Vorgaben")
            v1, v2, v3 = st.columns(3)
            v1.metric("Vorgaben angewendet", f"{n_used} / {len(checks)}")
            v2.metric("Widerspruch zur neuen GoÄ", n_conflict)
            v3.metric("Lücken in den Vorgaben", len(gaps))
            st.dataframe(
                [
                    {
                        "Vorgabe": c.requirement.id,
                        "Titel": c.requirement.title,
                        "Status": STATUS_LABELS.get(c.status, c.status),
                        "Angewendet in (Klauseln)": ", ".join(c.used_in) or "–",
                        "Kommentar": c.comment or "–",
                    }
                    for c in checks
                ],
                width="stretch",
                hide_index=True,
            )
            st.caption(
                "„Angewendet in“ wird deterministisch aus den Klausel-Vorschlägen gezählt, nicht aus der "
                "Selbstauskunft des Modells. Als angewendet bewertete Vorgaben, die in keiner Klausel "
                "referenziert werden, erscheinen als „inkonsistent“."
            )
            for c in checks:
                if c.status == "widerspruch_zur_neuen_goae":
                    st.error(f"🔴 **{c.requirement.id} – {c.requirement.title}** passt nicht zur neuen GoÄ und wurde nicht angewendet: {c.comment}")
            if req_check["unknown_refs"]:
                st.warning(
                    "Unbekannte Vorgaben-IDs referenziert: "
                    + "; ".join(f"{k}: {', '.join(v)}" for k, v in req_check["unknown_refs"].items())
                )

            st.markdown(f"#### 🧩 Lücken in Ihren Vorgaben ({len(gaps)})")
            if not result.get("requirement_assessment") and not valid_updates:
                st.warning(
                    "Die KI hat weder Vorschläge noch eine Bewertung der Vorgaben geliefert – das Ergebnis "
                    "ist unvollständig. Bitte die Analyse erneut starten."
                )
            elif not gaps:
                st.caption("Keine Lücken identifiziert: alle betroffenen Stellen sind durch Vorgaben abgedeckt.")
            for j, g in enumerate(gaps):
                with st.container(border=True):
                    where = f" · Abschnitt {g['document_section']}" if g.get("document_section") else " · dokumentweit"
                    st.markdown(f"**{g.get('gap_topic', 'Lücke')}**{where}")
                    st.markdown(g.get("description", ""))
                    if g.get("accepted_as"):
                        st.success(
                            f"✅ Als **{g['accepted_as']}** in die Richtlinien übernommen (siehe Reiter „📏 Richtlinien“). "
                            "Gilt ab der nächsten Analyse."
                        )
                        st.caption(g.get("accepted_text", ""))
                        continue
                    gap_key = f"gap_text_{result['name']}_{j}"
                    st.text_area(
                        "Vorgeschlagene Ergänzung Ihrer Vorgaben (bearbeitbar)",
                        value=g.get("suggested_requirement_text", ""),
                        key=gap_key,
                        height=90,
                    )
                    if st.button("➕ Als neue Richtlinie übernehmen", key=f"gap_accept_{result['name']}_{j}"):
                        text = str(st.session_state.get(gap_key, g.get("suggested_requirement_text", ""))).strip()
                        if text:
                            new_req = add_requirement(
                                g.get("gap_topic", "Ergänzung"), text, origin="gap",
                                note=f"Aus Gap-Analyse von {result['name']}"
                                     + (f", Abschnitt {g['document_section']}" if g.get("document_section") else ""),
                            )
                            g["accepted_as"] = new_req.id
                            g["accepted_text"] = new_req.text
                            st.rerun()

        if invalid_updates:
            with st.expander(f"🚫 {len(invalid_updates)} verworfene Vorschläge ansehen (Grund)"):
                for u in invalid_updates:
                    st.markdown(f"**{u.clause_reference}** — {u.note}")

        if not valid_updates:
            st.warning("Keine validierten Vorschläge zum Freigeben vorhanden.")
            continue

        st.markdown(
            "**Freigabe pro Klausel** — Checkbox an-/abwählen, Details per Klick aufklappen. "
            "Nur ausgewählte Klauseln werden übernommen."
        )
        approved_flags = []
        for i, u in enumerate(valid_updates):
            # Toggle-Pattern (identisch zu Diff-Tab): on_click setzt State vor dem Neurendern,
            # damit Pfeil-Symbol und Detailblock immer synchron sind.
            clause_key = f"clause_open_{result['name']}_{i}"

            def _toggle_clause(_k=clause_key):
                st.session_state[_k] = not st.session_state.get(_k, False)

            is_open = st.session_state.get(clause_key, False)
            arrow = "▼" if is_open else "▶"

            row_left, row_right = st.columns([8, 1])
            with row_left:
                approved = st.checkbox(
                    f"**{u.clause_reference}** übernehmen",
                    value=True,
                    key=f"approve_{result['name']}_{i}",
                )
                approved_flags.append(approved)
                # Begründung immer sichtbar (auch zugeklappt): "100 % der Änderungen mit Begründung".
                chips = [f"`{b}`" for b in goae_basis_labels(u)]
                if result_requirements:
                    if u.applied_requirements:
                        chips += [f"📏 `{rid}`" for rid in u.applied_requirements]
                    else:
                        chips.append("⚠️ keine Vorgabe vorhanden – Vorschlag rein aus GoÄ-Analyse")
                st.caption(f"💬 {u.reasoning}" + (f"  \n{' · '.join(chips)}" if chips else ""))
            with row_right:
                st.button(
                    arrow,
                    key=f"toggle_{result['name']}_{i}",
                    on_click=_toggle_clause,
                    help="Details auf-/zuklappen",
                )

            # edit_key immer initialisieren – auch wenn zugeklappt – damit der Export-Block
            # beim Anwenden den aktuellen Wert lesen kann. Kein value= im text_area übergeben,
            # damit Streamlit den session_state-Wert nie überschreibt.
            edit_key = f"edit_{result['name']}_{i}"
            if edit_key not in st.session_state:
                st.session_state[edit_key] = u.proposed_text

            if is_open:
                with st.container(border=True):
                    if u.related_goae_codes:
                        st.caption(f"Bezug: Ziffer(n) {', '.join(u.related_goae_codes)}")
                    current_edit = str(st.session_state.get(edit_key, u.proposed_text)).strip()
                    st.markdown(
                        build_document_view_html("Original", "Aktueller Vorschlag", u.original_excerpt, current_edit),
                        unsafe_allow_html=True,
                    )
                    st.text_area(
                        "✏️ Formulierung anpassen",
                        key=edit_key,
                        height=100,
                    )
                    hitl_active = current_edit != str(u.proposed_text).strip()
                    if hitl_active:
                        st.caption("✅ Eigene HITL-Formulierung aktiv — diese Fassung wird für den DOCX-Export verwendet.")
                    else:
                        st.caption("Claude-Vorschlag unverändert — Text oben direkt bearbeiten.")

                    st.markdown("**🧾 Begründung der Änderung**")
                    basis = goae_basis_labels(u)
                    reason_lines = [
                        f"- **Warum:** {u.reasoning}",
                        f"- **GoÄ-Bezug:** {'; '.join(basis) if basis else '–'}",
                    ]
                    if result_requirements:
                        if u.applied_requirements:
                            req_by_id = {r.id: r for r in result_requirements}
                            names = ", ".join(
                                f"{rid} ({req_by_id[rid].title})" if rid in req_by_id else f"{rid} (unbekannt)"
                                for rid in u.applied_requirements
                            )
                            reason_lines.append(f"- **Angewandte Vorgaben:** {names}")
                            if u.requirement_note:
                                reason_lines.append(f"- **Umsetzung:** {u.requirement_note}")
                        else:
                            reason_lines.append("- **Angewandte Vorgaben:** keine passende Vorgabe vorhanden (siehe Lücken)")
                    reason_lines.append(
                        "- **Status:** " + ("durch Fachbereich angepasst" if hitl_active else "KI-Vorschlag, noch unverändert")
                    )
                    st.markdown("\n".join(reason_lines))
                    with st.expander("📄 Im Original-Dokument anzeigen"):
                        st.markdown(
                            build_highlighted_document_html(result["text"], u.original_excerpt, label=result["name"]),
                            unsafe_allow_html=True,
                        )
                    if u.related_goae_codes or u.related_general_provisions:
                        with st.expander("🔍 GoÄ-Quelle anzeigen"):
                            for code in u.related_goae_codes:
                                old_chunk = get_chunk(version_old, code)
                                new_chunk = get_chunk(version_new, code)
                                old_src = old_chunk["raw_text"] if old_chunk else "Ziffer nicht in Basisversion vorhanden."
                                new_src = new_chunk["raw_text"] if new_chunk else "Ziffer nicht in Reformversion vorhanden."
                                st.markdown(
                                    build_document_view_html(
                                        f"Alt ({version_old})", f"Neu ({version_new})", old_src, new_src, code
                                    ),
                                    unsafe_allow_html=True,
                                )
                                if new_chunk:
                                    neighbors = list_codes_by_chapter(version_new, new_chunk["chapter"], exclude_code=code)
                                    if neighbors:
                                        neighbor_list = ", ".join(n["code"] for n in neighbors)
                                        st.caption(f"Kapitel-Nachbarschaft ({new_chunk['chapter']}): Ziffer {neighbor_list}")
                            for topic in u.related_general_provisions:
                                prov = get_provision_by_topic(topic)
                                if prov is None:
                                    st.caption(f"Unbekanntes Topic: {topic}")
                                    continue
                                st.markdown(
                                    build_document_view_html(
                                        f"Alt ({prov['old_reference']})",
                                        f"Neu ({prov['new_reference']})",
                                        prov["old_rule"],
                                        prov["new_rule"],
                                        topic,
                                    ),
                                    unsafe_allow_html=True,
                                )

        n_selected = sum(approved_flags)
        st.info(f"{n_selected} von {len(valid_updates)} Vorschlägen ausgewählt.")

        # Der Button aktiviert den Exportbereich dauerhaft für dieses Dokument. Danach bleibt
        # der Bereich auch bei Reruns sichtbar. Änderungen in einem HITL-Textfeld lösen einen
        # Rerun aus, selected_updates und alle DOCX-Bytes werden dabei mit dem aktuellen Text
        # neu aufgebaut. Dadurch enthalten die Download-Dateien immer die sichtbare Fassung.
        applied_key = f"applied_{result['name']}"
        if st.button(
            f"✅ Ausgewählte Änderungen für {result['name']} anwenden",
            key=f"apply_{result['name']}",
        ):
            st.session_state[applied_key] = True

        if st.session_state.get(applied_key):
            selected_updates = []
            original_proposals = []  # positionsgleich zu selected_updates, für das Änderungsprotokoll
            empty_edits = []

            for i, (u, approved) in enumerate(zip(valid_updates, approved_flags)):
                if not approved:
                    continue

                edit_key = f"edit_{result['name']}_{i}"
                edited_text = str(
                    st.session_state.get(edit_key, u.proposed_text)
                ).strip()

                if not edited_text:
                    empty_edits.append(u.clause_reference)
                    continue

                # Immer ein neues Objekt mit dem aktuellen Textfeldinhalt erzeugen. So wird
                # weder ein veralteter Claude-Vorschlag noch ein früherer HITL-Stand exportiert.
                selected_updates.append(
                    dataclass_replace(u, proposed_text=edited_text)
                )
                original_proposals.append(u.proposed_text)

            for clause_reference in empty_edits:
                st.warning(
                    f"Die neue Formulierung für '{clause_reference}' ist leer und wird nicht übernommen."
                )

            if not selected_updates:
                st.warning("Keine Klausel mit einer gültigen neuen Formulierung ausgewählt.")
            else:
                with st.expander(
                    "🔎 Vorschau der aktuell zu übernehmenden HITL-Texte",
                    expanded=False,
                ):
                    for update in selected_updates:
                        st.markdown(f"**{update.clause_reference}**")
                        st.code(update.proposed_text, language=None)

                stem = Path(result["name"]).stem
                dl_row1 = st.columns(2)
                dl_row2 = st.columns(2)
                dl_track, dl5 = dl_row1
                dl3, dl4 = dl_row2

                try:
                    clean_bytes, clean_warnings = apply_updates_docx_inplace(
                        result["raw_bytes"],
                        selected_updates,
                        mark_changes=False,
                    )
                    marked_bytes, marked_warnings = apply_updates_docx_inplace(
                        result["raw_bytes"],
                        selected_updates,
                        mark_changes=True,
                    )
                    tracked_bytes, tracked_warnings = apply_updates_docx_inplace(
                        result["raw_bytes"],
                        selected_updates,
                        track_changes=True,
                    )

                    dl_track.download_button(
                        "📝 Word mit Änderungsverfolgung",
                        data=tracked_bytes,
                        file_name=f"{stem}_Aenderungsverfolgung.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"dl_tracked_{result['name']}",
                        help=(
                            "Öffnet in Word im Modus „Änderungen nachverfolgen“: jede Änderung kann unter "
                            "Überprüfen → Annehmen/Ablehnen einzeln übernommen werden. Begründung als Kommentar."
                        ),
                    )

                    dl3.download_button(
                        "📐 Stiltreu (bereinigt)",
                        data=clean_bytes,
                        file_name=f"{stem}_stiltreu_bereinigt.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"dl_inplace_clean_{result['name']}",
                    )
                    dl4.download_button(
                        "📐 Stiltreu (mit Änderungsmarkierung)",
                        data=marked_bytes,
                        file_name=f"{stem}_stiltreu_markiert.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"dl_inplace_marked_{result['name']}",
                        help="Änderungen gelb markiert, Begründung je Textstelle als Word-Kommentar.",
                    )
                    protocol_bytes = build_change_protocol_docx(
                        result["name"],
                        selected_updates,
                        original_proposals,
                        meta={
                            "goae_old": result.get("version_old", version_old),
                            "goae_new": result.get("version_new", version_new),
                            "model": result.get("model", ""),
                            "requirements_sources": result.get("requirement_sources") or [],
                        },
                        requirement_checks=req_check["checks"] if req_check else None,
                        requirement_gaps=result.get("requirement_gaps") if req_check else None,
                    )
                    dl5.download_button(
                        "📋 Änderungsprotokoll",
                        data=protocol_bytes,
                        file_name=f"{stem}_Aenderungsprotokoll.docx",
                        mime="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        key=f"dl_protocol_{result['name']}",
                        help="Begründung je Textstelle, GoÄ-Bezug, angewandte Vorgaben, Lücken.",
                    )

                    all_warnings = sorted(set(clean_warnings + marked_warnings + tracked_warnings))
                    if all_warnings:
                        with st.expander(
                            f"⚠️ {len(all_warnings)} Klausel(n) nicht stiltreu übernehmbar"
                        ):
                            for warning in all_warnings:
                                st.caption(warning)

                    st.success(
                        f"{len(selected_updates)} Änderung(en) wurden mit den aktuellen "
                        "HITL-Texten für den Download vorbereitet."
                    )
                except Exception as e:
                    st.error(f"Stiltreuer Export fehlgeschlagen: {e}")

    # Golden-Test-Set: am Ende des AVB-Tabs, zugeklappt — nur relevant für interne
    # Qualitätsprüfung, nicht für den Demo-Ablauf. War vorher ein separater Tab.
    st.divider()
    with st.expander("🧪 Golden-Test-Set (Qualitätsprüfung)", expanded=False):
        st.caption(
            "Gemessene Precision/Recall gegen vorläufige, unbestätigte Labels. "
            "Ersetzt keine fachliche Prüfung."
        )
        with open(GOLDEN_TEST_PATH, "r", encoding="utf-8") as f:
            golden = json.load(f)
        st.caption(golden["_disclaimer"])

        api_key_gt = get_active_api_key()
        if not api_key_gt:
            st.warning("Für den Golden-Test-Set-Lauf wird ein Anthropic API-Key benötigt (Sidebar oder .env).")

        if st.button("▶️ Golden-Test-Set jetzt ausführen", key="gt_run"):
            if not api_key_gt:
                st.warning("Bitte zuerst einen Anthropic API-Key eintragen.")
            else:
                versions_gt = list_versions()
                if len(versions_gt) < 2:
                    st.warning("Für den Golden-Test-Set-Lauf werden zwei GoÄ-Versionen in der DB benötigt.")
                else:
                    v_old_gt, v_new_gt = versions_gt[0], versions_gt[min(1, len(versions_gt) - 1)]
                    run_results = []
                    with st.spinner("Golden-Test-Set läuft …"):
                        for case in golden["cases"]:
                            path = ROOT / case["file_path"]
                            try:
                                if path.suffix.lower() == ".docx":
                                    with open(path, "rb") as f:
                                        text = extract_docx_text(f)
                                else:
                                    from pypdf import PdfReader
                                    reader = PdfReader(str(path))
                                    text = "\n".join(p.extract_text() or "" for p in reader.pages)
                            except Exception as e:
                                st.error(f"Konnte {case['document']} nicht laden: {e}")
                                continue

                            response = analyze_avb_agentic(text, v_old_gt, v_new_gt, api_key=api_key_gt)
                            updates = response["updates"]
                            gt_coverage = check_coverage(text, updates, v_old_gt, v_new_gt)

                            n_updates = len(updates)
                            passed = True
                            reasons = []
                            if "expected_min_updates" in case and n_updates < case["expected_min_updates"]:
                                passed = False
                                reasons.append(f"erwartet mind. {case['expected_min_updates']} Vorschläge, bekam {n_updates}")
                            if "expected_max_updates" in case and n_updates > case["expected_max_updates"]:
                                passed = False
                                reasons.append(f"erwartet max. {case['expected_max_updates']} Vorschläge, bekam {n_updates}")
                            if case.get("expected_flagged_topics_any_of"):
                                found_topics = set()
                                for u in updates:
                                    found_topics.update(u.get("related_general_provisions", []))
                                if not (found_topics & set(case["expected_flagged_topics_any_of"])):
                                    passed = False
                                    reasons.append("keines der erwarteten Themen wurde referenziert")
                            if gt_coverage.factual_errors:
                                passed = False
                                reasons.append(f"{len(gt_coverage.factual_errors)} Faktenwidersprüche")

                            run_results.append({
                                "case": case, "n_updates": n_updates, "coverage": gt_coverage,
                                "usage": response.get("usage", {}), "passed": passed, "reasons": reasons,
                            })

                    n_passed = sum(1 for r in run_results if r["passed"])
                    total_cost = sum(r["usage"].get("estimated_cost_usd", 0) for r in run_results)
                    total_time = sum(r["usage"].get("elapsed_seconds", 0) for r in run_results)
                    m1, m2, m3 = st.columns(3)
                    m1.metric("Bestanden", f"{n_passed} / {len(run_results)}")
                    m2.metric("Gesamtkosten", f"${total_cost:.4f}")
                    m3.metric("Gesamtdauer", f"{total_time:.1f}s")

                    for r in run_results:
                        icon = "✅" if r["passed"] else "❌"
                        with st.container(border=True):
                            st.markdown(
                                f"{icon} **{r['case']['document']}** — {r['n_updates']} Vorschläge, "
                                f"${r['usage'].get('estimated_cost_usd', 0):.4f}, {r['usage'].get('elapsed_seconds', 0):.1f}s"
                            )
                            st.caption(r["case"]["note"])
                            for reason in r["reasons"]:
                                st.caption(f"⚠️ {reason}")


view_options = {
    "diff": "📑 GoÄ Diff Checker",
    "rules": "📏 Richtlinien",
    "avb": "📄 AVB Update - GoÄ",
}
# Deep-Link-Unterstuetzung: ?view=diff | rules | avb waehlt die Ansicht beim ersten Laden vor.
# Das KI-Protokoll ist fuer die Demo aus der Navigation entfernt und nur noch intern ueber
# ?view=log erreichbar (Fehlersuche: Prompts, Thinking, Tokens, Kosten).
requested_view = st.query_params.get("view", "diff")
if requested_view == "log":
    render_llm_log()
    st.stop()
if requested_view not in view_options:
    requested_view = "diff"

selected_label = st.radio(
    "Ansicht",
    options=list(view_options.values()),
    index=list(view_options.keys()).index(requested_view),
    horizontal=True,
    label_visibility="collapsed",
)

if selected_label == view_options["diff"]:
    render_diff_tab()
elif selected_label == view_options["rules"]:
    render_requirements_tab()
else:
    render_avb_tab()
