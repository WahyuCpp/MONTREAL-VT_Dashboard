# MONTREAL-VT ESP32-S3 Live Acquisition Firmware

This directory contains the ESP32-S3 Arduino firmware sketch (`main/montreal_vt_esp32s3.ino`) for streaming live motor condition telemetry to the MONTREAL-VT backend over USB Serial.

## Serial Protocol (NDJSON)

- **Transport:** USB CDC / UART Serial
- **Default Baud Rate:** `115200` (configurable in firmware and backend UI; `921600` supported for higher rates)
- **Line Format:** One UTF-8 JSON object per newline (`\n`)

### Sample Payload Schema

```json
{"x":0.1234,"y":-0.0456,"z":9.8123,"current":0.452,"temperature":43.25,"rpm":1450.0,"ts_ms":123456}
```

| Field | Type | Unit | Required | Description |
|---|---|---|---|---|
| `x` | float | mm/s² | Yes | Vibration acceleration along X-axis |
| `y` | float | mm/s² | Yes | Vibration acceleration along Y-axis |
| `z` | float | mm/s² | Yes | Vibration acceleration along Z-axis |
| `current` | float | A | Optional | RMS motor line current (SCT-013-005); defaults to `0.0` if omitted |
| `temperature` | float | °C | Optional | Casing temperature (DS18B20); defaults to `0.0` if omitted |
| `rpm` | float \| null | RPM | Optional | Optical tachometer speed; `null` if unavailable |
| `ts_ms` | integer | ms | Optional | ESP32 monotonic uptime (`millis()`) |

### Optional Host-to-ESP32 Commands (Line-Terminated)

- `PING\n` → replies `{"event":"pong","ts_ms":...}\n`
- `START\n` → enables streaming
- `STOP\n` → pauses streaming

> **Note:** Non-data event lines (e.g., `{"event":"ready"}`) without `x`/`y`/`z` are safely ignored by the backend sample parser without counting as malformed sensor packets.

## Hardware Pin Mapping (Default ESP32-S3)

| Sensor | Interface | Default Pin(s) | Notes |
|---|---|---|---|
| ADXL345 (3-axis accel) | I2C | `SDA = GPIO 8`, `SCL = GPIO 9` | `0x53` I2C address, `±16g`, `1600 Hz` ODR |
| SCT-013-005 (Current) | ADC | `GPIO 4` (`ADC1_CH3`) | Scaled with burden resistor + DC bias calibration |
| DS18B20 (Temperature) | 1-Wire | `GPIO 5` | 4.7 kΩ pull-up resistor to 3.3 V |
| Optical Tachometer | Interrupt | `GPIO 6` | Falling-edge pulse counter (`PULSES_PER_REV`) |

## Flashing Instructions

1. Install **Arduino IDE 2.x** (or PlatformIO) with **esp32 by Espressif Systems** board package.
2. Install libraries: `Adafruit ADXL345`, `Adafruit Unified Sensor`, `OneWire`, `DallasTemperature`.
3. Open `firmware/isps/main/montreal_vt_esp32s3.ino`, select your ESP32-S3 board and COM/tty port, and upload.
4. Close the Arduino Serial Monitor before connecting from the MONTREAL-VT dashboard (a serial port can only be held by one process at a time).

## Synthetic Test Sketches

### USB Serial dummy data

Open `main/montreal_vt_esp32s3_dummy.ino` and upload it to test the dashboard without sensors. It generates simulated readings at 100 Hz in the same NDJSON schema as the hardware sketch. Select the ESP32 serial port, set baud rate to `115200`, and set the dashboard sampling rate to `100 Hz`. Close Arduino Serial Monitor before connecting the dashboard.

### MQTT dummy data

Open `main/montreal_vt_esp32s3_mqtt.ino`, install the Arduino `PubSubClient` library, and set `WIFI_SSID`, `WIFI_PASSWORD`, `MQTT_HOST`, and (if needed) MQTT credentials and port before uploading. `MQTT_HOST` must be the broker's LAN-reachable IP address or hostname, not `localhost`. The sketch publishes generated JSON samples to `montreal-vt/esp32s3/telemetry` at 100 Hz; use an MQTT client subscribed to that topic to inspect messages.

The current dashboard live-acquisition backend consumes USB serial only; it does not subscribe to MQTT yet. The MQTT sketch can verify the ESP32-to-broker stream, but MQTT messages will not appear in the dashboard until MQTT subscriber support is added to the backend.
