"""MQTT publisher for Home Assistant integration.

Publishes tracker locations as JSON to MQTT topics, allowing Home Assistant
to receive updates via its MQTT integration (simpler than the custom
GoogleFindMy integration).

Configuration via environment variables:
    MQTT_HOST: MQTT broker hostname or IP (default: empty = disabled)
    MQTT_PORT: MQTT broker port (default: 1883)
    MQTT_USERNAME: MQTT username (optional)
    MQTT_PASSWORD: MQTT password (optional)
    MQTT_TOPIC_PREFIX: Topic prefix (default: googlefindmy)

Each tracker publishes to: {topic_prefix}/{device_name}/location
Payload format:
    {
        "device_id": "uuid",
        "device_name": "Michael's Wallet",
        "latitude": 37.7749,
        "longitude": -122.4194,
        "accuracy": 10,
        "last_seen": "2026-12-05T12:34:56Z",
        "battery_level": null,
        "source": "poll" | "locate"
    }
"""

import json
import logging
import os
from datetime import UTC, datetime
from typing import Any

import paho.mqtt.client as mqtt

logger = logging.getLogger(__name__)


def _to_isoformat(value: Any) -> str:
    """Convert a time value to an ISO 8601 string.

    Accepts datetime objects, numeric Unix timestamps (int/float), or ISO
    strings. Falls back to the current UTC time when the value can't be
    converted (keeps the payload shape consistent for Home Assistant's
    timestamp device class).
    """
    if value is None:
        return datetime.now(UTC).isoformat()
    if isinstance(value, datetime):
        return value.isoformat()
    if isinstance(value, (int, float)):
        try:
            return datetime.fromtimestamp(value, tz=UTC).isoformat()
        except (OverflowError, OSError, ValueError):
            return datetime.now(UTC).isoformat()
    if isinstance(value, str):
        return value
    return datetime.now(UTC).isoformat()

# MQTT client singleton
_mqtt_client: mqtt.Client | None = None
_configured = False
_discovered_devices: set[str] = set()  # Track which devices have been registered in HA


def _get_config() -> dict[str, Any]:
    """Read MQTT configuration from environment variables."""
    host = os.getenv("MQTT_HOST", "").strip()
    if not host:
        return None

    return {
        "host": host,
        "port": int(os.getenv("MQTT_PORT", "1883")),
        "username": os.getenv("MQTT_USERNAME", ""),
        "password": os.getenv("MQTT_PASSWORD", ""),
        "topic_prefix": os.getenv("MQTT_TOPIC_PREFIX", "googlefindmy").strip("/"),
    }


def _sanitize_topic(device_name: str) -> str:
    """Convert device name to a valid MQTT topic segment.

    Replaces spaces and special characters with underscores.
    """
    return "".join(c if c.isalnum() else "_" for c in device_name)


def _ensure_client() -> mqtt.Client | None:
    """Initialize and connect the MQTT client if configured."""
    global _mqtt_client, _configured

    if _configured:
        return _mqtt_client

    _configured = True
    config = _get_config()
    if not config:
        logger.debug("MQTT disabled (MQTT_HOST not set)")
        return None

    logger.info(
        "Connecting to MQTT broker %s:%s as user '%s'",
        config["host"],
        config["port"],
        config["username"] or "(anonymous)",
    )

    client = mqtt.Client(protocol=mqtt.MQTTv311)
    if config["username"]:
        client.username_pw_set(config["username"], config["password"])

    try:
        client.connect(config["host"], config["port"], keepalive=60)
        client.loop_start()
        _mqtt_client = client
        logger.info("MQTT client connected successfully")
        # Publish WebUI discovery on first connect
        publish_webui_discovery()
        return client
    except Exception as exc:
        logger.error("Failed to connect to MQTT broker: %s", exc)
        return None


def publish_discovery(device_id: str, device_name: str, force: bool = False) -> bool:
    """Publish HA MQTT Discovery config messages for a device.
    
    Creates device_tracker and sensor entities in Home Assistant via MQTT
    Discovery. Entities are grouped under one HA device per tracker.
    
    Args:
        device_id: Unique device identifier (UUID)
        device_name: Human-readable device name
        force: If True, re-publish discovery even if already done
        
    Returns:
        True if published successfully, False otherwise
    """
    client = _ensure_client()
    if not client:
        return False

    # Skip if already discovered (unless forced)
    if device_id in _discovered_devices and not force:
        return True

    config = _get_config()
    sanitized = _sanitize_topic(device_name)
    state_topic = f"{config['topic_prefix']}/{sanitized}/location"
    node_id = f"{config['topic_prefix']}_{sanitized}"

    # Shared device block - groups all entities under one HA device
    device_block = {
        "identifiers": [f"{config['topic_prefix']}_{device_id}"],
        "name": device_name,
        "manufacturer": "Google Find My Device",
        "via_device": f"{config['topic_prefix']}_webui",
    }

    # Entity configs to publish
    entities = [
        # Device tracker (main location entity)
        {
            "component": "device_tracker",
            "object_id": f"{node_id}_tracker",
            "config": {
                "device": device_block,
                "name": None,  # Use device name
                "unique_id": f"{node_id}_tracker",
                "state_topic": state_topic,
                "json_attributes_topic": state_topic,
                "latitude_value_template": "{{ value_json.latitude }}",
                "longitude_value_template": "{{ value_json.longitude }}",
                "source_type": "gps",
                "icon": "mdi:map-marker",
            },
        },
        # Accuracy sensor
        {
            "component": "sensor",
            "object_id": f"{node_id}_accuracy",
            "config": {
                "device": device_block,
                "name": "Accuracy",
                "unique_id": f"{node_id}_accuracy",
                "state_topic": state_topic,
                "value_template": "{{ value_json.accuracy }}",
                "unit_of_measurement": "m",
                "device_class": "distance",
                "icon": "mdi:signal",
                "entity_category": "diagnostic",
            },
        },
        # Last seen sensor
        {
            "component": "sensor",
            "object_id": f"{node_id}_last_seen",
            "config": {
                "device": device_block,
                "name": "Last Seen",
                "unique_id": f"{node_id}_last_seen",
                "state_topic": state_topic,
                "value_template": "{{ value_json.last_seen }}",
                "device_class": "timestamp",
                "icon": "mdi:clock-outline",
                "entity_category": "diagnostic",
            },
        },
        # Battery sensor
        {
            "component": "sensor",
            "object_id": f"{node_id}_battery",
            "config": {
                "device": device_block,
                "name": "Battery",
                "unique_id": f"{node_id}_battery",
                "state_topic": state_topic,
                "value_template": "{{ value_json.battery_level }}",
                "unit_of_measurement": "%",
                "device_class": "battery",
                "icon": "mdi:battery",
                "entity_category": "diagnostic",
            },
        },
        # Source sensor
        {
            "component": "sensor",
            "object_id": f"{node_id}_source",
            "config": {
                "device": device_block,
                "name": "Source",
                "unique_id": f"{node_id}_source",
                "state_topic": state_topic,
                "value_template": "{{ value_json.source }}",
                "icon": "mdi:information-outline",
                "entity_category": "diagnostic",
            },
        },
    ]

    try:
        for entity in entities:
            config_topic = f"homeassistant/{entity['component']}/{entity['object_id']}/config"
            result = client.publish(
                config_topic,
                json.dumps(entity["config"]),
                qos=1,
                retain=True,
            )
            result.wait_for_publish()

        _discovered_devices.add(device_id)
        logger.info(
            "Published MQTT Discovery config for %s (%d entities)",
            device_name,
            len(entities),
        )
        return True
    except Exception as exc:
        logger.error("Failed to publish MQTT Discovery for %s: %s", device_name, exc)
        return False


def publish_location(
    device_id: str,
    device_name: str,
    latitude: float,
    longitude: float,
    accuracy: float | None = None,
    last_seen: Any = None,
    battery_level: int | None = None,
    source: str = "poll",
) -> bool:
    """Publish a tracker location to MQTT.

    On the first publish for a device, also publishes HA MQTT Discovery config
    so Home Assistant automatically creates the device_tracker and sensor
    entities. Subsequent publishes only send the state update.

    Args:
        device_id: Unique device identifier (UUID)
        device_name: Human-readable device name
        latitude: Latitude in decimal degrees
        longitude: Longitude in decimal degrees
        accuracy: Location accuracy in meters (optional)
        last_seen: Timestamp of last sighting (datetime, Unix timestamp, or
            ISO string; default: now)
        battery_level: Battery percentage 0-100 (optional)
        source: Source of location data ("poll" or "locate")

    Returns:
        True if published successfully, False otherwise
    """
    client = _ensure_client()
    if not client:
        return False

    # Auto-publish discovery config on first publish for this device
    publish_discovery(device_id, device_name)

    config = _get_config()
    topic = f"{config['topic_prefix']}/{_sanitize_topic(device_name)}/location"

    payload = {
        "device_id": device_id,
        "device_name": device_name,
        "latitude": latitude,
        "longitude": longitude,
        "accuracy": accuracy,
        "last_seen": _to_isoformat(last_seen),
        "battery_level": battery_level,
        "source": source,
    }

    try:
        result = client.publish(topic, json.dumps(payload), qos=1, retain=True)
        result.wait_for_publish()
        logger.info("Published location for %s to %s", device_name, topic)
        logger.debug("Location payload: %s", payload)
        return result.rc == mqtt.MQTT_ERR_SUCCESS
    except Exception as exc:
        logger.error("Failed to publish MQTT message for %s: %s", device_name, exc)
        return False


def disconnect() -> None:
    """Disconnect the MQTT client gracefully."""
    global _mqtt_client, _configured
    if _mqtt_client:
        try:
            _mqtt_client.loop_stop()
            _mqtt_client.disconnect()
            logger.info("MQTT client disconnected")
        except Exception as exc:
            logger.debug("Error during MQTT disconnect: %s", exc)
        _mqtt_client = None
    _configured = False
    _discovered_devices.clear()


def publish_webui_discovery() -> bool:
    """Publish HA MQTT Discovery config for the WebUI itself.
    
    Creates a parent device in HA that all trackers link to via via_device.
    Should be called once on startup.
    
    Returns:
        True if published successfully, False otherwise
    """
    client = _ensure_client()
    if not client:
        return False

    config = _get_config()
    node_id = f"{config['topic_prefix']}_webui"

    # Get WebUI version if available
    webui_version = os.getenv("WEBUI_VERSION", "dev")

    device_config = {
        "identifiers": [node_id],
        "name": "Google Find My Tools WebUI",
        "manufacturer": "Google Find My Tools",
        "model": "WebUI",
        "sw_version": webui_version,
        "configuration_url": f"http://{os.getenv('HOST', 'localhost')}:{os.getenv('PORT', '8080')}",
    }

    try:
        config_topic = f"homeassistant/device/{node_id}/config"
        result = client.publish(
            config_topic,
            json.dumps(device_config),
            qos=1,
            retain=True,
        )
        result.wait_for_publish()
        logger.info("Published MQTT Discovery config for WebUI")
        return True
    except Exception as exc:
        logger.error("Failed to publish MQTT Discovery for WebUI: %s", exc)
        return False


def rediscover_all_devices(device_ids: list[str], device_names: dict[str, str]) -> int:
    """Force re-publish discovery configs for multiple devices.
    
    Useful after HA restart or when entities need to be re-registered.
    
    Args:
        device_ids: List of device IDs to rediscover
        device_names: Dict mapping device_id -> device_name
        
    Returns:
        Number of devices successfully rediscovered
    """
    count = 0
    for device_id in device_ids:
        device_name = device_names.get(device_id)
        if device_name and publish_discovery(device_id, device_name, force=True):
            count += 1
    return count
