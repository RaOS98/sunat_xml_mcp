"""MCP Server for SUNAT XML parsing."""

import asyncio
import json
from pathlib import Path
from typing import Any, Sequence
from decimal import Decimal

from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.types import Tool, TextContent

from .parser import parse_invoice, list_xml_files, SUNATParserError
from .models import Invoice, JournalEntry
from .storage import export_to_csv, export_to_sqlite


# Create MCP server instance
app = Server("sunat_xml_parser_mcp")


def propose_journal_entry_from_invoice(invoice: Invoice) -> JournalEntry:
    """
    Generate a journal entry proposal from a parsed invoice.
    
    This is a simplified accounting entry proposal. In a real system,
    you would need to map accounts based on document type and business rules.
    """
    # Determine debit account based on document type
    # Factura (01) and Boleta (03) typically go to expenses or purchases
    debit_account = "601"  # Default: Compras/Mercaderías
    if invoice.document_type == "01":
        debit_account = "601"  # Compras
    elif invoice.document_type == "03":
        debit_account = "601"  # Compras
    elif invoice.document_type == "07":
        debit_account = "401"  # Nota de Crédito - could be a reversal
    elif invoice.document_type == "08":
        debit_account = "401"  # Nota de Débito
    
    # Credit account is typically accounts payable
    credit_account = "421"  # Cuentas por Pagar
    
    description = f"{invoice.document_type} {invoice.series_number} - {invoice.supplier.name}"
    
    journal_entry = JournalEntry(
        date=invoice.issue_date,
        document_type=invoice.document_type,
        series_number=invoice.series_number,
        supplier_ruc=invoice.supplier.ruc,
        supplier_name=invoice.supplier.name,
        description=description,
        debit_account=debit_account,
        credit_account=credit_account,
        amount=invoice.subtotal,
        tax_amount=invoice.tax_total.tax_amount,
        total_amount=invoice.total,
        currency=invoice.currency,
    )
    
    return journal_entry


@app.list_tools()
async def list_tools() -> list[Tool]:
    """List available MCP tools."""
    return [
        Tool(
            name="list_documents",
            description="List all XML invoice files in a directory",
            inputSchema={
                "type": "object",
                "properties": {
                    "directory": {
                        "type": "string",
                        "description": "Directory path to scan for XML files"
                    }
                },
                "required": ["directory"]
            }
        ),
        Tool(
            name="parse_invoice",
            description="Parse a SUNAT UBL 2.1 XML invoice file and extract structured data",
            inputSchema={
                "type": "object",
                "properties": {
                    "xml_path": {
                        "type": "string",
                        "description": "Path to the XML invoice file to parse"
                    }
                },
                "required": ["xml_path"]
            }
        ),
        Tool(
            name="propose_journal_entry",
            description="Generate an accounting journal entry proposal from a parsed invoice",
            inputSchema={
                "type": "object",
                "properties": {
                    "invoice_data": {
                        "type": "object",
                        "description": "Parsed invoice data (from parse_invoice tool)"
                    }
                },
                "required": ["invoice_data"]
            }
        ),
        Tool(
            name="export_ledger",
            description="Export journal entries to CSV or SQLite database",
            inputSchema={
                "type": "object",
                "properties": {
                    "journal_entries": {
                        "type": "array",
                        "description": "List of journal entry objects to export"
                    },
                    "output_path": {
                        "type": "string",
                        "description": "Output file path (CSV or SQLite .db file)"
                    },
                    "format": {
                        "type": "string",
                        "enum": ["csv", "sqlite"],
                        "description": "Export format: 'csv' or 'sqlite'"
                    },
                    "table_name": {
                        "type": "string",
                        "description": "Table name for SQLite export (optional, default: 'journal_entries')"
                    }
                },
                "required": ["journal_entries", "output_path", "format"]
            }
        ),
    ]


@app.call_tool()
async def call_tool(name: str, arguments: dict[str, Any]) -> Sequence[TextContent]:
    """Handle tool calls."""
    
    if name == "list_documents":
        directory = arguments.get("directory", "")
        if not directory:
            return [TextContent(
                type="text",
                text=json.dumps({"error": "directory parameter is required"}, indent=2)
            )]
        
        try:
            xml_files = list_xml_files(directory)
            return [TextContent(
                type="text",
                text=json.dumps({
                    "directory": directory,
                    "count": len(xml_files),
                    "files": xml_files
                }, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": str(e)}, indent=2)
            )]
    
    elif name == "parse_invoice":
        xml_path = arguments.get("xml_path", "")
        if not xml_path:
            return [TextContent(
                type="text",
                text=json.dumps({"error": "xml_path parameter is required"}, indent=2)
            )]
        
        try:
            invoice = parse_invoice(xml_path)
            return [TextContent(
                type="text",
                text=json.dumps(invoice.to_dict(), indent=2, default=str)
            )]
        except SUNATParserError as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Parser error: {str(e)}"}, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Unexpected error: {str(e)}"}, indent=2)
            )]
    
    elif name == "propose_journal_entry":
        invoice_data = arguments.get("invoice_data")
        if not invoice_data:
            return [TextContent(
                type="text",
                text=json.dumps({"error": "invoice_data parameter is required"}, indent=2)
            )]
        
        try:
            # Reconstruct Invoice object from dict
            # This is a simplified reconstruction - in production you'd want a proper deserializer
            from datetime import datetime
            invoice = Invoice(
                document_type=invoice_data.get("document_type", "01"),
                series_number=invoice_data.get("series_number", ""),
                issue_date=datetime.fromisoformat(invoice_data.get("issue_date")).date(),
                currency=invoice_data.get("currency", "PEN"),
                supplier=type('obj', (object,), {
                    'ruc': invoice_data.get("supplier", {}).get("ruc", ""),
                    'name': invoice_data.get("supplier", {}).get("name", ""),
                })(),
                customer=type('obj', (object,), {
                    'ruc': invoice_data.get("customer", {}).get("ruc"),
                    'name': invoice_data.get("customer", {}).get("name"),
                })(),
                subtotal=Decimal(str(invoice_data.get("subtotal", 0))),
                tax_total=type('obj', (object,), {
                    'tax_amount': Decimal(str(invoice_data.get("tax_total", {}).get("tax_amount", 0))),
                })(),
                total=Decimal(str(invoice_data.get("total", 0))),
            )
            
            journal_entry = propose_journal_entry_from_invoice(invoice)
            return [TextContent(
                type="text",
                text=json.dumps(journal_entry.to_dict(), indent=2, default=str)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Error generating journal entry: {str(e)}"}, indent=2)
            )]
    
    elif name == "export_ledger":
        journal_entries_data = arguments.get("journal_entries", [])
        output_path = arguments.get("output_path", "")
        format_type = arguments.get("format", "csv")
        table_name = arguments.get("table_name", "journal_entries")
        
        if not journal_entries_data:
            return [TextContent(
                type="text",
                text=json.dumps({"error": "journal_entries parameter is required"}, indent=2)
            )]
        
        if not output_path:
            return [TextContent(
                type="text",
                text=json.dumps({"error": "output_path parameter is required"}, indent=2)
            )]
        
        try:
            # Reconstruct JournalEntry objects from dicts
            from datetime import datetime
            journal_entries = []
            for entry_data in journal_entries_data:
                journal_entry = JournalEntry(
                    date=datetime.fromisoformat(entry_data.get("date")).date(),
                    document_type=entry_data.get("document_type", "01"),
                    series_number=entry_data.get("series_number", ""),
                    supplier_ruc=entry_data.get("supplier_ruc", ""),
                    supplier_name=entry_data.get("supplier_name", ""),
                    description=entry_data.get("description", ""),
                    debit_account=entry_data.get("debit_account"),
                    credit_account=entry_data.get("credit_account"),
                    amount=Decimal(str(entry_data.get("amount", 0))),
                    tax_amount=Decimal(str(entry_data.get("tax_amount", 0))),
                    total_amount=Decimal(str(entry_data.get("total_amount", 0))),
                    currency=entry_data.get("currency", "PEN"),
                )
                journal_entries.append(journal_entry)
            
            if format_type == "csv":
                result_path = export_to_csv(journal_entries, output_path)
            elif format_type == "sqlite":
                result_path = export_to_sqlite(journal_entries, output_path, table_name)
            else:
                return [TextContent(
                    type="text",
                    text=json.dumps({"error": f"Unsupported format: {format_type}"}, indent=2)
                )]
            
            return [TextContent(
                type="text",
                text=json.dumps({
                    "success": True,
                    "format": format_type,
                    "output_path": result_path,
                    "entries_exported": len(journal_entries)
                }, indent=2)
            )]
        except Exception as e:
            return [TextContent(
                type="text",
                text=json.dumps({"error": f"Export error: {str(e)}"}, indent=2)
            )]
    
    else:
        return [TextContent(
            type="text",
            text=json.dumps({"error": f"Unknown tool: {name}"}, indent=2)
        )]


async def main():
    """Run the MCP server."""
    async with stdio_server() as (read_stream, write_stream):
        await app.run(read_stream, write_stream, app.create_initialization_options())


def run_server():
    """Synchronous entry point for the MCP server."""
    asyncio.run(main())


if __name__ == "__main__":
    asyncio.run(main())

