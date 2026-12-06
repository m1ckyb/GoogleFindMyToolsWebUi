# MQTT Auto-Discovery and Polling Integration

This document describes the MQTT integration features that allow the WebUI to automatically publish tracker locations to Home Assistant without manual sensor configuration.

## Features

### 1. MQTT Auto-Discovery
- Automatically creates Home Assistant entities via MQTT Discovery
- No manual YAML configuration needed in Home Assistant
- Entities appear automatically when a tracker location is published

### 2. Enhanced Entity Support
The integration creates the following entities for each tracker:

#### Device Tracker
- **Entity**: `device_tracker.{sanitized_name}`
- **Purpose**: GPS coordinates for use in automations and maps
- **Attributes**: latitude, longitude, accuracy, source

#### Sensors
- **Last Location**: Human-readable coordinates (e.g., "-34.429333, 150.888143")
- **Last Seen**: Timestamp of last location update (ISO 8601 format)
- **Location Status**: OK/STALE/OLD based on location age
  - OK: Within 30 minutes
  - STALE: 30 minutes to 24 hours
  - OLD: Older than 24 hours
- **Accuracy**: Location accuracy in meters
- **Battery**: Battery level percentage (if available)
- **Source**: How the location was obtained (poll/locate/manual)
- **Discarded Coarse Fix**: "Not applicable" - the WebUI has no accuracy gate, so it never discards a coarse fix

#### Number
- **Poll Interval**: Automatic polling interval in seconds (60-86400)

#### Buttons
- **Locate Now**: Trigger an immediate location update
- **Play Sound**: Make the tracker play a sound
- **Stop Sound**: Stop the tracker from playing a sound

### 3. Automatic Location Polling
Independent of the forwarding scheduler, devices can be configured to automatically poll for locations at regular intervals via MQTT.

**Configuration per device:**
- `polling_enabled`: Enable/disable automatic polling
- `polling_interval`: Polling interval in seconds (minimum 60, default 300)

## Configuration

### Environment Variables
Add these to your `.env` file:

```bash
MQTT_ENABLED=true
MQTT_HOST=your-home-assistant-ip
MQTT_PORT=1883
MQTT_USERNAME=your-username
MQTT_PASSWORD=your-password
MQTT_TOPIC_PREFIX=googlefindmy
```

### Automatic Polling Configuration

Configure automatic polling for a device via the API:

**Get current configuration:**
```bash
GET /settings/devices/{canonic_id}/mqtt
```

Response:
```json
{
  "polling_enabled": true,
  "polling_interval": 300
}
```

**Set configuration:**
```bash
POST /settings/devices/{canonic_id}/mqtt
Content-Type: application/x-www-form-urlencoded

enabled=true&interval=300
```

## MQTT Topics

### State Topics
Each tracker publishes to: `{topic_prefix}/{sanitized_device_name}/location`.
The WebUI availability sensor uses `{topic_prefix}/webui/status`
(`online`/`offline`). The WebUI Google account sensor uses
`{topic_prefix}/webui/google_account` (email, or `Sign in required`) with
diagnostics on `{topic_prefix}/webui/google_account/attributes`.

Example: `googlefindmy/Michael_s_Wallet/location`

**Payload format:**
```json
{
  "device_id": "uuid",
  "device_name": "Michael's Wallet",
  "latitude": -34.4293329,
  "longitude": 150.8881427,
  "accuracy": 32.16,
  "gps_accuracy": 32.16,
  "last_seen": "2026-12-05T13:56:32+00:00",
  "battery_level": null,
  "source": "poll",
  "is_own_report": true,
  "status": "LAST_KNOWN",
  "status_id": 1,
  "last_location": "-34.429333, 150.888143",
  "location_status": "STALE",
  "discarded_coarse_fix": "Not applicable"
}
```

### Discovery Topics
Home Assistant MQTT Discovery topics:
- `homeassistant/device_tracker/{node_id}/config`
- `homeassistant/sensor/{node_id}_{sensor_name}/config`
- `homeassistant/number/{node_id}_poll_interval/config`
- `homeassistant/button/{node_id}_{button_name}/config`
- `homeassistant/device/{node_id}/config` (parent device; HA device-discovery
  schema with `device`, `origin` and `components`)

### Command Topics
Buttons publish to:
- `{topic_prefix}/{sanitized_device_name}/locate_now`
- `{topic_prefix}/{sanitized_device_name}/play_sound`
- `{topic_prefix}/{sanitized_device_name}/stop_sound`

## Architecture

### Components

1. **mqtt_publisher.py**: Core MQTT publishing logic
   - Manages MQTT client connection
   - Publishes discovery configs
   - Publishes location data
   - Handles command subscriptions

2. **mqtt_poller.py**: Automatic polling scheduler
   - Independent from forwarding scheduler
   - Per-device polling configuration
   - Automatic start/stop with app lifecycle
   - Publishes locations via mqtt_publisher

3. **webui/routers/settings.py**: Configuration API
   - GET/POST endpoints for MQTT polling config
   - Integrates with existing device configuration

4. **webui/main.py**: Application lifecycle
   - Starts MQTT pollers on startup
   - Stops all pollers on shutdown

### Device Tracker State Resolution

The device tracker has no `state_topic` or `value_template`. Home Assistant
computes the state entirely from the `latitude`, `longitude` and
`gps_accuracy` fields delivered on `json_attributes_topic`:

- Inside a configured zone: the zone name (`home`, or a custom zone's name)
- Outside every zone: `not_home`
- No location received yet: `unknown`

Setting `state_topic`/`value_template` on a GPS tracker overrides that
calculation with a literal state (for example the raw JSON payload, or
`not_home`), which is why they are deliberately omitted.

## Usage Examples

### Enable Automatic Polling
```bash
curl -X POST "http://localhost:4321/settings/devices/abc123/mqtt" \
  -d "enabled=true&interval=300"
```

### Trigger Manual Locate
Publish to command topic:
```bash
mosquitto_pub -h localhost -t "googlefindmy/Michael_s_Wallet/locate_now" -m ""
```

### Home Assistant Automation
```yaml
automation:
  - alias: "Notify when tracker location is stale"
    trigger:
      - platform: state
        entity_id: sensor.michael_s_wallet_location_status
        to: "STALE"
    action:
      - service: notify.mobile_app
        data:
          title: "Tracker Location Stale"
          message: "{{ states('sensor.michael_s_wallet_last_seen') }}"
```

## Troubleshooting

### Entities Not Appearing in Home Assistant
1. Verify MQTT broker is running and accessible
2. Check WebUI logs for MQTT connection errors
3. Ensure `MQTT_HOST` and other environment variables are set correctly
4. Trigger a location update to publish discovery configs

### Device Tracker Shows "Unknown"
- This is normal if Home Assistant hasn't received a location yet
- The state becomes a zone name or `not_home` after the first location
- If it stays `unknown` after a location is published, reload the MQTT
  integration once (Settings -> Devices & Services -> MQTT -> Reload). This
  is only needed for entities that were created by an older version which
  configured a `state_topic`; newly discovered entities are correct.

### Automatic Polling Not Working
1. Check device configuration: `GET /settings/devices/{canonic_id}/mqtt`
2. Verify `polling_enabled` is true
3. Check WebUI logs for polling errors
4. Ensure minimum interval of 60 seconds is respected

## Testing

Run the integration tests:
```bash
python3 test_mqtt_integration.py
```

This verifies:
- File syntax
- Required function structure
- Route definitions
- Lifespan integration

## Future Enhancements

Potential improvements:
- [ ] Web UI for configuring MQTT polling per device
- [ ] MQTT retention settings configuration
- [ ] QoS level configuration
- [ ] TLS/SSL support for MQTT broker
- [ ] Multiple MQTT broker support
- [ ] Location history via MQTT

## References

- [Home Assistant MQTT Discovery](https://www.home-assistant.io/integrations/mqtt/#mqtt-discovery)
- [Home Assistant Device Tracker](https://www.home-assistant.io/integrations/device_tracker/)
