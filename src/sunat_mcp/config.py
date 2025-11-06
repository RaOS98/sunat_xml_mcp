"""Configuration management for SUNAT MCP server and agent."""

import os
from pathlib import Path
from typing import Optional
import yaml


class Config:
    """Configuration manager that loads from .env and YAML files."""
    
    def __init__(self, config_file: Optional[str] = None):
        """
        Initialize configuration.
        
        Args:
            config_file: Optional path to YAML config file (default: config.yaml in project root)
        """
        # Find project root (parent of src directory)
        self.project_root = Path(__file__).parent.parent.parent
        
        # Load .env file if it exists
        self._load_env()
        
        # Load YAML config if it exists
        if config_file:
            config_path = Path(config_file)
        else:
            config_path = self.project_root / "config.yaml"
        
        self._load_yaml(config_path)
    
    def _load_env(self):
        """Load environment variables from .env file."""
        from dotenv import load_dotenv
        
        env_path = self.project_root / ".env"
        if env_path.exists():
            load_dotenv(env_path)
    
    def _load_yaml(self, config_path: Path):
        """Load configuration from YAML file."""
        if config_path.exists():
            try:
                with open(config_path, 'r') as f:
                    self.yaml_config = yaml.safe_load(f) or {}
            except Exception:
                self.yaml_config = {}
        else:
            self.yaml_config = {}
    
    def get(self, key: str, default: Optional[str] = None) -> Optional[str]:
        """
        Get configuration value, checking env vars first, then YAML.
        
        Args:
            key: Configuration key (supports nested keys like "ollama.model")
            default: Default value if not found
            
        Returns:
            Configuration value or default
        """
        # Environment variables take precedence
        env_value = os.getenv(key)
        if env_value is not None:
            return env_value
        
        # Then check YAML config
        if self.yaml_config:
            # Support nested keys like "ollama.model"
            keys = key.split('.')
            value = self.yaml_config
            for k in keys:
                if isinstance(value, dict) and k in value:
                    value = value[k]
                else:
                    # Try uppercase key as fallback (for env var style)
                    if isinstance(value, dict) and k.upper() in value:
                        value = value[k.upper()]
                    else:
                        return default
            return str(value) if value is not None else default
        
        return default
    
    @property
    def ollama_model(self) -> str:
        """Get Ollama model name."""
        return self.get("OLLAMA_MODEL") or self.get("ollama.model") or "llama3"
    
    @property
    def ollama_base_url(self) -> str:
        """Get Ollama base URL."""
        return self.get("OLLAMA_BASE_URL") or self.get("ollama.base_url") or "http://localhost:11434"
    
    @property
    def mcp_server_path(self) -> Optional[str]:
        """Get MCP server path."""
        return self.get("MCP_SERVER_PATH") or self.get("mcp.server_path")
    
    @property
    def default_invoice_dir(self) -> str:
        """Get default invoice directory."""
        return self.get("DEFAULT_INVOICE_DIR") or self.get("default.invoice_dir") or "./invoices"
    
    @property
    def default_output_dir(self) -> str:
        """Get default output directory."""
        return self.get("DEFAULT_OUTPUT_DIR") or self.get("default.output_dir") or "./output"


# Global config instance
_config: Optional[Config] = None


def get_config(config_file: Optional[str] = None) -> Config:
    """
    Get or create global configuration instance.
    
    Args:
        config_file: Optional path to YAML config file
        
    Returns:
        Config instance
    """
    global _config
    if _config is None:
        _config = Config(config_file)
    return _config

