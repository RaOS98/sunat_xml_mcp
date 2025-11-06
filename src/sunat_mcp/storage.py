"""Storage module for exporting journal entries to CSV and SQLite."""

import csv
import sqlite3
from pathlib import Path
from typing import List, Optional
from datetime import datetime

from .models import JournalEntry


def export_to_csv(journal_entries: List[JournalEntry], output_path: str) -> str:
    """
    Export journal entries to CSV file.
    
    Args:
        journal_entries: List of JournalEntry objects
        output_path: Path to output CSV file
        
    Returns:
        Path to the created CSV file
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    fieldnames = [
        "date",
        "document_type",
        "series_number",
        "supplier_ruc",
        "supplier_name",
        "description",
        "debit_account",
        "credit_account",
        "amount",
        "tax_amount",
        "total_amount",
        "currency",
    ]
    
    with open(output_path, "w", newline="", encoding="utf-8") as csvfile:
        writer = csv.DictWriter(csvfile, fieldnames=fieldnames)
        writer.writeheader()
        
        for entry in journal_entries:
            writer.writerow({
                "date": entry.date.isoformat(),
                "document_type": entry.document_type,
                "series_number": entry.series_number,
                "supplier_ruc": entry.supplier_ruc,
                "supplier_name": entry.supplier_name,
                "description": entry.description,
                "debit_account": entry.debit_account or "",
                "credit_account": entry.credit_account or "",
                "amount": str(entry.amount),
                "tax_amount": str(entry.tax_amount),
                "total_amount": str(entry.total_amount),
                "currency": entry.currency,
            })
    
    return str(output_path)


def export_to_sqlite(journal_entries: List[JournalEntry], db_path: str, table_name: str = "journal_entries") -> str:
    """
    Export journal entries to SQLite database.
    
    Args:
        journal_entries: List of JournalEntry objects
        db_path: Path to SQLite database file
        table_name: Name of the table to create/use
        
    Returns:
        Path to the created database file
    """
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    conn = sqlite3.connect(str(db_path))
    cursor = conn.cursor()
    
    # Create table if it doesn't exist
    cursor.execute(f"""
        CREATE TABLE IF NOT EXISTS {table_name} (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT NOT NULL,
            document_type TEXT NOT NULL,
            series_number TEXT NOT NULL,
            supplier_ruc TEXT NOT NULL,
            supplier_name TEXT NOT NULL,
            description TEXT,
            debit_account TEXT,
            credit_account TEXT,
            amount REAL NOT NULL,
            tax_amount REAL NOT NULL,
            total_amount REAL NOT NULL,
            currency TEXT NOT NULL DEFAULT 'PEN',
            created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(date, document_type, series_number)
        )
    """)
    
    # Insert entries
    for entry in journal_entries:
        cursor.execute(f"""
            INSERT OR REPLACE INTO {table_name} 
            (date, document_type, series_number, supplier_ruc, supplier_name, 
             description, debit_account, credit_account, amount, tax_amount, 
             total_amount, currency)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            entry.date.isoformat(),
            entry.document_type,
            entry.series_number,
            entry.supplier_ruc,
            entry.supplier_name,
            entry.description,
            entry.debit_account,
            entry.credit_account,
            float(entry.amount),
            float(entry.tax_amount),
            float(entry.total_amount),
            entry.currency,
        ))
    
    conn.commit()
    conn.close()
    
    return str(db_path)


def query_ledger(db_path: str, table_name: str = "journal_entries", 
                 start_date: Optional[str] = None,
                 end_date: Optional[str] = None,
                 supplier_ruc: Optional[str] = None) -> List[dict]:
    """
    Query journal entries from SQLite database.
    
    Args:
        db_path: Path to SQLite database file
        table_name: Name of the table to query
        start_date: Start date filter (ISO format)
        end_date: End date filter (ISO format)
        supplier_ruc: Filter by supplier RUC
        
    Returns:
        List of journal entries as dictionaries
    """
    db_path = Path(db_path)
    if not db_path.exists():
        return []
    
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()
    
    query = f"SELECT * FROM {table_name} WHERE 1=1"
    params = []
    
    if start_date:
        query += " AND date >= ?"
        params.append(start_date)
    
    if end_date:
        query += " AND date <= ?"
        params.append(end_date)
    
    if supplier_ruc:
        query += " AND supplier_ruc = ?"
        params.append(supplier_ruc)
    
    query += " ORDER BY date, series_number"
    
    cursor.execute(query, params)
    rows = cursor.fetchall()
    
    entries = [dict(row) for row in rows]
    
    conn.close()
    
    return entries


