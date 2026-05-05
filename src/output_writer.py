from __future__ import annotations

import csv
import shutil
from pathlib import Path
from typing import Any

from .utils import (
    current_day_folder,
    current_timestamp,
    decimal_to_string,
    safe_filename_component,
    unique_paths,
)

CSV_COLUMNS = [
    "numero_factura_completo",
    "prefijo_factura",
    "numero_factura",
    "fecha_emision",
    "nit_emisor",
    "tipo_identificacion_emisor",
    "razon_social_emisor",
    "responsabilidad_fiscal_emisor",
    "regimen_fiscal_emisor",
    "nombre1_emisor",
    "nombre2_emisor",
    "apellido1_emisor",
    "apellido2_emisor",
    "nit_adquiriente",
    "tipo_identificacion_adquiriente",
    "razon_social_adquiriente",
    "responsabilidad_fiscal_adquiriente",
    "regimen_fiscal_adquiriente",
    "excluido",
    "exento",
    "base_iva",
    "iva",
    "base_impuesto_consumo",
    "impuesto_consumo",
    "descuento",
    "subtotal",
    "total",
    "moneda",
    "cufe",
    "hash_xml",
    "llave_alternativa",
    "archivo_xml",
    "archivo_pdf",
    "fecha_procesamiento",
]

TXT_FIELDS = [
    "numero_factura_completo",
    "prefijo_factura",
    "numero_factura",
    "fecha_emision",
    "nit_emisor",
    "tipo_identificacion_emisor",
    "razon_social_emisor",
    "responsabilidad_fiscal_emisor",
    "regimen_fiscal_emisor",
    "nombre1_emisor",
    "nombre2_emisor",
    "apellido1_emisor",
    "apellido2_emisor",
    "nit_adquiriente",
    "tipo_identificacion_adquiriente",
    "razon_social_adquiriente",
    "responsabilidad_fiscal_adquiriente",
    "regimen_fiscal_adquiriente",
    "excluido",
    "exento",
    "base_iva",
    "iva",
    "base_impuesto_consumo",
    "impuesto_consumo",
    "descuento",
    "subtotal",
    "total",
    "moneda",
    "cufe",
    "hash_xml",
    "llave_alternativa",
]


class OutputDuplicateError(RuntimeError):
    def __init__(self, reason: str, value: str) -> None:
        super().__init__(f"Duplicado detectado en CSV por {reason}: {value}")
        self.reason = reason
        self.value = value


class OutputWriter:
    def __init__(self, paths: Any, logger: Any | None = None) -> None:
        self.paths = paths
        self.logger = logger
        self.csv_path = Path(paths.csv_path)
        self._csv_index = self._load_csv_index()

    def _load_csv_index(self) -> dict[str, set[str]]:
        index = {"CUFE": set(), "HASH_XML": set(), "LLAVE_ALTERNATIVA": set()}
        if not self.csv_path.exists():
            return index

        with self.csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                cufe = (row.get("cufe") or "").strip()
                hash_xml = (row.get("hash_xml") or "").strip()
                llave = (row.get("llave_alternativa") or "").strip()
                if cufe:
                    index["CUFE"].add(cufe)
                if hash_xml:
                    index["HASH_XML"].add(hash_xml)
                if llave:
                    index["LLAVE_ALTERNATIVA"].add(llave)
        return index

    def build_invoice_slug(self, invoice_data: dict[str, Any]) -> str:
        nit = safe_filename_component(invoice_data.get("nit_emisor", "") or "SINNIT")
        prefijo = safe_filename_component(invoice_data.get("prefijo_factura", ""), fallback="")
        numero = safe_filename_component(
            invoice_data.get("numero_factura", "")
            or invoice_data.get("numero_factura_completo", "")
            or invoice_data.get("hash_xml", "")[:12],
            fallback="SINNUMERO",
        )
        if prefijo:
            return f"{nit}_{prefijo}_{numero}"
        return f"{nit}_{numero}"

    def planned_paths(
        self,
        invoice_data: dict[str, Any],
        xml_path: Path,
        pdf_paths: list[Path],
        processing_day: str | None = None,
    ) -> dict[str, str]:
        return {
            "ruta_txt": "",
            "ruta_xml": "",
            "ruta_pdf": "",
            "fecha_procesamiento": current_timestamp(),
        }

    def check_csv_duplicate(self, invoice_data: dict[str, Any]) -> tuple[str, str] | None:
        cufe = (invoice_data.get("cufe") or "").strip()
        hash_xml = (invoice_data.get("hash_xml") or "").strip()
        llave = (invoice_data.get("llave_alternativa") or "").strip()
        if cufe and cufe in self._csv_index["CUFE"]:
            return "CUFE", cufe
        if hash_xml and hash_xml in self._csv_index["HASH_XML"]:
            return "HASH_XML", hash_xml
        if llave and llave in self._csv_index["LLAVE_ALTERNATIVA"]:
            return "LLAVE_ALTERNATIVA", llave
        return None

    def write_outputs(
        self,
        invoice_data: dict[str, Any],
        xml_path: Path,
        pdf_paths: list[Path],
        planned_paths: dict[str, str],
    ) -> dict[str, str]:
        duplicate = self.check_csv_duplicate(invoice_data)
        if duplicate:
            raise OutputDuplicateError(reason=duplicate[0], value=duplicate[1])

        return {
            "ruta_txt": "",
            "ruta_xml": "",
            "ruta_pdf": "",
            "fecha_procesamiento": planned_paths.get("fecha_procesamiento", current_timestamp()),
        }

    def copy_error_artifacts(self, files: list[Path]) -> list[Path]:
        return []

    def append_csv(self, invoice_data: dict[str, Any], paths: dict[str, str]) -> None:
        self._append_csv(invoice_data, paths)

    def cleanup_temporary_artifacts(
        self,
        archive_path: Path,
        extraction_dir: Path | None,
        *,
        cleanup_archive: bool,
    ) -> None:
        if extraction_dir and extraction_dir.exists():
            shutil.rmtree(extraction_dir, ignore_errors=True)
        if cleanup_archive and archive_path.exists():
            try:
                archive_path.unlink()
            except OSError:
                if self.logger:
                    self.logger.warning("No fue posible eliminar el archivo temporal %s", archive_path)

    def _write_txt_file(self, invoice_data: dict[str, Any], txt_path: Path) -> None:
        lines: list[str] = []
        for field in TXT_FIELDS:
            value = invoice_data.get(field, "")
            if field in {
                "excluido",
                "exento",
                "base_iva",
                "iva",
                "base_impuesto_consumo",
                "impuesto_consumo",
                "descuento",
                "subtotal",
                "total",
            }:
                rendered = decimal_to_string(value)
            else:
                rendered = str(value)
            lines.append(f"{field}={rendered}")
        txt_path.write_text("\n".join(lines), encoding="utf-8")

    def _append_csv(self, invoice_data: dict[str, Any], paths: dict[str, str]) -> None:
        self.csv_path.parent.mkdir(parents=True, exist_ok=True)
        file_exists = self.csv_path.exists()
        row = {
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
            "cufe": invoice_data.get("cufe", ""),
            "hash_xml": invoice_data.get("hash_xml", ""),
            "llave_alternativa": invoice_data.get("llave_alternativa", ""),
            "archivo_xml": paths.get("ruta_xml", ""),
            "archivo_pdf": paths.get("ruta_pdf", ""),
            "fecha_procesamiento": paths.get("fecha_procesamiento", current_timestamp()),
        }

        with self.csv_path.open("a", encoding="utf-8-sig", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
            if not file_exists:
                writer.writeheader()
            writer.writerow(row)

        if row["cufe"]:
            self._csv_index["CUFE"].add(row["cufe"])
        if row["hash_xml"]:
            self._csv_index["HASH_XML"].add(row["hash_xml"])
        if row["llave_alternativa"]:
            self._csv_index["LLAVE_ALTERNATIVA"].add(row["llave_alternativa"])
