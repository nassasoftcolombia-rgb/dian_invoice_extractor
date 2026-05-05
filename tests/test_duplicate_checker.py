from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from src.duplicate_checker import DuplicateChecker
from src.storage import Storage

TEST_RUNTIME_ROOT = Path(__file__).resolve().parent / ".test_runtime"
TEST_RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)


def _sample_invoice(
    *,
    cufe: str = "CUFE-1",
    hash_xml: str = "HASH-1",
    llave: str = "900123456|FE12345|2026-05-04|1190.00",
) -> dict:
    return {
        "numero_factura_completo": "FE12345",
        "prefijo_factura": "FE",
        "numero_factura": "12345",
        "fecha_emision": "2026-05-04",
        "nit_emisor": "900123456",
        "tipo_identificacion_emisor": "NIT",
        "razon_social_emisor": "Proveedor SAS",
        "nit_adquiriente": "800999111",
        "tipo_identificacion_adquiriente": "CC",
        "razon_social_adquiriente": "Comprador SAS",
        "excluido": "0.00",
        "exento": "0.00",
        "base_iva": "1000.00",
        "iva": "190.00",
        "base_impuesto_consumo": "0.00",
        "impuesto_consumo": "0.00",
        "subtotal": "1000.00",
        "total": "1190.00",
        "moneda": "COP",
        "cufe": cufe,
        "hash_xml": hash_xml,
        "llave_alternativa": llave,
        "advertencias": [],
        "errores": [],
    }


def _sample_paths(base_dir: Path) -> dict:
    return {
        "ruta_txt": str(base_dir / "factura.txt"),
        "ruta_xml": str(base_dir / "factura.xml"),
        "ruta_pdf": str(base_dir / "factura.pdf"),
        "fecha_procesamiento": "2026-05-04 09:00:00",
    }


def _build_checker(tmp_path):
    storage = Storage(tmp_path / "facturas.sqlite")
    storage.init_db()
    return storage, DuplicateChecker(storage)


def _new_test_dir() -> Path:
    target = TEST_RUNTIME_ROOT / uuid4().hex
    target.mkdir(parents=True, exist_ok=True)
    return target


def test_permitir_factura_nueva():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    invoice = _sample_invoice()

    decision = checker.check_duplicate(invoice)
    assert decision.is_duplicate is False

    reserved = checker.reserve_invoice(invoice, _sample_paths(tmp_path))
    assert reserved.is_duplicate is False
    assert storage.register_invoice(invoice, _sample_paths(tmp_path)) is True


def test_no_duplicar_por_cufe():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    storage.register_invoice(_sample_invoice(), _sample_paths(tmp_path))

    duplicate = _sample_invoice(cufe="CUFE-1", hash_xml="HASH-2", llave="900|OTRA|2026-05-04|200.00")
    decision = checker.check_duplicate(duplicate)

    assert decision.is_duplicate is True
    assert decision.reason == "CUFE"


def test_no_duplicar_por_hash_xml():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    first = _sample_invoice(cufe="", hash_xml="HASH-ABC", llave="900123456|A|2026-05-04|10.00")
    storage.register_invoice(first, _sample_paths(tmp_path))

    duplicate = _sample_invoice(cufe="", hash_xml="HASH-ABC", llave="900123456|B|2026-05-05|11.00")
    decision = checker.check_duplicate(duplicate)

    assert decision.is_duplicate is True
    assert decision.reason == "HASH_XML"


def test_no_duplicar_por_llave_alternativa():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    first = _sample_invoice(cufe="", hash_xml="HASH-1", llave="900123456|FE12345|2026-05-04|1190.00")
    storage.register_invoice(first, _sample_paths(tmp_path))

    duplicate = _sample_invoice(cufe="", hash_xml="HASH-2", llave="900123456|FE12345|2026-05-04|1190.00")
    decision = checker.check_duplicate(duplicate)

    assert decision.is_duplicate is True
    assert decision.reason == "LLAVE_ALTERNATIVA"


def test_manejar_integrity_error_sin_romper():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    invoice = _sample_invoice()

    assert storage.reserve_invoice(invoice, _sample_paths(tmp_path)) is True
    assert storage.reserve_invoice(invoice, _sample_paths(tmp_path)) is False

    decision = checker.check_duplicate(invoice)
    assert decision.is_duplicate is True


def test_registrar_duplicate_events_cuando_factura_repetida_llega_en_otro_correo():
    tmp_path = _new_test_dir()
    storage, checker = _build_checker(tmp_path)
    original = _sample_invoice()
    storage.register_invoice(original, _sample_paths(tmp_path))

    repeated = _sample_invoice(cufe="CUFE-1", hash_xml="HASH-999", llave="900|X|2026-05-04|1.00")
    decision = checker.check_duplicate(repeated)
    checker.register_duplicate_event(
        repeated,
        decision=decision,
        message_id="<nuevo-correo@example.com>",
        remitente="proveedor@example.com",
        asunto="Reenvio de factura",
        filename="reenviado.rar",
    )

    events = storage.list_duplicate_events()
    assert len(events) == 1
    assert events[0]["motivo"] == "CUFE"
    assert events[0]["message_id"] == "<nuevo-correo@example.com>"
