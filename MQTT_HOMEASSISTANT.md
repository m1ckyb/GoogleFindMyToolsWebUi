# MQTT Integration with Home Assistant

Instead of using the complex GoogleFindMy Home Assistant integration, you can use MQTT to publish tracker locations directly from the WebUI to Home Assistant.

## Why MQTT?

- **Simpler**: No custom integration to install or maintain
- **Reliable**: Uses standard MQTT protocol with QoS 1 delivery
- **Flexible**: Easy to configure sensors, automations, and device trackers in HA
- **Decoupled**: WebUI handles all the Google API complexity

## Setup

### 1. Install MQTT Broker

If you don't have an MQTT broker, install Mosquitto:

```bash
# Using Docker
docker run -d --name=mosquitto \
  -p 1883:1883 \
  -p 9001:9001 \
  -v mosquitto_data:/mosquitto/data \
  -v mosquitto_config:/mosquitto/config \
  eclipse-mosquitto:2

# Or using apt (Debian/Ubuntu)
sudo apt install mosquitto mosquitto-clients
```

Or use the **Mosquitto broker** add-on in Home Assistant.

### 2. Configure WebUI MQTT Settings

Set environment variables in your WebUI's `.env` file:

```bash
# MQTT broker connection
MQTT_HOST=192.168.1.100          # Your HA server IP
MQTT_PORT=1883                    # Default MQTT port
MQTT_USERNAME=homeassistant       # Optional: your MQTT username
MQTT_PASSWORD=yourpassword        # Optional: your MQTT password
MQTT_TOPIC_PREFIX=googlefindmy    # Optional: topic prefix (default: googlefindmy)
```

Restart the WebUI after setting these variables.

### 3. Configure Home Assistant MQTT

Add to your `configuration.yaml`:

```yaml
mqtt:
  broker: localhost  # or your MQTT broker IP
  port: 1883
  username: homeassistant
  password: yourpassword
```

Restart Home Assistant.

### 4. Create MQTT Sensors

Add MQTT sensors to your `configuration.yaml` (or `packages/` directory):

```yaml
# Example: Track Michael's Wallet
mqtt:
  sensor:
    - name: "Michael's Wallet Location"
      state_topic: "googlefindmy/Michael_s_Wallet/location"
      value_template: "{{ value_json.latitude }},{{ value_json.longitude }}"
      json_attributes_topic: "googlefindmy/Michael_s_Wallet/location"
      json_attributes_template: >
        {
          "accuracy": "{{ value_json.accuracy }}",
          "battery_level": "{{ value_json.battery_level }}",
          "last_seen": "{{ value_json.last_seen }}",
          "source": "{{ value_json.source }}"
        }
      unit_of_measurement: "°"
      icon: mdi:map-marker

    - name: "Michael's Wallet Battery"
      state_topic: "googlefindmy/Michael_s_Wallet/location"
      value_template: "{{ value_json.battery_level }}"
      unit_of_measurement: "%"
      icon: mdi:battery
```

### 5. Create Device Tracker (Optional)

For location-based automations, create a device tracker:

```yaml
# configuration.yaml
device_tracker:
  - platform: mqtt
    devices:
      michael_wallet: "googlefindmy/Michael_s_Wallet/location"
    payload_home: "home"
    payload_not_home: "not_home"
    source_type: gps
```

Or use the newer MQTT integration:

```yaml
mqtt:
  device_tracker:
    - name: "Michael's Wallet"
      state_topic: "googlefindmy/Michael_s_Wallet/location"
      json_attributes_topic: "googlefindmy/Michael_s_Wallet/location"
      latitude_value_template: "{{ value_json.latitude }}"
      longitude_value_template: "{{ value_json.longitude }}"
      source_type: gps
      payload_home: "home"
      payload_not_home: "not_home"
```

### 6. Create Zone-Based Automation

```yaml
automation:
  - alias: "Michael arrived home"
    trigger:
      - platform: state
        entity_id: device_tracker.michael_wallet
        to: "home"
    action:
      - service: notify.mobile_app_michael_phone
        data:
          message: "Welcome home!"

  - alias: "Michael left work"
    trigger:
      - platform: state
        entity_id: device_tracker.michael_wallet
        from: "work"
    action:
      - service: notify.mobile_app_michael_phone
        data:
          message: "Leaving work at {{ now().strftime('%H:%M') }}"
```

## MQTT Message Format

Each tracker publishes to: `{topic_prefix}/{device_name}/location`

Example topic: `googlefindmy/Michael_s_Wallet/location`

Payload (JSON):
```json
{
  "device_id": "6b0f41b7-0000-2ef9-ac1c-089e082ea830",
  "device_name": "Michael's Wallet",
  "latitude": 37.7749,
  "longitude": -122.4194,
  "accuracy": 10.0,
  "last_seen": "2026-12-05T12:34:56Z",
  "battery_level": 85,
  "source": "poll"
}
```

Fields:
- `device_id`: Unique device UUID
- `device_name`: Human-readable device name (sanitized for MQTT topic)
- `latitude`: Decimal degrees
- `longitude`: Decimal degrees
- `accuracy`: Location accuracy in meters (may be null)
- `last_seen`: ISO 8601 timestamp of last sighting
- `battery_level`: Battery percentage 0-100 (may be null)
- `source`: "poll" (scheduled) or "locate" (manual)

## Topic Naming

Device names are sanitized for MQTT topics:
- Spaces → underscores
- Special characters → underscores
- Example: "Michael's Wallet" → `Michael_s_Wallet`

Full topic: `googlefindmy/Michael_s_Wallet/location`

## Troubleshooting

### WebUI Not Publishing

Check the WebUI logs:
```bash
docker logs gfmt-webui | grep -i mqtt
```

You should see:
```
INFO mqtt_publisher: Connecting to MQTT broker 192.168.1.100:1883 as user 'homeassistant'
INFO mqtt_publisher: MQTT client connected successfully
DEBUG mqtt_publisher: Published location for Michael's Wallet to googlefindmy/Michael_s_Wallet/location
```

### Home Assistant Not Receiving

1. Verify MQTT is configured in HA:
   ```bash
   mosquitto_sub -h localhost -u homeassistant -P yourpassword -v -t '#'
   ```

2. Check HA logs for MQTT connection errors

3. Verify the topic name matches exactly (case-sensitive)

### Testing Manually

Test publishing from the command line:
```bash
mosquitto_pub -h localhost -u homeassistant -P yourpassword \
  -t "googlefindmy/test/location" \
  -m '{"device_id":"test","device_name":"test","latitude":37.7749,"longitude":-122.4194}'
```

## Advanced: Multiple Trackers

Each tracker automatically gets its own topic. No additional configuration needed.

Example topics:
- `googlefindmy/Michael_s_Wallet/location`
- `googlefindmy/Michael_s_Keys/location`
- `googlefindmy/Test_Tag_1/location`
- `googlefindmy/Pixel_11_Pro_XL/location`

## Advanced: Home Assistant Templates

### Show Last Update Time

```yaml
sensor:
  - name: "Michael's Wallet Last Update"
    state: >
      {{ state_attr('sensor.michael_s_wallet_location', 'last_seen') | as_datetime | relative_time }}
    icon: mdi:clock
```

### Distance from Home

```yaml
sensor:
  - name: "Michael's Wallet Distance from Home"
    unit_of_measurement: "km"
    state: >
      {% set home_lat = 37.7749 %}
      {% set home_lon = -122.4194 %}
      {% set device_lat = state_attr('sensor.michael_s_wallet_location', 'latitude') | float %}
      {% set device_lon = state_attr('sensor.michael_s_wallet_location', 'longitude') | float %}
      {{ ((home_lat - device_lat) ** 2 + (home_lon - device_lon) ** 2) ** 0.5 * 111 | round(2) }}
    icon: mdi:map-marker-distance
```

## Integration with Traccar

If you're also using Traccar, you can use both:
- **Traccar**: For location history, geofencing, and Traccar-specific features
- **MQTT**: For direct HA integration without Traccar overhead

Or use MQTT exclusively and skip Traccar entirely for a simpler setup.

## Performance Notes

- MQTT publishing happens on every poll/locate (non-blocking)
- Messages are QoS 1 with retain flag for last-known location
- No additional overhead compared to HTTP forwarding
- Works even if some HTTP endpoints fail
