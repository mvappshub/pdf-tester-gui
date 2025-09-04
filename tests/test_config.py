import pytest
import json
import tempfile
import os
from pathlib import Path
from unittest.mock import patch

from src.config import Config, DEFAULT_CONFIG


class TestConfig:
    def setup_method(self):
        # Use temporary config file for testing
        self.temp_dir = tempfile.mkdtemp()
        self.temp_config_file = Path(self.temp_dir) / "test_config.json"
        
    def teardown_method(self):
        # Clean up temporary files
        if self.temp_config_file.exists():
            self.temp_config_file.unlink()
        os.rmdir(self.temp_dir)

    def test_default_config_loading(self):
        """Test that default configuration is loaded when no config file exists"""
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            assert config.get_prompt_template() == DEFAULT_CONFIG["prompt_template"]
            assert config.get_max_prompt_length() == DEFAULT_CONFIG["max_prompt_length"]
            assert config.get_default_models() == DEFAULT_CONFIG["default_models"]

    def test_config_file_loading(self):
        """Test loading configuration from existing file"""
        # Create test config file
        test_config = {
            "prompt_template": "Custom prompt: {pdf_text}",
            "max_prompt_length": 5000,
            "default_models": ["custom/model"]
        }
        
        with open(self.temp_config_file, 'w', encoding='utf-8') as f:
            json.dump(test_config, f)
        
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            assert config.get_prompt_template() == "Custom prompt: {pdf_text}"
            assert config.get_max_prompt_length() == 5000
            assert config.get_default_models() == ["custom/model"]

    def test_config_file_merging_with_defaults(self):
        """Test that partial config file is merged with defaults"""
        # Create partial config file (missing some keys)
        partial_config = {
            "prompt_template": "Partial prompt: {pdf_text}"
        }
        
        with open(self.temp_config_file, 'w', encoding='utf-8') as f:
            json.dump(partial_config, f)
        
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Should have custom prompt
            assert config.get_prompt_template() == "Partial prompt: {pdf_text}"
            # Should have default values for missing keys
            assert config.get_max_prompt_length() == DEFAULT_CONFIG["max_prompt_length"]
            assert config.get_default_models() == DEFAULT_CONFIG["default_models"]

    def test_corrupted_config_file_fallback(self):
        """Test fallback to defaults when config file is corrupted"""
        # Create corrupted JSON file
        with open(self.temp_config_file, 'w') as f:
            f.write("{ invalid json content")
        
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Should fall back to defaults
            assert config.get_prompt_template() == DEFAULT_CONFIG["prompt_template"]
            assert config.get_max_prompt_length() == DEFAULT_CONFIG["max_prompt_length"]

    def test_save_config(self):
        """Test saving configuration to file"""
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Modify configuration
            config.set_prompt_template("New prompt: {pdf_text}")
            
            # Verify file was created and contains correct data
            assert self.temp_config_file.exists()
            
            with open(self.temp_config_file, 'r', encoding='utf-8') as f:
                saved_config = json.load(f)
            
            assert saved_config["prompt_template"] == "New prompt: {pdf_text}"

    def test_set_and_get_methods(self):
        """Test generic set/get methods"""
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Test setting and getting custom values
            config.set("custom_key", "custom_value")
            assert config.get("custom_key") == "custom_value"
            
            # Test default value for non-existent key
            assert config.get("non_existent", "default") == "default"

    def test_window_size_methods(self):
        """Test window size getter and setter"""
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Test default window size
            width, height = config.get_window_size()
            assert width == DEFAULT_CONFIG["window_width"]
            assert height == DEFAULT_CONFIG["window_height"]
            
            # Test setting window size
            config.set_window_size(1400, 900)
            width, height = config.get_window_size()
            assert width == 1400
            assert height == 900

    def test_default_models_methods(self):
        """Test default models getter and setter"""
        with patch('src.config.CONFIG_FILE', self.temp_config_file):
            config = Config()
            
            # Test setting default models
            new_models = ["model1", "model2"]
            config.set_default_models(new_models)
            assert config.get_default_models() == new_models
