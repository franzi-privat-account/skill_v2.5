"""
.doc → .docx-Konvertierung für den AVB-Upload.

Nutzt Microsoft Word per COM-Automation (nur Windows mit installiertem Word,
Python-Paket 'comtypes'). Ergebnis ist ein normales .docx, das anschließend
wie jeder andere Word-Upload verarbeitet wird.
"""
from __future__ import annotations

import io
import os
import re
import tempfile
import threading
import zipfile
from pathlib import Path

# Word constants
_WD_FORMAT_XML_DOCUMENT = 12                 # WdSaveFormat: .docx
_WD_ALERTS_NONE = 0                          # WdAlertLevel
_MSO_AUTOMATION_SECURITY_FORCE_DISABLE = 3   # never run macros of uploaded files

# Streamlit runs every session in its own thread; Word automation does not
# support parallel calls, so conversions are processed one after another.
_word_lock = threading.Lock()

_RE_IMAGE_ELEMENT = re.compile(r"<(?:v:imagedata|a:blip)\b[^>]*>")
_RE_LINK_ATTR = re.compile(r'\s+r:(href|link|pict)="([^"]+)"')


def _word_save_as_docx(doc_path: str, docx_path: str) -> None:
    """Lässt Microsoft Word eine .doc-Datei als .docx speichern."""
    try:
        import comtypes
        import comtypes.client
    except ImportError as e:
        raise RuntimeError(
            ".doc-Dateien werden nur unter Windows mit installiertem Word unterstützt "
            "(Python-Paket 'comtypes' fehlt). Alternativ die Datei in Word als .docx speichern."
        ) from e

    # Word needs absolute paths
    doc_path = str(Path(doc_path).resolve())
    docx_path = str(Path(docx_path).resolve())

    with _word_lock:
        comtypes.CoInitialize()  # required in non-main threads (Streamlit)
        word = None
        doc = None
        word_was_in_use = False
        try:
            word = comtypes.client.CreateObject("Word.Application")
            # If CreateObject attached to a Word the user is working in: leave its
            # documents alone and do not quit it at the end.
            word_was_in_use = word.Documents.Count > 0
            if not word_was_in_use:
                word.Visible = False
            word.DisplayAlerts = _WD_ALERTS_NONE
            word.AutomationSecurity = _MSO_AUTOMATION_SECURITY_FORCE_DISABLE
            doc = word.Documents.Open(
                FileName=doc_path,
                ConfirmConversions=False,
                ReadOnly=True,
                AddToRecentFiles=False,
                # A protected file raises an error instead of opening a password dialog
                # that nobody can see.
                PasswordDocument="",
                Visible=False,
            )
            doc.SaveAs2(FileName=docx_path, FileFormat=_WD_FORMAT_XML_DOCUMENT)
        finally:
            if doc is not None:
                doc.Close(SaveChanges=False)
            if word is not None and not word_was_in_use:
                word.Quit()
            word = None
            doc = None
            comtypes.CoUninitialize()


def remove_external_image_links(docx_bytes: bytes) -> tuple[bytes, int]:
    """
    Repariert Bilder alter .doc-Vorlagen nach der Word-Konvertierung. Deren Bilder verweisen
    teils auf
    - eine externe Datei (r:href, z.B. ein .eps-Logo): Word blockiert sie in der Geschützten Ansicht,
    - ein Mac-PICT (r:pict, .pcz): Word für Windows zeigt dann nur ein ✕.
    Beide Verweise werden entfernt, wenn das Bild zusätzlich eingebettet ist (r:id / r:embed);
    Word nutzt dann das eingebettete Bild (WMF).
    """
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as zin:
        infos = zin.infolist()
        data = {i.filename: zin.read(i.filename) for i in infos}

    removed = 0
    for rels_name in [n for n in data if re.match(r"word/_rels/[^/]+\.xml\.rels$", n)]:
        part_name = "word/" + rels_name.split("/")[-1][: -len(".rels")]
        if part_name not in data:
            continue
        rels = data[rels_name].decode("utf-8")
        xml = data[part_name].decode("utf-8")
        dropped_ids: set[str] = set()

        def _strip(m: re.Match) -> str:
            nonlocal removed
            tag = m.group(0)
            if not re.search(r'\br:(?:id|embed)="', tag):
                return tag

            def _drop(a: re.Match) -> str:
                dropped_ids.add(a.group(2))
                return ""

            new_tag = _RE_LINK_ATTR.sub(_drop, tag)
            removed += new_tag != tag
            return new_tag

        xml = _RE_IMAGE_ELEMENT.sub(_strip, xml)
        unused_ids = {i for i in dropped_ids if f'"{i}"' not in xml}
        if not dropped_ids:
            continue
        rels = re.sub(
            r"<Relationship\b[^>]*>",
            lambda m: "" if (re.search(r'Id="([^"]+)"', m.group(0)) or [None, None])[1] in unused_ids else m.group(0),
            rels,
        )
        data[part_name] = xml.encode("utf-8")
        data[rels_name] = rels.encode("utf-8")

    if not removed:
        return docx_bytes, 0
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zout:
        for info in infos:
            zout.writestr(info, data[info.filename])
    return out.getvalue(), removed


def convert_doc_to_docx(file_bytes: bytes) -> bytes:
    """
    Konvertiert ein .doc-Dokument in .docx via Microsoft Word COM-Automation.
    Erfordert Microsoft Word auf dem System.
    """
    tf_in = tempfile.NamedTemporaryFile(suffix=".doc", delete=False)
    tf_in.write(file_bytes)
    tf_in.close()
    tf_out_path = tf_in.name + ".docx"

    try:
        _word_save_as_docx(tf_in.name, tf_out_path)
        with open(tf_out_path, "rb") as f:
            converted = f.read()
    except RuntimeError:
        raise
    except Exception as e:
        raise RuntimeError(
            f".doc-Konvertierung fehlgeschlagen. Microsoft Word muss installiert sein. Detail: {e}"
        ) from e
    finally:
        for p in (tf_in.name, tf_out_path):
            try:
                os.unlink(p)
            except Exception:
                pass
    return remove_external_image_links(converted)[0]
