#!/usr/bin/env python3
"""Test script for MQTT polling functionality."""

import asyncio
import sys
import os

# Add the project root to the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Mock the device_location_store to avoid import errors
sys.modules['webui.device_location_store'] = type(sys)('webui.device_location_store')

# Now we can import mqtt_poller
from webui import mqtt_poller
from webui.forwarders import config_store

def test_mqtt_poller_config():
    """Test MQTT poller configuration functions."""
    print("Testing MQTT poller configuration...")
    
    # Test getting config for non-existent device
    config = mqtt_poller.get_mqtt_poll_config("non-existent-device")
    assert config == {"enabled": False, "interval": 300}, f"Expected default config, got {config}"
    print("✓ Default config for non-existent device: OK")
    
    # Test setting config
    mqtt_poller.set_mqtt_poll_config("test-device", True, 120)
    config = mqtt_poller.get_mqtt_poll_config("test-device")
    assert config == {"enabled": True, "interval": 120}, f"Expected custom config, got {config}"
    print("✓ Set custom config: OK")
    
    # Test minimum interval enforcement
    mqtt_poller.set_mqtt_poll_config("test-device", True, 30)
    config = mqtt_poller.get_mqtt_poll_config("test-device")
    assert config["interval"] == 60, f"Expected minimum interval 60, got {config['interval']}"
    print("✓ Minimum interval enforcement: OK")
    
    print("\nAll tests passed! ✓")

if __name__ == "__main__":
    test_mqtt_poller_config()
