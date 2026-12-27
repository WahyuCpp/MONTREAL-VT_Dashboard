const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const dashboardScript = fs.readFileSync(
    path.join(root, 'web', 'static', 'js', 'dashboard.js'),
    'utf8'
);
const dashboardStyles = fs.readFileSync(
    path.join(root, 'web', 'static', 'css', 'styles.css'),
    'utf8'
);
const dashboardTemplate = fs.readFileSync(
    path.join(root, 'web', 'templates', 'dashboard.html'),
    'utf8'
);

function loadDashboard(elements) {
    const plotCalls = [];
    const context = {
        document: {
            getElementById: (id) => elements[id] || null,
            addEventListener: () => {},
        },
        Plotly: {
            react: (...args) => plotCalls.push(args),
            newPlot: (...args) => plotCalls.push(args),
        },
        console,
    };
    vm.runInNewContext(dashboardScript, context);
    context.plotCalls = plotCalls;
    return context;
}

test('muted dashboard text is white without changing muted text elsewhere', () => {
    assert.match(dashboardStyles, /\.dashboard-page\s+\.small\.text-muted\s*\{\s*color:\s*#fff\s*!important;/);
    assert.doesNotMatch(dashboardStyles, /^\.text-muted[ \t]*\{\s*color:\s*#fff/m);
});

test('configuration calculations update the machine characteristics card', () => {
    const elements = Object.fromEntries(
        ['freq1x', 'freq2x', 'freq3x', 'freqBPFO', 'freqBPFI', 'freqBSF', 'freqFTF', 'source1x', 'activeBearingModelBadge']
            .map((id) => [id, { innerText: '' }])
    );
    const dashboard = loadDashboard(elements);

    dashboard.updateCharacteristicFrequencies({
        shaft_frequency_hz: 30,
        harmonics: { '2x': 60, '3x': 90 },
        bpfo: 85,
        bpfi: 155,
        bsf: 58,
        ftf: 10,
        bearing_model: 'TEST-6206',
        speed_source: 'Estimated from Rated Speed',
    }, { pole_pass_frequency: 7 });

    assert.equal(elements.freq1x.innerText, '30.00');
    assert.equal(elements.freq2x.innerText, '60.00');
    assert.equal(elements.freq3x.innerText, '90.00');
    assert.equal(elements.freqBPFO.innerText, '85.00');
    assert.equal(elements.freqBPFI.innerText, '155.00');
    assert.equal(elements.freqBSF.innerText, '58.00');
    assert.equal(elements.freqFTF.innerText, '10.00');
    assert.equal(elements.activeBearingModelBadge.innerText, 'TEST-6206');
});

test('initial spectral card uses an unavailable state until data arrives', () => {
    assert.match(dashboardTemplate, /Spectral analysis unavailable/);
    assert.doesNotMatch(dashboardTemplate, /Evaluating\.\.\./);
});

test('envelope plots render real signal arrays, spectrum, and configured bearing markers', () => {
    const dashboard = loadDashboard({});
    dashboard.updateBearingPlots({
        status: 'evaluated',
        sampling_rate: 1000,
        nyquist_frequency: 500,
        filter_band: [100, 400],
        time_seconds: [0, 0.001, 0.002],
        filtered_signal: [1, -1, 0.5],
        envelope: [1.1, 1.2, 0.8],
        envelope_spectrum: {
            frequency: [0, 100, 200, 300, 400, 500],
            magnitude: [0, 0.1, 0.2, 0.1, 0.05, 0],
        },
    }, { fr: 25, bpfo: 100, bpfi: 150, bsf: null, ftf: 10 });

    const calls = dashboard.plotCalls.filter(([name]) => name.startsWith('plotBearing'));
    assert.equal(calls.length, 3);
    assert.deepEqual(Array.from(calls[0][1][0].x), [0, 0.001, 0.002]);
    assert.deepEqual(Array.from(calls[0][1][0].y), [1, -1, 0.5]);
    assert.deepEqual(Array.from(calls[1][1][0].y), [1.1, 1.2, 0.8]);
    assert.deepEqual(Array.from(calls[2][1][0].x), [0, 100, 200, 300, 400, 500]);
    assert.ok(calls[2][2].shapes.some((shape) => shape.x0 === 100));
    assert.equal(calls[2][2].xaxis.title.text, 'Frequency (Hz)');
    assert.equal(calls[2][2].yaxis.title.text, 'Amplitude (m/s²)');
});

test('envelope plots clear stale traces and explain missing FFT data or invalid analysis', () => {
    const dashboard = loadDashboard({});
    dashboard.updateBearingPlots({
        status: 'evaluated',
        sampling_rate: 1000,
        nyquist_frequency: 500,
        time_seconds: [0, 0.001],
        filtered_signal: [1, -1],
        envelope: [1.1, 1.2],
        envelope_spectrum: { frequency: [], magnitude: [] },
    }, null);
    let fftCall = dashboard.plotCalls.at(-1);
    assert.equal(fftCall[0], 'plotBearingEnvelopeFFT');
    assert.equal(fftCall[1].length, 0);
    assert.match(fftCall[2].annotations[0].text, /missing or invalid/);
    assert.equal(fftCall[2].shapes, undefined);

    dashboard.updateBearingPlots({ status: 'invalid_filter_band', message: 'Filter exceeds Nyquist.' }, null);
    const latestCalls = dashboard.plotCalls.slice(-3);
    assert.ok(latestCalls.every((call) => call[1].length === 0));
    assert.ok(latestCalls.every((call) => call[2].annotations[0].text === 'Filter exceeds Nyquist.'));
});

test('envelope marker annotations are omitted when shaft speed is missing', () => {
    const dashboard = loadDashboard({});
    dashboard.updateBearingPlots({
        status: 'evaluated',
        sampling_rate: 1000,
        nyquist_frequency: 500,
        time_seconds: [0, 0.001],
        filtered_signal: [1, -1],
        envelope: [1.1, 1.2],
        envelope_spectrum: { frequency: [0, 500], magnitude: [0, 0] },
    }, { bpfo: 100, bpfi: 150, bsf: 50, ftf: 10 });

    const fftCall = dashboard.plotCalls.at(-1);
    assert.equal(fftCall[0], 'plotBearingEnvelopeFFT');
    assert.equal(fftCall[2].shapes.length, 0);
    assert.equal(fftCall[2].annotations.length, 0);
});

test('bearing analysis targets follow the active configuration while buffering', () => {
    const ids = [
        'envTargetBPFO', 'envTargetBPFI', 'envTargetBSF', 'envTargetFTF',
        'envDetBPFO', 'envAmpBPFO', 'envHarmBPFO', 'envBadgeBPFO',
        'envOverallBadge', 'envStatusText',
    ];
    const elements = Object.fromEntries(ids.map((id) => [id, { innerText: 'stale', className: '' }]));
    const dashboard = loadDashboard(elements);

    dashboard.updateBearingEnvelopeAnalysis(
        { status: 'insufficient_data' },
        { bpfo: 90, bpfi: 150, bsf: 60, ftf: 10 }
    );

    assert.equal(elements.envTargetBPFO.innerText, '90.00');
    assert.equal(elements.envTargetBPFI.innerText, '150.00');
    assert.equal(elements.envTargetBSF.innerText, '60.00');
    assert.equal(elements.envTargetFTF.innerText, '10.00');
    assert.equal(elements.envDetBPFO.innerText, '-');
    assert.equal(elements.envBadgeBPFO.innerText, 'Awaiting Data');
});

test('spectral cards render results and terminal unavailable states', () => {
    const table = { innerHTML: '' };
    const dashboard = loadDashboard({ potentialFaultsTable: table });

    dashboard.updatePotentialFaults({
        status: 'Evaluated',
        potential_faults: [{
            fault: '1x Shaft Frequency',
            evidence: 'Peak at 30 Hz',
            status: 'High',
        }],
    });
    assert.match(table.innerHTML, /Peak at 30 Hz/);
    assert.doesNotMatch(table.innerHTML, /Evaluating/);

    dashboard.updatePotentialFaults({
        status: 'Invalid spectral data',
        message: 'FFT arrays contain invalid values',
        potential_faults: [],
    });
    assert.match(table.innerHTML, /FFT analysis unavailable/);
    assert.match(table.innerHTML, /FFT arrays contain invalid values/);
    assert.doesNotMatch(table.innerHTML, /Evaluating|Buffering/);

    dashboard.updatePotentialFaults(null);
    assert.match(table.innerHTML, /No FFT analysis result was received/);
    assert.doesNotMatch(table.innerHTML, /Evaluating|Buffering/);
});

test('current and temperature trends sample at 1s/5s intervals and scale to 10s/1min date axes', () => {
    const dashboard = loadDashboard({});
    const baseMs = Date.UTC(2026, 11, 27, 12, 0, 0);

    // First packet at t=0s: all three trend plots render immediately
    dashboard.updatePlots(
        { has_measurements: true, timestamp: '2026-07-12 13:15:00.000', total_samples: 1 },
        0.5, 0.40, 42.0, baseMs
    );

    // Sub-second packet at t=0.5s: should accumulate without re-rendering current/temp/severity
    const callsBeforeSubsecond = dashboard.plotCalls.length;
    dashboard.updatePlots(
        { has_measurements: true, timestamp: '2026-07-12 13:15:00.050', total_samples: 2 },
        0.7, 0.60, 44.0, baseMs + 500
    );
    assert.equal(dashboard.plotCalls.length, callsBeforeSubsecond);

    // Packet at t=1.0s: current (1s) and severity (1s) update with averaged values; temperature (5s) does not
    dashboard.updatePlots(
        { has_measurements: true, timestamp: '2026-07-12 13:15:00.100', total_samples: 3 },
        0.9, 0.80, 46.0, baseMs + 1000
    );
    const currCall1s = dashboard.plotCalls.filter(([name]) => name === 'plotCurrent').at(-1);
    assert.equal(currCall1s[1][0].x.length, 2);
    assert.equal(currCall1s[1][0].y[1], 0.7); // average of 0.60 and 0.80
    assert.equal(currCall1s[2].xaxis.type, 'date');
    assert.equal(
        currCall1s[2].xaxis.range[1].getTime() - currCall1s[2].xaxis.range[0].getTime(),
        10000
    );
    assert.equal(dashboard.plotCalls.filter(([name]) => name === 'plotTemperature').length, 1);

    // Packet at t=5.0s: temperature updates with averaged value and 60s window
    dashboard.updatePlots(
        { has_measurements: true, timestamp: '2026-07-12 13:15:00.500', total_samples: 4 },
        0.6, 0.50, 48.0, baseMs + 5000
    );
    const tempCalls = dashboard.plotCalls.filter(([name]) => name === 'plotTemperature');
    assert.equal(tempCalls.length, 2);
    const tempCall5s = tempCalls.at(-1);
    assert.equal(tempCall5s[1][0].x.length, 2);
    assert.equal(tempCall5s[1][0].y[1], 46.0); // average of 44.0, 46.0, 48.0
    assert.equal(tempCall5s[2].xaxis.type, 'date');
    assert.equal(
        tempCall5s[2].xaxis.range[1].getTime() - tempCall5s[2].xaxis.range[0].getTime(),
        60000
    );

    // Packet at t=12.0s: current window prunes points older than 10s
    dashboard.updatePlots(
        { has_measurements: true, timestamp: '2026-07-12 13:15:01.200', total_samples: 5 },
        0.6, 0.55, 48.5, baseMs + 12000
    );
    const currCall12s = dashboard.plotCalls.filter(([name]) => name === 'plotCurrent').at(-1);
    assert.ok(currCall12s[1][0].x.every((dt) => dt.getTime() >= baseMs + 2000));

    // Reset clears trend buffers cleanly
    dashboard.clearTrendBuffers();
    const currReset = dashboard.plotCalls.filter(([name]) => name === 'plotCurrent').at(-1);
    assert.equal(currReset[1][0].x.length, 0);
});
