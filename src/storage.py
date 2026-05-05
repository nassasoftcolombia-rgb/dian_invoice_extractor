from __future__ import annotations

import csv
import sqlite3
from pathlib import Path
from typing import Any

from .utils import build_alternative_key, current_timestamp, decimal_to_string, normalize_whitespace

PROCESSED_INVOICE_COLUMNS = [
    "cufe",
    "hash_xml",
    "llave_alternativa",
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
    "nombre1_adquiriente",
    "nombre2_adquiriente",
    "apellido1_adquiriente",
    "apellido2_adquiriente",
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
    "ruta_txt",
    "ruta_xml",
    "ruta_pdf",
    "message_id",
    "fecha_procesamiento",
    "estado_procesamiento",
    "errores",
    "advertencias",
]


def _serialize_messages(messages: list[str] | None) -> str:
    return " | ".join(item.strip() for item in (messages or []) if item and item.strip())


class Storage:
    def __init__(self, db_path: str | Path, logger: Any | None = None) -> None:
        self.db_path = Path(db_path)
        self.logger = logger

    def _connect(self) -> sqlite3.Connection:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.db_path, timeout=30, check_same_thread=False)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode = WAL;")
        connection.execute("PRAGMA busy_timeout = 30000;")
        return connection

    def init_db(self) -> None:
        script = """
        CREATE TABLE IF NOT EXISTS processed_invoices (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cufe TEXT,
            hash_xml TEXT NOT NULL,
            llave_alternativa TEXT,
            numero_factura_completo TEXT,
            prefijo_factura TEXT,
            numero_factura TEXT,
            fecha_emision TEXT,
            nit_emisor TEXT,
            tipo_identificacion_emisor TEXT,
            razon_social_emisor TEXT,
            responsabilidad_fiscal_emisor TEXT,
            regimen_fiscal_emisor TEXT,
            nombre1_emisor TEXT,
            nombre2_emisor TEXT,
            apellido1_emisor TEXT,
            apellido2_emisor TEXT,
            nit_adquiriente TEXT,
            tipo_identificacion_adquiriente TEXT,
            razon_social_adquiriente TEXT,
            responsabilidad_fiscal_adquiriente TEXT,
            regimen_fiscal_adquiriente TEXT,
            nombre1_adquiriente TEXT,
            nombre2_adquiriente TEXT,
            apellido1_adquiriente TEXT,
            apellido2_adquiriente TEXT,
            excluido NUMERIC,
            exento NUMERIC,
            base_iva NUMERIC,
            iva NUMERIC,
            base_impuesto_consumo NUMERIC,
            impuesto_consumo NUMERIC,
            descuento NUMERIC,
            subtotal NUMERIC,
            total NUMERIC,
            moneda TEXT,
            ruta_txt TEXT,
            ruta_xml TEXT,
            ruta_pdf TEXT,
            message_id TEXT,
            fecha_procesamiento TEXT,
            estado_procesamiento TEXT,
            errores TEXT,
            advertencias TEXT
        );

        CREATE TABLE IF NOT EXISTS email_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT UNIQUE,
            fecha_correo TEXT,
            remitente TEXT,
            asunto TEXT,
            tiene_adjuntos INTEGER,
            estado TEXT,
            fecha_revision TEXT,
            error TEXT
        );

        CREATE TABLE IF NOT EXISTS email_attachments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            message_id TEXT,
            filename TEXT,
            filepath TEXT,
            sha256 TEXT,
            estado TEXT,
            fecha_descarga TEXT,
            error TEXT
        );

        CREATE TABLE IF NOT EXISTS duplicate_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            cufe TEXT,
            hash_xml TEXT,
            llave_alternativa TEXT,
            numero_factura_completo TEXT,
            nit_emisor TEXT,
            razon_social_emisor TEXT,
            total NUMERIC,
            message_id TEXT,
            remitente TEXT,
            asunto TEXT,
            filename TEXT,
            fecha_detectado TEXT,
            motivo TEXT
        );

        CREATE UNIQUE INDEX IF NOT EXISTS idx_processed_invoices_cufe_unique
            ON processed_invoices (cufe)
            WHERE cufe IS NOT NULL AND TRIM(cufe) <> '';

        CREATE UNIQUE INDEX IF NOT EXISTS idx_processed_invoices_hash_xml_unique
            ON processed_invoices (hash_xml);

        CREATE UNIQUE INDEX IF NOT EXISTS idx_processed_invoices_llave_alt_unique
            ON processed_invoices (llave_alternativa)
            WHERE llave_alternativa IS NOT NULL AND TRIM(llave_alternativa) <> '';
        """
        with self._connect() as connection:
            connection.executescript(script)
            self._ensure_column(connection, "processed_invoices", "descuento", "NUMERIC")
            self._ensure_column(connection, "processed_invoices", "responsabilidad_fiscal_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "regimen_fiscal_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "nombre1_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "nombre2_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "apellido1_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "apellido2_emisor", "TEXT")
            self._ensure_column(connection, "processed_invoices", "responsabilidad_fiscal_adquiriente", "TEXT")
            self._ensure_column(connection, "processed_invoices", "regimen_fiscal_adquiriente", "TEXT")
            self._ensure_column(connection, "processed_invoices", "nombre1_adquiriente", "TEXT")
            self._ensure_column(connection, "processed_invoices", "nombre2_adquiriente", "TEXT")
            self._ensure_column(connection, "processed_invoices", "apellido1_adquiriente", "TEXT")
            self._ensure_column(connection, "processed_invoices", "apellido2_adquiriente", "TEXT")

    def _ensure_column(
        self,
        connection: sqlite3.Connection,
        table_name: str,
        column_name: str,
        column_definition: str,
    ) -> None:
        existing = {
            row["name"]
            for row in connection.execute(f"PRAGMA table_info({table_name})").fetchall()
        }
        if column_name not in existing:
            connection.execute(
                f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_definition}"
            )

    def _invoice_identity(self, invoice_data: dict[str, Any]) -> tuple[str, str]:
        cufe = normalize_whitespace(invoice_data.get("cufe"))
        hash_xml = normalize_whitespace(invoice_data.get("hash_xml"))
        llave_alternativa = normalize_whitespace(invoice_data.get("llave_alternativa"))

        if cufe:
            return "CUFE", cufe
        if hash_xml:
            return "HASH_XML", hash_xml
        if llave_alternativa:
            return "LLAVE_ALTERNATIVA", llave_alternativa
        fallback = build_alternative_key(
            invoice_data.get("nit_emisor", ""),
            invoice_data.get("numero_factura_completo", ""),
            invoice_data.get("fecha_emision", ""),
            invoice_data.get("total", "0"),
        )
        return "LLAVE_ALTERNATIVA", fallback

    def exists_by_cufe(self, cufe: str) -> bool:
        cufe = normalize_whitespace(cufe)
        if not cufe:
            return False
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM processed_invoices WHERE cufe = ? LIMIT 1",
                (cufe,),
            ).fetchone()
        return row is not None

    def exists_by_hash_xml(self, hash_xml: str) -> bool:
        hash_xml = normalize_whitespace(hash_xml)
        if not hash_xml:
            return False
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM processed_invoices WHERE hash_xml = ? LIMIT 1",
                (hash_xml,),
            ).fetchone()
        return row is not None

    def exists_by_fallback_key(self, llave_alternativa: str) -> bool:
        llave_alternativa = normalize_whitespace(llave_alternativa)
        if not llave_alternativa:
            return False
        with self._connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM processed_invoices WHERE llave_alternativa = ? LIMIT 1",
                (llave_alternativa,),
            ).fetchone()
        return row is not None

    def invoice_exists(self, invoice_data: dict[str, Any]) -> tuple[bool, str]:
        cufe = normalize_whitespace(invoice_data.get("cufe"))
        hash_xml = normalize_whitespace(invoice_data.get("hash_xml"))
        llave_alternativa = normalize_whitespace(
            invoice_data.get("llave_alternativa")
            or build_alternative_key(
                invoice_data.get("nit_emisor", ""),
                invoice_data.get("numero_factura_completo", ""),
                invoice_data.get("fecha_emision", ""),
                invoice_data.get("total", "0"),
            )
        )

        if cufe and self.exists_by_cufe(cufe):
            return True, "CUFE"
        if hash_xml and self.exists_by_hash_xml(hash_xml):
            return True, "HASH_XML"
        if llave_alternativa and self.exists_by_fallback_key(llave_alternativa):
            return True, "LLAVE_ALTERNATIVA"
        return False, ""

    def _build_invoice_record(
        self,
        invoice_data: dict[str, Any],
        paths: dict[str, Any],
        *,
        estado_procesamiento: str,
    ) -> dict[str, Any]:
        return {
            "cufe": normalize_whitespace(invoice_data.get("cufe")),
            "hash_xml": normalize_whitespace(invoice_data.get("hash_xml")),
            "llave_alternativa": normalize_whitespace(
                invoice_data.get("llave_alternativa")
                or build_alternative_key(
                    invoice_data.get("nit_emisor", ""),
                    invoice_data.get("numero_factura_completo", ""),
                    invoice_data.get("fecha_emision", ""),
                    invoice_data.get("total", "0"),
                )
            ),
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
            "ruta_txt": str(paths.get("ruta_txt", "")),
            "ruta_xml": str(paths.get("ruta_xml", "")),
            "ruta_pdf": str(paths.get("ruta_pdf", "")),
            "message_id": invoice_data.get("message_id", ""),
            "fecha_procesamiento": paths.get("fecha_procesamiento") or current_timestamp(),
            "estado_procesamiento": estado_procesamiento,
            "errores": _serialize_messages(invoice_data.get("errores")),
            "advertencias": _serialize_messages(invoice_data.get("advertencias")),
        }

    def reserve_invoice(self, invoice_data: dict[str, Any], paths: dict[str, Any]) -> bool:
        record = self._build_invoice_record(invoice_data, paths, estado_procesamiento="RESERVED")
        placeholders = ", ".join("?" for _ in PROCESSED_INVOICE_COLUMNS)
        columns = ", ".join(PROCESSED_INVOICE_COLUMNS)
        values = [record[column] for column in PROCESSED_INVOICE_COLUMNS]
        try:
            with self._connect() as connection:
                connection.execute(
                    f"INSERT INTO processed_invoices ({columns}) VALUES ({placeholders})",
                    values,
                )
            return True
        except sqlite3.IntegrityError:
            if self.logger:
                self.logger.info("Reserva omitida por duplicado para hash_xml=%s", record["hash_xml"])
            return False

    def register_invoice(self, invoice_data: dict[str, Any], paths: dict[str, Any]) -> bool:
        record = self._build_invoice_record(invoice_data, paths, estado_procesamiento="OK")
        identity_kind, identity_value = self._invoice_identity(record)
        where_column = {
            "CUFE": "cufe",
            "HASH_XML": "hash_xml",
            "LLAVE_ALTERNATIVA": "llave_alternativa",
        }[identity_kind]

        assignments = ", ".join(f"{column} = ?" for column in PROCESSED_INVOICE_COLUMNS)
        update_values = [record[column] for column in PROCESSED_INVOICE_COLUMNS]
        update_values.append(identity_value)

        try:
            with self._connect() as connection:
                cursor = connection.execute(
                    f"UPDATE processed_invoices SET {assignments} WHERE {where_column} = ?",
                    update_values,
                )
                if cursor.rowcount == 0:
                    placeholders = ", ".join("?" for _ in PROCESSED_INVOICE_COLUMNS)
                    columns = ", ".join(PROCESSED_INVOICE_COLUMNS)
                    insert_values = [record[column] for column in PROCESSED_INVOICE_COLUMNS]
                    connection.execute(
                        f"INSERT INTO processed_invoices ({columns}) VALUES ({placeholders})",
                        insert_values,
                    )
            return True
        except sqlite3.IntegrityError:
            if self.logger:
                self.logger.info("Registro omitido por duplicado para hash_xml=%s", record["hash_xml"])
            return False

    def discard_invoice_reservation(self, invoice_data: dict[str, Any]) -> None:
        identity_kind, identity_value = self._invoice_identity(invoice_data)
        where_column = {
            "CUFE": "cufe",
            "HASH_XML": "hash_xml",
            "LLAVE_ALTERNATIVA": "llave_alternativa",
        }[identity_kind]
        with self._connect() as connection:
            connection.execute(
                f"DELETE FROM processed_invoices WHERE {where_column} = ? AND estado_procesamiento = 'RESERVED'",
                (identity_value,),
            )

    def register_email_message(
        self,
        *,
        message_id: str,
        fecha_correo: str,
        remitente: str,
        asunto: str,
        tiene_adjuntos: bool,
        estado: str,
        error: str = "",
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO email_messages (
                    message_id, fecha_correo, remitente, asunto,
                    tiene_adjuntos, estado, fecha_revision, error
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(message_id) DO UPDATE SET
                    fecha_correo = excluded.fecha_correo,
                    remitente = excluded.remitente,
                    asunto = excluded.asunto,
                    tiene_adjuntos = excluded.tiene_adjuntos,
                    estado = excluded.estado,
                    fecha_revision = excluded.fecha_revision,
                    error = excluded.error
                """,
                (
                    message_id,
                    fecha_correo,
                    remitente,
                    asunto,
                    1 if tiene_adjuntos else 0,
                    estado,
                    current_timestamp(),
                    error,
                ),
            )

    def get_email_message(self, message_id: str) -> sqlite3.Row | None:
        with self._connect() as connection:
            return connection.execute(
                "SELECT * FROM email_messages WHERE message_id = ? LIMIT 1",
                (message_id,),
            ).fetchone()

    def set_email_message_status(self, message_id: str, estado: str, error: str = "") -> None:
        with self._connect() as connection:
            connection.execute(
                """
                UPDATE email_messages
                SET estado = ?, fecha_revision = ?, error = ?
                WHERE message_id = ?
                """,
                (estado, current_timestamp(), error, message_id),
            )

    def register_email_attachment(
        self,
        *,
        message_id: str,
        filename: str,
        filepath: str,
        sha256: str,
        estado: str,
        error: str = "",
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO email_attachments (
                    message_id, filename, filepath, sha256,
                    estado, fecha_descarga, error
                )
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    message_id,
                    filename,
                    filepath,
                    sha256,
                    estado,
                    current_timestamp(),
                    error,
                ),
            )

    def register_duplicate_event(
        self,
        *,
        invoice_data: dict[str, Any],
        message_id: str = "",
        remitente: str = "",
        asunto: str = "",
        filename: str = "",
        motivo: str = "",
    ) -> None:
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO duplicate_events (
                    cufe, hash_xml, llave_alternativa, numero_factura_completo,
                    nit_emisor, razon_social_emisor, total, message_id,
                    remitente, asunto, filename, fecha_detectado, motivo
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    normalize_whitespace(invoice_data.get("cufe")),
                    normalize_whitespace(invoice_data.get("hash_xml")),
                    normalize_whitespace(invoice_data.get("llave_alternativa")),
                    invoice_data.get("numero_factura_completo", ""),
                    invoice_data.get("nit_emisor", ""),
                    invoice_data.get("razon_social_emisor", ""),
                    decimal_to_string(invoice_data.get("total", "0")),
                    message_id,
                    remitente,
                    asunto,
                    filename,
                    current_timestamp(),
                    motivo,
                ),
            )

    def list_duplicate_events(self) -> list[sqlite3.Row]:
        with self._connect() as connection:
            return connection.execute(
                "SELECT * FROM duplicate_events ORDER BY id"
            ).fetchall()

    def rebuild_db_from_csv(self, csv_path: str | Path) -> int:
        csv_path = Path(csv_path)
        if not csv_path.exists():
            return 0

        inserted = 0
        with csv_path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                invoice_data = {
                    "numero_factura_completo": row.get("numero_factura_completo", ""),
                    "prefijo_factura": row.get("prefijo_factura", ""),
                    "numero_factura": row.get("numero_factura", ""),
                    "fecha_emision": row.get("fecha_emision", ""),
                    "nit_emisor": row.get("nit_emisor", ""),
                    "tipo_identificacion_emisor": row.get("tipo_identificacion_emisor", ""),
                    "razon_social_emisor": row.get("razon_social_emisor", ""),
                    "responsabilidad_fiscal_emisor": row.get("responsabilidad_fiscal_emisor", ""),
                    "regimen_fiscal_emisor": row.get("regimen_fiscal_emisor", ""),
                    "nombre1_emisor": row.get("nombre1_emisor", ""),
                    "nombre2_emisor": row.get("nombre2_emisor", ""),
                    "apellido1_emisor": row.get("apellido1_emisor", ""),
                    "apellido2_emisor": row.get("apellido2_emisor", ""),
                    "nit_adquiriente": row.get("nit_adquiriente", ""),
                    "tipo_identificacion_adquiriente": row.get("tipo_identificacion_adquiriente", ""),
                    "razon_social_adquiriente": row.get("razon_social_adquiriente", ""),
                    "responsabilidad_fiscal_adquiriente": row.get("responsabilidad_fiscal_adquiriente", ""),
                    "regimen_fiscal_adquiriente": row.get("regimen_fiscal_adquiriente", ""),
                    "nombre1_adquiriente": row.get("nombre1_adquiriente", ""),
                    "nombre2_adquiriente": row.get("nombre2_adquiriente", ""),
                    "apellido1_adquiriente": row.get("apellido1_adquiriente", ""),
                    "apellido2_adquiriente": row.get("apellido2_adquiriente", ""),
                    "excluido": row.get("excluido", "0"),
                    "exento": row.get("exento", "0"),
                    "base_iva": row.get("base_iva", "0"),
                    "iva": row.get("iva", "0"),
                    "base_impuesto_consumo": row.get("base_impuesto_consumo", "0"),
                    "impuesto_consumo": row.get("impuesto_consumo", "0"),
                    "descuento": row.get("descuento", "0"),
                    "subtotal": row.get("subtotal", "0"),
                    "total": row.get("total", "0"),
                    "moneda": row.get("moneda", ""),
                    "cufe": row.get("cufe", ""),
                    "hash_xml": row.get("hash_xml", ""),
                    "llave_alternativa": row.get("llave_alternativa", ""),
                    "advertencias": [],
                    "errores": [],
                }
                if not invoice_data["hash_xml"] and self.invoice_exists(invoice_data)[0]:
                    continue
                paths = {
                    "ruta_txt": "",
                    "ruta_xml": row.get("archivo_xml", ""),
                    "ruta_pdf": row.get("archivo_pdf", ""),
                    "fecha_procesamiento": row.get("fecha_procesamiento", current_timestamp()),
                }
                if self.invoice_exists(invoice_data)[0]:
                    continue
                if self.register_invoice(invoice_data, paths):
                    inserted += 1
        return inserted


_DEFAULT_STORAGE: Storage | None = None


def configure_database(db_path: str | Path, logger: Any | None = None) -> Storage:
    global _DEFAULT_STORAGE
    _DEFAULT_STORAGE = Storage(db_path, logger=logger)
    return _DEFAULT_STORAGE


def _get_default_storage() -> Storage:
    if _DEFAULT_STORAGE is None:
        raise RuntimeError("La base de datos no ha sido configurada.")
    return _DEFAULT_STORAGE


def init_db() -> None:
    _get_default_storage().init_db()


def invoice_exists(invoice_data: dict[str, Any]) -> tuple[bool, str]:
    return _get_default_storage().invoice_exists(invoice_data)


def register_invoice(invoice_data: dict[str, Any], paths: dict[str, Any]) -> bool:
    return _get_default_storage().register_invoice(invoice_data, paths)


def exists_by_cufe(cufe: str) -> bool:
    return _get_default_storage().exists_by_cufe(cufe)


def exists_by_hash_xml(hash_xml: str) -> bool:
    return _get_default_storage().exists_by_hash_xml(hash_xml)


def exists_by_fallback_key(llave_alternativa: str) -> bool:
    return _get_default_storage().exists_by_fallback_key(llave_alternativa)


def register_email_message(**kwargs: Any) -> None:
    _get_default_storage().register_email_message(**kwargs)


def register_email_attachment(**kwargs: Any) -> None:
    _get_default_storage().register_email_attachment(**kwargs)


def register_duplicate_event(**kwargs: Any) -> None:
    _get_default_storage().register_duplicate_event(**kwargs)
