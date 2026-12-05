"""Tests for MQTT publisher."""
import json
from unittest.mock import Mock, patch

import pytest

from mqtt_publisher import (
    _get_config,
    _sanitize_topic,
    publish_location,
)


@pytest.fixture
def mqtt_env(monkeypatch):
    """Set up MQTT environment variables."""
    monkeypatch.setenv("MQTT_HOST", "localhost")
    monkeypatch.setenv("MQTT_PORT", "1883")
    monkeypatch.setenv("MQTT_USERNAME", "testuser")
    monkeypatch.setenv("MQTT_PASSWORD", "testpass")
    monkeypatch.setenv("MQTT_TOPIC_PREFIX", "googlefindmy")


def test_get_config_with_env(mqtt_env):
    """Test reading config from environment variables."""
    config = _get_config()
    assert config is not None
    assert config["host"] == "localhost"
    assert config["port"] == 1883
    assert config["username"] == "testuser"
    assert config["password"] == "testpass"
    assert config["topic_prefix"] == "googlefindmy"


def test_get_config_disabled(monkeypatch):
    """Test that MQTT is disabled when MQTT_HOST is not set."""
    monkeypatch.delenv("MQTT_HOST", raising=False)
    config = _get_config()
    assert config is None


def test_sanitize_topic():
    """Test topic sanitization."""
    assert _sanitize_topic("Michael's Wallet") == "Michael_s_Wallet"
    assert _sanitize_topic("My Phone (Work)") == "My_Phone__Work_"
    assert _sanitize_topic("test-device") == "test_device"
    assert _sanitize_topic("simple") == "simple"


@patch("mqtt_publisher.mqtt.Client")
def test_publish_location(mock_client_class, mqtt_env):
    """Test publishing a location to MQTT."""
    mock_client = Mock()
    mock_client_class.return_value = mock_client
    mock_result = Mock()
    mock_result.rc = 0  # MQTT_ERR_SUCCESS
    mock_client.publish.return_value = mock_result

    # Reset the module-level state
    import mqtt_publisher
    mqtt_publisher._mqtt_client = None
    mqtt_publisher._configured = False
    mqtt_publisher._discovered_devices.clear()

    success = publish_location(
        device_id="test-uuid",
        device_name="Test Device",
        latitude=37.7749,
        longitude=-122.4194,
        accuracy=10.0,
        battery_level=85,
        source="poll",
    )

    assert success is True
    mock_client.connect.assert_called_once()
    mock_client.loop_start.assert_called_once()

    # Verify publish was called multiple times:
    # 1x WebUI discovery + 5x device discovery + 1x location = 7 total
    assert mock_client.publish.call_count == 7

    # Verify the last call is the location message
    calls = mock_client.publish.call_args_list
    location_call = calls[-1]
    topic = location_call[0][0]
    payload = json.loads(location_call[0][1])

    assert topic == "googlefindmy/Test_Device/location"
    assert payload["device_id"] == "test-uuid"
    assert payload["device_name"] == "Test Device"
    assert payload["latitude"] == 37.7749
    assert payload["longitude"] == -122.4194
    assert payload["accuracy"] == 10.0
    assert payload["battery_level"] == 85
    assert payload["source"] == "poll"
    assert "last_seen" in payload

    # Verify discovery config was published
    discovery_topics = [c[0][0] for c in calls[:-1]]
    assert "homeassistant/device/googlefindmy_webui/config" in discovery_topics
    assert "homeassistant/device_tracker/googlefindmy_Test_Device_tracker/config" in discovery_topics
    assert "homeassistant/sensor/googlefindmy_Test_Device_accuracy/config" in discovery_topics
    assert "homeassistant/sensor/googlefindmy_Test_Device_last_seen/config" in discovery_topics
    assert "homeassistant/sensor/googlefindmy_Test_Device_battery/config" in discovery_topics
    assert "homeassistant/sensor/googlefindmy_Test_Device_source/config" in discovery_topics

    mqtt_publisher.disconnect()


@patch("mqtt_publisher.mqtt.Client")
def test_discovery_only_happens_once(mock_client_class, mqtt_env):
    """Test that discovery is only published once per device."""
    mock_client = Mock()
    mock_client_class.return_value = mock_client
    mock_result = Mock()
    mock_result.rc = 0
    mock_client.publish.return_value = mock_result

    import mqtt_publisher
    mqtt_publisher._mqtt_client = None
    mqtt_publisher._configured = False
    mqtt_publisher._discovered_devices.clear()

    # First publish - should include discovery
    publish_location(
        device_id="test-uuid",
        device_name="Test Device",
        latitude=37.7749,
        longitude=-122.4194,
    )
    first_call_count = mock_client.publish.call_count

    # Second publish - should NOT include discovery again
    publish_location(
        device_id="test-uuid",
        device_name="Test Device",
        latitude=37.7749,
        longitude=-122.4194,
    )
    second_call_count = mock_client.publish.call_count

    # First publish: 1 WebUI + 5 device discovery + 1 location = 7
    # Second publish: 1 location only (discovery already done)
    assert first_call_count == 7
    assert second_call_count == 8  # 7 + 1 location

    mqtt_publisher.disconnect()
