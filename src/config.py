# src/config.py
import json
import os
from pathlib import Path
from typing import Dict, Any
from dotenv import load_dotenv

# Load environment variables
load_dotenv()

# Configuration file path
CONFIG_FILE = Path("config.json")

# Import the correct prompt template
from src.constants import DEFAULT_PROMPT_TEMPLATE, MAX_PROMPT_LENGTH

# Default configuration
DEFAULT_CONFIG = {
    "prompt_template": DEFAULT_PROMPT_TEMPLATE,
    "max_prompt_length": MAX_PROMPT_LENGTH,
    "default_models": ["mistralai/mistral-7b-instruct:free"],
    "window_width": 1200,
    "window_height": 800
}


class Config:
    """Configuration manager for the PDF Tester application."""
    
    def __init__(self):
        self._config = self._load_config()
    
    def _load_config(self) -> Dict[str, Any]:
        """Load configuration from file or create default."""
        if CONFIG_FILE.exists():
            try:
                with open(CONFIG_FILE, 'r', encoding='utf-8') as f:
                    config = json.load(f)
                # Merge with defaults to ensure all keys exist
                merged_config = DEFAULT_CONFIG.copy()
                merged_config.update(config)
                return merged_config
            except (json.JSONDecodeError, IOError) as e:
                print(f"Warning: Failed to load config file: {e}. Using defaults.")
                return DEFAULT_CONFIG.copy()
        else:
            return DEFAULT_CONFIG.copy()
    
    def save_config(self) -> None:
        """Save current configuration to file."""
        try:
            with open(CONFIG_FILE, 'w', encoding='utf-8') as f:
                json.dump(self._config, f, indent=2, ensure_ascii=False)
        except IOError as e:
            print(f"Warning: Failed to save config file: {e}")
    
    def get(self, key: str, default: Any = None) -> Any:
        """Get configuration value."""
        return self._config.get(key, default)
    
    def set(self, key: str, value: Any) -> None:
        """Set configuration value."""
        self._config[key] = value
    
    def get_prompt_template(self) -> str:
        """Get the current prompt template."""
        return self.get("prompt_template", DEFAULT_CONFIG["prompt_template"])
    
    def set_prompt_template(self, template: str) -> None:
        """Set and save the prompt template."""
        self.set("prompt_template", template)
        self.save_config()
    
    def get_max_prompt_length(self) -> int:
        """Get the maximum prompt length."""
        return self.get("max_prompt_length", MAX_PROMPT_LENGTH)
    
    def get_default_models(self) -> list:
        """Get the list of default selected models."""
        return self.get("default_models", DEFAULT_CONFIG["default_models"])
    
    def set_default_models(self, models: list) -> None:
        """Set and save the default selected models."""
        self.set("default_models", models)
        self.save_config()
    
    def get_window_size(self) -> tuple[int, int]:
        """Get window width and height."""
        return (
            self.get("window_width", DEFAULT_CONFIG["window_width"]),
            self.get("window_height", DEFAULT_CONFIG["window_height"])
        )
    
    def set_window_size(self, width: int, height: int) -> None:
        """Set and save window size."""
        self.set("window_width", width)
        self.set("window_height", height)
        self.save_config()


# Global config instance
config = Config()
