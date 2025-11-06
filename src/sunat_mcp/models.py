"""Data models for SUNAT XML invoice parsing."""

from dataclasses import dataclass, field
from datetime import date
from typing import Optional, List
from decimal import Decimal


@dataclass
class SupplierInfo:
    """Supplier/Issuer information."""
    ruc: str
    name: str
    registration_name: Optional[str] = None


@dataclass
class CustomerInfo:
    """Customer information."""
    ruc: Optional[str] = None
    name: Optional[str] = None
    registration_name: Optional[str] = None


@dataclass
class InvoiceLine:
    """Invoice line item."""
    line_id: str
    quantity: Decimal
    unit_price: Decimal
    description: str
    taxable_amount: Decimal
    tax_amount: Optional[Decimal] = None
    line_total: Optional[Decimal] = None


@dataclass
class TaxInfo:
    """Tax information."""
    taxable_amount: Decimal
    tax_amount: Decimal
    tax_code: Optional[str] = None
    tax_name: Optional[str] = None  # Typically "IGV" for VAT


@dataclass
class DetractionInfo:
    """Detraction information."""
    payment_percent: Optional[Decimal] = None
    amount: Optional[Decimal] = None


@dataclass
class Invoice:
    """SUNAT UBL 2.1 Invoice structure."""
    # Document identification
    document_type: str  # InvoiceTypeCode (01=Factura, 03=Boleta, 07=Nota Crédito, 08=Nota Débito)
    series_number: str  # ID (e.g., "F001-000123")
    issue_date: date  # IssueDate
    
    # Currency
    currency: str  # DocumentCurrencyCode (e.g., "PEN")
    
    # Parties
    supplier: SupplierInfo
    customer: CustomerInfo
    
    # Amounts
    subtotal: Decimal  # TaxableAmount
    tax_total: TaxInfo  # IGV typically
    total: Decimal  # PayableAmount
    
    # Optional fields
    detraction: Optional[DetractionInfo] = None
    lines: List[InvoiceLine] = field(default_factory=list)
    
    # Additional metadata
    xml_file_path: Optional[str] = None
    
    def to_dict(self) -> dict:
        """Convert invoice to dictionary for JSON serialization."""
        return {
            "document_type": self.document_type,
            "series_number": self.series_number,
            "issue_date": self.issue_date.isoformat(),
            "currency": self.currency,
            "supplier": {
                "ruc": self.supplier.ruc,
                "name": self.supplier.name,
                "registration_name": self.supplier.registration_name,
            },
            "customer": {
                "ruc": self.customer.ruc,
                "name": self.customer.name,
                "registration_name": self.customer.registration_name,
            },
            "subtotal": float(self.subtotal),
            "tax_total": {
                "taxable_amount": float(self.tax_total.taxable_amount),
                "tax_amount": float(self.tax_total.tax_amount),
                "tax_code": self.tax_total.tax_code,
                "tax_name": self.tax_total.tax_name,
            },
            "total": float(self.total),
            "detraction": {
                "payment_percent": float(self.detraction.payment_percent) if self.detraction and self.detraction.payment_percent else None,
                "amount": float(self.detraction.amount) if self.detraction and self.detraction.amount else None,
            } if self.detraction else None,
            "lines": [
                {
                    "line_id": line.line_id,
                    "quantity": float(line.quantity),
                    "unit_price": float(line.unit_price),
                    "description": line.description,
                    "taxable_amount": float(line.taxable_amount),
                    "tax_amount": float(line.tax_amount) if line.tax_amount else None,
                    "line_total": float(line.line_total) if line.line_total else None,
                }
                for line in self.lines
            ],
            "xml_file_path": self.xml_file_path,
        }


@dataclass
class JournalEntry:
    """Accounting journal entry proposal."""
    date: date
    document_type: str
    series_number: str
    supplier_ruc: str
    supplier_name: str
    description: str
    debit_account: Optional[str] = None
    credit_account: Optional[str] = None
    amount: Decimal = Decimal("0.00")
    tax_amount: Decimal = Decimal("0.00")
    total_amount: Decimal = Decimal("0.00")
    currency: str = "PEN"
    
    def to_dict(self) -> dict:
        """Convert journal entry to dictionary for JSON serialization."""
        return {
            "date": self.date.isoformat(),
            "document_type": self.document_type,
            "series_number": self.series_number,
            "supplier_ruc": self.supplier_ruc,
            "supplier_name": self.supplier_name,
            "description": self.description,
            "debit_account": self.debit_account,
            "credit_account": self.credit_account,
            "amount": float(self.amount),
            "tax_amount": float(self.tax_amount),
            "total_amount": float(self.total_amount),
            "currency": self.currency,
        }


