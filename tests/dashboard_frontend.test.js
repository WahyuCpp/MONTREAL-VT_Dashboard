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
