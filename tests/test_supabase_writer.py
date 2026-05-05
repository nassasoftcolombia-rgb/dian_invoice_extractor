from __future__ import annotations

from types import SimpleNamespace

from src.supabase_writer import SupabaseWriter


def _sample_invoice() -> dict:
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
        "descuento": "50.00",
        "subtotal": "1000.00",
        "total": "1190.00",
        "moneda": "COP",
        "cufe": "CUFE-1",
        "hash_xml": "HASH-1",
        "llave_alternativa": "900123456|FE12345|2026-05-04|1190.00",
        "message_id": "<test@example.com>",
        "estado_procesamiento": "OK",
        "advertencias": [],
        "errores": [],
    }


def _sample_paths() -> dict:
    return {
        "ruta_txt": r"C:\FacturasDIAN\salida\2026-05-04\900123456_FE_12345.txt",
        "ruta_xml": r"C:\FacturasDIAN\processed\2026-05-04\900123456_FE_12345\factura.xml",
        "ruta_pdf": r"C:\FacturasDIAN\processed\2026-05-04\900123456_FE_12345\factura.pdf",
        "fecha_procesamiento": "2026-05-04 09:00:00",
    }


def test_supabase_writer_enabled_only_with_full_settings():
    disabled = SupabaseWriter(SimpleNamespace(enabled=False, url="", service_role_key="", table=""))
    assert disabled.enabled is False

    enabled = SupabaseWriter(
        SimpleNamespace(
            enabled=True,
            url="https://example.supabase.co",
            service_role_key="secret",
            table="facturas_dian",
        )
    )
    assert enabled.enabled is True


def test_supabase_payload_only_keeps_business_fields():
    writer = SupabaseWriter(
        SimpleNamespace(
            enabled=True,
            url="https://example.supabase.co",
            service_role_key="secret",
            table="facturas_dian",
        )
    )
    payload = writer._build_payload(_sample_invoice(), _sample_paths())

    assert payload["cufe"] == "CUFE-1"
    assert payload["descuento"] == "50.00"
    assert payload["total"] == "1190.00"
    assert "hash_xml" not in payload
    assert "ruta_txt" not in payload
    assert "archivo_xml" not in payload
    assert "archivo_pdf" not in payload
    assert "message_id" not in payload
    assert "advertencias" not in payload
