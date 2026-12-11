/*
 * MONTREAL-VT ESP32-S3 synthetic telemetry source.
 *
 * Generates simulated sensor readings and streams them as newline-delimited
 * JSON over USB Serial. No sensors or external Arduino libraries are needed.
 *
 * Configure the dashboard for the ESP32 serial port, 115200 baud, and a
 * nominal sampling rate of 100 Hz.
 */

#include <Arduino.h>
#include <esp_system.h>
#include <math.h>

static const uint32_t SERIAL_BAUD_RATE = 115200;
static const uint32_t SAMPLE_INTERVAL_US = 10000;  // 100 Hz

bool streamingEnabled = true;
uint32_t lastSampleUs = 0;

void handleSerialCommand(const String &cmd) {
    String trimmed = cmd;
    trimmed.trim();
    trimmed.toUpperCase();

    if (trimmed == "START") {
        streamingEnabled = true;
        Serial.printf("{\"event\":\"started\",\"ts_ms\":%lu}\n", static_cast<unsigned long>(millis()));
    } else if (trimmed == "STOP") {
        streamingEnabled = false;
        Serial.printf("{\"event\":\"stopped\",\"ts_ms\":%lu}\n", static_cast<unsigned long>(millis()));
    } else if (trimmed == "PING") {
        Serial.printf("{\"event\":\"pong\",\"ts_ms\":%lu}\n", static_cast<unsigned long>(millis()));
    }
}

void setup() {
    Serial.begin(SERIAL_BAUD_RATE);
    delay(200);
    lastSampleUs = micros();
    Serial.printf(
        "{\"event\":\"ready\",\"mode\":\"dummy\",\"baud\":%lu,\"sample_rate_hz\":100,\"ts_ms\":%lu}\n",
        static_cast<unsigned long>(SERIAL_BAUD_RATE),
        static_cast<unsigned long>(millis())
    );
}

void loop() {
    if (Serial.available() > 0) {
        handleSerialCommand(Serial.readStringUntil('\n'));
    }

    if (!streamingEnabled) {
        return;
    }

    const uint32_t nowUs = micros();
    if (static_cast<uint32_t>(nowUs - lastSampleUs) < SAMPLE_INTERVAL_US) {
        return;
    }
    lastSampleUs = nowUs;

    const uint32_t nowMs = millis();
    const float t = nowMs / 1000.0f;
    const float shaftPhase = 2.0f * PI * (1450.0f / 60.0f) * t;
    const float slowPhase = 2.0f * PI * 0.2f * t;
    const float noise = (static_cast<int32_t>(esp_random() % 2001) - 1000) / 100000.0f;

    const float x = 0.25f * sinf(shaftPhase) + 0.015f * sinf(2.0f * shaftPhase) + noise;
    const float y = 0.20f * cosf(shaftPhase + 0.35f) + noise;
    const float z = 9.81f + 0.12f * sinf(shaftPhase * 0.5f) + noise;
    const float current = 0.45f + 0.03f * sinf(slowPhase) + noise * 0.2f;
    const float temperature = 42.0f + 0.3f * sinf(slowPhase * 0.05f);
    const float rpm = 1450.0f + 8.0f * sinf(slowPhase);

    Serial.printf(
        "{\"x\":%.4f,\"y\":%.4f,\"z\":%.4f,\"current\":%.3f,"
        "\"temperature\":%.2f,\"rpm\":%.1f,\"ts_ms\":%lu}\n",
        x,
        y,
        z,
        current,
        temperature,
        rpm,
        static_cast<unsigned long>(nowMs)
    );
}
