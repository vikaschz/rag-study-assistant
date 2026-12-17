import io
import uuid
import zipfile
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from docx import Document as DocxDocument
from pptx import Presentation
from pptx.util import Inches
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import Document, DocumentPage
from app.routers import documents as document_routes
from app.services import document_storage
from app.services.document_extractor import ExtractionError, extract_document, extract_docx, extract_pdf, extract_pptx, extract_txt
from conftest import TestingSessionLocal, register_user


@pytest.fixture
def storage_root(tmp_path, monkeypatch):
    root = tmp_path / "storage"
    monkeypatch.setattr(document_storage, "get_storage_root", lambda: root)
    return root


def make_pdf(page_texts: list[str], path=None, password: str | None = None) -> bytes:
    document = fitz.open()
    for text in page_texts:
        page = document.new_page()
        if text:
            page.insert_text((72, 72), text)
    if path is None:
        if password:
            result = document.tobytes(
                encryption=fitz.PDF_ENCRYPT_AES_256, owner_pw="test-owner", user_pw=password
            )
        else:
            result = document.tobytes()
    else:
        options = {"encryption": fitz.PDF_ENCRYPT_AES_256, "owner_pw": "test-owner", "user_pw": password} if password else {}
        document.save(path, **options)
        result = path.read_bytes()
    document.close()
    return result


def make_docx(paragraphs: list[str], table_rows: list[list[str]] | None = None) -> bytes:
    document = DocxDocument()
    for text in paragraphs:
        document.add_paragraph(text)
    if table_rows:
        table = document.add_table(rows=0, cols=len(table_rows[0]))
        for row in table_rows:
            cells = table.add_row().cells
            for cell, text in zip(cells, row):
                cell.text = text
    stream = io.BytesIO()
    document.save(stream)
    return stream.getvalue()


def make_pptx(slides: list[str]) -> bytes:
    presentation = Presentation()
    for text in slides:
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        shape = slide.shapes.add_textbox(Inches(1), Inches(1), Inches(5), Inches(1))
        shape.text = text
    stream = io.BytesIO()
    presentation.save(stream)
    return stream.getvalue()


def make_malformed_office_file(kind: str) -> bytes:
    stream = io.BytesIO()
    main_entry = "word/document.xml" if kind == "docx" else "ppt/presentation.xml"
    with zipfile.ZipFile(stream, "w") as archive:
        archive.writestr("[Content_Types].xml", "not valid xml")
        archive.writestr(main_entry, "not valid xml")
    return stream.getvalue()


def make_project(client, auth_headers):
    response = client.post("/api/projects/", json={"name": "Extraction tests"}, headers=auth_headers)
    assert response.status_code == 201
    return response.json()


def upload(client, project_id, auth_headers, filename, content):
    return client.post(
        f"/api/projects/{project_id}/documents/",
        files={"file": (filename, content, "application/octet-stream")},
        headers=auth_headers,
    )


@pytest.mark.parametrize(
    ("content", "expected_page_count"),
    [(make_pdf(["First page", "Second page"]), 2)],
    ids=["two-page-pdf"],
)
def test_pdf_extraction_preserves_page_numbers_and_text(tmp_path, content, expected_page_count):
    path = tmp_path / "multiple.pdf"
    path.write_bytes(content)

    pages = extract_pdf(path)

    assert [page.page_number for page in pages] == list(range(1, expected_page_count + 1))
    assert "First page" in pages[0].content
    assert "Second page" in pages[1].content


def test_docx_extracts_paragraphs_and_tables_as_one_logical_page(tmp_path):
    path = tmp_path / "notes.docx"
    path.write_bytes(make_docx(["Introduction", "Résumé and café"], [["Topic", "Value"], ["Cells", "Appear"]]))

    pages = extract_docx(path)

    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert "Introduction" in pages[0].content
    assert "Résumé and café" in pages[0].content
    assert "Topic\tValue" in pages[0].content
    assert "Cells\tAppear" in pages[0].content


def test_pptx_extracts_each_slide_and_table_content(tmp_path):
    presentation = Presentation()
    first = presentation.slides.add_slide(presentation.slide_layouts[6])
    text = first.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1))
    text.text = "Slide one"
    table = first.shapes.add_table(1, 2, Inches(1), Inches(2), Inches(4), Inches(1)).table
    table.cell(0, 0).text = "Term"
    table.cell(0, 1).text = "Meaning"
    second = presentation.slides.add_slide(presentation.slide_layouts[6])
    second.shapes.add_textbox(Inches(1), Inches(1), Inches(4), Inches(1)).text = "Slide two"
    path = tmp_path / "slides.pptx"
    presentation.save(path)

    pages = extract_pptx(path)

    assert [page.page_number for page in pages] == [1, 2]
    assert "Slide one" in pages[0].content
    assert "Term\tMeaning" in pages[0].content
    assert "Slide two" in pages[1].content


def test_txt_handles_bom_unicode_and_preserves_line_breaks(tmp_path):
    path = tmp_path / "notes.txt"
    path.write_bytes("\ufeffFirst line — café\r\nSecond line\n".encode("utf-8"))

    pages = extract_txt(path)

    assert len(pages) == 1
    assert pages[0].page_number == 1
    assert pages[0].content == "First line — café\r\nSecond line\n"


def test_empty_txt_and_unsupported_format_fail_clearly(tmp_path):
    path = tmp_path / "empty.txt"
    path.write_bytes(b"")
    with pytest.raises(ExtractionError, match="No extractable text"):
        extract_txt(path)
    with pytest.raises(ExtractionError, match="not supported"):
        extract_document(path, "exe")


def test_corrupt_pdf_and_malformed_office_files_fail_clearly(tmp_path):
    bad_pdf = tmp_path / "broken.pdf"
    bad_pdf.write_bytes(b"%PDF-1.7\nnot a complete PDF")
    with pytest.raises(ExtractionError):
        extract_pdf(bad_pdf)

    for kind in ("docx", "pptx"):
        bad_office = tmp_path / f"broken.{kind}"
        bad_office.write_bytes(make_malformed_office_file(kind))
        with pytest.raises(ExtractionError):
            extract_document(bad_office, kind)


def test_pdf_without_selectable_text_and_password_protected_pdf_fail(tmp_path):
    blank = tmp_path / "blank.pdf"
    blank.write_bytes(make_pdf([""]))
    with pytest.raises(ExtractionError, match="No selectable text"):
        extract_pdf(blank)

    protected = tmp_path / "protected.pdf"
    protected.write_bytes(make_pdf(["secret text"], protected, password="test-password"))
    with pytest.raises(ExtractionError, match="Password-protected"):
        extract_pdf(protected)


def test_upload_persists_page_metadata_and_pages_endpoint(client, auth_headers, storage_root):
    project = make_project(client, auth_headers)
    response = upload(client, project["id"], auth_headers, "two-pages.pdf", make_pdf(["Alpha", "Beta"]))

    assert response.status_code == 201
    document = response.json()
    assert document["processing_status"] == "completed"
    assert document["processing_error"] is None
    pages_response = client.get(f"/api/documents/{document['id']}/pages/", headers=auth_headers)
    assert pages_response.status_code == 200
    result = pages_response.json()
    assert result["document_id"] == document["id"]
    assert result["processing_status"] == "completed"
    assert result["total_pages"] == 2
    assert [page["page_number"] for page in result["pages"]] == [1, 2]
    assert "Alpha" in result["pages"][0]["content"]
    assert "Beta" in result["pages"][1]["content"]

    with TestingSessionLocal() as session:
        stored_document = session.get(Document, uuid.UUID(document["id"]))
        assert len(stored_document.pages) == 2
        assert stored_document.pages[0].document_id == stored_document.id


def test_document_page_number_is_unique_per_document(client, auth_headers):
    project = make_project(client, auth_headers)
    document = upload(client, project["id"], auth_headers, "one-page.txt", b"one page").json()
    with TestingSessionLocal() as session:
        session.add(DocumentPage(document_id=uuid.UUID(document["id"]), page_number=1, content="duplicate"))
        with pytest.raises(IntegrityError):
            session.commit()
        session.rollback()


def test_pages_endpoint_requires_auth_and_hides_other_users_documents(client, auth_headers):
    project = make_project(client, auth_headers)
    document = upload(client, project["id"], auth_headers, "private.txt", b"private text").json()
    pages_url = f"/api/documents/{document['id']}/pages/"
    assert client.get(pages_url).status_code == 401

    other_user = register_user(client, {"username": "page_reader", "email": "page_reader@example.com", "password": "password123"})
    token = client.post(
        "/api/auth/login", json={"email": other_user["email"], "password": "password123"}
    ).json()["access_token"]
    assert client.get(pages_url, headers={"Authorization": f"Bearer {token}"}).status_code == 404


def test_failed_extraction_keeps_file_and_reports_status(client, auth_headers, storage_root):
    project = make_project(client, auth_headers)
    response = upload(client, project["id"], auth_headers, "corrupt.pdf", b"%PDF-1.7\ncorrupt")

    assert response.status_code == 201
    document = response.json()
    assert document["processing_status"] == "failed"
    assert document["processing_error"]
    assert len(list(storage_root.rglob("*.pdf"))) == 1
    pages = client.get(f"/api/documents/{document['id']}/pages/", headers=auth_headers).json()
    assert pages["processing_status"] == "failed"
    assert pages["total_pages"] == 0
    assert pages["pages"] == []


@pytest.mark.parametrize(
    ("filename", "content", "expected_error"),
    [
        ("blank.pdf", make_pdf([""]), "No selectable text"),
        ("protected.pdf", make_pdf(["private"], password="test-password"), "Password-protected"),
        ("malformed.docx", make_malformed_office_file("docx"), "DOCX"),
        ("malformed.pptx", make_malformed_office_file("pptx"), "PPTX"),
    ],
    ids=["blank-pdf", "password-protected-pdf", "malformed-docx", "malformed-pptx"],
)
def test_upload_marks_extraction_errors_failed(client, auth_headers, filename, content, expected_error):
    project = make_project(client, auth_headers)
    response = upload(client, project["id"], auth_headers, filename, content)

    assert response.status_code == 201
    assert response.json()["processing_status"] == "failed"
    assert expected_error.casefold() in response.json()["processing_error"].casefold()


def test_page_insert_failure_rolls_back_all_pages_and_marks_document_failed(client, auth_headers, monkeypatch):
    project = make_project(client, auth_headers)
    original_commit = Session.commit
    calls = 0

    def fail_page_transaction(session):
        nonlocal calls
        calls += 1
        if calls == 3:
            raise RuntimeError("simulated page transaction failure")
        return original_commit(session)

    monkeypatch.setattr(Session, "commit", fail_page_transaction)
    response = upload(client, project["id"], auth_headers, "pages.pdf", make_pdf(["One", "Two"]))

    assert response.status_code == 201
    document = response.json()
    assert document["processing_status"] == "failed"
    pages = client.get(f"/api/documents/{document['id']}/pages/", headers=auth_headers).json()
    assert pages["pages"] == []
    assert pages["total_pages"] == 0


def test_virtual_sections(tmp_path):
    from app.services.document_extractor import extract_txt, extract_docx
    from docx import Document
    path = tmp_path / "test.txt"
    text = "x" * 2600 + "\n\n" + "y" * 1000
    path.write_text(text, encoding="utf8", newline="")
    pages = extract_txt(path)
    assert len(pages) == 2 and "".join(p.content for p in pages) == text
    doc = Document()
    for title in ["First", "Second"]:
        doc.add_heading(title, 1)
        doc.add_paragraph("Text")
    doc.save(tmp_path / "d.docx")
    assert [p.content for p in extract_docx(tmp_path / "d.docx")] == ["First\nText", "Second\nText"]
