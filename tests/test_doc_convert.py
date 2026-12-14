import io
import zipfile

from goae.core.doc_convert import remove_external_image_links

NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
      'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
      'xmlns:v="urn:schemas-microsoft-com:vml" '
      'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"')
IMG = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/image"


def make_docx(body_xml: str, relationships: list[tuple[str, str, bool]]) -> bytes:
    rels = "".join(
        f'<Relationship Id="{rid}" Type="{IMG}" Target="{target}"' + (' TargetMode="External"' if ext else "") + "/>"
        for rid, target, ext in relationships
    )
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("word/document.xml", f"<w:document {NS}><w:body>{body_xml}</w:body></w:document>")
        z.writestr("word/_rels/document.xml.rels",
                   f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{rels}</Relationships>')
    return buf.getvalue()


def read_parts(docx_bytes: bytes) -> tuple[str, str]:
    with zipfile.ZipFile(io.BytesIO(docx_bytes)) as z:
        return z.read("word/document.xml").decode(), z.read("word/_rels/document.xml.rels").decode()


def test_external_link_is_removed_when_image_is_also_embedded():
    src = make_docx('<w:p><v:imagedata r:id="rId1" r:href="rId2"/></w:p>',
                    [("rId1", "media/image1.wmf", False), ("rId2", "file:///C:/logo.eps", True)])
    out, removed = remove_external_image_links(src)
    xml, rels = read_parts(out)
    assert removed == 1
    assert 'r:href' not in xml and 'r:id="rId1"' in xml
    assert 'Id="rId2"' not in rels and 'Id="rId1"' in rels          # unbenutzte Relationship entfernt


def test_mac_pict_reference_is_removed():
    src = make_docx('<w:p><v:imagedata r:id="rId1" r:pict="rId3"/></w:p>',
                    [("rId1", "media/image1.wmf", False), ("rId3", "media/image1.pcz", False)])
    out, removed = remove_external_image_links(src)
    xml, rels = read_parts(out)
    assert removed == 1 and 'r:pict' not in xml and 'Id="rId3"' not in rels


def test_drawingml_blip_with_link_is_cleaned():
    src = make_docx('<w:p><a:blip r:embed="rId1" r:link="rId2"/></w:p>',
                    [("rId1", "media/image1.png", False), ("rId2", "file:///x.png", True)])
    out, removed = remove_external_image_links(src)
    assert removed == 1 and 'r:link' not in read_parts(out)[0]


def test_link_without_embedded_fallback_is_kept():
    body = '<w:p><v:imagedata r:href="rId2"/></w:p>'
    src = make_docx(body, [("rId2", "file:///C:/logo.eps", True)])
    out, removed = remove_external_image_links(src)
    assert removed == 0 and out == src                           # Original-Bytes unveraendert


def test_document_without_images_is_returned_unchanged():
    src = make_docx("<w:p><w:r><w:t>Nur Text</w:t></w:r></w:p>", [])
    out, removed = remove_external_image_links(src)
    assert removed == 0 and out == src


def test_result_is_still_a_valid_zip_with_all_parts():
    src = make_docx('<w:p><v:imagedata r:id="rId1" r:href="rId2"/></w:p>',
                    [("rId1", "m.wmf", False), ("rId2", "file:///a", True)])
    out, _ = remove_external_image_links(src)
    with zipfile.ZipFile(io.BytesIO(out)) as z:
        assert z.testzip() is None
        assert set(z.namelist()) == {"word/document.xml", "word/_rels/document.xml.rels"}
