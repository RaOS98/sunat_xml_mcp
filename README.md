# SUNAT XML MCP Server and Agent

A Model Context Protocol (MCP) server and Ollama-based agent for extracting structured accounting data from SUNAT-compliant XML invoices (UBL 2.1 format).

## Overview

This project provides:
- **MCP Server**: Exposes deterministic tools for parsing SUNAT XML invoices and generating accounting entries
- **Ollama Agent**: Natural language interface to interact with the MCP server using local LLM models

## Features

- Parse SUNAT UBL 2.1 XML invoices (Facturas, Boletas, Notas de Crédito/Débito)
- Extract structured data including supplier, customer, amounts, taxes, and line items
- Generate accounting journal entry proposals
- Export ledger data to CSV or SQLite
- Natural language interaction via Ollama

## Prerequisites

- Python 3.11 or higher
- [Ollama](https://ollama.ai) installed and running locally
- A local LLM model (e.g., `llama3`) pulled via Ollama

## Installation

1. **Clone the repository** (if applicable):
   ```bash
   cd sunat_mcp
   ```

2. **Create and activate a virtual environment**:
   ```bash
   python -m venv venv
   source venv/bin/activate  # On Windows: venv\Scripts\activate
   ```

3. **Install dependencies**:
   ```bash
   pip install -r requirements.txt
   ```

   Or install as a package:
   ```bash
   pip install -e .
   ```

4. **Install Ollama** (if not already installed):
   - Follow instructions at [https://ollama.ai](https://ollama.ai)
   - Pull a model: `ollama pull llama3`

## Project Structure

```
sunat_mcp/
├── src/
│   ├── sunat_mcp/
│   │   ├── __init__.py
│   │   ├── server.py          # MCP server implementation
│   │   ├── parser.py           # SUNAT UBL 2.1 XML parser
│   │   ├── models.py            # Data models
│   │   └── storage.py           # CSV/SQLite export
│   └── agent/
│       ├── __init__.py
│       └── ollama_agent.py     # Ollama-based agent
├── tests/
│   ├── test_parser.py
│   └── fixtures/
│       └── sample_invoice.xml
├── requirements.txt
├── pyproject.toml
└── README.md
```

## Usage

### Running the MCP Server

The MCP server can be run standalone via stdio transport:

```bash
python src/sunat_mcp/server.py
```

Or use it with an MCP client (like Claude Desktop, Cursor, etc.) by configuring it in your MCP settings.

### Using the Agent

Run the interactive agent:

```bash
python src/agent/ollama_agent.py
```

Example interactions:
```
You: List all XML files in ./invoices
Agent: [Lists XML files]

You: Parse invoice F001-000123.xml
Agent: [Parses and displays invoice data]

You: Process all invoices from November and calculate total IGV
Agent: [Processes invoices and calculates totals]
```

### MCP Tools

The server exposes the following tools:

1. **list_documents(directory)**
   - Lists all XML files in a directory
   - Returns file metadata (name, path, size, modified date)

2. **parse_invoice(xml_path)**
   - Parses a SUNAT UBL 2.1 XML invoice
   - Returns structured JSON with all invoice fields

3. **propose_journal_entry(invoice_data)**
   - Generates an accounting journal entry proposal
   - Returns debit/credit account suggestions based on document type

4. **export_ledger(journal_entries, output_path, format)**
   - Exports journal entries to CSV or SQLite
   - Format: "csv" or "sqlite"

## Example: Python API Usage

```python
from sunat_mcp.parser import parse_invoice, list_xml_files
from sunat_mcp.models import Invoice
from sunat_mcp.storage import export_to_csv, export_to_sqlite

# List XML files
xml_files = list_xml_files("./invoices")
print(f"Found {len(xml_files)} XML files")

# Parse an invoice
invoice = parse_invoice("./invoices/F001-000123.xml")
print(f"Invoice: {invoice.series_number}")
print(f"Total: {invoice.total} {invoice.currency}")

# Generate journal entry
from sunat_mcp.server import propose_journal_entry_from_invoice
journal_entry = propose_journal_entry_from_invoice(invoice)

# Export to CSV
export_to_csv([journal_entry], "./ledger.csv")
```

## Supported Document Types

- **01**: Factura (Invoice)
- **03**: Boleta (Receipt)
- **07**: Nota de Crédito (Credit Note)
- **08**: Nota de Débito (Debit Note)

## Extracted Fields

- Document type and series/number
- Issue date
- Currency
- Supplier information (RUC, name)
- Customer information (RUC, name)
- Amounts (subtotal, IGV/tax, total)
- Detraction information (if present)
- Line items with quantities and prices

## Development

### Running Tests

The project includes comprehensive tests using your real invoice data files.

#### Quick Test with Real Data

Use the test runner script to test all files in your `data` directory:

```bash
python test_runner.py
```

This will:
- Parse all XML files in the `data` directory
- Display detailed information for each file
- Show a summary with success/failure rates
- Test journal entry generation

#### Running Pytest Tests

Run all unit tests:

```bash
pytest tests/
```

Run specific test files:

```bash
# Test parser with real data files
pytest tests/test_data_files.py -v

# Test MCP tools
pytest tests/test_mcp_tools.py -v

# Test basic parser functionality
pytest tests/test_parser.py -v
```

Run with detailed output:

```bash
pytest tests/ -v -s  # -s shows print statements
```

#### Test Structure

- `tests/test_parser.py` - Basic parser unit tests with fixtures
- `tests/test_data_files.py` - Tests using real invoice files from `data/` directory
- `tests/test_mcp_tools.py` - Integration tests for MCP server tools

The test suite automatically detects and tests:
- **Facturas** (type 01) - `factura_1.xml`, `factura_2.xml`
- **Boletas** (type 03) - `boleta_1.xml`, `boleta_2.xml`
- **Notas de Crédito** (type 07) - `nc_1.xml`, `nc_2.xml`
- **Notas de Débito** (type 08) - `nd_1.xml`, `nd_2.xml`
- Files in subdirectories like `Factesol_2024-01-01_2024-11-20/`

### Code Formatting

```bash
black src/
ruff check src/
```

## Configuration

The agent supports configuration via `.env` files or YAML configuration files, making it easy to customize the model and Ollama URL without modifying code.

### Using .env File (Recommended)

Create a `.env` file in the project root:

```bash
cp .env.example .env
```

Then edit `.env` with your settings:

```env
# Ollama Configuration
OLLAMA_MODEL=llama3
OLLAMA_BASE_URL=http://localhost:11434

# MCP Server Configuration
MCP_SERVER_PATH=src/sunat_mcp/server.py

# Default Directories
DEFAULT_INVOICE_DIR=./invoices
DEFAULT_OUTPUT_DIR=./output
```

### Using YAML Configuration

Alternatively, create a `config.yaml` file in the project root:

```bash
cp config.yaml.example config.yaml
```

Then edit `config.yaml`:

```yaml
# Ollama Configuration
ollama:
  model: llama3
  base_url: http://localhost:11434

# MCP Server Configuration
mcp:
  server_path: src/sunat_mcp/server.py

# Default Directories
default:
  invoice_dir: ./invoices
  output_dir: ./output
```

### Configuration Priority

Configuration values are loaded in this order (highest priority first):
1. Environment variables (from `.env` file)
2. YAML configuration file (`config.yaml`)
3. Default values

### Programmatic Configuration

You can also override configuration programmatically:

```python
from agent.ollama_agent import SUNATAgent

# Override specific settings
agent = SUNATAgent(
    model="llama3.2",
    ollama_base_url="http://localhost:11434",
    config_file="custom_config.yaml"  # Optional custom config file
)
```

## References

- [SUNAT: Guía de Elaboración de Documentos XML UBL 2.1](https://www.sunat.gob.pe/)
- [OASIS: Universal Business Language (UBL) 2.1 Standard](https://www.oasis-open.org/committees/ubl/)
- [Model Context Protocol (MCP) Documentation](https://modelcontextprotocol.io/)

## License

MIT

## Contributing

Contributions are welcome! Please feel free to submit a Pull Request.
