from __future__ import annotations

import hashlib
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path
from typing import Iterable

DECIMAL_ZERO = Decimal("0.00")
DECIMAL_Q = Decimal("0.01")


def normalize_whitespace(value: str | None) -> str:
    if not value:
        return ""
    return " ".join(value.split()).strip()


def normalize_identifier_type(*candidates: str | None) -> str:
    combined = " ".join(filter(None, (normalize_whitespace(item).upper() for item in candidates)))
    if not combined:
        return "DESCONOCIDO"

    mappings = {
        "31": "NIT",
        "13": "CC",
        "22": "CE",
        "41": "PASAPORTE",
    }
    for code, normalized in mappings.items():
        if code in combined:
            return normalized

    if "NIT" in combined:
        return "NIT"
    if "CEDULA DE CIUDADANIA" in combined or re.search(r"\bCC\b", combined):
        return "CC"
    if "CEDULA DE EXTRANJERIA" in combined or re.search(r"\bCE\b", combined):
        return "CE"
    if "PASAPORTE" in combined or "PASS" in combined:
        return "PASAPORTE"
    return "DESCONOCIDO"


def to_decimal(value: object, default: Decimal = DECIMAL_ZERO) -> Decimal:
    if value is None:
        return default
    if isinstance(value, Decimal):
        return value.quantize(DECIMAL_Q, rounding=ROUND_HALF_UP)
    if isinstance(value, (int, float)):
        return Decimal(str(value)).quantize(DECIMAL_Q, rounding=ROUND_HALF_UP)
    text = normalize_whitespace(str(value)).replace(",", "")
    if not text:
        return default
    try:
        return Decimal(text).quantize(DECIMAL_Q, rounding=ROUND_HALF_UP)
    except (InvalidOperation, ValueError):
        return default


def decimal_to_string(value: object) -> str:
    return format(to_decimal(value), ".2f")


def sha256_for_bytes(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


def sha256_for_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def safe_filename_component(value: str, fallback: str = "sin_valor") -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "_", normalize_whitespace(value))
    cleaned = cleaned.strip("._")
    return cleaned or fallback


def split_invoice_number(invoice_id: str) -> tuple[str, str, list[str]]:
    invoice_id = normalize_whitespace(invoice_id)
    warnings: list[str] = []
    if not invoice_id:
        warnings.append("No se encontro numero de factura en cbc:ID.")
        return "", "", warnings

    match = re.match(r"^([A-Za-z]+)[\s_-]?(\d+)$", invoice_id)
    if match:
        return match.group(1), match.group(2), warnings

    warnings.append("No fue posible separar prefijo y numero de factura.")
    return "", "", warnings


def build_alternative_key(
    nit_emisor: str,
    numero_factura_completo: str,
    fecha_emision: str,
    total: object,
) -> str:
    parts = [
        normalize_whitespace(nit_emisor),
        normalize_whitespace(numero_factura_completo),
        normalize_whitespace(fecha_emision),
        decimal_to_string(total),
    ]
    joined = "|".join(parts)
    return joined.strip("|")


def current_timestamp() -> str:
    return datetime.now().replace(microsecond=0).isoformat(sep=" ")


def current_day_folder() -> str:
    return datetime.now().date().isoformat()


def unique_paths(paths: Iterable[Path | None]) -> list[Path]:
    unique: list[Path] = []
    seen: set[str] = set()
    for path in paths:
        if not path:
            continue
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        unique.append(path)
    return unique


def choose_best_pdf(xml_path: Path, pdf_files: list[Path]) -> tuple[Path | None, list[Path]]:
    if not pdf_files:
        return None, []

    xml_stem = xml_path.stem.lower()
    xml_tokens = {token for token in re.split(r"[^a-z0-9]+", xml_stem) if token}

    scored: list[tuple[int, Path]] = []
    for pdf_path in pdf_files:
        pdf_stem = pdf_path.stem.lower()
        score = 0
        if pdf_stem == xml_stem:
            score += 10
        pdf_tokens = {token for token in re.split(r"[^a-z0-9]+", pdf_stem) if token}
        score += len(xml_tokens.intersection(pdf_tokens))
        if xml_stem in pdf_stem or pdf_stem in xml_stem:
            score += 2
        scored.append((score, pdf_path))

    scored.sort(key=lambda item: item[0], reverse=True)
    primary = scored[0][1]
    backups = [item[1] for item in scored[1:]]
    return primary, backups


def list_archive_files(folder: Path) -> list[Path]:
    supported_suffixes = {".rar", ".zip"}
    return sorted(
        path for path in folder.iterdir() if path.is_file() and path.suffix.lower() in supported_suffixes
    )


def split_person_name(full_name: str) -> dict[str, str]:
    tokens = [token for token in normalize_whitespace(full_name).split(" ") if token]
    result = {
        "nombre1": "",
        "nombre2": "",
        "apellido1": "",
        "apellido2": "",
    }
    if not tokens:
        return result
    if len(tokens) == 1:
        result["nombre1"] = tokens[0]
        return result
    if len(tokens) == 2:
        result["nombre1"], result["apellido1"] = tokens
        return result
    if len(tokens) == 3:
        result["nombre1"], result["apellido1"], result["apellido2"] = tokens
        return result

    result["nombre1"] = tokens[0]
    result["nombre2"] = tokens[1]
    result["apellido1"] = tokens[-2]
    result["apellido2"] = tokens[-1]
    if len(tokens) > 4:
        middle = tokens[2:-2]
        if middle:
            result["nombre2"] = " ".join([result["nombre2"], *middle])
    return result
