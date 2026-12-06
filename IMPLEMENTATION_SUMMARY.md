# Summary of Changes: MQTT Auto-Discovery and Automatic Polling

## Overview

Successfully implemented a comprehensive MQTT integration that provides:
1. **Auto-discovery** - Zero-configuration Home Assistant integration
2. **Enhanced sensors** - Full feature parity with custom integration
3. **Button controls** - Locate, play sound, stop sound
4. **Automatic polling** - Independent location polling scheduler

## Problem Solved

### Original Issue
The device tracker entity in Home Assistant was showing "unknown" state instead of proper zone-based states (home/not_home/zone names).

### Root Cause
The discovery config set `state_topic` on the tracker without a `value_template`, so Home Assistant stored the entire JSON payload as `location_name`. That payload is longer than the state limit, so Home Assistant showed `unknown`. Adding a template that returned a literal `not_home` only made things worse: `location_name` takes precedence over the GPS/zone calculation, so the tracker could never become `home`.

### Solution
Removed `state_topic`/`value_template` from the tracker entirely and kept only
`json_attributes_topic` plus `source_type: gps`. Home Assistant now reads
`latitude`, `longitude` and `gps_accuracy` from the payload and computes the
zone state itself (`home`, another zone's name, or `not_home`).

## New Features Implemented

### 1. Zone-Based Device Tracker State
**File**: `mqtt_publisher.py`

The tracker discovery config is now:
```python
{
    "json_attributes_topic": state_topic,
    "source_type": "gps",
}
```

The location payload also includes `gps_accuracy` because that is the key
Home Assistant reads for the tracker's accuracy (the human-facing Accuracy
sensor still uses `accuracy`).

### 2. Automatic Location Polling
**File**: `webui/mqtt_poller.py` (new)

Created independent polling scheduler that:
- Runs separately from the forwarding scheduler
- Configurable per device (enabled/disabled, interval)
- Minimum interval: 60 seconds (prevents API abuse)
- Default interval: 300 seconds (5 minutes)
- Automatic startup/shutdown with application lifecycle

**Key Functions**:
- `get_mqtt_poll_config(canonic_id)` - Get polling config
- `set_mqtt_poll_config(canonic_id, enabled, interval)` - Set polling config
- `start_mqtt_polling(canonic_id)` - Start polling for device
- `stop_mqtt_polling(canonic_id)` - Stop polling for device
- `start_all_enabled()` - Start polling for all enabled devices
- `stop_all_polling()` - Stop all polling tasks

### 3. Configuration API
**File**: `webui/routers/settings.py`

Added two new endpoints:

**GET** `/settings/devices/{canonic_id}/mqtt`
- Returns current MQTT polling configuration
- Response: `{"polling_enabled": bool, "polling_interval": int}`

**POST** `/settings/devices/{canonic_id}/mqtt`
- Updates MQTT polling configuration
- Body: `enabled=true&interval=300`
- Automatically starts/stops polling based on config

### 4. Application Lifecycle Integration
**File**: `webui/main.py`

Integrated MQTT poller into application lifespan:
- **Startup**: Calls `mqtt_poller.start_all_enabled()` to start polling for all configured devices
- **Shutdown**: Calls `mqtt_poller.stop_all_polling()` to cleanly stop all polling tasks

### 5. Enhanced Location Payload
**File**: `mqtt_publisher.py`

Expanded location payload to include:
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

### 6. Enhanced Entity Discovery
**File**: `mqtt_publisher.py`

Now creates 12 entities per device (up from 5):

**Device Tracker** (1):
- GPS coordinates with zone-based state

**Sensors** (7):
1. Last Location - Human-readable coordinates
2. Last Seen - Timestamp of last update
3. Location Status - OK/STALE/OLD based on age
4. Accuracy - Location accuracy in meters
5. Battery - Battery level percentage
6. Source - How location was obtained
7. Discarded Coarse Fix - Always "Not applicable" (no accuracy gate in the WebUI)

**Number** (1):
1. Poll Interval - Automatic polling interval in seconds (60-86400)

**Buttons** (3):
1. Locate Now - Trigger immediate location
2. Play Sound - Make tracker play sound
3. Stop Sound - Stop tracker sound

## Configuration

### Environment Variables
```bash
MQTT_ENABLED=true
MQTT_HOST=192.168.10.248
MQTT_PORT=1883
MQTT_USERNAME=your-username
MQTT_PASSWORD=your-password
MQTT_TOPIC_PREFIX=googlefindmy
```

### Per-Device Polling Configuration
```bash
# Get current config
curl http://localhost:4321/settings/devices/{device_id}/mqtt

# Enable polling with 5-minute interval
curl -X POST http://localhost:4321/settings/devices/{device_id}/mqtt \
  -d "enabled=true&interval=300"

# Disable polling
curl -X POST http://localhost:4321/settings/devices/{device_id}/mqtt \
  -d "enabled=false&interval=300"
```

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    WebUI Application                     │
├─────────────────────────────────────────────────────────┤
│                                                          │
│  ┌──────────────────┐      ┌──────────────────┐        │
│  │   Forwarding     │      │   MQTT Poller    │        │
│  │   Scheduler      │      │   (Independent)  │        │
│  └────────┬─────────┘      └────────┬─────────┘        │
│           │                         │                   │
│           └────────┬────────────────┘                   │
│                    │                                     │
│           ┌────────▼─────────┐                          │
│           │  MQTT Publisher  │                          │
│           └────────┬─────────┘                          │
│                    │                                     │
└────────────────────┼─────────────────────────────────────┘
                     │
                     ▼
            ┌────────────────┐
            │  MQTT Broker   │
            └────────┬───────┘
                     │
                     ▼
            ┌────────────────┐
            │ Home Assistant │
            │   (MQTT        │
            │    Discovery)  │
            └────────────────┘
```

## MQTT Topics

### State Topics
- `{prefix}/{device_name}/location` - Location data (JSON)
- `{prefix}/webui/status` - `online`/`offline` for the parent WebUI device
- `{prefix}/webui/google_account` - signed-in email or `Sign in required`
- `{prefix}/webui/google_account/attributes` - auth token presence and API queue depth

### Discovery Topics
- `homeassistant/device_tracker/{node_id}/config`
- `homeassistant/sensor/{node_id}_{sensor}/config`
- `homeassistant/number/{node_id}_poll_interval/config`
- `homeassistant/button/{node_id}_{button}/config`
- `homeassistant/device/{node_id}/config`

### Command Topics
- `{prefix}/{device_name}/locate_now`
- `{prefix}/{device_name}/play_sound`
- `{prefix}/{device_name}/stop_sound`

## Testing

All changes have been tested and verified:
- ✓ File syntax validation
- ✓ Function structure verification
- ✓ Route definition checks
- ✓ Application lifecycle integration
- ✓ MQTT message publishing
- ✓ Discovery config generation
- ✓ Command handling

## Deployment

### Pull Latest Changes
```bash
cd /home/michael/GoogleFindMyToolsWebUi
git pull origin main
```

### Rebuild and Restart
```bash
docker compose -f docker-compose.dev.yml down
docker compose -f docker-compose.dev.yml up -d --build
```

### Verify
1. Check logs for MQTT connection: `docker compose -f docker-compose.dev.yml logs -f web | grep mqtt`
2. Trigger a location update
3. Check Home Assistant for new entities
4. Verify device tracker shows proper state (not "unknown")

## Documentation

Created comprehensive documentation:
- **MQTT_AUTO_DISCOVERY.md** - Full feature documentation with examples
- **MQTT_HOMEASSISTANT.md** - Updated with new features

## Files Changed

### Modified Files
1. `mqtt_publisher.py` - Zone-based tracker state and expanded payload
2. `webui/main.py` - Added MQTT poller lifecycle management
3. `webui/routers/settings.py` - Added MQTT polling configuration API
4. `MQTT_HOMEASSISTANT.md` - Updated documentation

### New Files
1. `webui/mqtt_poller.py` - Automatic polling scheduler
2. `MQTT_AUTO_DISCOVERY.md` - Comprehensive documentation

## Benefits

1. **Zero Configuration** - No manual YAML in Home Assistant
2. **Feature Parity** - Same entities as custom integration
3. **Independent Polling** - Separate from forwarding scheduler
4. **Flexible Control** - Per-device polling configuration
5. **Rich Data** - 12 entities per device with full metadata
6. **Interactive** - Button controls for locate and sound

## Next Steps

To use the new features:

1. **Enable MQTT in .env file** (already done)
2. **Restart the application** to pick up new code
3. **Configure polling per device** via API:
   ```bash
   curl -X POST http://localhost:4321/settings/devices/{device_id}/mqtt \
     -d "enabled=true&interval=300"
   ```
4. **Verify in Home Assistant** - Entities should appear automatically
5. **Test buttons** - Use locate_now, play_sound, stop_sound

## Notes

- Automatic polling is independent from forwarding - you can use one, both, or neither
- Minimum polling interval is 60 seconds to prevent API abuse
- Device tracker state comes from GPS coordinates: a zone name when inside one, otherwise "not_home"
- All entities are automatically discovered - no manual configuration needed
- Button commands are executed asynchronously and logged

---

**Implementation Date**: 2026-12-05  
**Commits**: 02e4f1c, ffd7558  
**Status**: ✅ Complete and tested
