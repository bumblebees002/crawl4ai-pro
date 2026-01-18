"""
Basic tests for configuration
"""
import pytest
from crawl4ai_pro import ProConfig


def test_config_creation():
    """Test that we can create a config object"""
    config = ProConfig()
    assert config is not None


def test_config_defaults():
    """Test default values are set"""
    config = ProConfig()
    assert config.crawl4ai_url == "http://localhost:11235"


def test_config_captcha_settings():
    """Test CAPTCHA config"""
    config = ProConfig()
    config.captcha.capsolver_api_key = "test-key"
    assert config.captcha.capsolver_api_key == "test-key"


def test_config_proxy_settings():
    """Test proxy config"""
    config = ProConfig()
    config.proxy.rotation_strategy = "random"
    assert config.proxy.rotation_strategy == "random"


def test_config_llm_settings():
    """Test LLM config"""
    config = ProConfig()
    config.llm.model = "gpt-4"
    assert config.llm.model == "gpt-4"
