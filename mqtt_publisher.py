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

# MQTT client singleton
_mqtt_client: mqtt.Client | None = None
_configured = False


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
        return client
    except Exception as exc:
        logger.error("Failed to connect to MQTT broker: %s", exc)
        return None


def publish_location(
    device_id: str,
    device_name: str,
    latitude: float,
    longitude: float,
    accuracy: float | None = None,
    last_seen: datetime | None = None,
    battery_level: int | None = None,
    source: str = "poll",
) -> bool:
    """Publish a tracker location to MQTT.

    Args:
        device_id: Unique device identifier (UUID)
        device_name: Human-readable device name
        latitude: Latitude in decimal degrees
        longitude: Longitude in decimal degrees
        accuracy: Location accuracy in meters (optional)
        last_seen: Timestamp of last sighting (default: now)
        battery_level: Battery percentage 0-100 (optional)
        source: Source of location data ("poll" or "locate")

    Returns:
        True if published successfully, False otherwise
    """
    client = _ensure_client()
    if not client:
        return False

    config = _get_config()
    topic = f"{config['topic_prefix']}/{_sanitize_topic(device_name)}/location"

    payload = {
        "device_id": device_id,
        "device_name": device_name,
        "latitude": latitude,
        "longitude": longitude,
        "accuracy": accuracy,
        "last_seen": (last_seen or datetime.now(UTC)).isoformat(),
        "battery_level": battery_level,
        "source": source,
    }

    try:
        result = client.publish(topic, json.dumps(payload), qos=1, retain=True)
        result.wait_for_publish()
        logger.debug("Published location for %s to %s", device_name, topic)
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
