"""Upload validation and text extraction for PDF, DOCX and TXT."""
import io
import zipfile

import pytest

from app.services.documents import DocumentError, parse_document, resolve_stored, store_document

BODY = "The system shall provide an online store with card payments and a React frontend. " * 3
MAX = 1024 * 1024


def make_pdf(text: str) -> bytes:
    """A minimal valid one-page PDF with a text stream (built by hand, no extra library)."""
    stream = f"BT /F1 10 Tf 20 700 Td ({text}) Tj ET".encode()
    objs = [b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
            b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, o in enumerate(objs, 1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + o + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref))
    return out.getvalue()


def make_docx(text: str) -> bytes:
    import docx
    d = docx.Document()
    d.add_paragraph(text)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def test_txt_ok():
    doc = parse_document("rfp.txt", BODY.encode(), MAX)
    assert doc.kind == "txt" and "online store" in doc.text


def test_pdf_ok():
    doc = parse_document("rfp.pdf", make_pdf(BODY[:200]), MAX)
    assert doc.kind == "pdf" and "online store" in doc.text


def test_docx_ok():
    doc = parse_document("RFP.DOCX", make_docx(BODY), MAX)
    assert doc.kind == "docx" and "card payments" in doc.text


@pytest.mark.parametrize("name,data,code", [
    ("rfp.exe", b"MZ....", "file_type_not_allowed"),
    ("rfp.pdf", b"not a pdf at all", "file_content_mismatch"),
    ("rfp.docx", b"%PDF-1.4 fake", "file_content_mismatch"),
    ("rfp.txt", b"\x00\x01binary", "file_content_mismatch"),
    ("rfp.txt", b"\xff\xfe\xfa", "file_content_mismatch"),
    ("rfp.txt", b"", "file_empty"),
    ("rfp.txt", b"too short", "file_no_text"),
    ("rfp.txt", b"x" * (MAX + 1), "file_too_large"),
    ("rfp.pdf", b"%PDF-1.4 garbage that is not a pdf", "file_unreadable"),
])
def test_rejections(name, data, code):
    with pytest.raises(DocumentError) as exc:
        parse_document(name, data, MAX)
    assert exc.value.code == code


def test_zip_without_word_document_is_rejected():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("hello.txt", "hi")
    with pytest.raises(DocumentError) as exc:
        parse_document("x.docx", buf.getvalue(), MAX)
    assert exc.value.code == "file_content_mismatch"


def test_storage_uses_random_names_and_blocks_traversal(tmp_path):
    name = store_document(tmp_path, "pdf", b"%PDF-1.4")
    assert name.endswith(".pdf") and len(name) == 36
    assert resolve_stored(tmp_path, name) is not None
    assert resolve_stored(tmp_path, "../etc/passwd") is None


def test_upload_api_rejects_bad_files(market):
    client = market.register("client", "u@example.com")
    r = client.post("/api/v1/client/projects", data={"title": "Bad"},
                    files={"file": ("rfp.pdf", io.BytesIO(b"MZ not pdf"), "application/pdf")})
    assert r.status_code == 422 and r.json()["detail"] == "file_content_mismatch"
    r = client.post("/api/v1/client/projects", data={"title": "Both", "text": BODY},
                    files={"file": ("rfp.txt", io.BytesIO(BODY.encode()), "text/plain")})
    assert r.json()["detail"] == "send_file_or_text"
    r = client.post("/api/v1/client/projects", data={"title": "None"})
    assert r.json()["detail"] == "send_file_or_text"
    r = client.post("/api/v1/client/projects", data={"title": "Short", "text": "tiny"})
    assert r.json()["detail"] == "text_too_short"
    market.settings.max_upload_mb = 0  # 0 MB limit: everything is too large
    r = client.post("/api/v1/client/projects", data={"title": "Big"},
                    files={"file": ("rfp.txt", io.BytesIO(BODY.encode()), "text/plain")})
    assert r.json()["detail"] == "file_too_large"
    assert not market.settings.upload_dir.exists() or not any(market.settings.upload_dir.iterdir())


def test_upload_pdf_and_docx_via_api(market):
    client = market.register("client", "u2@example.com")
    for name, data in (("a.pdf", make_pdf(BODY[:200])), ("b.docx", make_docx(BODY))):
        r = client.post("/api/v1/client/projects", data={"title": name},
                        files={"file": (name, io.BytesIO(data), "application/octet-stream")})
        assert r.status_code == 201, r.text
        assert r.json()["document_type"] == name.split(".")[1] and r.json()["analysis"]["requirements"]
