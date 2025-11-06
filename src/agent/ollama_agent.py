"""Ollama-based agent that interacts with SUNAT XML MCP server."""

import asyncio
import json
import logging
import subprocess
import re
from pathlib import Path
from typing import Optional, Dict, Any, List

import ollama
from sunat_mcp.config import get_config

# Set up logging (only warnings and errors)
logger = logging.getLogger(__name__)


class SUNATAgent:
    """Agent that uses Ollama to interact with SUNAT XML MCP server."""
    
    def __init__(self, model: Optional[str] = None, 
                 ollama_base_url: Optional[str] = None,
                 mcp_server_path: Optional[str] = None,
                 config_file: Optional[str] = None):
        """
        Initialize the agent.
        
        Args:
            model: Ollama model name to use (overrides config)
            ollama_base_url: Ollama base URL (overrides config)
            mcp_server_path: Path to MCP server script (overrides config)
            config_file: Optional path to YAML config file
        """
        self.config = get_config(config_file)
        
        # Use provided values or fall back to config
        self.model = model or self.config.ollama_model
        self.ollama_base_url = ollama_base_url or self.config.ollama_base_url
        self.mcp_server_path = mcp_server_path or self.config.mcp_server_path or self._get_default_server_path()
        self.mcp_process: Optional[subprocess.Popen] = None
        
        # Configure Ollama client with base URL
        try:
            if hasattr(ollama, 'Client'):
                self.ollama_client = ollama.Client(host=self.ollama_base_url)
            else:
                import os
                os.environ['OLLAMA_HOST'] = self.ollama_base_url
                self.ollama_client = None
        except Exception:
            import os
            os.environ['OLLAMA_HOST'] = self.ollama_base_url
            self.ollama_client = None
        
        # Define available tools for Ollama function calling
        self.tools = self._define_tools()
        
    def _get_default_server_path(self) -> str:
        """Get default path to MCP server."""
        current_dir = Path(__file__).parent.parent.parent
        return str(current_dir / "src" / "sunat_mcp" / "server.py")
    
    def _define_tools(self) -> List[Dict[str, Any]]:
        """Define tools in JSON schema format for Ollama function calling."""
        return [
            {
                "type": "function",
                "function": {
                    "name": "list_documents",
                    "description": "List all XML invoice files in a directory",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "directory": {
                                "type": "string",
                                "description": "Directory path to scan for XML files"
                            }
                        },
                        "required": ["directory"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "parse_invoice",
                    "description": "Parse a SUNAT UBL 2.1 XML invoice file and extract structured data",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "xml_path": {
                                "type": "string",
                                "description": "Path to the XML invoice file to parse"
                            }
                        },
                        "required": ["xml_path"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "propose_journal_entry",
                    "description": "Generate an accounting journal entry proposal from a parsed invoice",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "invoice_data": {
                                "type": "object",
                                "description": "Parsed invoice data (from parse_invoice tool)"
                            }
                        },
                        "required": ["invoice_data"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "export_ledger",
                    "description": "Export journal entries to CSV or SQLite database",
                    "parameters": {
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
                }
            }
        ]
    
    async def start_mcp_server(self):
        """Start the MCP server as a subprocess."""
        if self.mcp_process is not None:
            return
        
        server_path = Path(self.mcp_server_path)
        if not server_path.exists():
            raise FileNotFoundError(f"MCP server not found at: {self.mcp_server_path}")
        
        self.mcp_process = subprocess.Popen(
            ["python", str(server_path)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
    
    async def stop_mcp_server(self):
        """Stop the MCP server subprocess."""
        if self.mcp_process:
            self.mcp_process.terminate()
            self.mcp_process.wait()
            self.mcp_process = None
    
    async def call_mcp_tool(self, tool_name: str, arguments: Dict[str, Any]) -> Dict[str, Any]:
        """
        Call an MCP tool directly.
        
        Args:
            tool_name: Name of the tool to call
            arguments: Arguments for the tool
            
        Returns:
            Tool execution result
        """
        import sys
        from datetime import datetime
        from decimal import Decimal
        
        # Add parent directory to path for imports
        parent_dir = Path(__file__).parent.parent.parent
        if str(parent_dir) not in sys.path:
            sys.path.insert(0, str(parent_dir))
        
        from sunat_mcp.parser import parse_invoice, list_xml_files
        from sunat_mcp.models import Invoice, JournalEntry
        from sunat_mcp.server import propose_journal_entry_from_invoice
        from sunat_mcp.storage import export_to_csv, export_to_sqlite
        
        try:
            if tool_name == "list_documents":
                directory = arguments.get("directory", "")
                files = list_xml_files(directory)
                return {
                    "success": True,
                    "directory": directory,
                    "count": len(files),
                    "files": files
                }
            
            elif tool_name == "parse_invoice":
                xml_path = arguments.get("xml_path", "")
                invoice = parse_invoice(xml_path)
                return {
                    "success": True,
                    "invoice": invoice.to_dict()
                }
            
            elif tool_name == "propose_journal_entry":
                invoice_data = arguments.get("invoice_data", {})
                # Reconstruct Invoice object from dict
                supplier_data = invoice_data.get("supplier", {})
                customer_data = invoice_data.get("customer", {})
                tax_total_data = invoice_data.get("tax_total", {})
                
                invoice = Invoice(
                    document_type=invoice_data.get("document_type", "01"),
                    series_number=invoice_data.get("series_number", ""),
                    issue_date=datetime.fromisoformat(invoice_data.get("issue_date")).date(),
                    currency=invoice_data.get("currency", "PEN"),
                    supplier=type('obj', (object,), {
                        'ruc': supplier_data.get("ruc", ""),
                        'name': supplier_data.get("name", ""),
                    })(),
                    customer=type('obj', (object,), {
                        'ruc': customer_data.get("ruc"),
                        'name': customer_data.get("name"),
                    })(),
                    subtotal=Decimal(str(invoice_data.get("subtotal", 0))),
                    tax_total=type('obj', (object,), {
                        'tax_amount': Decimal(str(tax_total_data.get("tax_amount", 0))),
                    })(),
                    total=Decimal(str(invoice_data.get("total", 0))),
                )
                
                journal_entry = propose_journal_entry_from_invoice(invoice)
                return {
                    "success": True,
                    "journal_entry": journal_entry.to_dict()
                }
            
            elif tool_name == "export_ledger":
                journal_entries_data = arguments.get("journal_entries", [])
                output_path = arguments.get("output_path", "")
                format_type = arguments.get("format", "csv")
                table_name = arguments.get("table_name", "journal_entries")
                
                # Reconstruct JournalEntry objects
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
                    return {"success": False, "error": f"Unsupported format: {format_type}"}
                
                return {
                    "success": True,
                    "format": format_type,
                    "output_path": result_path,
                    "entries_exported": len(journal_entries)
                }
            
            else:
                return {"success": False, "error": f"Unknown tool: {tool_name}"}
        
        except Exception as e:
            return {"success": False, "error": str(e)}
    
    def _extract_function_calls(self, response: Any) -> List[Dict[str, Any]]:
        """
        Extract function calls from Ollama response.
        
        Ollama may return function calls in different formats depending on the model.
        This method tries to extract them from various possible response formats.
        Handles both dict and Pydantic ChatResponse objects.
        """
        function_calls = []
        
        # Handle Pydantic ChatResponse object
        if hasattr(response, 'message'):
            # It's a Pydantic object, access attributes directly
            message_obj = response.message
            
            # Check for tool_calls in Pydantic message
            if hasattr(message_obj, 'tool_calls') and message_obj.tool_calls:
                tool_calls = message_obj.tool_calls
                # Convert to dict format if needed
                if tool_calls:
                    result = []
                    for tc in tool_calls:
                        if hasattr(tc, 'model_dump'):
                            result.append(tc.model_dump())
                        elif hasattr(tc, 'dict'):
                            result.append(tc.dict())
                        else:
                            result.append(tc)
                    return result
            
            # Convert Pydantic message to dict for further processing
            if hasattr(message_obj, 'model_dump'):
                message = message_obj.model_dump()
            elif hasattr(message_obj, 'dict'):
                message = message_obj.dict()
            else:
                # Fallback: build dict manually
                message = {
                    'content': getattr(message_obj, 'content', ''),
                    'tool_calls': getattr(message_obj, 'tool_calls', None),
                }
        else:
            # It's a dict
            message = response.get("message", {}) if isinstance(response, dict) else {}
        
        # Check if message has tool_calls (Ollama function calling format)
        if isinstance(message, dict) and "tool_calls" in message:
            tool_calls = message["tool_calls"]
            if tool_calls:
                return tool_calls
        
        # Check if message has function_call field
        if isinstance(message, dict):
            if "function" in message or "function_call" in message:
                func_call = message.get("function_call") or message.get("function")
                if func_call:
                    function_calls.append(func_call)
        
        # Try to parse from content if it's JSON
        if isinstance(message, dict):
            content = message.get("content", "")
        elif hasattr(response, 'message'):
            message_obj = response.message
            content = getattr(message_obj, 'content', '')
        else:
            content = ""
        
        if content:
            # Try to extract JSON function calls from markdown code blocks
            json_match = re.search(r'```json\s*(\{.*?\})\s*```', content, re.DOTALL)
            if json_match:
                try:
                    parsed = json.loads(json_match.group(1))
                    if "function" in parsed or "function_call" in parsed:
                        func_call = parsed.get("function_call") or parsed.get("function")
                        function_calls.append(func_call)
                except json.JSONDecodeError:
                    pass
            
            # Try to parse direct JSON
            try:
                parsed = json.loads(content)
                if isinstance(parsed, dict) and ("function" in parsed or "function_call" in parsed):
                    func_call = parsed.get("function_call") or parsed.get("function")
                    function_calls.append(func_call)
            except (json.JSONDecodeError, ValueError):
                pass
        
        return function_calls
    
    async def process_query(self, user_query: str, conversation_history: Optional[List[Dict[str, Any]]] = None) -> str:
        """
        Process a natural language query using Ollama with function calling.
        
        Args:
            user_query: Natural language query from user
            conversation_history: Optional conversation history
            
        Returns:
            Natural language response
        """
        system_prompt = """You are an AI assistant that helps process SUNAT XML invoices.
You have access to tools that can parse invoices, list files, generate journal entries, and export data.
Always use the tools when the user asks to parse, list, or process invoices. Don't make up data - use the actual tools."""
        
        messages = []
        if conversation_history:
            messages.extend(conversation_history)
        else:
            messages.append({"role": "system", "content": system_prompt})
        
        messages.append({"role": "user", "content": user_query})
        
        max_iterations = 5  # Prevent infinite loops
        iteration = 0
        
        while iteration < max_iterations:
            iteration += 1
            
            try:
                # Call Ollama with tools
                if self.ollama_client:
                    try:
                        response = self.ollama_client.chat(
                            model=self.model,
                            messages=messages,
                            tools=self.tools
                        )
                    except Exception:
                        # Fallback if function calling not supported
                        response = self.ollama_client.chat(
                            model=self.model,
                            messages=messages
                        )
                else:
                    # For older Ollama versions, try with tools first
                    try:
                        response = ollama.chat(
                            model=self.model,
                            messages=messages,
                            tools=self.tools
                        )
                    except Exception:
                        # Fallback: try without tools
                        response = ollama.chat(
                            model=self.model,
                            messages=messages
                        )
                
                # Handle Pydantic ChatResponse object
                if hasattr(response, 'message'):
                    # It's a Pydantic object, access attributes directly
                    message = response.message
                    if hasattr(message, 'content'):
                        content = message.content
                    else:
                        content = getattr(message, 'content', None)
                else:
                    # Fallback to dict access
                    message = response.get("message") if isinstance(response, dict) else None
                    content = message.get("content") if message and isinstance(message, dict) else None
                
                # Check if model wants to call a function
                function_calls = self._extract_function_calls(response)
                
                if not function_calls:
                    # No function calls, return the response
                    if not content:
                        content = ""
                    return content
                
                # Process function calls
                for idx, func_call in enumerate(function_calls):
                    # Handle Pydantic ToolCall object or dict
                    if isinstance(func_call, dict):
                        # Check if it's in the format {'function': {'name': ..., 'arguments': ...}}
                        if "function" in func_call:
                            func_dict = func_call["function"]
                            func_name = func_dict.get("name", "")
                            func_args = func_dict.get("arguments", {})
                        else:
                            # Direct format: {'name': ..., 'arguments': ...}
                            func_name = func_call.get("name") or func_call.get("function", "")
                            func_args = func_call.get("arguments") or func_call.get("parameters", {})
                    else:
                        # Handle Pydantic ToolCall object directly
                        if hasattr(func_call, 'function'):
                            func_obj = func_call.function
                            func_name = getattr(func_obj, 'name', '')
                            func_args_raw = getattr(func_obj, 'arguments', {})
                            # arguments might be a dict or a JSON string
                            if isinstance(func_args_raw, str):
                                try:
                                    func_args = json.loads(func_args_raw)
                                except json.JSONDecodeError:
                                    func_args = {}
                            else:
                                func_args = func_args_raw
                        else:
                            logger.warning(f"Unknown function call format: {func_call}")
                            continue
                    
                    # Parse arguments if they're a string
                    if isinstance(func_args, str):
                        try:
                            func_args = json.loads(func_args)
                        except json.JSONDecodeError:
                            func_args = {}
                    
                    if not func_name:
                        logger.warning(f"Could not extract function name from: {func_call}")
                        continue
                    
                    # Execute the tool
                    tool_result = await self.call_mcp_tool(func_name, func_args)
                    
                    # Add function result to conversation
                    # Ollama expects arguments as a dict, not a JSON string
                    tool_call_msg = {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [{
                            "id": f"call_{iteration}_{idx}",
                            "type": "function",
                            "function": {
                                "name": func_name,
                                "arguments": func_args  # Keep as dict, not JSON string
                            }
                        }]
                    }
                    messages.append(tool_call_msg)
                    
                    tool_result_msg = {
                        "role": "tool",
                        "content": json.dumps(tool_result),
                        "name": func_name
                    }
                    messages.append(tool_result_msg)
                
                # Continue the conversation loop to get final response
                # The model should now respond with the tool results
                
            except Exception as e:
                # If function calling fails, try fallback approach
                logger.error(f"Exception in process_query: {e}", exc_info=True)
                return await self._fallback_process_query(user_query)
        
        # If we've done too many iterations, return a message
        logger.warning(f"Reached max_iterations ({max_iterations}). Loop exited without getting final response.")
        return "I've processed multiple tool calls. Here's what I found (check the conversation above)."
    
    async def _fallback_process_query(self, user_query: str) -> str:
        """
        Fallback method that uses simple pattern matching to call tools.
        Used when Ollama function calling isn't available.
        """
        # Try to detect parse intent - more flexible pattern
        # Matches "parse ... invoice ... file.xml" or "parse ... file.xml"
        parse_match = re.search(r'parse\s+.*?([^\s]+\.xml)', user_query, re.IGNORECASE)
        if parse_match:
            xml_path = parse_match.group(1)
            result = await self.call_mcp_tool("parse_invoice", {"xml_path": xml_path})
            if result.get("success"):
                invoice = result.get("invoice", {})
                return f"""I've parsed the invoice:

**Invoice Details:**
- Document Type: {invoice.get('document_type')} {invoice.get('series_number')}
- Issue Date: {invoice.get('issue_date')}
- Supplier: {invoice.get('supplier', {}).get('name')} (RUC: {invoice.get('supplier', {}).get('ruc')})
- Customer: {invoice.get('customer', {}).get('name')} (RUC: {invoice.get('customer', {}).get('ruc')})
- Currency: {invoice.get('currency')}
- Subtotal: {invoice.get('subtotal')}
- Tax (IGV): {invoice.get('tax_total', {}).get('tax_amount')}
- Total: {invoice.get('total')}

Would you like me to generate a journal entry for this invoice?"""
            else:
                return f"Error parsing invoice: {result.get('error', 'Unknown error')}"
        
        # Try to detect list intent
        list_match = re.search(r'list\s+(?:files\s+)?(?:in\s+)?([^\s]+)', user_query, re.IGNORECASE)
        if list_match:
            directory = list_match.group(1)
            result = await self.call_mcp_tool("list_documents", {"directory": directory})
            if result.get("success"):
                files = result.get("files", [])
                file_list = "\n".join([f"- {f.get('name')}" for f in files[:10]])
                more = f"\n... and {len(files) - 10} more files" if len(files) > 10 else ""
                return f"Found {result.get('count')} XML files in {directory}:\n{file_list}{more}"
            else:
                return f"Error listing files: {result.get('error', 'Unknown error')}"
        
        # Default response
        return "I can help you parse invoices, list files, or generate journal entries. Please try: 'Parse the file data/factura_1.xml' or 'List files in data/'"
    
    async def process_invoices_interactive(self):
        """Run an interactive session to process invoices."""
        print("SUNAT XML Invoice Processing Agent")
        print("Type 'quit' to exit\n")
        
        conversation_history = []
        
        try:
            while True:
                user_input = input("You: ").strip()
                if user_input.lower() in ['quit', 'exit', 'q']:
                    break
                
                if not user_input:
                    continue
                
                # Process query
                response = await self.process_query(user_input, conversation_history)
                print(f"Agent: {response}\n")
                
                # Update conversation history
                conversation_history.append({"role": "user", "content": user_input})
                conversation_history.append({"role": "assistant", "content": response})
        
        finally:
            await self.stop_mcp_server()


async def main():
    """Main entry point for the agent."""
    agent = SUNATAgent()
    await agent.process_invoices_interactive()


def run_agent():
    """Synchronous entry point for the agent."""
    asyncio.run(main())


if __name__ == "__main__":
    asyncio.run(main())
