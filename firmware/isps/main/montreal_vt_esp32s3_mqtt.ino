/*
 * MONTREAL-VT ESP32-S3 synthetic telemetry over MQTT.
 *
 * Generates the same simulated sensor fields as the dummy serial sketch and
 * publishes one JSON object per message. Configure Wi-Fi and broker settings
 * below before uploading. The broker must be reachable from the ESP32's Wi-Fi
 * network; do not use "localhost" as the broker host.
 *
 * Arduino library required: PubSubClient by Nick O'Leary.
 */

#include <Arduino.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <esp_system.h>
#include <math.h>
#include <stdio.h>
#include <string.h>

// Set these locally; do not commit real credentials.
static const char *WIFI_SSID = "YOUR_WIFI_SSID";
static const char *WIFI_PASSWORD = "YOUR_WIFI_PASSWORD";
static const char *MQTT_HOST = "YOUR_MQTT_BROKER_HOST";
static const uint16_t MQTT_PORT = 1883;
static const char *MQTT_USERNAME = "";
static const char *MQTT_PASSWORD = "";
static const char *MQTT_TOPIC = "montreal-vt/esp32s3/telemetry";

static const uint32_t SAMPLE_INTERVAL_MS = 10;  // 100 Hz
static const uint32_t RECONNECT_INTERVAL_MS = 5000;

WiFiClient wifiClient;
PubSubClient mqttClient(wifiClient);

uint32_t lastPublishMs = 0;
uint32_t lastMqttReconnectAttemptMs = 0;
uint32_t lastWifiReconnectAttemptMs = 0;
bool wasConnected = false;

bool credentialsAreConfigured() {
    return strcmp(WIFI_SSID, "YOUR_WIFI_SSID") != 0 &&
           strcmp(WIFI_PASSWORD, "YOUR_WIFI_PASSWORD") != 0 &&
           strcmp(MQTT_HOST, "YOUR_MQTT_BROKER_HOST") != 0;
}

void connectToMqtt() {
    if (WiFi.status() != WL_CONNECTED || mqttClient.connected()) {
        return;
    }

    const uint32_t now = millis();
    if (static_cast<uint32_t>(now - lastMqttReconnectAttemptMs) < RECONNECT_INTERVAL_MS) {
        return;
    }
    lastMqttReconnectAttemptMs = now;

    char clientId[40];
    snprintf(
        clientId,
        sizeof(clientId),
        "montreal-vt-%08lx",
        static_cast<unsigned long>(ESP.getEfuseMac() & 0xFFFFFFFF)
    );

    bool connected;
    if (MQTT_USERNAME[0] != '\0') {
        connected = mqttClient.connect(clientId, MQTT_USERNAME, MQTT_PASSWORD);
    } else {
        connected = mqttClient.connect(clientId);
    }

    if (connected) {
        Serial.printf("MQTT connected; publishing to %s\n", MQTT_TOPIC);
    } else {
        Serial.printf("MQTT connection failed, state=%d\n", mqttClient.state());
    }
}

void publishSyntheticSample(uint32_t nowMs) {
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

    char payload[192];
    const int payloadLength = snprintf(
        payload,
        sizeof(payload),
        "{\"x\":%.4f,\"y\":%.4f,\"z\":%.4f,\"current\":%.3f,"
        "\"temperature\":%.2f,\"rpm\":%.1f,\"ts_ms\":%lu,\"mode\":\"dummy\"}",
        x,
        y,
        z,
        current,
        temperature,
        rpm,
        static_cast<unsigned long>(nowMs)
    );

    if (payloadLength <= 0 || static_cast<size_t>(payloadLength) >= sizeof(payload)) {
        Serial.println("MQTT sample serialization failed.");
        return;
    }

    if (!mqttClient.publish(MQTT_TOPIC, payload, false)) {
        Serial.println("MQTT publish failed.");
    }
}

void setup() {
    Serial.begin(115200);
    delay(200);

    if (!credentialsAreConfigured()) {
        Serial.println("Configure Wi-Fi credentials and MQTT_HOST before uploading.");
        return;
    }

    WiFi.mode(WIFI_STA);
    WiFi.setAutoReconnect(true);
    WiFi.begin(WIFI_SSID, WIFI_PASSWORD);
    mqttClient.setServer(MQTT_HOST, MQTT_PORT);
    mqttClient.setKeepAlive(30);
    mqttClient.setBufferSize(256);

    Serial.printf("Connecting to Wi-Fi %s\n", WIFI_SSID);
    lastPublishMs = millis();
}

void loop() {
    if (!credentialsAreConfigured()) {
        delay(1000);
        return;
    }

    if (WiFi.status() != WL_CONNECTED) {
        if (wasConnected) {
            Serial.println("Wi-Fi disconnected; reconnecting.");
            wasConnected = false;
        }
        const uint32_t now = millis();
        if (static_cast<uint32_t>(now - lastWifiReconnectAttemptMs) >= RECONNECT_INTERVAL_MS) {
            lastWifiReconnectAttemptMs = now;
            WiFi.reconnect();
        }
        return;
    }
    if (!wasConnected) {
        Serial.printf("Wi-Fi connected; IP=%s\n", WiFi.localIP().toString().c_str());
    }
    wasConnected = true;

    connectToMqtt();
    mqttClient.loop();

    if (!mqttClient.connected()) {
        return;
    }

    const uint32_t now = millis();
    if (static_cast<uint32_t>(now - lastPublishMs) >= SAMPLE_INTERVAL_MS) {
        lastPublishMs = now;
        publishSyntheticSample(now);
    }
}
