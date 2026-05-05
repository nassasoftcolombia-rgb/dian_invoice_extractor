from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .storage import Storage
from .utils import build_alternative_key, normalize_whitespace


@dataclass(frozen=True)
class DuplicateDecision:
    is_duplicate: bool
    reason: str = ""
    value: str = ""


class DuplicateChecker:
    def __init__(self, storage: Storage, logger: Any | None = None) -> None:
        self.storage = storage
        self.logger = logger

    def check_duplicate(self, invoice_data: dict[str, Any]) -> DuplicateDecision:
        exists, reason = self.storage.invoice_exists(invoice_data)
        if not exists:
            return DuplicateDecision(is_duplicate=False)
        return DuplicateDecision(
            is_duplicate=True,
            reason=reason,
            value=self._decision_value(reason, invoice_data),
        )

    def reserve_invoice(self, invoice_data: dict[str, Any], planned_paths: dict[str, Any]) -> DuplicateDecision:
        decision = self.check_duplicate(invoice_data)
        if decision.is_duplicate:
            return decision

        if self.storage.reserve_invoice(invoice_data, planned_paths):
            return DuplicateDecision(is_duplicate=False)

        decision = self.check_duplicate(invoice_data)
        if decision.is_duplicate:
            return decision

        return DuplicateDecision(
            is_duplicate=True,
            reason="HASH_XML",
            value=normalize_whitespace(invoice_data.get("hash_xml")),
        )

    def register_duplicate_event(
        self,
        invoice_data: dict[str, Any],
        *,
        decision: DuplicateDecision,
        message_id: str = "",
        remitente: str = "",
        asunto: str = "",
        filename: str = "",
    ) -> None:
        self.storage.register_duplicate_event(
            invoice_data=invoice_data,
            message_id=message_id,
            remitente=remitente,
            asunto=asunto,
            filename=filename,
            motivo=decision.reason,
        )

    def duplicate_log_message(self, decision: DuplicateDecision) -> str:
        reason = {
            "CUFE": "CUFE",
            "HASH_XML": "hash XML",
            "LLAVE_ALTERNATIVA": "llave alternativa",
        }.get(decision.reason, decision.reason or "motivo desconocido")
        return f"Factura duplicada omitida por {reason}: {decision.value}"

    def _decision_value(self, reason: str, invoice_data: dict[str, Any]) -> str:
        if reason == "CUFE":
            return normalize_whitespace(invoice_data.get("cufe"))
        if reason == "HASH_XML":
            return normalize_whitespace(invoice_data.get("hash_xml"))
        if reason == "LLAVE_ALTERNATIVA":
            return normalize_whitespace(
                invoice_data.get("llave_alternativa")
                or build_alternative_key(
                    invoice_data.get("nit_emisor", ""),
                    invoice_data.get("numero_factura_completo", ""),
                    invoice_data.get("fecha_emision", ""),
                    invoice_data.get("total", "0"),
                )
            )
        return ""
