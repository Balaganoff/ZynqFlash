const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const directory = __dirname;
const crypto = require('node:crypto');
const path = require('node:path');
const asset = path.join(directory, '..', 'buildroot', 'external', 'package',
    'websdr', 'c2', 'zynqflash-c2-d3f6bbd456b58b95.js');
const source = fs.readFileSync(asset, 'utf8').replace(/\r\n/g, '\n');
assert.equal(crypto.createHash('sha256').update(source).digest('hex'),
    'd3f6bbd456b58b953ee0d22425af069cd0e211d96e2f7a84e6b6babc10aa92ef');
const env = {
    Float32Array, Math, window: {},
    audio_prepare: (...args) => args,
    audio_rate: rate => rate,
    audio_connect: reconnect => reconnect,
    audio_input_rate: 10546.875,
    audio_output_rate: 48000
};
vm.runInNewContext(source, env);
assert.equal(env.window.zynqflashC2, 'c2-12k-fir-a2');
assert.deepEqual(env.audio_prepare(1, 2, 3, 4, 5), [1, 2, 3, 4, 5]);
env.audio_input_rate = 12000;
env.audio_output_rate = 12000;
assert.deepEqual(env.audio_prepare(1, 2, 3, 4, 5), [1, 2, 3, 4, 5]);
const FIR = env.AudioFractionalResampler;
env.audio_fractional_resampler = new FIR(12000, 48000, 1);
assert.equal(env.audio_rate(12000), 12000);
assert.equal(env.audio_fractional_resampler, null);
env.audio_fractional_resampler = new FIR(12000, 48000, 1);
assert.equal(env.audio_connect(true), true);
assert.equal(env.audio_fractional_resampler, null);
const inputRate = 12000;
const testFreq = [557,807,1307,2307,3307,3957,4500];
function capture(data, rate, channels, pattern) {
    const fir = new FIR(inputRate, rate, channels);
    const i=[],q=[];
    let at=0, step=0;
    while (at<data.length/channels) {
        const size=Math.min(pattern[step++%pattern.length],data.length/channels-at);
        const block=data.subarray(at*channels,(at+size)*channels);
        const half=new Float32Array(Math.ceil(size*rate/inputRate)+1);
        const other=new Float32Array(half.length);
        const n=fir.process(block,block.length,half,other);
        i.push(...half.subarray(0,n)); if(channels===2) q.push(...other.subarray(0,n));
        at+=size;
    }
    assert.equal(i.length,Math.ceil(data.length/channels*rate/inputRate));
    return {i,q};
}
function amplitude(samples,rate,frequency) {
    let a=0,b=0,w=0;
    for(let n=1000;n<samples.length;n++) {
        const window=.5-.5*Math.cos(2*Math.PI*(n-1000)/(samples.length-1000));
        const angle=2*Math.PI*frequency*n/rate;
        a+=window*samples[n]*Math.cos(angle);
        b+=window*samples[n]*Math.sin(angle);
        w+=window;
    }
    return 2*Math.hypot(a,b)/w;
}
for(const rate of [44100,48000]) {
    const gains=[];
    for(const f of testFreq) {
        const signal=Float32Array.from({length:12000},(_,n)=>Math.cos(2*Math.PI*f*n/inputRate));
        const measured=capture(signal,rate,1,[512]).i;
        gains.push(20*Math.log10(amplitude(measured,rate,f)));
    }
    assert.ok(Math.max(...gains)-Math.min(...gains)<.02);
    const dual=Float32Array.from({length:24014},(_,n)=> {
        const f=n%2?2131:1009;
        return Math.sin(2*Math.PI*f*Math.floor(n/2)/inputRate);
    });
    const irregular=capture(dual,rate,2,[1,7,512,29,1000,3]);
    const regular=capture(dual,rate,2,[512]);
    assert.deepEqual(irregular,regular);
    assert.ok(amplitude(irregular.i,rate,1009)>.999);
    assert.ok(amplitude(irregular.q,rate,2131)>.999);
    assert.ok(amplitude(irregular.i,rate,2131)<1e-5);
    assert.ok(amplitude(irregular.q,rate,1009)<1e-5);
    console.log(JSON.stringify({rate, frequencies:testFreq, response_db:gains, frames:irregular.i.length,
        packetIndependent:true,iqIsolation:true}));
}
