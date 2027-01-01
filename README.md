# tecnoalarm-tcs-python

Python client library and CLI for the **Tecnoalarm TCS Cloud** service.

Connects to Tecnoalarm TP-series alarm panels (TP042, TP042E, TP440, TP440E, TP888P, TP888PE) via the TCS REST API and optional MQTT real-time events.

## Features

- **Full REST API** — auth, panel sync, arm/disarm, remotes, zones, isolation, events, memory clear, keep-alive
- **MQTT support** — real-time panel events via WebSocket (optional `paho-mqtt` dependency)
- **CLI** — `tecnoalarm-tcs` command with all operations
- **Clean Python API** — typed dataclasses, context manager, exception hierarchy

## Install

```bash
pip install .

# With MQTT support:
pip install '.[mqtt]'
```

## CLI Usage

```bash
# Set credentials (or use --email/--password flags)
export TECNOALARM_TCS_EMAIL="your@email.com"
export TECNOALARM_TCS_PASSWORD="yourpassword"

# List panels
tecnoalarm-tcs panels

# Panel status
tecnoalarm-tcs status

# Arm program 0
tecnoalarm-tcs arm 0

# Arm program 0 excluding zones 3,5
tecnoalarm-tcs arm 0 --exclude 3,5

# Disarm program 0
tecnoalarm-tcs disarm 0

# Zone status
tecnoalarm-tcs zones

# Isolate zone 2
tecnoalarm-tcs isolate 2

# Event log
tecnoalarm-tcs events

# Continuous monitoring
tecnoalarm-tcs watch --interval 30
```

If multiple panels are on the account, specify one with `--panel` or `TECNOALARM_TCS_PANEL` (serial number or identifier like `tp042.3042053`).

## Library Usage

```python
from tecnoalarm_tcs import TCSClient

with TCSClient("your@email.com", "yourpassword") as client:
    client.connect()

    # List panels
    panels = client.get_panels()
    client.load_panel(panels[0])

    # Monitor status
    monitor = client.get_monitor()
    print(f"Armed: {monitor.armed}, Alive: {monitor.alive}")

    # Arm program 0
    open_zones = client.arm(0)

    # Get zones
    for zone in client.get_zones():
        if zone.allocated:
            print(f"  {zone.index}: {zone.status} {zone.description}")

    # Event log
    events = client.get_events(page=0)

    # Keep-alive
    client.keep_alive()
```

### Two-Factor Authentication

```python
from tecnoalarm_tcs import TCSClient, OTPRequired

client = TCSClient("your@email.com", "yourpassword")
try:
    client.connect()
except OTPRequired:
    otp = input("Enter OTP code: ")
    client.connect(otp=otp)
```

### MQTT Real-Time Events

```python
# Requires: pip install 'tecnoalarm-tcs[mqtt]'

def on_message(client, userdata, msg):
    print(f"Topic: {msg.topic}, Payload: {msg.payload}")

client.connect_mqtt(on_message=on_message)
# ... client.disconnect_mqtt() when done
```

## API Reference

### TCSClient Methods

| Method | Description |
|--------|-------------|
| `connect(otp=)` | Handshake + login + register app |
| `get_panels()` | List panels on the account |
| `load_panel(panel)` | Select and sync a panel |
| `unload_panel()` | Disconnect from panel |
| `keep_alive()` | Send keep-alive |
| `get_programs()` | Program status list |
| `arm(index, exclude_zones=)` | Arm a program |
| `disarm(index)` | Disarm a program |
| `get_remotes()` | Remote output status |
| `remote_on(index)` | Activate remote |
| `remote_off(index)` | Deactivate remote |
| `get_zones()` | Zone status list |
| `isolate(index)` | Bypass a zone |
| `reintegrate(index)` | Restore a zone |
| `clear_memory()` | Clear alarm memory |
| `get_events(page=0)` | Event log |
| `get_monitor(panel=)` | Panel monitor status |
| `connect_mqtt(on_message=)` | Connect to MQTT broker |
| `disconnect_mqtt()` | Disconnect from MQTT |
| `logout()` | Logout |

### Exceptions

| Exception | HTTP | Meaning |
|-----------|------|---------|
| `AuthError` | 401/407 | Invalid or expired token |
| `OTPRequired` | 202 | 2FA code needed |
| `PanelOfflineError` | 404 | Panel not connected |
| `PanelBusyError` | 429 | Panel busy |
| `MaintenanceError` | 423 | Panel in maintenance |
| `SyncTimeout` | — | Panel sync timed out |

### Panel Models

Type 35: TP440, 36: TP440E, 38: TP042, 39: TP042E, 45: TP888P, 46: TP888PE

## Acknowledgements

This project was inspired by and cross-referenced with
[pytcs-tecnoalarm](https://github.com/icovada/pytcs-tecnoalarm) by
[@icovada](https://github.com/icovada). Thank you for the pioneering work
on the TCS cloud protocol.

## License

MIT
