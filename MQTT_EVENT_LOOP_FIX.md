# MQTT Event Loop Fix - Summary

## Problem
The MQTT integration was failing with the error:
```
ERROR mqtt_publisher: Error handling MQTT message: There is no current event loop in thread 'paho-mqtt-client-'.
```

This occurred when trying to set poll_interval or trigger locate_now from Home Assistant.

## Root Cause
The paho-mqtt client runs its network loop in a separate thread (`paho-mqtt-client-*`). When the `_on_message` callback was triggered from this thread, it tried to use `asyncio.get_event_loop()` to get the main application's event loop. However:

1. The MQTT callback thread doesn't have an event loop
2. `asyncio.get_event_loop()` cannot access the main thread's event loop from a different thread
3. This caused the callback to fail when trying to schedule async tasks

## Solution
Store a reference to the main event loop at module initialization time, when `_ensure_client()` is called from the main application thread. Then use this stored reference in the MQTT callbacks to schedule async tasks.

### Implementation

1. **Added module-level variable** to store the main event loop:
   ```python
   _main_loop = None  # Store reference to main event loop for cross-thread scheduling
   ```

2. **Capture the event loop in `_ensure_client()`**:
   ```python
   def _ensure_client() -> mqtt.Client | None:
       global _mqtt_client, _configured, _main_loop
       
       if _configured:
           return _mqtt_client
       
       # Capture the event loop reference if we're in the main thread
       try:
           import asyncio
           _main_loop = asyncio.get_event_loop()
           if not _main_loop.is_running():
               _main_loop = None
       except Exception:
           _main_loop = None
       
       # ... rest of initialization
   ```

3. **Use the stored loop in `_on_message()`**:
   ```python
   def _on_message(client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
       # For async handlers (locate_now, poll_interval)
       if _main_loop is not None and _main_loop.is_running():
           asyncio.run_coroutine_threadsafe(
               _handle_poll_interval(device_id, device_name, interval),
               _main_loop
           )
       else:
           logger.error("Cannot schedule poll_interval: no main event loop available")
   ```

## Why This Works
- `_ensure_client()` is initially called from the main FastAPI thread (e.g., from `webui/routers/locate.py` when a location is published)
- At that point, we can capture the running event loop reference
- The MQTT callbacks run in a separate thread, but they can use the stored `_main_loop` reference
- `asyncio.run_coroutine_threadsafe()` is the correct way to schedule async tasks from a different thread

## Files Modified
- `mqtt_publisher.py`:
  - Added `_main_loop` module variable
  - Modified `_ensure_client()` to capture the event loop
  - Simplified `_on_message()` to use the stored loop reference

## Testing
All existing tests pass:
```
tests/test_mqtt_publisher.py::test_get_config_with_env PASSED
tests/test_mqtt_publisher.py::test_get_config_disabled PASSED
tests/test_mqtt_publisher.py::test_sanitize_topic PASSED
tests/test_mqtt_publisher.py::test_publish_location PASSED
tests/test_mqtt_publisher.py::test_discovery_always_forced PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_none PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_datetime PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_int_timestamp PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_float_timestamp PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_string PASSED
tests/test_mqtt_publisher.py::test_to_isoformat_handles_garbage PASSED
tests/test_mqtt_publisher.py::test_publish_location_handles_int_timestamp PASSED
tests/test_mqtt_publisher.py::test_format_last_location PASSED
tests/test_mqtt_publisher.py::test_compute_location_status PASSED
```

## Benefits
- ✅ Fixes the event loop error for poll_interval and locate_now commands
- ✅ Simpler and more reliable than trying to detect threads
- ✅ Works correctly with FastAPI's async event loop
- ✅ No performance impact
- ✅ Thread-safe

## Deployment
The fix has been committed and pushed. After rebuilding the Docker image, the MQTT commands from Home Assistant will work correctly without event loop errors.
