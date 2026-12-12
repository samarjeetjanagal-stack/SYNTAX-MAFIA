import io
import zipfile

import pytest

from app.security.uploads import UploadRejected, safe_filename, sniff_media_type, validate_upload


def _docx_bytes(extra=None):
    import docx

    d = docx.Document()
    d.add_paragraph("hello")
    b = io.BytesIO()
    d.save(b)
    data = b.getvalue()
    if extra:
        out = io.BytesIO()
        with zipfile.ZipFile(io.BytesIO(data)) as zin, zipfile.ZipFile(out, "w") as zout:
            for i in zin.infolist():
                zout.writestr(i, zin.read(i.filename))
            for name, content in extra.items():
                zout.writestr(name, content)
        data = out.getvalue()
    return data


def test_accepts_supported_types():
    assert validate_upload(b"%PDF-1.4\n...", "a.pdf", 1000) == "application/pdf"
    assert validate_upload(_docx_bytes(), "a.docx", 10**7).endswith("wordprocessingml.document")
    assert validate_upload("Résumé text".encode(), "a.txt", 1000) == "text/plain"
    assert validate_upload(b"# Title", "a.md", 1000) == "text/markdown"


def test_fake_pdf_rejected():
    with pytest.raises(UploadRejected) as e:
        validate_upload(b"just some text pretending", "resume.pdf", 1000)
    assert e.value.status == 415


def test_size_and_type_limits():
    with pytest.raises(UploadRejected) as e:
        validate_upload(b"%PDF-" + b"0" * 100, "a.pdf", 50)
    assert e.value.status == 413
    with pytest.raises(UploadRejected) as e:
        validate_upload(b"MZ\x90\x00binary", "a.exe", 1000)
    assert e.value.status == 415
    with pytest.raises(UploadRejected):
        validate_upload(b"\xff\xfe\x00bad", "a.txt", 1000)


def test_docx_macros_and_non_word_zip_rejected():
    with pytest.raises(UploadRejected):
        sniff_media_type(_docx_bytes({"word/vbaProject.bin": b"x"}), "a.docx")
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("hello.txt", "x")
    with pytest.raises(UploadRejected):
        sniff_media_type(b.getvalue(), "a.docx")


def test_zip_bomb_guard():
    b = io.BytesIO()
    with zipfile.ZipFile(b, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", "<x/>")
        z.writestr("word/big.xml", b"0" * (60 * 1024 * 1024))
    with pytest.raises(UploadRejected, match="zip bomb"):
        sniff_media_type(b.getvalue(), "a.docx")


def test_safe_filename():
    assert safe_filename("../../etc/passwd") == "passwd"
    assert safe_filename("C:\\Users\\x\\My CV;rm -rf.pdf") == "My CV_rm -rf.pdf"
    assert safe_filename("") == "upload"
