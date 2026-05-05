from __future__ import annotations

import json
from typing import Any
from urllib import error, parse, request

from .utils import decimal_to_string, normalize_whitespace


class SupabaseSyncError(RuntimeError):
    pass


class SupabaseWriter:
    def __init__(self, settings: Any, logger: Any | None = None) -> None:
        self.settings = settings
        self.logger = logger

    @property
    def enabled(self) -> bool:
        return bool(
            self.settings.enabled
            and self.settings.url
            and self.settings.service_role_key
            and self.settings.table
        )

    def sync_invoice(self, invoice_data: dict[str, Any], paths: dict[str, Any]) -> bool:
        if not self.enabled:
            return False

        payload = self._build_payload(invoice_data, paths)
        table_name = parse.quote(self.settings.table, safe="")
        url = f"{self.settings.url.rstrip('/')}/rest/v1/{table_name}?on_conflict=dedupe_key"
        body = json.dumps(payload).encode("utf-8")
        headers = {
            "apikey": self.settings.service_role_key,
            "Authorization": f"Bearer {self.settings.service_role_key}",
            "Content-Type": "application/json",
            "Prefer": "resolution=merge-duplicates,return=minimal",
        }
        req = request.Request(url, data=body, headers=headers, method="POST")
        try:
            with request.urlopen(req, timeout=30) as response:
                return 200 <= response.status < 300
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise SupabaseSyncError(f"Supabase respondio HTTP {exc.code}: {detail}") from exc
        except error.URLError as exc:
            raise SupabaseSyncError(f"No fue posible conectar con Supabase: {exc.reason}") from exc

    def _build_payload(self, invoice_data: dict[str, Any], paths: dict[str, Any]) -> dict[str, Any]:
        cufe = normalize_whitespace(invoice_data.get("cufe"))
        hash_xml = normalize_whitespace(invoice_data.get("hash_xml"))
        llave_alternativa = normalize_whitespace(invoice_data.get("llave_alternativa"))
        dedupe_key = cufe or hash_xml or llave_alternativa

        return {
            "dedupe_key": dedupe_key,
            "cufe": cufe or None,
            "hash_xml": hash_xml,
            "llave_alternativa": llave_alternativa or None,
            "numero_factura_completo": invoice_data.get("numero_factura_completo", ""),
            "prefijo_factura": invoice_data.get("prefijo_factura", ""),
            "numero_factura": invoice_data.get("numero_factura", ""),
            "fecha_emision": invoice_data.get("fecha_emision", ""),
            "nit_emisor": invoice_data.get("nit_emisor", ""),
            "tipo_identificacion_emisor": invoice_data.get("tipo_identificacion_emisor", ""),
            "razon_social_emisor": invoice_data.get("razon_social_emisor", ""),
            "responsabilidad_fiscal_emisor": invoice_data.get("responsabilidad_fiscal_emisor", ""),
            "regimen_fiscal_emisor": invoice_data.get("regimen_fiscal_emisor", ""),
            "nombre1_emisor": invoice_data.get("nombre1_emisor", ""),
            "nombre2_emisor": invoice_data.get("nombre2_emisor", ""),
            "apellido1_emisor": invoice_data.get("apellido1_emisor", ""),
            "apellido2_emisor": invoice_data.get("apellido2_emisor", ""),
            "nit_adquiriente": invoice_data.get("nit_adquiriente", ""),
            "tipo_identificacion_adquiriente": invoice_data.get("tipo_identificacion_adquiriente", ""),
            "razon_social_adquiriente": invoice_data.get("razon_social_adquiriente", ""),
            "responsabilidad_fiscal_adquiriente": invoice_data.get("responsabilidad_fiscal_adquiriente", ""),
            "regimen_fiscal_adquiriente": invoice_data.get("regimen_fiscal_adquiriente", ""),
            "nombre1_adquiriente": invoice_data.get("nombre1_adquiriente", ""),
            "nombre2_adquiriente": invoice_data.get("nombre2_adquiriente", ""),
            "apellido1_adquiriente": invoice_data.get("apellido1_adquiriente", ""),
            "apellido2_adquiriente": invoice_data.get("apellido2_adquiriente", ""),
            "excluido": decimal_to_string(invoice_data.get("excluido", "0")),
            "exento": decimal_to_string(invoice_data.get("exento", "0")),
            "base_iva": decimal_to_string(invoice_data.get("base_iva", "0")),
            "iva": decimal_to_string(invoice_data.get("iva", "0")),
            "base_impuesto_consumo": decimal_to_string(invoice_data.get("base_impuesto_consumo", "0")),
            "impuesto_consumo": decimal_to_string(invoice_data.get("impuesto_consumo", "0")),
            "descuento": decimal_to_string(invoice_data.get("descuento", "0")),
            "subtotal": decimal_to_string(invoice_data.get("subtotal", "0")),
            "total": decimal_to_string(invoice_data.get("total", "0")),
            "moneda": invoice_data.get("moneda", ""),
            "archivo_xml": paths.get("ruta_xml", ""),
            "archivo_pdf": paths.get("ruta_pdf", ""),
            "ruta_txt": paths.get("ruta_txt", ""),
            "message_id": invoice_data.get("message_id", ""),
            "fecha_procesamiento": paths.get("fecha_procesamiento", ""),
            "estado_procesamiento": invoice_data.get("estado_procesamiento", "OK"),
            "advertencias": list(invoice_data.get("advertencias", [])),
            "errores": list(invoice_data.get("errores", [])),
        }
