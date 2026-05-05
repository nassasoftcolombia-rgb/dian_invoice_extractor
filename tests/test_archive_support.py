from __future__ import annotations

import zipfile
from pathlib import Path
from uuid import uuid4

from src.rar_extractor import RarExtractor
from src.utils import list_archive_files

TEST_RUNTIME_ROOT = Path(__file__).resolve().parent / ".test_runtime"
TEST_RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)


def _new_test_dir() -> Path:
    target = TEST_RUNTIME_ROOT / uuid4().hex
    target.mkdir(parents=True, exist_ok=True)
    return target


def test_list_archive_files_includes_rar_and_zip():
    tmp_path = _new_test_dir()
    (tmp_path / "a.rar").write_bytes(b"rar")
    (tmp_path / "b.zip").write_bytes(b"zip")
    (tmp_path / "c.xml").write_bytes(b"xml")

    found = [path.name for path in list_archive_files(tmp_path)]
    assert found == ["a.rar", "b.zip"]


def test_extractor_supports_zip_with_xml_and_pdf():
    tmp_path = _new_test_dir()
    zip_path = tmp_path / "factura.zip"
    extractor = RarExtractor(tmp_path / "extracted")

    with zipfile.ZipFile(zip_path, "w") as archive:
        archive.writestr("interno/factura.xml", "<Invoice></Invoice>")
        archive.writestr("interno/factura.pdf", b"%PDF-1.4")

    result = extractor.extract(zip_path)

    assert result.errors == []
    assert len(result.xml_files) == 1
    assert len(result.pdf_files) == 1
    assert result.archive_path.name == "factura.zip"
