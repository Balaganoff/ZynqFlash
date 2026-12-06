const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

const patch = fs.readFileSync(path.join(__dirname, '../buildroot/external/package/websdr/0010-support-external-54mhz-rx.patch'), 'utf8');
const additions = patch.split('\n').filter(line => line.startsWith('+')).map(line => line.slice(1)).join('\n');
const start = additions.indexOf('function audio_resample_fractional(');
const end = additions.indexOf('\n}', start);
assert.ok(start >= 0 && end > start);
const resampler = additions.slice(start, end + 2);

for (const outputRate of [44100, 48000, 96000]) {
    for (const channels of [1, 2]) {
        test(`fractional audio at ${outputRate} Hz, ${channels} channel(s)`, () => {
            const run = vm.runInNewContext(`(outputRate, audio_channels) => {
                ${resampler}
                let audio_fractional_phase = 0;
                let resample_last = 0;
                let resample_last2 = 0;
                const resample_output_buffer = [];
                const resample_output_buffer2 = [];
                const audio_resample_ratio = outputRate / 10546.875;
                let input = 0;
                let output = 0;
                let valid = true;
                for (let packet = 0; packet < 300; packet++) {
                    const frames = [512, 200, 1024][packet % 3];
                    const pcm = Array.from({length: frames * audio_channels}, (_, index) =>
                        Math.sin((input * audio_channels + index) / 30));
                    const count = audio_resample_fractional(pcm, pcm.length);
                    input += frames;
                    output += count;
                    valid &&= audio_fractional_phase >= 0 && audio_fractional_phase < 1;
                    valid &&= resample_output_buffer.slice(0, count).every(Number.isFinite);
                    if (audio_channels === 2)
                        valid &&= resample_output_buffer2.slice(0, count).every(Number.isFinite);
                }
                return {valid, error: output - input * audio_resample_ratio};
            }`);
            const counters = run(outputRate, channels);
            assert.ok(counters.valid);
            assert.ok(Math.abs(counters.error) < 1.0001);
        });
    }
}
