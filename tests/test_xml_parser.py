from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from uuid import uuid4

from src.xml_parser import parse_invoice_xml

TEST_RUNTIME_ROOT = Path(__file__).resolve().parent / ".test_runtime"
TEST_RUNTIME_ROOT.mkdir(parents=True, exist_ok=True)


def _build_tax_subtotal(
    *,
    taxable: str,
    amount: str,
    percent: str,
    scheme_id: str,
    scheme_name: str,
) -> str:
    return f"""
    <cac:TaxSubtotal>
      <cbc:TaxableAmount currencyID="COP">{taxable}</cbc:TaxableAmount>
      <cbc:TaxAmount currencyID="COP">{amount}</cbc:TaxAmount>
      <cac:TaxCategory>
        <cbc:Percent>{percent}</cbc:Percent>
        <cac:TaxScheme>
          <cbc:ID>{scheme_id}</cbc:ID>
          <cbc:Name>{scheme_name}</cbc:Name>
        </cac:TaxScheme>
      </cac:TaxCategory>
    </cac:TaxSubtotal>
    """


def _build_invoice_xml(
    *,
    invoice_id: str = "FE12345",
    issue_date: str = "2026-05-04",
    supplier_nit: str = "900123456",
    supplier_name: str = "Proveedor SAS",
    customer_nit: str = "800999111",
    customer_name: str = "Comprador SAS",
    supplier_scheme: str = "31",
    customer_scheme: str = "13",
    supplier_tax_level_code: str = "O-13;O-23",
    customer_tax_level_code: str = "R-99-PN",
    currency: str = "COP",
    cufe: str = "CUFE-ABC-123",
    subtotal: str = "1000.00",
    total: str = "1190.00",
    tax_subtotals: str = "",
    include_customer: bool = True,
    include_uuid: bool = True,
) -> str:
    customer_block = (
        f"""
        <cac:AccountingCustomerParty>
          <cac:Party>
            <cac:PartyTaxScheme>
              <cbc:CompanyID schemeID="{customer_scheme}">{customer_nit}</cbc:CompanyID>
              <cbc:TaxLevelCode>{customer_tax_level_code}</cbc:TaxLevelCode>
            </cac:PartyTaxScheme>
            <cac:PartyLegalEntity>
              <cbc:RegistrationName>{customer_name}</cbc:RegistrationName>
            </cac:PartyLegalEntity>
          </cac:Party>
        </cac:AccountingCustomerParty>
        """
        if include_customer
        else ""
    )
    uuid_block = f"<cbc:UUID>{cufe}</cbc:UUID>" if include_uuid else ""
    tax_total_block = f"<cac:TaxTotal>{tax_subtotals}</cac:TaxTotal>" if tax_subtotals else ""
    return f"""<?xml version="1.0" encoding="UTF-8"?>
    <Invoice
      xmlns="urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"
      xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
      xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2"
      xmlns:ext="urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2"
      xmlns:sts="dian:gov:co:facturaelectronica:Structures-2-1"
      xmlns:ds="http://www.w3.org/2000/09/xmldsig#">
      <cbc:ID>{invoice_id}</cbc:ID>
      <cbc:IssueDate>{issue_date}</cbc:IssueDate>
      {uuid_block}
      <cbc:DocumentCurrencyCode>{currency}</cbc:DocumentCurrencyCode>
      <cac:AccountingSupplierParty>
        <cac:Party>
          <cac:PartyTaxScheme>
            <cbc:CompanyID schemeID="{supplier_scheme}">{supplier_nit}</cbc:CompanyID>
            <cbc:TaxLevelCode>{supplier_tax_level_code}</cbc:TaxLevelCode>
          </cac:PartyTaxScheme>
          <cac:PartyLegalEntity>
            <cbc:RegistrationName>{supplier_name}</cbc:RegistrationName>
          </cac:PartyLegalEntity>
        </cac:Party>
      </cac:AccountingSupplierParty>
      {customer_block}
      {tax_total_block}
      <cac:LegalMonetaryTotal>
        <cbc:LineExtensionAmount currencyID="{currency}">{subtotal}</cbc:LineExtensionAmount>
        <cbc:TaxExclusiveAmount currencyID="{currency}">{subtotal}</cbc:TaxExclusiveAmount>
        <cbc:PayableAmount currencyID="{currency}">{total}</cbc:PayableAmount>
      </cac:LegalMonetaryTotal>
    </Invoice>
    """


def _write_xml(tmp_path, content: str, name: str = "invoice.xml"):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return path


def _new_test_dir() -> Path:
    target = TEST_RUNTIME_ROOT / uuid4().hex
    target.mkdir(parents=True, exist_ok=True)
    return target


def test_parse_invoice_with_iva_cufe_prefix_and_parties():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        tax_subtotals=_build_tax_subtotal(
            taxable="1000.00",
            amount="190.00",
            percent="19",
            scheme_id="01",
            scheme_name="IVA",
        )
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml)))

    assert result["numero_factura_completo"] == "FE12345"
    assert result["prefijo_factura"] == "FE"
    assert result["numero_factura"] == "12345"
    assert result["cufe"] == "CUFE-ABC-123"
    assert result["nit_emisor"] == "900123456"
    assert result["razon_social_emisor"] == "Proveedor SAS"
    assert result["nit_adquiriente"] == "800999111"
    assert result["razon_social_adquiriente"] == "Comprador SAS"
    assert result["responsabilidad_fiscal_emisor"] == "O-13;O-23"
    assert result["responsabilidad_fiscal_adquiriente"] == "R-99-PN"
    assert result["base_iva"] == Decimal("1000.00")
    assert result["iva"] == Decimal("190.00")
    assert result["total"] == Decimal("1190.00")


def test_parse_invoice_without_iva():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        invoice_id="FAC999",
        include_uuid=False,
        subtotal="500.00",
        total="500.00",
        tax_subtotals="",
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="sin_iva.xml")))

    assert result["base_iva"] == Decimal("0.00")
    assert result["iva"] == Decimal("0.00")
    assert result["cufe"] == ""
    assert result["subtotal"] == Decimal("500.00")
    assert result["total"] == Decimal("500.00")


def test_parse_invoice_with_consumption_tax():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        invoice_id="INC800",
        subtotal="1000.00",
        total="1080.00",
        tax_subtotals=_build_tax_subtotal(
            taxable="1000.00",
            amount="80.00",
            percent="8",
            scheme_id="04",
            scheme_name="Impuesto Nacional al Consumo",
        ),
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="consumo.xml")))

    assert result["base_impuesto_consumo"] == Decimal("1000.00")
    assert result["impuesto_consumo"] == Decimal("80.00")
    assert result["base_iva"] == Decimal("0.00")


def test_parse_invoice_with_zero_percent_iva_marks_exempt():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        invoice_id="FE0001",
        subtotal="250.00",
        total="250.00",
        tax_subtotals=_build_tax_subtotal(
            taxable="250.00",
            amount="0.00",
            percent="0",
            scheme_id="01",
            scheme_name="IVA",
        ),
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="exento.xml")))

    assert result["exento"] == Decimal("250.00")
    assert result["iva"] == Decimal("0.00")


def test_parse_invoice_when_prefix_cannot_be_split():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(invoice_id="INV-ABC")
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="prefijo_incierto.xml")))

    assert result["prefijo_factura"] == ""
    assert result["numero_factura"] == ""
    assert any("separar prefijo" in item.lower() for item in result["advertencias"])


def test_parse_invoice_with_missing_fields():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        include_customer=False,
        include_uuid=False,
        supplier_name="Solo Proveedor",
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="faltantes.xml")))

    assert result["cufe"] == ""
    assert result["nit_adquiriente"] == ""
    assert result["razon_social_adquiriente"] == ""
    assert result["razon_social_emisor"] == "Solo Proveedor"
    assert result["estado_procesamiento"] == "OK"


def test_parse_person_natural_name_parts_for_cc_only_keep_full_name():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(
        customer_name="HECTOR FABIO MARIN AREHORTUA",
        customer_nit="1088030477",
        customer_scheme="13",
    )
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="persona_cc.xml")))

    assert result["tipo_identificacion_adquiriente"] == "CC"
    assert result["razon_social_adquiriente"] == "HECTOR FABIO MARIN AREHORTUA"
    assert "nombre1_adquiriente" not in result
    assert "nombre2_adquiriente" not in result
    assert "apellido1_adquiriente" not in result
    assert "apellido2_adquiriente" not in result


def test_parse_invoice_hash_and_fallback_key_are_populated():
    tmp_path = _new_test_dir()
    xml = _build_invoice_xml(invoice_id="FE55555", total="321.00", subtotal="321.00")
    result = parse_invoice_xml(str(_write_xml(tmp_path, xml, name="hash.xml")))

    assert result["hash_xml"]
    assert result["llave_alternativa"] == "900123456|FE55555|2026-05-04|321.00"


def test_parse_attached_document_uses_embedded_invoice():
    tmp_path = _new_test_dir()
    inner_invoice = _build_invoice_xml(
        invoice_id="PEMG37583",
        supplier_nit="900630128",
        supplier_name="MGI COMPUTERS SAS",
        customer_nit="1088030477",
        customer_name="JOSE ANDRES CASTRO ESPINAL",
        subtotal="7310.92",
        total="8700.00",
        tax_subtotals=_build_tax_subtotal(
            taxable="7310.92",
            amount="1389.08",
            percent="19",
            scheme_id="01",
            scheme_name="IVA",
        ),
    )
    attached_document = f"""<?xml version="1.0" encoding="UTF-8"?>
    <AttachedDocument
      xmlns="urn:oasis:names:specification:ubl:schema:xsd:AttachedDocument-2"
      xmlns:cac="urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2"
      xmlns:cbc="urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2">
      <cbc:ID>PEMG37583</cbc:ID>
      <cbc:IssueDate>2026-01-28</cbc:IssueDate>
      <cac:SenderParty>
        <cac:PartyTaxScheme>
          <cbc:RegistrationName>MGI COMPUTERS SAS</cbc:RegistrationName>
          <cbc:CompanyID schemeName="31">900630128</cbc:CompanyID>
        </cac:PartyTaxScheme>
      </cac:SenderParty>
      <cac:ReceiverParty>
        <cac:PartyTaxScheme>
          <cbc:RegistrationName>JOSE ANDRES CASTRO ESPINAL</cbc:RegistrationName>
          <cbc:CompanyID schemeName="13">1088030477</cbc:CompanyID>
        </cac:PartyTaxScheme>
      </cac:ReceiverParty>
      <cac:Attachment>
        <cac:ExternalReference>
          <cbc:Description><![CDATA[{inner_invoice}]]></cbc:Description>
        </cac:ExternalReference>
      </cac:Attachment>
    </AttachedDocument>
    """

    result = parse_invoice_xml(str(_write_xml(tmp_path, attached_document, name="attached.xml")))

    assert result["numero_factura_completo"] == "PEMG37583"
    assert result["nit_emisor"] == "900630128"
    assert result["razon_social_emisor"] == "MGI COMPUTERS SAS"
    assert result["nit_adquiriente"] == "1088030477"
    assert result["razon_social_adquiriente"] == "JOSE ANDRES CASTRO ESPINAL"
    assert result["subtotal"] == Decimal("7310.92")
    assert result["base_iva"] == Decimal("7310.92")
    assert result["iva"] == Decimal("1389.08")
    assert result["total"] == Decimal("8700.00")
    assert any("AttachedDocument" in item for item in result["advertencias"])
