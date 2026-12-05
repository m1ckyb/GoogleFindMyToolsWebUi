# MQTT Integration Fixes - December 5, 2026

## Issues Fixed

### 1. Device Tracker State "Unknown" Issue

**Problem**: The device_tracker entity in Home Assistant was showing "unknown" state instead of "home" or "not_home".

**Root Cause**: The `value_template` in the device_tracker discovery configuration was using `is defined` to check for latitude and longitude values, which doesn't properly evaluate null/None values in Jinja2 templates.

**Solution**: Changed the template from:
```jinja2
{% if value_json.latitude is defined and value_json.longitude is defined %}not_home{% else %}unknown{% endif %}
```

To:
```jinja2
{% if value_json.latitude is not none and value_json.longitude is not none %}not_home{% else %}unknown{% endif %}
```

This properly checks if the values are not None/null, which correctly identifies when valid GPS coordinates are present.

**Note**: The state will be "not_home" when coordinates are present. Home Assistant will automatically update this to "home" or a zone name when the device is within a defined zone.

### 2. Automatic Location Polling

**Added**: New polling interval control entity for each device.

**Features**:
- **Poll Interval Number Entity**: Configure automatic polling interval (0-86400 seconds, 1-minute steps)
  - Setting to 0 disables automatic polling
  - Setting to any value > 0 enables polling at that interval
  - Changes take effect immediately without restart
  
- **MQTT Topic**: `{prefix}/{device_name}/poll_interval`
  - State topic shows current polling interval
  - Command topic allows setting new interval via Home Assistant

- **Automatic Persistence**: Polling interval is saved to device configuration and persists across restarts

- **Automatic Poller Restart**: When polling interval is changed via MQTT, the poller is automatically stopped and restarted with the new interval

## How to Use Automatic Polling

### Via Home Assistant UI

1. Go to **Settings** → **Devices & Services** → **MQTT**
2. Find your device (e.g., "Michael's Wallet")
3. Look for the **"Poll interval"** number entity
4. Set the desired interval in seconds:
   - `0` = Disable automatic polling
   - `300` = Poll every 5 minutes
   - `900` = Poll every 15 minutes
   - `3600` = Poll every hour

### Via MQTT Directly

```bash
# Set polling interval to 5 minutes (300 seconds)
mosquitto_pub -h 192.168.10.248 -u michael -P yourpassword \
  -t "googlefindmy/Michael_s_Wallet/poll_interval/set" \
  -m "300"

# Disable automatic polling
mosquitto_pub -h 192.168.10.248 -u michael -P yourpassword \
  -t "googlefindmy/Michael_s_Wallet/poll_interval/set" \
  -m "0"
```

## What You Need to Do

### 1. Sign In to WebUI

The container just restarted and is waiting for authentication:
- Open the WebUI in your browser: `http://your-server:4321`
- Sign in with your Google account
- Wait for the initial setup to complete

### 2. Trigger a Location Update

After signing in, trigger a location update to see the fix in action:
- Click the **"Locate now"** button in the WebUI for your device
- Or wait for the first automatic poll if you've configured polling

### 3. Verify in Home Assistant

Check Home Assistant:
1. Go to **Settings** → **Devices & Services** → **MQTT**
2. Find your device (e.g., "Michael's Wallet")
3. Verify:
   - **Device tracker state** should now show "not_home" (or "home"/zone name if in a zone) instead of "unknown"
   - **Poll interval** number entity should be visible
   - All other sensors should have values

### 4. Configure Automatic Polling (Optional)

If you want automatic location updates:
1. Set the poll interval using the number entity in Home Assistant
2. The poller will start automatically
3. You'll see location updates at your configured interval

## Technical Details

### Files Modified

1. **mqtt_publisher.py**:
   - Fixed device_tracker `value_template` to use `is not none` instead of `is defined`
   - Added poll_interval number entity to discovery configuration
   - Added subscription to `poll_interval/set` command topic
   - Added `_handle_poll_interval()` function to process poll interval changes
   - Added logic to publish current poll interval state on discovery
   - Added automatic poller restart when interval changes

### New Entities Added

Each device now has **14 entities** (previously 13):
- 1 device_tracker (GPS location)
- 10 sensors (location data, battery, accuracy, etc.)
- 3 buttons (locate now, play sound, stop sound)
- **1 number** (poll interval) ← NEW

### Polling Behavior

- **Interval = 0**: Polling is disabled, no automatic updates
- **Interval > 0**: Polling is enabled at the specified interval
- **Minimum interval**: 60 seconds (enforced in mqtt_poller.py)
- **Default interval**: 300 seconds (5 minutes)

### State Persistence

The polling interval is stored in the device configuration under:
```yaml
mqtt:
  polling_enabled: true/false
  polling_interval: <seconds>
```

This configuration persists across WebUI restarts.

## Troubleshooting

### Device Tracker Still Shows "Unknown"

If the device tracker still shows "unknown" after a location update:
1. Check the WebUI logs for MQTT publishing errors
2. Verify the location data contains valid latitude/longitude values
3. Check Home Assistant MQTT integration logs
4. Try triggering a manual location update

### Polling Not Working

If automatic polling isn't working:
1. Verify the poll interval is set to a value > 0
2. Check the WebUI logs for "MQTT poller started" messages
3. Verify the device is signed in and has valid credentials
4. Check for any errors in the WebUI logs

### Poll Interval Not Updating

If changing the poll interval doesn't take effect:
1. Check the WebUI logs for "MQTT command: set poll_interval" messages
2. Verify the MQTT message was received correctly
3. Check if the poller was restarted (look for "Stopped MQTT polling" and "Started MQTT polling" messages)

## Next Steps

1. Sign in to the WebUI
2. Trigger a location update
3. Verify device_tracker state is no longer "unknown"
4. Configure automatic polling if desired
5. Test the poll interval control from Home Assistant

## Support

If you encounter any issues:
1. Check the WebUI logs: `docker compose logs web`
2. Check for MQTT-related errors
3. Verify your MQTT broker is accessible
4. Ensure your Google account credentials are valid
