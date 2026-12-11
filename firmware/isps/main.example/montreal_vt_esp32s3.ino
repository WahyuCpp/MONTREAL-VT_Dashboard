/*
 * MONTREAL-VT ESP32-S3 Live Sensor Acquisition Firmware
 *
 * Emits one newline-delimited JSON (NDJSON) object per sample over USB Serial:
 * {"x":0.1234,"y":-0.0456,"z":9.8123,"current":0.452,"temperature":43.25,"rpm":1450.0,"ts_ms":123456}
 *
 * Sensors:
 *   - ADXL345 (I2C)     -> Triaxial acceleration (m/s^2)
 *   - SCT-013-005 (ADC) -> Motor RMS current (A)
 *   - DS18B20 (1-Wire)  -> Motor casing temperature (C)
 *   - Optical Tach      -> Shaft rotational speed (RPM)
 */

#include <Arduino.h>
#include <Wire.h>
#include <Adafruit_Sensor.h>
#include <Adafruit_ADXL345_U.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <math.h>

// ---------------- Configuration ----------------
static const uint32_t SERIAL_BAUD_RATE = 115200;
// Note: At 115200 baud (~11.5 KB/s) and ~100 bytes/line, practical NDJSON ceiling is ~100 Hz;
// raise SERIAL_BAUD_RATE to 921600 for higher-rate streaming (up to ~800-1000 Hz).
static const uint32_t SAMPLE_INTERVAL_US = 10000;  // 100 Hz default at 115200 baud

// Pin definitions (ESP32-S3 default mapping)
static const int I2C_SDA_PIN = 8;
static const int I2C_SCL_PIN = 9;
static const int CURRENT_ADC_PIN = 4;
static const int TEMP_ONEWIRE_PIN = 5;
static const int TACH_PIN = 6;

// Calibration constants
static const float ADC_VREF = 3.3f;
static const float ADC_MAX = 4095.0f;
static const float SCT013_AMPS_PER_VOLT = 5.0f;   // 5 A / 1 V for SCT-013-005
static const uint8_t PULSES_PER_REV = 1;
static const uint32_t TEMP_REFRESH_MS = 1000;
static const uint32_t RPM_WINDOW_MS = 500;

// ---------------- Sensor Objects ----------------
Adafruit_ADXL345_Unified accel = Adafruit_ADXL345_Unified(12345);
OneWire oneWire(TEMP_ONEWIRE_PIN);
DallasTemperature tempSensors(&oneWire);

// ---------------- Runtime State ----------------
bool adxlReady = false;
bool streamingEnabled = true;
uint32_t lastSampleUs = 0;
uint32_t lastTempMs = 0;
uint32_t lastRpmMs = 0;

float latestTempC = 0.0f;
float latestCurrentA = 0.0f;
float latestRpm = 0.0f;

volatile uint32_t tachPulseCount = 0;

// Running RMS accumulator for current ADC
double currentSqSum = 0.0;
uint32_t currentSamples = 0;
float currentDcOffsetV = 1.65f;

void IRAM_ATTR onTachPulse() {
    tachPulseCount++;
}

void handleSerialCommand(const String &cmd) {
    String trimmed = cmd;
    trimmed.trim();
    trimmed.toUpperCase();

    if (trimmed == "START") {
        streamingEnabled = true;
        Serial.printf("{\"event\":\"started\",\"ts_ms\":%lu}\n", millis());
    } else if (trimmed == "STOP") {
        streamingEnabled = false;
        Serial.printf("{\"event\":\"stopped\",\"ts_ms\":%lu}\n", millis());
    } else if (trimmed == "PING") {
        Serial.printf("{\"event\":\"pong\",\"ts_ms\":%lu}\n", millis());
    }
}

void setup() {
    Serial.begin(SERIAL_BAUD_RATE);
    delay(200);

    Wire.begin(I2C_SDA_PIN, I2C_SCL_PIN);
    if (accel.begin()) {
        accel.setRange(ADXL345_RANGE_16_G);
        accel.setDataRate(ADXL345_DATARATE_1600_HZ);
        adxlReady = true;
    } else {
        Serial.printf("{\"event\":\"error\",\"message\":\"ADXL345 not detected\",\"ts_ms\":%lu}\n", millis());
    }

    analogReadResolution(12);
    tempSensors.begin();
    tempSensors.setWaitForConversion(false);
    tempSensors.requestTemperatures();

    pinMode(TACH_PIN, INPUT_PULLUP);
    attachInterrupt(digitalPinToInterrupt(TACH_PIN), onTachPulse, FALLING);

    lastSampleUs = micros();
    lastTempMs = millis();
    lastRpmMs = millis();

    Serial.printf("{\"event\":\"ready\",\"baud\":%lu,\"ts_ms\":%lu}\n", SERIAL_BAUD_RATE, millis());
}

void loop() {
    // Handle optional host commands without blocking
    if (Serial.available() > 0) {
        String cmd = Serial.readStringUntil('\n');
        if (cmd.length() > 0) {
            handleSerialCommand(cmd);
        }
    }

    uint32_t nowMs = millis();

    // Periodic non-blocking DS18B20 temperature update
    if (nowMs - lastTempMs >= TEMP_REFRESH_MS) {
        float t = tempSensors.getTempCByIndex(0);
        if (t != DEVICE_DISCONNECTED_C && !isnan(t)) {
            latestTempC = t;
        }
        tempSensors.requestTemperatures();
        lastTempMs = nowMs;
    }

    // Periodic optical tachometer RPM calculation
    if (nowMs - lastRpmMs >= RPM_WINDOW_MS) {
        noInterrupts();
        uint32_t pulses = tachPulseCount;
        tachPulseCount = 0;
        interrupts();

        float elapsedSec = (nowMs - lastRpmMs) / 1000.0f;
        if (elapsedSec > 0.0f && PULSES_PER_REV > 0) {
            latestRpm = (pulses / (float)PULSES_PER_REV) * (60.0f / elapsedSec);
        }
        lastRpmMs = nowMs;
    }

    if (!streamingEnabled || !adxlReady) {
        return;
    }

    uint32_t nowUs = micros();
    if ((uint32_t)(nowUs - lastSampleUs) < SAMPLE_INTERVAL_US) {
        return;
    }
    lastSampleUs = nowUs;

    // Sample SCT-013-005 ADC and update short-window RMS estimate
    int rawAdc = analogRead(CURRENT_ADC_PIN);
    float voltage = ((float)rawAdc / ADC_MAX) * ADC_VREF;
    currentDcOffsetV = 0.995f * currentDcOffsetV + 0.005f * voltage;
    float acV = voltage - currentDcOffsetV;
    currentSqSum += (double)(acV * acV);
    currentSamples++;
    if (currentSamples >= 50) {
        float vRms = sqrt((float)(currentSqSum / (double)currentSamples));
        latestCurrentA = vRms * SCT013_AMPS_PER_VOLT;
        currentSqSum = 0.0;
        currentSamples = 0;
    }

    sensors_event_t event;
    accel.getEvent(&event);

    Serial.printf(
        "{\"x\":%.4f,\"y\":%.4f,\"z\":%.4f,\"current\":%.3f,\"temperature\":%.2f,\"rpm\":%.1f,\"ts_ms\":%lu}\n",
        event.acceleration.x,
        event.acceleration.y,
        event.acceleration.z,
        latestCurrentA,
        latestTempC,
        latestRpm,
        nowMs
    );
}
