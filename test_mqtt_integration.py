#!/usr/bin/env python3
"""Simple syntax and structure test for MQTT polling."""

import ast
import sys

def test_file_syntax(filename):
    """Test that a Python file has valid syntax."""
    print(f"Testing {filename}...")
    with open(filename, 'r') as f:
        code = f.read()
    try:
        ast.parse(code)
        print(f"✓ {filename} syntax: OK")
        return True
    except SyntaxError as e:
        print(f"✗ {filename} syntax error: {e}")
        return False

def test_mqtt_poller_structure():
    """Test that mqtt_poller.py has the expected structure."""
    print("\nTesting mqtt_poller.py structure...")
    
    with open('/home/michael/GoogleFindMyToolsWebUi/webui/mqtt_poller.py', 'r') as f:
        code = f.read()
    
    # Check for required functions
    required_functions = [
        'get_mqtt_poll_config',
        'set_mqtt_poll_config',
        'start_mqtt_polling',
        'stop_mqtt_polling',
        'stop_all_polling',
        'start_all_enabled',
    ]
    
    for func_name in required_functions:
        if f'def {func_name}' in code:
            print(f"✓ Function {func_name} found")
        else:
            print(f"✗ Function {func_name} NOT found")
            return False
    
    return True

def test_settings_routes():
    """Test that settings.py has MQTT polling routes."""
    print("\nTesting settings.py routes...")
    
    with open('/home/michael/GoogleFindMyToolsWebUi/webui/routers/settings.py', 'r') as f:
        code = f.read()
    
    required_routes = [
        'get_mqtt_polling_config',
        'set_mqtt_polling_config',
    ]
    
    for route_name in required_routes:
        if f'async def {route_name}' in code:
            print(f"✓ Route {route_name} found")
        else:
            print(f"✗ Route {route_name} NOT found")
            return False
    
    return True

def test_main_lifespan():
    """Test that main.py has MQTT poller in lifespan."""
    print("\nTesting main.py lifespan...")
    
    with open('/home/michael/GoogleFindMyToolsWebUi/webui/main.py', 'r') as f:
        code = f.read()
    
    if 'mqtt_poller.start_all_enabled()' in code:
        print("✓ MQTT poller startup found in lifespan")
    else:
        print("✗ MQTT poller startup NOT found in lifespan")
        return False
    
    if 'mqtt_poller.stop_all_polling()' in code:
        print("✓ MQTT poller shutdown found in lifespan")
    else:
        print("✗ MQTT poller shutdown NOT found in lifespan")
        return False
    
    return True

def main():
    """Run all tests."""
    print("=" * 60)
    print("MQTT Polling Integration Tests")
    print("=" * 60)
    
    files_to_test = [
        '/home/michael/GoogleFindMyToolsWebUi/webui/mqtt_poller.py',
        '/home/michael/GoogleFindMyToolsWebUi/webui/routers/settings.py',
        '/home/michael/GoogleFindMyToolsWebUi/webui/main.py',
    ]
    
    all_passed = True
    
    for filename in files_to_test:
        if not test_file_syntax(filename):
            all_passed = False
    
    if not test_mqtt_poller_structure():
        all_passed = False
    
    if not test_settings_routes():
        all_passed = False
    
    if not test_main_lifespan():
        all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("All tests passed! ✓")
        print("=" * 60)
        return 0
    else:
        print("Some tests failed! ✗")
        print("=" * 60)
        return 1

if __name__ == "__main__":
    sys.exit(main())
