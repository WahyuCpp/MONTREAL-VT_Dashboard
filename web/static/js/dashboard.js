/**
 * MONTREAL-VT Dashboard Real-Time Visualizer
 * Plotly.js + WebSocket Client
 * Signal Processing, Machine & Bearing Parameter Configuration, and Envelope Analysis
 */

// Plotly layout configuration with dark engineering palette
const darkLayoutBase = {
    paper_bgcolor: 'rgba(30, 41, 59, 0.4)',
    plot_bgcolor: 'rgba(15, 23, 42, 0.8)',
    font: { family: '-apple-system, BlinkMacSystemFont, Segoe UI, Roboto', color: '#94a3b8', size: 10 },
    margin: { l: 45, r: 20, t: 25, b: 35 },
    xaxis: { gridcolor: '#334155', zerolinecolor: '#475569' },
    yaxis: { gridcolor: '#334155', zerolinecolor: '#475569' },
    legend: { orientation: 'h', y: 1.15, x: 0.1, font: { color: '#f8fafc', size: 10 } },
    showlegend: true
};

// Rolling trend history buffers and sampling configuration
const rawTrendConfig = (typeof window !== 'undefined' && window.MONITORING_TREND_CONFIG) || {};
const TREND_SETTINGS = {
    severityUpdateMs: (Number(rawTrendConfig.severity_update_interval_sec) || 1.0) * 1000,
    severityWindowMs: (Number(rawTrendConfig.severity_window_seconds) || 60.0) * 1000,
    currentUpdateMs: (Number(rawTrendConfig.current_update_interval_sec) || 1.0) * 1000,
    currentWindowMs: (Number(rawTrendConfig.current_window_seconds) || 10.0) * 1000,
    tempUpdateMs: (Number(rawTrendConfig.temperature_update_interval_sec) || 5.0) * 1000,
    tempWindowMs: (Number(rawTrendConfig.temperature_window_seconds) || 60.0) * 1000,
};

function createTrendState() {
    return { times: [], values: [], lastUpdateMs: null, sum: 0, count: 0 };
}

const severityTrend = createTrendState();
const currentTrend = createTrendState();
const tempTrend = createTrendState();

let isPaused = false;
let activeSourceMode = 'csv';
let liveStatusPollTimer = null;
let serialPortsPollTimer = null;
let ws = null;
let reconnectTimer = null;
let lastIngestedTimestamp = null;
let lastIngestedIndex = -1;

// Helper to safely format numbers without throwing TypeErrors
function safeFixed(val, digits = 2, fallback = '0.00') {
    if (val === null || val === undefined || isNaN(val) || !isFinite(val)) {
        return fallback;
    }
    return Number(val).toFixed(digits);
}

// Initialize Plotly Charts
function initPlots() {
    // 1. Time-Domain Plot
    const traceX = { x: [], y: [], name: 'Acc X', mode: 'lines', line: { color: '#38bdf8', width: 1.2 } };
    const traceY = { x: [], y: [], name: 'Acc Y', mode: 'lines', line: { color: '#4ade80', width: 1.2 } };
    const traceZ = { x: [], y: [], name: 'Acc Z', mode: 'lines', line: { color: '#f43f5e', width: 1.2 } };

    const layoutTime = {
        ...darkLayoutBase,
        xaxis: { ...darkLayoutBase.xaxis, title: { text: 'Time (ms)', font: { size: 10 } } },
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Acceleration (mm/s²)', font: { size: 10 } } }
    };
    Plotly.newPlot('plotTimeDomain', [traceX, traceY, traceZ], layoutTime, { responsive: true, displayModeBar: false });

    // 2. Frequency Spectrum Plot
    const traceFftX = { x: [], y: [], name: 'FFT X', mode: 'lines', line: { color: '#38bdf8', width: 1.2 } };
    const traceFftY = { x: [], y: [], name: 'FFT Y', mode: 'lines', line: { color: '#4ade80', width: 1.2 } };
    const traceFftZ = { x: [], y: [], name: 'FFT Z', mode: 'lines', line: { color: '#f43f5e', width: 1.2 } };

    const layoutFFT = {
        ...darkLayoutBase,
        xaxis: { ...darkLayoutBase.xaxis, range: [0, 500], title: { text: 'Frequency (Hz)', font: { size: 10 } } },
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Amplitude (mm/s²)', font: { size: 10 } } }
    };
    Plotly.newPlot('plotFFT', [traceFftX, traceFftY, traceFftZ], layoutFFT, { responsive: true, displayModeBar: false });

    // 3. Bearing envelope plots
    const emptyBearingLayout = (title, yTitle) => ({
        ...darkLayoutBase,
        showlegend: false,
        xaxis: { ...darkLayoutBase.xaxis, title: { text: title, font: { size: 10 } } },
        yaxis: { ...darkLayoutBase.yaxis, title: { text: yTitle, font: { size: 10 } } },
        annotations: [{
            text: 'No bearing-analysis data available yet',
            xref: 'paper', yref: 'paper', x: 0.5, y: 0.5,
            showarrow: false, font: { color: '#94a3b8', size: 11 }
        }]
    });
    Plotly.newPlot('plotBearingFiltered', [], emptyBearingLayout('Time (s)', 'Acceleration (m/s²)'), { responsive: true, displayModeBar: false });
    Plotly.newPlot('plotBearingEnvelope', [], emptyBearingLayout('Time (s)', 'Envelope (m/s²)'), { responsive: true, displayModeBar: false });
    Plotly.newPlot('plotBearingEnvelopeFFT', [], emptyBearingLayout('Frequency (Hz)', 'Amplitude (m/s²)'), { responsive: true, displayModeBar: false });

    // 4. Severity Trend Plot
    const traceSev = { x: [], y: [], name: 'Velocity RMS', mode: 'lines+markers', line: { color: '#38bdf8', width: 2 } };
    const layoutSev = {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.severityWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Velocity RMS (mm/s)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.71, y1: 0.71, line: { color: '#22c55e', dash: 'dot', width: 1 } },
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 1.80, y1: 1.80, line: { color: '#f59e0b', dash: 'dot', width: 1 } },
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 4.50, y1: 4.50, line: { color: '#ef4444', dash: 'dot', width: 1 } },
        ]
    };
    Plotly.newPlot('plotSeverity', [traceSev], layoutSev, { responsive: true, displayModeBar: false });

    // 5. Current Trend Plot
    const traceCurr = { x: [], y: [], name: 'Current', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#fbbf24', width: 2 } };
    const layoutCurr = {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.currentWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Current (A)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.5, y1: 0.5, line: { color: '#ef4444', dash: 'dot', width: 1 } }
        ]
    };
    Plotly.newPlot('plotCurrent', [traceCurr], layoutCurr, { responsive: true, displayModeBar: false });

    // 6. Temperature Trend Plot
    const traceTemp = { x: [], y: [], name: 'Temp', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#f87171', width: 2 } };
    const layoutTemp = {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.tempWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Temp (°C)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 70.0, y1: 70.0, line: { color: '#ef4444', dash: 'dot', width: 1 } }
        ]
    };
    Plotly.newPlot('plotTemperature', [traceTemp], layoutTemp, { responsive: true, displayModeBar: false });
}

// WebSocket Connection & Packet Processing
function connectWebSocket() {
    if (ws && (ws.readyState === WebSocket.OPEN || ws.readyState === WebSocket.CONNECTING)) {
        return;
    }

    const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
    const wsUrl = `${protocol}//${window.location.host}/ws/live`;

    ws = new WebSocket(wsUrl);

    ws.onopen = () => {
        console.log('[WebSocket] Connected to Montreal-VT monitoring stream.');
        const dbBadge = document.getElementById('navDbBadge');
        if (dbBadge && dbBadge.innerText.includes('Connecting')) {
            dbBadge.innerText = 'Stream: Live';
            dbBadge.style.color = '#38bdf8';
        }
        if (reconnectTimer) clearInterval(reconnectTimer);
    };

    ws.onmessage = (event) => {
        if (isPaused) return;
        try {
            const data = JSON.parse(event.data);
            handleDataPacket(data);
        } catch (e) {
            console.error('Failed to parse monitoring packet:', e);
        }
    };

    ws.onclose = () => {
        console.warn('[WebSocket] Closed. Fallback to polling and reconnecting in 2s...');
        scheduleReconnect();
    };

    ws.onerror = (err) => {
        console.error('[WebSocket] Error:', err);
        ws.close();
    };
}

function scheduleReconnect() {
    if (!reconnectTimer) {
        reconnectTimer = setInterval(() => {
            connectWebSocket();
            fetchLatestData();
        }, 1500);
    }
}

// REST Fallback fetch
async function fetchLatestData(force = false) {
    if (isPaused && !force) return;
    try {
        const res = await fetch('/api/data/latest');
        if (res.ok) {
            const data = await res.json();
            handleDataPacket(data);
        }
    } catch (e) {
        // quiet
    }
}

// Update UI with Data Packet
function handleDataPacket(data) {
    if (!data) return;

    // 1. Update KPI Values (independent of buffering vs analyzed state)
    const lr = data.latest_readings || {};
    document.getElementById('valAccX').innerText = safeFixed(lr.x, 3, '0.00');
    document.getElementById('valAccY').innerText = safeFixed(lr.y, 3, '0.00');
    document.getElementById('valAccZ').innerText = safeFixed(lr.z, 3, '9.81');

    const rms = data.rms || {};
    const aRmsTot = (rms.a_rms_total !== undefined && rms.a_rms_total !== null && !isNaN(rms.a_rms_total))
        ? Number(rms.a_rms_total)
        : 0.0;
    const vRmsTot = (rms.v_rms_total !== undefined && rms.v_rms_total !== null && !isNaN(rms.v_rms_total))
        ? Number(rms.v_rms_total)
        : 0.0;
    document.getElementById('valRmsTotal').innerText = safeFixed(aRmsTot, 3, '0.00');

    // Vibration Severity Indicator
    const cond = data.condition || {};
    const vibEval = cond.vibration_eval || {};
    const sevBadge = document.getElementById('severityBadge');
    if (sevBadge && vibEval.zone) {
        sevBadge.innerText = `${vibEval.zone}: ${vibEval.severity}`;
        sevBadge.style.background = `${vibEval.color}33`;
        sevBadge.style.color = vibEval.color;
        sevBadge.style.borderColor = vibEval.color;
    }

    // Current & Temperature
    const currVal = (lr.current !== undefined && lr.current !== null && !isNaN(lr.current)) ? Number(lr.current) : 0.42;
    document.getElementById('valCurrent').innerText = safeFixed(currVal, 2, '0.42');
    document.getElementById('valCurrentRms').innerText = safeFixed(currVal, 2, '0.42');

    const tempVal = (lr.temperature !== undefined && lr.temperature !== null && !isNaN(lr.temperature)) ? Number(lr.temperature) : 43.2;
    document.getElementById('valTemp').innerText = safeFixed(tempVal, 1, '43.2');

    // RPM & 1X Shaft Frequency
    const rpmVal = (lr.rpm !== undefined && lr.rpm !== null && !isNaN(lr.rpm)) ? Number(lr.rpm) : 1450.0;
    document.getElementById('valRpm').innerText = Math.round(rpmVal);
    document.getElementById('valShaftFreq').innerText = safeFixed(rpmVal / 60.0, 2, '24.17');

    // Header Badges
    const navFsBadge = document.getElementById('navFsBadge');
    if (navFsBadge && data.sampling_rate) {
        navFsBadge.innerText = `fs: ${Math.round(data.sampling_rate)} Hz`;
    }
    const navStateBadge = document.getElementById('navStateBadge');
    if (navStateBadge && cond.machine_state) {
        navStateBadge.innerText = cond.machine_state;
        if (cond.machine_state === 'WARNING') {
            navStateBadge.className = 'badge-custom badge-danger';
        } else if (cond.machine_state === 'STARTING') {
            navStateBadge.className = 'badge-custom badge-warning';
        } else {
            navStateBadge.className = 'badge-custom badge-healthy';
        }
    }

    // Header Info for plots
    const timeInfo = document.getElementById('timeDomainInfo');
    if (timeInfo) {
        timeInfo.innerText = `N: ${data.window_size || 1024} samples | fs: ${Math.round(data.sampling_rate || 1500)} Hz`;
    }
    const fftInfo = document.getElementById('fftInfo');
    if (fftInfo) {
        if (data.status === 'Buffering') {
            fftInfo.innerText = `Buffering: ${data.sample_count || 0}/16 samples collected...`;
        } else {
            fftInfo.innerText = `Δf: ${data.frequency_resolution || 1.46} Hz | Nyquist: ${data.nyquist_frequency || 750} Hz | Window: ${data.fft_window_function || 'Hann'}`;
        }
    }

    // 2. ML Prediction Badge
    const ml = data.ml_prediction || {};
    const mlBadge = document.getElementById('mlPredictionBadge');
    if (mlBadge) {
        const condName = ml.condition_name || (data.status === 'Buffering' ? 'Buffering' : 'Healthy');
        const predCode = ml.predicted_label || 'A';
        mlBadge.innerText = `${condName} (${predCode})`;
        if (predCode === 'A' || condName.toLowerCase() === 'healthy') {
            mlBadge.className = 'badge-custom badge-healthy';
        } else if (condName === 'Buffering') {
            mlBadge.className = 'badge-custom badge-info';
        } else {
            mlBadge.className = 'badge-custom badge-warning';
        }
    }
    document.getElementById('mlConfidence').innerText = `${safeFixed((ml.confidence || 0.95) * 100, 1, '95.0')}%`;
    document.getElementById('activeModelLabel').innerText = (ml.model_used || 'KNN').toUpperCase();

    // ML Probabilities breakdown bars
    renderMLProbabilities(ml.probabilities || {});

    // 3. Update Plots (Oscilloscope, FFT, and Rolling Trends)
    updatePlots(data, vRmsTot, currVal, tempVal);

    // 4. Update Characteristic Frequencies & Rule-Based Faults
    updateCharacteristicFrequencies(data.bearing_frequencies, data.electrical_frequencies);
    updatePotentialFaults(data.fault_analysis);

    // 5. Update Bearing Envelope Analysis Panel (Hilbert Demodulation)
    updateBearingEnvelopeAnalysis(data.bearing_envelope_analysis, data.bearing_frequencies);
    updateBearingPlots(data.bearing_envelope_analysis, data.bearing_frequencies);
}

// Render ML class probabilities
function renderMLProbabilities(probs) {
    const container = document.getElementById('mlProbBars');
    if (!container) return;

    const entries = Object.entries(probs || {});
    if (entries.length === 0) {
        container.innerHTML = '<div class="small text-muted">Awaiting probability estimates...</div>';
        return;
    }

    let html = '';
    for (const [cls, prob] of entries) {
        const pct = Math.round((Number(prob) || 0) * 100);
        const color = cls.toLowerCase() === 'healthy' ? '#22c55e' : '#f59e0b';
        html += `
            <div class="mb-1">
                <div class="d-flex justify-content-between small text-muted">
                    <span>${cls}</span>
                    <span>${pct}%</span>
                </div>
                <div class="progress" style="height: 5px; background: #0f172a;">
                    <div class="progress-bar" role="progressbar" style="width: ${pct}%; background-color: ${color};"></div>
                </div>
            </div>
        `;
    }
    container.innerHTML = html;
}

function buildTrendXAxis(times, windowMs) {
    const axis = {
        ...darkLayoutBase.xaxis,
        title: { text: 'Time', font: { size: 10 } },
        type: 'date',
        tickformat: '%H:%M:%S',
        nticks: 6,
    };
    if (times.length > 0) {
        const latestMs = times[times.length - 1].getTime();
        const earliestMs = times[0].getTime();
        const startMs = (latestMs - earliestMs) >= windowMs ? (latestMs - windowMs) : earliestMs;
        axis.range = [new Date(startMs), new Date(startMs + windowMs)];
    }
    return axis;
}

function recordTrendSample(trend, rawValue, nowMs, updateIntervalMs, windowMs) {
    const value = Number(rawValue);
    if (!Number.isFinite(value)) return false;

    trend.sum += value;
    trend.count += 1;

    if (trend.lastUpdateMs !== null && (nowMs - trend.lastUpdateMs) < updateIntervalMs) {
        return false;
    }

    const avgValue = trend.sum / trend.count;
    trend.sum = 0;
    trend.count = 0;
    trend.lastUpdateMs = nowMs;

    trend.times.push(new Date(nowMs));
    trend.values.push(avgValue);

    const cutoffMs = nowMs - windowMs;
    while (trend.times.length > 1 && trend.times[0].getTime() < cutoffMs) {
        trend.times.shift();
        trend.values.shift();
    }
    return true;
}

// Fast plot updating using Plotly.react
function updatePlots(data, velocityRms, currVal, tempVal, nowMs = Date.now()) {
    const wf = data.waveform || {};
    const fft = data.fft || {};

    const showX = document.getElementById('axisXToggle') ? document.getElementById('axisXToggle').checked : true;
    const showY = document.getElementById('axisYToggle') ? document.getElementById('axisYToggle').checked : true;
    const showZ = document.getElementById('axisZToggle') ? document.getElementById('axisZToggle').checked : true;

    // 1. Time-Domain oscilloscope update
    if (wf.x && wf.x.length > 0) {
        const fs = data.sampling_rate || 1500;
        const dtMs = 1000.0 / fs;
        const timeX = (wf.x || []).map((_, i) => (i * dtMs).toFixed(1));

        Plotly.react('plotTimeDomain', [
            { x: timeX, y: showX ? (wf.x || []) : [], name: 'Acc X', mode: 'lines', line: { color: '#38bdf8', width: 1.2 }, visible: showX },
            { x: timeX, y: showY ? (wf.y || []) : [], name: 'Acc Y', mode: 'lines', line: { color: '#4ade80', width: 1.2 }, visible: showY },
            { x: timeX, y: showZ ? (wf.z || []) : [], name: 'Acc Z', mode: 'lines', line: { color: '#f43f5e', width: 1.2 }, visible: showZ }
        ], {
            ...darkLayoutBase,
            xaxis: { ...darkLayoutBase.xaxis, title: { text: 'Time (ms)', font: { size: 10 } } },
            yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Acceleration (m/s²)', font: { size: 10 } } }
        }, { responsive: true, displayModeBar: false });
    }

    // 2. Frequency Spectrum update
    if (fft.frequency && fft.frequency.length > 0) {
        Plotly.react('plotFFT', [
            { x: fft.frequency || [], y: showX ? (fft.magnitude_x || []) : [], name: 'FFT X', mode: 'lines', line: { color: '#38bdf8', width: 1.2 }, visible: showX },
            { x: fft.frequency || [], y: showY ? (fft.magnitude_y || []) : [], name: 'FFT Y', mode: 'lines', line: { color: '#4ade80', width: 1.2 }, visible: showY },
            { x: fft.frequency || [], y: showZ ? (fft.magnitude_z || []) : [], name: 'FFT Z', mode: 'lines', line: { color: '#f43f5e', width: 1.2 }, visible: showZ }
        ], {
            ...darkLayoutBase,
            xaxis: { ...darkLayoutBase.xaxis, range: [0, Math.min(500, (data.nyquist_frequency || 750))], title: { text: 'Frequency (Hz)', font: { size: 10 } } },
            yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Amplitude (m/s²)', font: { size: 10 } } }
        }, { responsive: true, displayModeBar: false });
    }

    // 3. Trend plots: Sample and render each trend at its configured update period & window
    const currentTs = data.timestamp || '';
    const currentIndex = data.total_samples !== undefined ? data.total_samples : -1;
    const isNewData = data.has_measurements && (currentTs !== lastIngestedTimestamp || currentIndex !== lastIngestedIndex);

    if (isNewData && !isPaused) {
        lastIngestedTimestamp = currentTs;
        lastIngestedIndex = currentIndex;

        if (recordTrendSample(severityTrend, velocityRms, nowMs, TREND_SETTINGS.severityUpdateMs, TREND_SETTINGS.severityWindowMs)) {
            Plotly.react('plotSeverity', [
                { x: severityTrend.times.slice(), y: severityTrend.values.slice(), name: 'Velocity RMS', mode: 'lines+markers', line: { color: '#38bdf8', width: 2 } }
            ], {
                ...darkLayoutBase,
                margin: { l: 45, r: 15, t: 15, b: 30 },
                showlegend: false,
                xaxis: buildTrendXAxis(severityTrend.times, TREND_SETTINGS.severityWindowMs),
                yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Velocity RMS (mm/s)', font: { size: 10 } } },
                shapes: [
                    { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.71, y1: 0.71, line: { color: '#22c55e', dash: 'dot', width: 1 } },
                    { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 1.80, y1: 1.80, line: { color: '#f59e0b', dash: 'dot', width: 1 } },
                    { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 4.50, y1: 4.50, line: { color: '#ef4444', dash: 'dot', width: 1 } },
                ]
            }, { responsive: true, displayModeBar: false });
        }

        if (recordTrendSample(currentTrend, currVal, nowMs, TREND_SETTINGS.currentUpdateMs, TREND_SETTINGS.currentWindowMs)) {
            Plotly.react('plotCurrent', [
                { x: currentTrend.times.slice(), y: currentTrend.values.slice(), name: 'Current', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#fbbf24', width: 2 } }
            ], {
                ...darkLayoutBase,
                margin: { l: 45, r: 15, t: 15, b: 30 },
                showlegend: false,
                xaxis: buildTrendXAxis(currentTrend.times, TREND_SETTINGS.currentWindowMs),
                yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Current (A)', font: { size: 10 } } },
                shapes: [
                    { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.5, y1: 0.5, line: { color: '#ef4444', dash: 'dot', width: 1 } }
                ]
            }, { responsive: true, displayModeBar: false });
        }

        if (recordTrendSample(tempTrend, tempVal, nowMs, TREND_SETTINGS.tempUpdateMs, TREND_SETTINGS.tempWindowMs)) {
            Plotly.react('plotTemperature', [
                { x: tempTrend.times.slice(), y: tempTrend.values.slice(), name: 'Temp', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#f87171', width: 2 } }
            ], {
                ...darkLayoutBase,
                margin: { l: 45, r: 15, t: 15, b: 30 },
                showlegend: false,
                xaxis: buildTrendXAxis(tempTrend.times, TREND_SETTINGS.tempWindowMs),
                yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Temp (°C)', font: { size: 10 } } },
                shapes: [
                    { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 70.0, y1: 70.0, line: { color: '#ef4444', dash: 'dot', width: 1 } }
                ]
            }, { responsive: true, displayModeBar: false });
        }
    }
}

function updateBearingPlots(env, bearingFrequencies) {
    const status = env && env.status;
    const errorMessage = env && env.message
        ? env.message
        : (status === 'insufficient_data' ? 'Collecting enough vibration samples.'
            : 'Bearing envelope analysis is unavailable.');
    const plotOptions = { responsive: true, displayModeBar: false };
    const validValues = (values) => Array.isArray(values)
        && values.length >= 2
        && values.every((value) => typeof value === 'number' && Number.isFinite(value));
    const emptyLayout = (xTitle, yTitle, message) => ({
        ...darkLayoutBase,
        showlegend: false,
        xaxis: { ...darkLayoutBase.xaxis, title: { text: xTitle, font: { size: 10 } } },
        yaxis: { ...darkLayoutBase.yaxis, title: { text: yTitle, font: { size: 10 } } },
        annotations: [{
            text: message,
            xref: 'paper', yref: 'paper', x: 0.5, y: 0.5,
            showarrow: false, font: { color: '#94a3b8', size: 11 }
        }]
    });
    const updateInfo = (id, text) => {
        const element = document.getElementById(id);
        if (element) element.innerText = text;
    };
    const time = env && env.time_seconds;
    const hasTime = status === 'evaluated' && validValues(time);
    const filtered = env && env.filtered_signal;
    const envelope = env && env.envelope;
    const fs = Number(env && env.sampling_rate);
    const band = env && env.filter_band;

    if (hasTime && validValues(filtered) && filtered.length === time.length) {
        Plotly.react('plotBearingFiltered', [{
            x: time, y: filtered, name: 'Bandpass-filtered signal',
            mode: 'lines', line: { color: '#38bdf8', width: 1.2 }
        }], {
            ...darkLayoutBase,
            showlegend: false,
            xaxis: { ...darkLayoutBase.xaxis, title: { text: 'Time (s)', font: { size: 10 } } },
            yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Acceleration (m/s²)', font: { size: 10 } } }
        }, plotOptions);
        updateInfo('envFilteredInfo', `${filtered.length} samples | ${band ? `${band[0]}-${band[1]} Hz` : 'Bandpass'}`);
    } else {
        Plotly.react('plotBearingFiltered', [], emptyLayout('Time (s)', 'Acceleration (m/s²)', errorMessage), plotOptions);
        updateInfo('envFilteredInfo', 'Unavailable');
    }

    if (hasTime && validValues(envelope) && envelope.length === time.length) {
        Plotly.react('plotBearingEnvelope', [{
            x: time, y: envelope, name: 'Hilbert envelope',
            mode: 'lines', line: { color: '#4ade80', width: 1.2 }
        }], {
            ...darkLayoutBase,
            showlegend: false,
            xaxis: { ...darkLayoutBase.xaxis, title: { text: 'Time (s)', font: { size: 10 } } },
            yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Envelope (m/s²)', font: { size: 10 } } }
        }, plotOptions);
        updateInfo('envSignalInfo', `${envelope.length} samples | Hilbert magnitude`);
    } else {
        Plotly.react('plotBearingEnvelope', [], emptyLayout('Time (s)', 'Envelope (m/s²)', errorMessage), plotOptions);
        updateInfo('envSignalInfo', 'Unavailable');
    }

    const spectrum = env && env.envelope_spectrum;
    const frequencies = spectrum && spectrum.frequency;
    const magnitudes = spectrum && spectrum.magnitude;
    const nyquist = Number(env && env.nyquist_frequency);
    if (status === 'evaluated' && validValues(frequencies)
        && validValues(magnitudes) && frequencies.length === magnitudes.length) {
        const shapes = [];
        const annotations = [];
        const shaftFrequency = Number(bearingFrequencies && (bearingFrequencies.fr ?? bearingFrequencies.shaft_frequency_hz));
        const characteristicFrequencies = [
            ['BPFO', bearingFrequencies && bearingFrequencies.bpfo, '#fb7185'],
            ['BPFI', bearingFrequencies && bearingFrequencies.bpfi, '#fbbf24'],
            ['BSF', bearingFrequencies && bearingFrequencies.bsf, '#a78bfa'],
            ['FTF', bearingFrequencies && bearingFrequencies.ftf, '#2dd4bf']
        ];
        if (Number.isFinite(shaftFrequency) && shaftFrequency > 0 && Number.isFinite(nyquist) && nyquist > 0) {
            for (const [label, rawFrequency, color] of characteristicFrequencies) {
                const faultFrequency = Number(rawFrequency);
                if (!Number.isFinite(faultFrequency) || faultFrequency <= 0) continue;
                for (let harmonic = 1; harmonic <= 3; harmonic += 1) {
                    const markerFrequency = faultFrequency * harmonic;
                    if (markerFrequency >= nyquist) break;
                    shapes.push({
                        type: 'line', xref: 'x', yref: 'paper',
                        x0: markerFrequency, x1: markerFrequency, y0: 0, y1: 1,
                        line: { color, width: 1, dash: harmonic === 1 ? 'dot' : 'dash' }
                    });
                    annotations.push({
                        x: markerFrequency, y: 1, xref: 'x', yref: 'paper',
                        text: `${label} ${harmonic}x`, textangle: -90,
                        showarrow: false, xanchor: 'left', yanchor: 'top',
                        font: { color, size: 8 }
                    });
                }
            }
        }
        Plotly.react('plotBearingEnvelopeFFT', [{
            x: frequencies, y: magnitudes, name: 'Envelope FFT',
            mode: 'lines', line: { color: '#fbbf24', width: 1.3 }
        }], {
            ...darkLayoutBase,
            showlegend: false,
            shapes,
            annotations,
            xaxis: { ...darkLayoutBase.xaxis, range: [0, Number.isFinite(nyquist) && nyquist > 0 ? nyquist : frequencies[frequencies.length - 1]], title: { text: 'Frequency (Hz)', font: { size: 10 } } },
            yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Amplitude (m/s²)', font: { size: 10 } } }
        }, plotOptions);
        const frequencyResolution = Number.isFinite(fs) && fs > 0 && hasTime
            ? `${safeFixed(fs / time.length, 2)} Hz`
            : 'N/A';
        updateInfo('envFftInfo', `Δf: ${frequencyResolution} | ${shapes.length ? 'Fault orders marked' : 'No valid fault markers'}`);
    } else {
        const spectrumMessage = status === 'evaluated'
            ? 'Envelope FFT data is missing or invalid.'
            : errorMessage;
        Plotly.react('plotBearingEnvelopeFFT', [], emptyLayout('Frequency (Hz)', 'Amplitude (m/s²)', spectrumMessage), plotOptions);
        updateInfo('envFftInfo', 'Unavailable');
    }
}

// Characteristic Frequencies Update
function updateCharacteristicFrequencies(bf, ef) {
    if (!bf) return;
    const setFrequency = (id, value) => {
        const element = document.getElementById(id);
        if (element) element.innerText = value === undefined || value === null ? 'N/A' : safeFixed(value, 2);
    };
    const shaftFrequency = bf.fr ?? bf.shaft_frequency_hz;
    setFrequency('freq1x', shaftFrequency);
    setFrequency('freq2x', bf.harmonics?.['2x']);
    setFrequency('freq3x', bf.harmonics?.['3x']);
    setFrequency('freqBPFO', bf.bpfo);
    setFrequency('freqBPFI', bf.bpfi);
    setFrequency('freqBSF', bf.bsf);
    setFrequency('freqFTF', bf.ftf);

    const sourceLabel = bf.is_manual_override ? 'Manual' : 'Kinematic';
    const shaftSource = document.getElementById('source1x');
    if (shaftSource) shaftSource.innerText = bf.speed_source || 'Operating';
    const srcBpfo = document.getElementById('sourceBPFO');
    if (srcBpfo) srcBpfo.innerText = sourceLabel;
    const srcBpfi = document.getElementById('sourceBPFI');
    if (srcBpfi) srcBpfi.innerText = sourceLabel;

    if (ef && ef.pole_pass_frequency !== undefined && ef.pole_pass_frequency !== null) {
        const polePassFrequency = document.getElementById('freqPP');
        if (polePassFrequency) polePassFrequency.innerText = safeFixed(ef.pole_pass_frequency, 2);
    }
    const model = bf.model || bf.bearing_model;
    if (model) {
        const badge = document.getElementById('activeBearingModelBadge');
        if (badge) badge.innerText = model;
    }
}

// Potential Faults Table Update (Rule-Based Spectral Indications)
function updatePotentialFaults(fa) {
    const tableBody = document.getElementById('potentialFaultsTable');
    if (!tableBody) return;

    if (!fa) {
        tableBody.innerHTML = `
            <tr>
                <td>Spectral analysis unavailable</td>
                <td>No FFT analysis result was received</td>
                <td><span class="badge-custom badge-warning">Unavailable</span></td>
            </tr>
        `;
        return;
    }

    if (fa.status === 'Buffering') {
        tableBody.innerHTML = `
            <tr>
                <td>Buffering...</td>
                <td>Collecting window samples for spectral peak detection</td>
                <td><span class="badge-custom badge-info">Buffering</span></td>
            </tr>
        `;
        return;
    }

    if (fa.status !== 'Evaluated') {
        tableBody.innerHTML = `
            <tr>
                <td>FFT analysis unavailable</td>
                <td>${fa.message || (fa.status === 'Insufficient spectral data' ? 'Not enough valid FFT samples to evaluate spectral peaks' : `FFT data could not be evaluated (${fa.status || 'unknown status'})`)}</td>
                <td><span class="badge-custom badge-warning">Unavailable</span></td>
            </tr>
        `;
        return;
    }

    const faults = fa.potential_faults || [];
    if (faults.length === 0) {
        tableBody.innerHTML = `
            <tr>
                <td>None Detected</td>
                <td>Baseline spectral vibration levels within acceptable tolerances</td>
                <td><span class="badge-custom badge-healthy">Nominal</span></td>
            </tr>
        `;
        return;
    }

    let html = '';
    for (const f of faults) {
        let badgeClass = 'badge-info';
        if (f.status === 'High' || f.status === 'Strong indication') badgeClass = 'badge-danger';
        else if (f.status === 'Moderate' || f.status === 'Moderate indication') badgeClass = 'badge-warning';
        else if (f.status === 'Nominal') badgeClass = 'badge-healthy';

        html += `
            <tr>
                <td><strong>${f.fault}</strong></td>
                <td>${f.evidence}</td>
                <td><span class="badge-custom ${badgeClass}">${f.status}</span></td>
            </tr>
        `;
    }
    tableBody.innerHTML = html;
}

// NEW: Bearing Envelope Analysis Update (Hilbert Demodulation)
function updateBearingEnvelopeAnalysis(env, bearingFrequencies) {
    const components = [
        { key: 'bpfo', targetId: 'envTargetBPFO', detId: 'envDetBPFO', ampId: 'envAmpBPFO', harmId: 'envHarmBPFO', badgeId: 'envBadgeBPFO' },
        { key: 'bpfi', targetId: 'envTargetBPFI', detId: 'envDetBPFI', ampId: 'envAmpBPFI', harmId: 'envHarmBPFI', badgeId: 'envBadgeBPFI' },
        { key: 'bsf', targetId: 'envTargetBSF', detId: 'envDetBSF', ampId: 'envAmpBSF', harmId: 'envHarmBSF', badgeId: 'envBadgeBSF' },
        { key: 'ftf', targetId: 'envTargetFTF', detId: 'envDetFTF', ampId: 'envAmpFTF', harmId: 'envHarmFTF', badgeId: 'envBadgeFTF' },
    ];
    if (bearingFrequencies) {
        for (const comp of components) {
            const target = document.getElementById(comp.targetId);
            const frequency = bearingFrequencies[comp.key];
            if (target) target.innerText = frequency === undefined || frequency === null ? 'N/A' : safeFixed(frequency, 2);
        }
    }
    const overallBadge = document.getElementById('envOverallBadge');
    const filterBandText = document.getElementById('envFilterBand');
    const statusText = document.getElementById('envStatusText');
    if (filterBandText && env && env.filter_band) {
        filterBandText.innerText = `Bandpass: ${env.filter_band[0]} - ${env.filter_band[1]} Hz (Nyquist: ${env.nyquist_frequency || 'N/A'} Hz) | Hilbert-transform envelope`;
    }
    const clearComponentReadings = (label, badgeClass) => {
        for (const comp of components) {
            const detected = document.getElementById(comp.detId);
            const amplitude = document.getElementById(comp.ampId);
            const harmonics = document.getElementById(comp.harmId);
            const badge = document.getElementById(comp.badgeId);
            if (detected) detected.innerText = '-';
            if (amplitude) amplitude.innerText = '-';
            if (harmonics) harmonics.innerText = '-';
            if (badge) {
                badge.innerText = label;
                badge.className = `badge-custom ${badgeClass}`;
            }
        }
    };

    if (!env) {
        if (overallBadge) {
            overallBadge.innerText = 'Unavailable';
            overallBadge.className = 'badge-custom badge-warning';
        }
        if (statusText) statusText.innerText = 'Status: Analysis Unavailable';
        clearComponentReadings('Unavailable', 'badge-warning');
        return;
    }

    if (env.status === 'insufficient_data') {
        if (overallBadge) {
            overallBadge.innerText = 'Buffering';
            overallBadge.className = 'badge-custom badge-info';
        }
        if (statusText) statusText.innerText = 'Status: Buffering Samples';
        clearComponentReadings('Awaiting Data', 'badge-info');
        return;
    }

    if (env.status === 'invalid_filter_band') {
        if (overallBadge) {
            overallBadge.innerText = 'Bandwidth Limit';
            overallBadge.className = 'badge-custom badge-warning';
        }
        if (statusText) statusText.innerText = 'Status: Filter Band Exceeds Nyquist';
        clearComponentReadings('Unavailable', 'badge-warning');
        return;
    }
    if (env.status !== 'evaluated') {
        if (overallBadge) {
            overallBadge.innerText = 'Unavailable';
            overallBadge.className = 'badge-custom badge-warning';
        }
        if (statusText) statusText.innerText = 'Status: Analysis Unavailable';
        clearComponentReadings('Unavailable', 'badge-warning');
        return;
    }

    if (overallBadge) {
        if (env.overall_condition === 'Defect Indication') {
            overallBadge.innerText = 'Defect Indication';
            overallBadge.className = 'badge-custom badge-danger';
        } else {
            overallBadge.innerText = 'Nominal';
            overallBadge.className = 'badge-custom badge-healthy';
        }
    }

    if (statusText) statusText.innerText = 'Status: Evaluated';

    const b = env.bearings || {};

    for (const comp of components) {
        const item = b[comp.key] || {};
        const elTarget = document.getElementById(comp.targetId);
        const elDet = document.getElementById(comp.detId);
        const elAmp = document.getElementById(comp.ampId);
        const elHarm = document.getElementById(comp.harmId);
        const elBadge = document.getElementById(comp.badgeId);

        if (elTarget && !bearingFrequencies) {
            elTarget.innerText = item.expected_frequency_hz === undefined || item.expected_frequency_hz === null
                ? 'N/A'
                : safeFixed(item.expected_frequency_hz, 2);
        }
        if (elDet) elDet.innerText = item.detected_frequency_hz ? safeFixed(item.detected_frequency_hz, 2) : '-';
        if (elAmp) elAmp.innerText = item.amplitude ? `${safeFixed(item.amplitude, 4)} (prom: ${safeFixed(item.prominence, 4)})` : '-';

        if (elHarm) {
            if (item.harmonics && item.harmonics.length > 0) {
                elHarm.innerText = item.harmonics.map(h => `${h.order}X: ${safeFixed(h.detected_hz, 1)} Hz`).join(', ');
            } else {
                elHarm.innerText = '-';
            }
        }

        if (elBadge) {
            if (item.status === 'detected') {
                elBadge.innerText = `Detected (${item.confidence || 'mod'})`;
                elBadge.className = 'badge-custom badge-danger';
            } else if (item.status === 'not_configured') {
                elBadge.innerText = 'Unconfigured';
                elBadge.className = 'badge-custom badge-info';
            } else {
                elBadge.innerText = 'Not Detected';
                elBadge.className = 'badge-custom badge-healthy';
            }
        }
    }
}

function resetTrendState(trend) {
    trend.times.length = 0;
    trend.values.length = 0;
    trend.lastUpdateMs = null;
    trend.sum = 0;
    trend.count = 0;
}

// Reset Trend Buffers cleanly
function clearTrendBuffers() {
    resetTrendState(severityTrend);
    resetTrendState(currentTrend);
    resetTrendState(tempTrend);
    lastIngestedTimestamp = null;
    lastIngestedIndex = -1;

    // React with empty data to reset visual traces
    Plotly.react('plotSeverity', [{ x: [], y: [], name: 'Velocity RMS', mode: 'lines+markers', line: { color: '#38bdf8', width: 2 } }], {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.severityWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Velocity RMS (mm/s)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.71, y1: 0.71, line: { color: '#22c55e', dash: 'dot', width: 1 } },
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 1.80, y1: 1.80, line: { color: '#f59e0b', dash: 'dot', width: 1 } },
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 4.50, y1: 4.50, line: { color: '#ef4444', dash: 'dot', width: 1 } },
        ]
    }, { responsive: true, displayModeBar: false });

    Plotly.react('plotCurrent', [{ x: [], y: [], name: 'Current', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#fbbf24', width: 2 } }], {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.currentWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Current (A)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 0.5, y1: 0.5, line: { color: '#ef4444', dash: 'dot', width: 1 } }
        ]
    }, { responsive: true, displayModeBar: false });

    Plotly.react('plotTemperature', [{ x: [], y: [], name: 'Temp', mode: 'lines+markers', marker: { size: 4 }, line: { color: '#f87171', width: 2 } }], {
        ...darkLayoutBase,
        margin: { l: 45, r: 15, t: 15, b: 30 },
        showlegend: false,
        xaxis: buildTrendXAxis([], TREND_SETTINGS.tempWindowMs),
        yaxis: { ...darkLayoutBase.yaxis, title: { text: 'Temp (°C)', font: { size: 10 } } },
        shapes: [
            { type: 'line', x0: 0, x1: 1, xref: 'paper', y0: 70.0, y1: 70.0, line: { color: '#ef4444', dash: 'dot', width: 1 } }
        ]
    }, { responsive: true, displayModeBar: false });
}

function getSelectedSerialPort() {
    const portSelect = document.getElementById('serialPortSelect');
    const customInput = document.getElementById('serialPortCustom');
    if (!portSelect) return '';
    if (portSelect.value === '__custom__') {
        return customInput ? customInput.value.trim() : '';
    }
    return portSelect.value.trim();
}

function renderLiveStatusBanner(statusObj, overrideError = null) {
    const banner = document.getElementById('liveStatusBanner');
    const badge = document.getElementById('liveConnectionBadge');
    const summary = document.getElementById('liveTelemetrySummary');
    const errEl = document.getElementById('liveErrorText');
    if (!banner || !badge || !summary || !errEl) return;

    if (activeSourceMode !== 'live') {
        banner.style.display = 'none';
        return;
    }

    banner.style.display = 'block';
    const st = statusObj || {};
    const state = st.connection_state || 'disconnected';
    const portLabel = st.port || getSelectedSerialPort() || 'unselected';
    const baudLabel = st.baud_rate || (document.getElementById('baudRateSelect')?.value || '115200');

    const badgeMap = {
        connected: { text: st.is_paused ? 'Paused' : 'Connected', cls: st.is_paused ? 'badge-custom badge-warning' : 'badge-custom badge-healthy' },
        connecting: { text: 'Connecting...', cls: 'badge-custom badge-info' },
        reconnecting: { text: 'Reconnecting...', cls: 'badge-custom badge-warning' },
        error: { text: 'Error', cls: 'badge-custom badge-danger' },
        disconnected: { text: 'Disconnected', cls: 'badge-custom badge-info' },
    };
    const bInfo = badgeMap[state] || badgeMap.disconnected;
    badge.innerText = bInfo.text;
    badge.className = bInfo.cls;

    const samples = st.samples_emitted || 0;
    const malformed = st.malformed_packets || 0;
    summary.innerText = `Port: ${portLabel} | Baud: ${baudLabel} | Samples: ${samples} | Malformed: ${malformed}`;

    const errMsg = overrideError || st.last_error;
    if (errMsg) {
        errEl.innerText = errMsg;
        errEl.style.display = 'block';
    } else {
        errEl.innerText = '';
        errEl.style.display = 'none';
    }
}

async function refreshSerialPorts(preferredPort = null) {
    const portSelect = document.getElementById('serialPortSelect');
    const customInput = document.getElementById('serialPortCustom');
    const baudSelect = document.getElementById('baudRateSelect');
    const fsInput = document.getElementById('liveSamplingRateInput');
    const portMessage = document.getElementById('serialPortMessage');
    if (!portSelect) return;

    try {
        const res = await fetch('/api/live/ports');
        if (!res.ok) {
            throw new Error(`Port scan failed (HTTP ${res.status})`);
        }
        const data = await res.json();
        const prevVal = preferredPort !== null ? preferredPort : portSelect.value;
        const customVal = prevVal === '__custom__' && customInput ? customInput.value.trim() : '';

        portSelect.innerHTML = '';
        const ports = Array.isArray(data.ports) ? data.ports : [];
        if (ports.length === 0) {
            const emptyOpt = document.createElement('option');
            emptyOpt.value = '';
            emptyOpt.innerText = 'No serial ports detected';
            portSelect.appendChild(emptyOpt);
        } else {
            const promptOpt = document.createElement('option');
            promptOpt.value = '';
            promptOpt.innerText = 'Select serial port...';
            portSelect.appendChild(promptOpt);
            for (const p of ports) {
                const opt = document.createElement('option');
                opt.value = p.device;
                opt.innerText = p.description && p.description !== p.device ? `${p.device} (${p.description})` : p.device;
                portSelect.appendChild(opt);
            }
        }

        const customOpt = document.createElement('option');
        customOpt.value = '__custom__';
        customOpt.innerText = 'Custom port...';
        portSelect.appendChild(customOpt);

        const defaultPort = data.default_port || '';
        const targetPort = customVal || (prevVal && prevVal !== '__custom__' ? prevVal : '') || defaultPort;
        if (prevVal === '__custom__' && (!customVal || !ports.some(p => p.device === customVal))) {
            portSelect.value = '__custom__';
            if (customInput) customInput.style.display = 'inline-block';
        } else if (targetPort && Array.from(portSelect.options).some(o => o.value === targetPort)) {
            portSelect.value = targetPort;
            if (customInput) customInput.style.display = 'none';
        } else if (targetPort) {
            portSelect.value = '__custom__';
            if (customInput) {
                if (!customVal) customInput.value = targetPort;
                customInput.style.display = 'inline-block';
            }
        } else {
            portSelect.value = '';
            if (customInput) customInput.style.display = 'none';
        }

        if (portMessage) {
            portMessage.innerText = ports.length === 0
                ? 'No serial ports found on the dashboard host. Check the USB data cable and driver, then refresh.'
                : `Found ${ports.length} serial port${ports.length === 1 ? '' : 's'}. Select one, then click Connect & Start.`;
            portMessage.className = ports.length === 0 ? 'small text-warning' : 'small text-muted';
        }

        if (baudSelect && data.default_baud_rate && !baudSelect.dataset.userEdited) {
            baudSelect.value = String(data.default_baud_rate);
        }
        if (fsInput && data.default_sampling_rate && !fsInput.dataset.userEdited) {
            fsInput.value = String(data.default_sampling_rate);
        }
    } catch (e) {
        console.error('Failed to enumerate serial ports:', e);
        if (portMessage) {
            portMessage.innerText = `Could not read serial ports: ${e.message}`;
            portMessage.className = 'small text-danger';
        }
    }
}

async function refreshLiveStatus() {
    if (activeSourceMode !== 'live') return;
    try {
        const res = await fetch('/api/live/status');
        if (res.ok) {
            const st = await res.json();
            renderLiveStatusBanner(st);
        }
    } catch (e) {
        // quiet
    }
}

function updateSourceModeUI() {
    const isLive = activeSourceMode === 'live';
    const csvGroup = document.getElementById('csvControlsGroup');
    const csvSpeedDivider = document.getElementById('csvSpeedDivider');
    const csvSpeedGroup = document.getElementById('csvSpeedGroup');
    const liveGroup = document.getElementById('liveControlsGroup');
    const btnStart = document.getElementById('btnStart');
    const btnStop = document.getElementById('btnStop');

    if (csvGroup) csvGroup.style.display = isLive ? 'none' : 'flex';
    if (csvSpeedDivider) csvSpeedDivider.style.display = isLive ? 'none' : 'block';
    if (csvSpeedGroup) csvSpeedGroup.style.display = isLive ? 'none' : 'flex';
    if (liveGroup) liveGroup.style.display = isLive ? 'flex' : 'none';

    if (btnStart) btnStart.innerText = isLive ? '▶ Connect & Start' : '▶ Start Replay';
    if (btnStop) btnStop.innerText = isLive ? '⏹ Disconnect' : '⏹ Stop';

    if (isLive) {
        renderLiveStatusBanner({ connection_state: 'disconnected' });
        if (!liveStatusPollTimer) {
            liveStatusPollTimer = setInterval(refreshLiveStatus, 1500);
        }
        if (!serialPortsPollTimer) {
            serialPortsPollTimer = setInterval(() => refreshSerialPorts(), 3000);
        }
    } else {
        if (liveStatusPollTimer) {
            clearInterval(liveStatusPollTimer);
            liveStatusPollTimer = null;
        }
        if (serialPortsPollTimer) {
            clearInterval(serialPortsPollTimer);
            serialPortsPollTimer = null;
        }
        renderLiveStatusBanner(null);
    }
}

// Initialize Controls & Event Listeners
async function setupControls() {
    // Source Mode Switcher (CSV Replay vs Live ESP32 Serial)
    const sourceSelect = document.getElementById('sourceSelect');
    if (sourceSelect) {
        sourceSelect.addEventListener('change', async (e) => {
            const newMode = e.target.value;
            activeSourceMode = newMode;
            isPaused = false;
            clearTrendBuffers();
            document.getElementById('btnPause').style.display = 'inline-block';
            document.getElementById('btnResume').style.display = 'none';

            try {
                const res = await fetch('/api/control/source', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ source: newMode })
                });
                const payload = await res.json();
                updateSourceModeUI();
                if (newMode === 'live') {
                    await refreshSerialPorts(payload.live?.port || null);
                    renderLiveStatusBanner(payload.live || {});
                }
            } catch (err) {
                updateSourceModeUI();
                if (newMode === 'live') {
                    renderLiveStatusBanner({ connection_state: 'error' }, `Failed to switch source: ${err.message}`);
                }
            }
        });
    }

    const portSelect = document.getElementById('serialPortSelect');
    const customPortInput = document.getElementById('serialPortCustom');
    if (portSelect) {
        portSelect.addEventListener('change', () => {
            if (customPortInput) {
                customPortInput.style.display = portSelect.value === '__custom__' ? 'inline-block' : 'none';
            }
        });
    }
    const btnRefreshPorts = document.getElementById('btnRefreshPorts');
    if (btnRefreshPorts) {
        btnRefreshPorts.addEventListener('click', () => refreshSerialPorts());
    }
    const baudSelect = document.getElementById('baudRateSelect');
    if (baudSelect) {
        baudSelect.addEventListener('change', () => { baudSelect.dataset.userEdited = '1'; });
    }
    const fsInput = document.getElementById('liveSamplingRateInput');
    if (fsInput) {
        fsInput.addEventListener('change', () => { fsInput.dataset.userEdited = '1'; });
    }

    // Start / Pause / Resume / Stop / Reset Buttons
    document.getElementById('btnStart').addEventListener('click', async () => {
        if (activeSourceMode === 'live') {
            const port = getSelectedSerialPort();
            const baudRate = parseInt(document.getElementById('baudRateSelect').value, 10) || 115200;
            const samplingRate = parseFloat(document.getElementById('liveSamplingRateInput').value) || 1500.0;
            renderLiveStatusBanner({ connection_state: 'connecting', port, baud_rate: baudRate });
            try {
                const res = await fetch('/api/control/live', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ action: 'start', port, baud_rate: baudRate, sampling_rate: samplingRate })
                });
                const payload = await res.json();
                if (!res.ok) {
                    isPaused = true;
                    renderLiveStatusBanner({ connection_state: 'error', port, baud_rate: baudRate }, payload.detail || 'Failed to connect to ESP32.');
                    return;
                }
                isPaused = false;
                document.getElementById('btnPause').style.display = 'inline-block';
                document.getElementById('btnResume').style.display = 'none';
                renderLiveStatusBanner(payload.status || {});
            } catch (err) {
                isPaused = true;
                renderLiveStatusBanner({ connection_state: 'error', port, baud_rate: baudRate }, `Connection request failed: ${err.message}`);
            }
            return;
        }

        await fetch('/api/control/replay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'start' })
        });
        isPaused = false;
        document.getElementById('btnPause').style.display = 'inline-block';
        document.getElementById('btnResume').style.display = 'none';
    });

    document.getElementById('btnPause').addEventListener('click', async () => {
        const endpoint = activeSourceMode === 'live' ? '/api/control/live' : '/api/control/replay';
        await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'pause' })
        });
        isPaused = true;
        document.getElementById('btnPause').style.display = 'none';
        document.getElementById('btnResume').style.display = 'inline-block';
        if (activeSourceMode === 'live') await refreshLiveStatus();
    });

    document.getElementById('btnResume').addEventListener('click', async () => {
        const endpoint = activeSourceMode === 'live' ? '/api/control/live' : '/api/control/replay';
        await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'resume' })
        });
        isPaused = false;
        document.getElementById('btnPause').style.display = 'inline-block';
        document.getElementById('btnResume').style.display = 'none';
        if (activeSourceMode === 'live') await refreshLiveStatus();
    });

    document.getElementById('btnStop').addEventListener('click', async () => {
        const endpoint = activeSourceMode === 'live' ? '/api/control/live' : '/api/control/replay';
        await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'stop' })
        });
        isPaused = true;
        document.getElementById('btnPause').style.display = 'none';
        document.getElementById('btnResume').style.display = 'inline-block';
        if (activeSourceMode === 'live') await refreshLiveStatus();
        // Do NOT clear trend history on stop; preserve history for inspection
    });

    document.getElementById('btnReset').addEventListener('click', async () => {
        const endpoint = activeSourceMode === 'live' ? '/api/control/live' : '/api/control/replay';
        await fetch(endpoint, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'reset' })
        });
        isPaused = false;
        clearTrendBuffers();
        document.getElementById('btnPause').style.display = 'inline-block';
        document.getElementById('btnResume').style.display = 'none';
        if (activeSourceMode === 'live') await refreshLiveStatus();
    });

    // Speed Selector
    document.getElementById('speedSelect').addEventListener('change', async (e) => {
        await fetch('/api/control/replay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'speed', speed: e.target.value })
        });
    });

    // Loop Toggle
    document.getElementById('loopCheckbox').addEventListener('change', async (e) => {
        await fetch('/api/control/replay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'loop', loop: e.target.checked })
        });
    });

    // Window Size Selector
    document.getElementById('windowSizeSelect').addEventListener('change', async (e) => {
        const sz = parseInt(e.target.value);
        await fetch('/api/control/dsp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ window_size: sz })
        });
        document.getElementById('mlInputSize').innerText = sz;
    });

    // FFT Window Selector
    document.getElementById('fftWindowSelect').addEventListener('change', async (e) => {
        await fetch('/api/control/dsp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ fft_window: e.target.value })
        });
    });

    // ML Model Selector
    document.getElementById('mlModelSelect').addEventListener('change', async (e) => {
        await fetch('/api/control/dsp', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ml_model: e.target.value })
        });
    });

    // Dataset Selector: Reset trend buffers when switching datasets
    const datasetSelect = document.getElementById('datasetSelect');
    datasetSelect.addEventListener('change', async (e) => {
        if (!e.target.value) return;
        clearTrendBuffers();
        await fetch('/api/control/replay', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'load_dataset', file_path: e.target.value })
        });
        isPaused = false;
        document.getElementById('btnPause').style.display = 'inline-block';
        document.getElementById('btnResume').style.display = 'none';
    });

    // Populate Datasets Dropdown
    try {
        const res = await fetch('/api/datasets');
        if (res.ok) {
            const datasets = await res.json();
            datasetSelect.innerHTML = '';
            for (const d of datasets) {
                const opt = document.createElement('option');
                opt.value = d.file_path;
                opt.innerText = `${d.condition}: ${d.file_name}`;
                if (d.is_active) opt.selected = true;
                datasetSelect.appendChild(opt);
            }
        }
    } catch (e) {
        console.error('Failed to load datasets list:', e);
    }

    // Fetch Database Status for Navbar
    try {
        const stRes = await fetch('/api/status');
        if (stRes.ok) {
            const st = await stRes.json();
            const dbBadge = document.getElementById('navDbBadge');
            if (dbBadge && st.database) {
                dbBadge.innerText = `DB: ${st.database.db_type}`;
                dbBadge.style.color = st.database.is_mysql ? '#22c55e' : '#fbbf24';
            }
            if (st.machine && st.machine.machine_id) {
                const machBadge = document.getElementById('navMachineBadge');
                if (machBadge) machBadge.innerText = st.machine.machine_id;
            }
            if (st.active_source) {
                activeSourceMode = st.active_source;
                const srcSel = document.getElementById('sourceSelect');
                if (srcSel) srcSel.value = activeSourceMode;
                updateSourceModeUI();
                if (activeSourceMode === 'live') {
                    await refreshSerialPorts(st.live?.port || null);
                    renderLiveStatusBanner(st.live || {});
                }
            }
        }
    } catch (e) {}

    // Initialize Motor & Bearing Configuration Modal Controls
    setupMachineConfigModal();
}

// Machine & Bearing Configuration Modal Controller
async function setupMachineConfigModal() {
    const useManualCheck = document.getElementById('cfgUseManualFreqs');
    const geomContainer = document.getElementById('geometryFieldsContainer');
    const manualContainer = document.getElementById('manualFieldsContainer');
    const alertBox = document.getElementById('configAlertBox');

    // Toggle between kinematic geometry fields and manual override inputs
    if (useManualCheck) {
        useManualCheck.addEventListener('change', () => {
            if (useManualCheck.checked) {
                geomContainer.style.display = 'none';
                manualContainer.style.display = 'flex';
            } else {
                geomContainer.style.display = 'flex';
                manualContainer.style.display = 'none';
            }
            triggerPreviewCalculation();
        });
    }

    // Attach change/input listeners across all modal fields for real-time preview
    const fieldIds = [
        'cfgMachineId', 'cfgMachineName', 'cfgRatedRpm', 'cfgActualRpm',
        'cfgRatedPower', 'cfgSupplyFreq', 'cfgPoles', 'cfgRatedCurrent',
        'cfgBearingModel', 'cfgElementsN', 'cfgBallDiam', 'cfgPitchDiam',
        'cfgContactAngle', 'cfgEnvelopeFilterLow', 'cfgEnvelopeFilterHigh',
        'cfgManualBPFO', 'cfgManualBPFI', 'cfgManualBSF', 'cfgManualFTF'
    ];

    fieldIds.forEach(id => {
        const el = document.getElementById(id);
        if (el) {
            el.addEventListener('input', triggerPreviewCalculation);
            el.addEventListener('change', triggerPreviewCalculation);
        }
    });

    // Populate modal fields on load
    await loadActiveConfigIntoModal();

    // Save & Apply Configuration Button
    const btnSave = document.getElementById('btnSaveConfig');
    if (btnSave) {
        btnSave.addEventListener('click', async () => {
            const cfg = gatherModalConfigData();
            alertBox.style.display = 'none';

            try {
                const res = await fetch('/api/config/machine', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify(cfg)
                });
                const result = await res.json();

                if (!res.ok || !result.success) {
                    const errs = result.detail && result.detail.errors ? Object.values(result.detail.errors).join('<br>') : (result.detail || 'Validation error');
                    alertBox.innerHTML = `<strong>Error saving configuration:</strong><br>${errs}`;
                    alertBox.style.display = 'block';
                    return;
                }

                // Update navbar and dashboard UI
                const machBadge = document.getElementById('navMachineBadge');
                if (machBadge) machBadge.innerText = cfg.machine_id;

                if (result.calculations) {
                    updateCharacteristicFrequencies(result.calculations, null);
                }
                await fetchLatestData(true);

                // Close modal via Bootstrap modal instance
                const modalEl = document.getElementById('machineConfigModal');
                const modalInstance = bootstrap.Modal.getInstance(modalEl);
                if (modalInstance) modalInstance.hide();
            } catch (e) {
                alertBox.innerText = `Network or server error: ${e.message}`;
                alertBox.style.display = 'block';
            }
        });
    }

    // Reset Defaults Button
    const btnResetDefaults = document.getElementById('btnResetConfigDefaults');
    if (btnResetDefaults) {
        btnResetDefaults.addEventListener('click', () => {
            document.getElementById('cfgMachineId').value = 'MOTOR_001';
            document.getElementById('cfgMachineName').value = 'MONTREAL-VT Induction Motor Test Bench';
            document.getElementById('cfgRatedRpm').value = '1450';
            document.getElementById('cfgActualRpm').value = '';
            document.getElementById('cfgRatedPower').value = '0.75';
            document.getElementById('cfgSupplyFreq').value = '50.0';
            document.getElementById('cfgPoles').value = '4';
            document.getElementById('cfgRatedCurrent').value = '3.2';

            document.getElementById('cfgBearingModel').value = '6205-2RS';
            useManualCheck.checked = false;
            geomContainer.style.display = 'flex';
            manualContainer.style.display = 'none';
            document.getElementById('cfgElementsN').value = '9';
            document.getElementById('cfgBallDiam').value = '7.94';
            document.getElementById('cfgPitchDiam').value = '39.04';
            document.getElementById('cfgContactAngle').value = '0.0';
            document.getElementById('cfgEnvelopeFilterLow').value = '100';
            document.getElementById('cfgEnvelopeFilterHigh').value = '450';

            document.getElementById('cfgManualBPFO').value = '';
            document.getElementById('cfgManualBPFI').value = '';
            document.getElementById('cfgManualBSF').value = '';
            document.getElementById('cfgManualFTF').value = '';

            triggerPreviewCalculation();
        });
    }
}

// Read modal input values into config object
function gatherModalConfigData() {
    const useManual = document.getElementById('cfgUseManualFreqs').checked;
    const actualRpmVal = document.getElementById('cfgActualRpm').value.trim();

    return {
        machine_id: document.getElementById('cfgMachineId').value.trim() || 'MOTOR_001',
        machine_name: document.getElementById('cfgMachineName').value.trim() || 'Induction Motor',
        rated_speed_rpm: parseFloat(document.getElementById('cfgRatedRpm').value) || 1450.0,
        actual_speed_rpm: actualRpmVal ? parseFloat(actualRpmVal) : null,
        rated_power_kw: parseFloat(document.getElementById('cfgRatedPower').value) || 0.75,
        supply_frequency_hz: parseFloat(document.getElementById('cfgSupplyFreq').value) || 50.0,
        number_of_poles: parseInt(document.getElementById('cfgPoles').value) || 4,
        rated_current_a: parseFloat(document.getElementById('cfgRatedCurrent').value) || 3.2,
        bearing: {
            model: document.getElementById('cfgBearingModel').value.trim() || '6205-2RS',
            use_manual_frequencies: useManual,
            number_of_rolling_elements: parseInt(document.getElementById('cfgElementsN').value) || 9,
            ball_diameter: parseFloat(document.getElementById('cfgBallDiam').value) || 7.94,
            pitch_diameter: parseFloat(document.getElementById('cfgPitchDiam').value) || 39.04,
            contact_angle_deg: parseFloat(document.getElementById('cfgContactAngle').value) || 0.0,
            envelope_filter_low_hz: document.getElementById('cfgEnvelopeFilterLow').value.trim()
                ? parseFloat(document.getElementById('cfgEnvelopeFilterLow').value) : 100.0,
            envelope_filter_high_hz: document.getElementById('cfgEnvelopeFilterHigh').value.trim()
                ? parseFloat(document.getElementById('cfgEnvelopeFilterHigh').value) : 450.0,
            manual_bpfo: document.getElementById('cfgManualBPFO').value ? parseFloat(document.getElementById('cfgManualBPFO').value) : null,
            manual_bpfi: document.getElementById('cfgManualBPFI').value ? parseFloat(document.getElementById('cfgManualBPFI').value) : null,
            manual_bsf: document.getElementById('cfgManualBSF').value ? parseFloat(document.getElementById('cfgManualBSF').value) : null,
            manual_ftf: document.getElementById('cfgManualFTF').value ? parseFloat(document.getElementById('cfgManualFTF').value) : null,
        }
    };
}

// Fetch active configuration and populate modal fields
async function loadActiveConfigIntoModal() {
    try {
        const res = await fetch('/api/config/machine');
        if (!res.ok) return;
        const data = await res.json();
        const cfg = data.config || {};
        const b = cfg.bearing || {};

        document.getElementById('cfgMachineId').value = cfg.machine_id || 'MOTOR_001';
        document.getElementById('cfgMachineName').value = cfg.machine_name || '';
        document.getElementById('cfgRatedRpm').value = cfg.rated_speed_rpm || 1450;
        document.getElementById('cfgActualRpm').value = (cfg.actual_speed_rpm !== null && cfg.actual_speed_rpm !== undefined) ? cfg.actual_speed_rpm : '';
        document.getElementById('cfgRatedPower').value = cfg.rated_power_kw || 0.75;
        document.getElementById('cfgSupplyFreq').value = cfg.supply_frequency_hz || 50.0;
        document.getElementById('cfgPoles').value = cfg.number_of_poles || 4;
        document.getElementById('cfgRatedCurrent').value = cfg.rated_current_a || 3.2;

        document.getElementById('cfgBearingModel').value = b.model || '6205-2RS';
        const useManual = Boolean(b.use_manual_frequencies);
        document.getElementById('cfgUseManualFreqs').checked = useManual;

        document.getElementById('geometryFieldsContainer').style.display = useManual ? 'none' : 'flex';
        document.getElementById('manualFieldsContainer').style.display = useManual ? 'flex' : 'none';

        document.getElementById('cfgElementsN').value = b.number_of_rolling_elements || 9;
        document.getElementById('cfgBallDiam').value = b.ball_diameter || 7.94;
        document.getElementById('cfgPitchDiam').value = b.pitch_diameter || 39.04;
        document.getElementById('cfgContactAngle').value = b.contact_angle_deg !== undefined ? b.contact_angle_deg : 0.0;
        document.getElementById('cfgEnvelopeFilterLow').value = b.envelope_filter_low_hz ?? 100.0;
        document.getElementById('cfgEnvelopeFilterHigh').value = b.envelope_filter_high_hz ?? 450.0;

        document.getElementById('cfgManualBPFO').value = b.manual_bpfo || '';
        document.getElementById('cfgManualBPFI').value = b.manual_bpfi || '';
        document.getElementById('cfgManualBSF').value = b.manual_bsf || '';
        document.getElementById('cfgManualFTF').value = b.manual_ftf || '';

        triggerPreviewCalculation();
    } catch (e) {
        console.error('Error loading machine config into modal:', e);
    }
}

// Live preview calculation inside modal
let calcDebounceTimer = null;
function triggerPreviewCalculation() {
    if (calcDebounceTimer) clearTimeout(calcDebounceTimer);
    calcDebounceTimer = setTimeout(async () => {
        const cfg = gatherModalConfigData();
        const alertBox = document.getElementById('configAlertBox');

        try {
            const res = await fetch('/api/config/machine/calculate', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify(cfg)
            });
            const result = await res.json();

            if (!result.valid) {
                const errMsgs = Object.values(result.errors || {}).join('<br>');
                alertBox.innerHTML = `<strong>Configuration warning:</strong><br>${errMsgs}`;
                alertBox.style.display = 'block';
                return;
            }

            alertBox.style.display = 'none';
            const c = result.calculations || {};

            document.getElementById('previewSpeedSource').innerText = c.speed_source || 'Operating Speed';
            document.getElementById('previewRpm').innerText = `${c.operating_rpm || 1450.0} RPM`;

            const syncText = c.synchronous_speed_rpm ? `${c.synchronous_speed_rpm} RPM (${((c.slip || 0) * 100).toFixed(1)}% slip)` : 'N/A';
            document.getElementById('previewSync').innerText = syncText;

            const h = c.harmonics || {};
            document.getElementById('previewShaft').innerText = `${h['1x'] || 24.17} Hz (${h['2x'] || 48.3}, ${h['3x'] || 72.5})`;

            const bpfoStr = c.bpfo ? `${c.bpfo} Hz` : 'N/A';
            const bpfiStr = c.bpfi ? `${c.bpfi} Hz` : 'N/A';
            document.getElementById('previewBearing').innerText = `${bpfoStr} / ${bpfiStr}`;
        } catch (e) {
            // quiet
        }
    }, 150);
}

// On Page Load
document.addEventListener('DOMContentLoaded', () => {
    initPlots();
    setupControls();
    connectWebSocket();
    fetchLatestData();
});
