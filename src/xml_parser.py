from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import Any

from lxml import etree

from .utils import (
    DECIMAL_ZERO,
    build_alternative_key,
    normalize_identifier_type,
    normalize_whitespace,
    sha256_for_bytes,
    split_person_name,
    split_invoice_number,
    to_decimal,
)

NAMESPACES = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
    "sts": "dian:gov:co:facturaelectronica:Structures-2-1",
    "ds": "http://www.w3.org/2000/09/xmldsig#",
}


def _xpath_text(node: etree._Element, expressions: list[str]) -> str:
    for expression in expressions:
        result = node.xpath(expression, namespaces=NAMESPACES)
        if not result:
            continue
        if isinstance(result[0], etree._Element):
            value = "".join(result[0].itertext()).strip()
        else:
            value = str(result[0]).strip()
        if value:
            return value
    return ""


def _find_first(node: etree._Element, expressions: list[str]) -> etree._Element | None:
    for expression in expressions:
        result = node.xpath(expression, namespaces=NAMESPACES)
        if result:
            return result[0]
    return None


def _root_local_name(node: etree._Element) -> str:
    return etree.QName(node).localname


def _find_embedded_invoice_root(root: etree._Element) -> etree._Element | None:
    descriptions = root.xpath(
        "//*[local-name()='Attachment']//*[local-name()='Description']/text()",
        namespaces=NAMESPACES,
    )
    for description in descriptions:
        text = (description or "").strip()
        if "<Invoice" not in text:
            continue
        try:
            parser = etree.XMLParser(recover=True, remove_blank_text=True)
            embedded_root = etree.fromstring(text.encode("utf-8"), parser=parser)
        except etree.XMLSyntaxError:
            continue
        if _root_local_name(embedded_root) == "Invoice":
            return embedded_root
    return None


def _extract_company_id(party_node: etree._Element | None) -> tuple[str, str]:
    if party_node is None:
        return "", "DESCONOCIDO"

    candidate_nodes = party_node.xpath(
        ".//*[local-name()='PartyTaxScheme']/*[local-name()='CompanyID'] | "
        ".//*[local-name()='PartyLegalEntity']/*[local-name()='CompanyID'] | "
        ".//*[local-name()='CompanyID'] | "
        ".//*[local-name()='CustomerAssignedAccountID']",
        namespaces=NAMESPACES,
    )
    for node in candidate_nodes:
        value = normalize_whitespace(node.text)
        if not value:
            continue
        identifier_type = normalize_identifier_type(
            node.get("schemeName"),
            node.get("schemeID"),
            node.get("schemeAgencyID"),
        )
        return value, identifier_type
    return "", "DESCONOCIDO"


def _extract_party_name(party_node: etree._Element | None) -> str:
    if party_node is None:
        return ""
    return _xpath_text(
        party_node,
        [
            ".//*[local-name()='PartyLegalEntity']/*[local-name()='RegistrationName']/text()",
            ".//*[local-name()='PartyName']/*[local-name()='Name']/text()",
            ".//*[local-name()='RegistrationName']/text()",
            ".//*[local-name()='Name']/text()",
        ],
    )


def _extract_tax_level_code(party_node: etree._Element | None) -> str:
    if party_node is None:
        return ""
    return _xpath_text(
        party_node,
        [
            ".//*[local-name()='PartyTaxScheme']/*[local-name()='TaxLevelCode']/text()",
            ".//*[local-name()='TaxLevelCode']/text()",
        ],
    )


def _infer_regimen_from_tax_level_code(tax_level_code: str) -> str:
    normalized = normalize_whitespace(tax_level_code).upper()
    if not normalized:
        return ""
    if "47" in normalized:
        return "SIMPLE"
    return ""


def _extract_party(root: etree._Element, local_name: str) -> dict[str, str]:
    party_node = _find_first(
        root,
        [
            f"./*[local-name()='{local_name}']/*[local-name()='Party']",
            f"//*[local-name()='{local_name}']/*[local-name()='Party']",
            f"./*[local-name()='{local_name}']",
            f"//*[local-name()='{local_name}']",
        ],
    )
    nit, tipo = _extract_company_id(party_node)
    razon_social = _extract_party_name(party_node)
    tipo = tipo
    person_name = (
        split_person_name(razon_social)
        if tipo in {"CC", "CE", "PASAPORTE"} and razon_social
        else {"nombre1": "", "nombre2": "", "apellido1": "", "apellido2": ""}
    )
    tax_level_code = _extract_tax_level_code(party_node)
    return {
        "nit": nit,
        "tipo_identificacion": tipo,
        "razon_social": razon_social,
        "responsabilidad_fiscal": tax_level_code,
        "regimen_fiscal": _infer_regimen_from_tax_level_code(tax_level_code),
        **person_name,
    }


def _extract_supplier(root: etree._Element, envelope_root: etree._Element | None = None) -> dict[str, str]:
    supplier = _extract_party(root, "AccountingSupplierParty")
    if supplier["nit"] or supplier["razon_social"]:
        return supplier
    if envelope_root is not None:
        envelope_supplier = _extract_party(envelope_root, "SenderParty")
        if envelope_supplier["nit"] or envelope_supplier["razon_social"]:
            return envelope_supplier
    return supplier


def _extract_customer(root: etree._Element, envelope_root: etree._Element | None = None) -> dict[str, str]:
    customer = _extract_party(root, "AccountingCustomerParty")
    if customer["nit"] or customer["razon_social"]:
        return customer
    if envelope_root is not None:
        envelope_customer = _extract_party(envelope_root, "ReceiverParty")
        if envelope_customer["nit"] or envelope_customer["razon_social"]:
            return envelope_customer
    return customer


def _parse_tax_totals(root: etree._Element, advertencias: list[str]) -> dict[str, Decimal]:
    values = {
        "excluido": DECIMAL_ZERO,
        "exento": DECIMAL_ZERO,
        "base_iva": DECIMAL_ZERO,
        "iva": DECIMAL_ZERO,
        "base_impuesto_consumo": DECIMAL_ZERO,
        "impuesto_consumo": DECIMAL_ZERO,
    }

    ambiguous_zero_tax = False
    tax_subtotals = root.xpath("./*[local-name()='TaxTotal']/*[local-name()='TaxSubtotal']", namespaces=NAMESPACES)
    if not tax_subtotals:
        tax_subtotals = root.xpath(
            ".//*[local-name()='InvoiceLine']/*[local-name()='TaxTotal']/*[local-name()='TaxSubtotal']",
            namespaces=NAMESPACES,
        )

    for subtotal in tax_subtotals:
        taxable_amount = to_decimal(
            _xpath_text(subtotal, ["./*[local-name()='TaxableAmount']/text()"])
        )
        tax_amount = to_decimal(
            _xpath_text(subtotal, ["./*[local-name()='TaxAmount']/text()"])
        )
        percent = to_decimal(
            _xpath_text(subtotal, ["./*[local-name()='TaxCategory']/*[local-name()='Percent']/text()"])
        )
        scheme_id = _xpath_text(
            subtotal,
            ["./*[local-name()='TaxCategory']/*[local-name()='TaxScheme']/*[local-name()='ID']/text()"],
        ).upper()
        scheme_name = _xpath_text(
            subtotal,
            ["./*[local-name()='TaxCategory']/*[local-name()='TaxScheme']/*[local-name()='Name']/text()"],
        ).upper()

        is_iva = scheme_id == "01" or "IVA" in scheme_name
        is_consumo = scheme_id == "04" or any(
            token in scheme_name for token in ("INC", "IMPUESTO NACIONAL AL CONSUMO", "CONSUMO", " IC ")
        )

        if is_iva:
            if percent > 0:
                values["base_iva"] += taxable_amount
                values["iva"] += tax_amount
            else:
                values["exento"] += taxable_amount
                ambiguous_zero_tax = True
            continue

        if is_consumo:
            values["base_impuesto_consumo"] += taxable_amount
            values["impuesto_consumo"] += tax_amount

    subtotal = _extract_subtotal(root)
    known_bases = values["base_iva"] + values["exento"] + values["base_impuesto_consumo"]
    if subtotal > known_bases:
        values["excluido"] = subtotal - known_bases
        if ambiguous_zero_tax:
            advertencias.append(
                "No fue posible distinguir con certeza entre exento y excluido; se aplico una heuristica."
            )

    return {key: amount.quantize(Decimal("0.01")) for key, amount in values.items()}


def _extract_subtotal(root: etree._Element) -> Decimal:
    return to_decimal(
        _xpath_text(
            root,
            [
                "./*[local-name()='LegalMonetaryTotal']/*[local-name()='LineExtensionAmount']/text()",
                "./*[local-name()='LegalMonetaryTotal']/*[local-name()='TaxExclusiveAmount']/text()",
                ".//*[local-name()='LineExtensionAmount'][1]/text()",
            ],
        )
    )


def _extract_currency(root: etree._Element) -> str:
    currency = _xpath_text(root, ["./*[local-name()='DocumentCurrencyCode']/text()"])
    if currency:
        return currency
    amount_node = _find_first(
        root,
        [
            "./*[local-name()='LegalMonetaryTotal']/*[@currencyID]",
            ".//*[@currencyID][1]",
        ],
    )
    if amount_node is not None:
        return normalize_whitespace(amount_node.get("currencyID"))
    return ""


def _extract_discount(root: etree._Element) -> Decimal:
    header_discount = to_decimal(
        _xpath_text(
            root,
            ["./*[local-name()='LegalMonetaryTotal']/*[local-name()='AllowanceTotalAmount']/text()"],
        )
    )
    if header_discount > DECIMAL_ZERO:
        return header_discount

    total_discount = DECIMAL_ZERO
    allowance_nodes = root.xpath(
        ".//*[local-name()='AllowanceCharge'][translate(normalize-space(*[local-name()='ChargeIndicator']/text()), 'FALSETRUE', 'falsetrue')='false']",
        namespaces=NAMESPACES,
    )
    for node in allowance_nodes:
        amount = to_decimal(
            _xpath_text(
                node,
                [
                    "./*[local-name()='Amount']/text()",
                    "./*[local-name()='BaseAmount']/text()",
                ],
            )
        )
        total_discount += amount
    return total_discount.quantize(Decimal("0.01"))


def parse_invoice_xml(xml_path: str) -> dict[str, Any]:
    path = Path(xml_path)
    xml_bytes = path.read_bytes()
    parser = etree.XMLParser(recover=True, remove_blank_text=True)
    envelope_root = etree.fromstring(xml_bytes, parser=parser)
    embedded_invoice_root = _find_embedded_invoice_root(envelope_root)
    invoice_root = embedded_invoice_root if embedded_invoice_root is not None else envelope_root

    numero_factura_completo = _xpath_text(invoice_root, ["./*[local-name()='ID']/text()"])
    prefijo_factura, numero_factura, split_warnings = split_invoice_number(numero_factura_completo)
    fecha_emision = _xpath_text(invoice_root, ["./*[local-name()='IssueDate']/text()"])

    supplier = _extract_supplier(invoice_root, envelope_root=envelope_root)
    customer = _extract_customer(invoice_root, envelope_root=envelope_root)

    advertencias = list(split_warnings)
    errores: list[str] = []
    if invoice_root is not envelope_root:
        advertencias.append("Se detecto AttachedDocument; se uso la factura interna embebida para extraer datos.")

    tax_values = _parse_tax_totals(invoice_root, advertencias)
    subtotal = _extract_subtotal(invoice_root)
    total = to_decimal(
        _xpath_text(
            invoice_root,
            ["./*[local-name()='LegalMonetaryTotal']/*[local-name()='PayableAmount']/text()"],
        )
    )
    descuento = _extract_discount(invoice_root)
    moneda = _extract_currency(invoice_root)
    cufe = _xpath_text(
        invoice_root,
        ["./*[local-name()='UUID']/text()", ".//*[local-name()='UUID'][1]/text()"],
    )
    if not cufe:
        cufe = _xpath_text(
            envelope_root,
            ["./*[local-name()='UUID']/text()", ".//*[local-name()='UUID'][1]/text()"],
        )
    hash_xml = sha256_for_bytes(xml_bytes)
    llave_alternativa = build_alternative_key(
        supplier["nit"],
        numero_factura_completo,
        fecha_emision,
        total,
    )

    return {
        "archivo_xml": path.name,
        "archivo_pdf": "",
        "numero_factura_completo": numero_factura_completo,
        "prefijo_factura": prefijo_factura,
        "numero_factura": numero_factura,
        "fecha_emision": fecha_emision,
        "nit_emisor": supplier["nit"],
        "tipo_identificacion_emisor": supplier["tipo_identificacion"],
        "razon_social_emisor": supplier["razon_social"],
        "responsabilidad_fiscal_emisor": supplier.get("responsabilidad_fiscal", ""),
        "regimen_fiscal_emisor": supplier.get("regimen_fiscal", ""),
        "nombre1_emisor": supplier.get("nombre1", ""),
        "nombre2_emisor": supplier.get("nombre2", ""),
        "apellido1_emisor": supplier.get("apellido1", ""),
        "apellido2_emisor": supplier.get("apellido2", ""),
        "nit_adquiriente": customer["nit"],
        "tipo_identificacion_adquiriente": customer["tipo_identificacion"],
        "razon_social_adquiriente": customer["razon_social"],
        "responsabilidad_fiscal_adquiriente": customer.get("responsabilidad_fiscal", ""),
        "regimen_fiscal_adquiriente": customer.get("regimen_fiscal", ""),
        "nombre1_adquiriente": customer.get("nombre1", ""),
        "nombre2_adquiriente": customer.get("nombre2", ""),
        "apellido1_adquiriente": customer.get("apellido1", ""),
        "apellido2_adquiriente": customer.get("apellido2", ""),
        "excluido": tax_values["excluido"],
        "exento": tax_values["exento"],
        "base_iva": tax_values["base_iva"],
        "iva": tax_values["iva"],
        "base_impuesto_consumo": tax_values["base_impuesto_consumo"],
        "impuesto_consumo": tax_values["impuesto_consumo"],
        "descuento": descuento,
        "subtotal": subtotal,
        "total": total,
        "moneda": moneda,
        "cufe": cufe,
        "hash_xml": hash_xml,
        "llave_alternativa": llave_alternativa,
        "estado_procesamiento": "OK",
        "advertencias": advertencias,
        "errores": errores,
    }
