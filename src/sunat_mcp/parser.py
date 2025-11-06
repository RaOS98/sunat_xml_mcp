"""SUNAT UBL 2.1 XML parser."""

import os
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from typing import Optional
from lxml import etree

from .models import (
    Invoice,
    SupplierInfo,
    CustomerInfo,
    InvoiceLine,
    TaxInfo,
    DetractionInfo,
)


# SUNAT UBL 2.1 Namespaces
NAMESPACES = {
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "ext": "urn:oasis:names:specification:ubl:schema:xsd:CommonExtensionComponents-2",
}


class SUNATParserError(Exception):
    """Exception raised for SUNAT XML parsing errors."""
    pass


def safe_find_text(element, xpath: str, default: Optional[str] = None) -> Optional[str]:
    """Safely find text in element with optional default."""
    result = element.find(xpath, NAMESPACES)
    return result.text if result is not None and result.text else default


def safe_find_decimal(element, xpath: str, default: Decimal = Decimal("0.00")) -> Decimal:
    """Safely find decimal value in element."""
    text = safe_find_text(element, xpath)
    if text:
        try:
            return Decimal(text)
        except (ValueError, TypeError):
            return default
    return default


def parse_date(date_str: Optional[str]) -> Optional[datetime]:
    """Parse date string to datetime object."""
    if not date_str:
        return None
    # Handle ISO format (YYYY-MM-DD)
    try:
        return datetime.strptime(date_str, "%Y-%m-%d")
    except ValueError:
        # Try other formats if needed
        return None


def parse_invoice(xml_path: str) -> Invoice:
    """
    Parse a SUNAT UBL 2.1 XML invoice file.
    
    Args:
        xml_path: Path to the XML file
        
    Returns:
        Invoice object with parsed data
        
    Raises:
        SUNATParserError: If parsing fails
    """
    xml_path = Path(xml_path)
    if not xml_path.exists():
        raise SUNATParserError(f"XML file not found: {xml_path}")
    
    try:
        tree = etree.parse(str(xml_path))
        root = tree.getroot()
    except etree.XMLSyntaxError as e:
        raise SUNATParserError(f"Invalid XML syntax: {e}")
    
    # Determine document type from root element name
    root_tag = root.tag
    if "Invoice" in root_tag:
        doc_type = "01"  # Factura
    elif "CreditNote" in root_tag:
        doc_type = "07"  # Nota de Crédito
    elif "DebitNote" in root_tag:
        doc_type = "08"  # Nota de Débito
    else:
        # Try to get from InvoiceTypeCode
        doc_type = safe_find_text(root, ".//cbc:InvoiceTypeCode", "01")
    
    # Extract basic document information
    series_number = safe_find_text(root, ".//cbc:ID", "")
    issue_date_str = safe_find_text(root, ".//cbc:IssueDate")
    currency = safe_find_text(root, ".//cbc:DocumentCurrencyCode", "PEN")
    
    # Parse issue date
    issue_date = parse_date(issue_date_str)
    if not issue_date:
        raise SUNATParserError(f"Invalid or missing issue date: {issue_date_str}")
    issue_date = issue_date.date()
    
    # Extract supplier information
    supplier_party = root.find(".//cac:AccountingSupplierParty", NAMESPACES)
    if supplier_party is None:
        raise SUNATParserError("Missing AccountingSupplierParty")
    
    supplier_party = supplier_party.find(".//cac:Party", NAMESPACES)
    if supplier_party is None:
        raise SUNATParserError("Missing Party in AccountingSupplierParty")
    
    # Extract RUC from PartyIdentification (this is where it's typically located)
    supplier_ruc = ""
    party_identification = supplier_party.find(".//cac:PartyIdentification", NAMESPACES)
    if party_identification is not None:
        supplier_ruc = safe_find_text(party_identification, ".//cbc:ID", "")
    
    # If not found in PartyIdentification, try PartyLegalEntity/CompanyID as fallback
    if not supplier_ruc:
        supplier_legal_entity = supplier_party.find(".//cac:PartyLegalEntity", NAMESPACES)
        if supplier_legal_entity is not None:
            supplier_ruc = safe_find_text(supplier_legal_entity, ".//cbc:CompanyID", "")
    
    supplier_legal_entity = supplier_party.find(".//cac:PartyLegalEntity", NAMESPACES)
    supplier_name = ""
    supplier_registration_name = None
    
    if supplier_legal_entity is not None:
        supplier_registration_name = safe_find_text(supplier_legal_entity, ".//cbc:RegistrationName")
        
        # Try to get name from PartyName
        party_name = supplier_party.find(".//cac:PartyName", NAMESPACES)
        if party_name is not None:
            name_from_party = safe_find_text(party_name, ".//cbc:Name", "")
            # Only use PartyName if it's not just "-" or empty
            if name_from_party and name_from_party.strip() != "-":
                supplier_name = name_from_party
            else:
                supplier_name = supplier_registration_name or ""
        else:
            supplier_name = supplier_registration_name or ""
    
    supplier = SupplierInfo(
        ruc=supplier_ruc,
        name=supplier_name,
        registration_name=supplier_registration_name,
    )
    
    # Extract customer information
    customer_party = root.find(".//cac:AccountingCustomerParty", NAMESPACES)
    customer_ruc = None
    customer_name = None
    customer_registration_name = None
    
    if customer_party is not None:
        customer_party = customer_party.find(".//cac:Party", NAMESPACES)
        if customer_party is not None:
            # Extract RUC from PartyIdentification first
            party_identification = customer_party.find(".//cac:PartyIdentification", NAMESPACES)
            if party_identification is not None:
                ruc_text = safe_find_text(party_identification, ".//cbc:ID")
                # Only use if it's not just "1" or a generic ID (schemeID="1" usually means DNI)
                if ruc_text and ruc_text != "1":
                    customer_ruc = ruc_text
            
            # If not found in PartyIdentification, try PartyLegalEntity/CompanyID as fallback
            if not customer_ruc:
                customer_legal_entity = customer_party.find(".//cac:PartyLegalEntity", NAMESPACES)
                if customer_legal_entity is not None:
                    customer_ruc = safe_find_text(customer_legal_entity, ".//cbc:CompanyID")
            
            customer_legal_entity = customer_party.find(".//cac:PartyLegalEntity", NAMESPACES)
            if customer_legal_entity is not None:
                customer_registration_name = safe_find_text(customer_legal_entity, ".//cbc:RegistrationName")
                
                party_name = customer_party.find(".//cac:PartyName", NAMESPACES)
                if party_name is not None:
                    customer_name = safe_find_text(party_name, ".//cbc:Name", customer_registration_name)
                else:
                    customer_name = customer_registration_name
    
    customer = CustomerInfo(
        ruc=customer_ruc,
        name=customer_name,
        registration_name=customer_registration_name,
    )
    
    # Extract tax information (IGV)
    tax_total = root.find(".//cac:TaxTotal", NAMESPACES)
    taxable_amount = Decimal("0.00")
    tax_amount = Decimal("0.00")
    tax_code = None
    tax_name = None
    
    if tax_total is not None:
        # Get total tax amount
        tax_amount = safe_find_decimal(tax_total, ".//cbc:TaxAmount")
        
        # Get tax subtotal details (typically IGV)
        tax_subtotal = tax_total.find(".//cac:TaxSubtotal", NAMESPACES)
        if tax_subtotal is not None:
            taxable_amount = safe_find_decimal(tax_subtotal, ".//cbc:TaxableAmount")
            tax_category = tax_subtotal.find(".//cac:TaxCategory", NAMESPACES)
            if tax_category is not None:
                tax_scheme = tax_category.find(".//cac:TaxScheme", NAMESPACES)
                if tax_scheme is not None:
                    tax_code = safe_find_text(tax_scheme, ".//cbc:ID")
                    tax_name = safe_find_text(tax_scheme, ".//cbc:Name", "IGV")
    
    tax_info = TaxInfo(
        taxable_amount=taxable_amount,
        tax_amount=tax_amount,
        tax_code=tax_code,
        tax_name=tax_name,
    )
    
    # Extract monetary totals
    legal_monetary_total = root.find(".//cac:LegalMonetaryTotal", NAMESPACES)
    # Use LineExtensionAmount as subtotal (before taxes)
    if legal_monetary_total is not None:
        subtotal = safe_find_decimal(legal_monetary_total, ".//cbc:LineExtensionAmount", Decimal("0.00"))
        # If LineExtensionAmount not found, use TaxableAmount from tax total
        if subtotal == Decimal("0.00") and tax_info.taxable_amount > Decimal("0.00"):
            subtotal = tax_info.taxable_amount
        total = safe_find_decimal(legal_monetary_total, ".//cbc:PayableAmount", Decimal("0.00"))
    else:
        # Fallback: try to calculate from line items or use tax info
        subtotal = tax_info.taxable_amount if tax_info.taxable_amount > Decimal("0.00") else Decimal("0.00")
        total = tax_info.tax_amount + subtotal
    
    # Extract detraction information
    detraction = None
    payment_terms = root.findall(".//cac:PaymentTerms", NAMESPACES)
    for term in payment_terms:
        payment_percent = safe_find_text(term, ".//cbc:PaymentPercent")
        detraction_amount = safe_find_text(term, ".//cbc:Amount")
        
        if payment_percent or detraction_amount:
            detraction = DetractionInfo(
                payment_percent=Decimal(payment_percent) if payment_percent else None,
                amount=safe_find_decimal(term, ".//cbc:Amount") if detraction_amount else None,
            )
            break
    
    # Extract invoice lines
    # Different document types use different line element names
    lines = []
    if doc_type == "07":  # Credit Note
        line_elements = root.findall(".//cac:CreditNoteLine", NAMESPACES)
    elif doc_type == "08":  # Debit Note
        line_elements = root.findall(".//cac:DebitNoteLine", NAMESPACES)
    else:  # Invoice or Boleta
        line_elements = root.findall(".//cac:InvoiceLine", NAMESPACES)
    
    for line in line_elements:
        line_id = safe_find_text(line, ".//cbc:ID", "")
        quantity = safe_find_decimal(line, ".//cbc:InvoicedQuantity", Decimal("1.00"))
        
        # Get line description
        description = safe_find_text(line, ".//cbc:Description", "")
        if not description:
            item = line.find(".//cac:Item", NAMESPACES)
            if item is not None:
                description = safe_find_text(item, ".//cbc:Description", "")
        
        # Get pricing
        price = line.find(".//cac:Price", NAMESPACES)
        unit_price = safe_find_decimal(price, ".//cbc:PriceAmount", Decimal("0.00")) if price is not None else Decimal("0.00")
        
        # Get line totals
        line_extension_amount = safe_find_decimal(line, ".//cbc:LineExtensionAmount", Decimal("0.00"))
        
        # Get tax for this line
        line_tax_total = line.find(".//cac:TaxTotal", NAMESPACES)
        line_tax_amount = Decimal("0.00")
        if line_tax_total is not None:
            line_tax_amount = safe_find_decimal(line_tax_total, ".//cbc:TaxAmount")
        
        invoice_line = InvoiceLine(
            line_id=line_id,
            quantity=quantity,
            unit_price=unit_price,
            description=description,
            taxable_amount=line_extension_amount,
            tax_amount=line_tax_amount if line_tax_amount > 0 else None,
            line_total=line_extension_amount + line_tax_amount if line_tax_amount > 0 else line_extension_amount,
        )
        lines.append(invoice_line)
    
    # Create Invoice object
    invoice = Invoice(
        document_type=doc_type,
        series_number=series_number,
        issue_date=issue_date,
        currency=currency,
        supplier=supplier,
        customer=customer,
        subtotal=subtotal,
        tax_total=tax_info,
        total=total,
        detraction=detraction,
        lines=lines,
        xml_file_path=str(xml_path),
    )
    
    return invoice


def list_xml_files(directory: str) -> list:
    """
    List all XML files in a directory.
    
    Args:
        directory: Directory path to scan
        
    Returns:
        List of dictionaries with file metadata
    """
    dir_path = Path(directory)
    if not dir_path.exists():
        return []
    
    xml_files = []
    for xml_file in dir_path.glob("*.xml"):
        stat = xml_file.stat()
        xml_files.append({
            "filename": xml_file.name,
            "path": str(xml_file),
            "size": stat.st_size,
            "modified": datetime.fromtimestamp(stat.st_mtime).isoformat(),
        })
    
    return sorted(xml_files, key=lambda x: x["filename"])

