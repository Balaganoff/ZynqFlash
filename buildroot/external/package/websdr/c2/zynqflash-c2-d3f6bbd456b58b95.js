// ZynqFlash C2: browser-only extension for the nominal 12 kHz stream.
var audio_fractional_resampler = null;

// Streaming fractional-rate FIR. Positions are in units of 1/outputRate
// input frames, so packet boundaries never round the output frame count.
function AudioFractionalResampler(inputRate, outputRate, channels)
{
    this.inputRate = inputRate;
    this.outputRate = outputRate;
    this.channels = channels;
    this.position = 0;
    this.taps = 96;
    this.phases = 256;
    this.history = new Float32Array((this.taps - 1) * channels);
    this.samples = new Float32Array(0);
    this.coefficients = new Float32Array((this.phases + 1) * this.taps);

    // At 12 kHz the cutoff is 5.58 kHz, above the 4.5 kHz
    // receive passband. Also allow an output rate below the input rate.
    const cutoff = 0.465 * Math.min(1, outputRate / inputRate);
    for (let phase = 0; phase <= this.phases; phase++) {
        const row = phase * this.taps;
        const center = this.taps / 2 - 1 + phase / this.phases;
        let sum = 0;
        for (let tap = 0; tap < this.taps; tap++) {
            const distance = tap - center;
            const angle = 2 * Math.PI * distance / this.taps;
            const window = 0.42 + 0.5 * Math.cos(angle) + 0.08 * Math.cos(2 * angle);
            const sinc = distance === 0 ? 2 * cutoff :
                Math.sin(2 * Math.PI * cutoff * distance) / (Math.PI * distance);
            this.coefficients[row + tap] = sinc * window;
            sum += this.coefficients[row + tap];
        }
        for (let tap = 0; tap < this.taps; tap++) {
            this.coefficients[row + tap] /= sum;
        }
    }
}

AudioFractionalResampler.prototype.process = function(data, length, output, outputQ)
{
    const channels = this.channels;
    const historyLength = this.history.length;
    const used = historyLength + length;
    if (this.samples.length < used) {
        this.samples = new Float32Array(used);
    }
    this.samples.set(this.history);
    this.samples.set(data.subarray(0, length), historyLength);

    const limit = length / channels * this.outputRate;
    let position = this.position;
    let count = 0;
    while (position < limit) {
        const time = position / this.outputRate;
        const index = Math.floor(time);
        const phase = (time - index) * this.phases;
        const row = Math.floor(phase) * this.taps;
        const mix = phase - Math.floor(phase);
        let sum = 0;
        let sumQ = 0;
        for (let tap = 0; tap < this.taps; tap++) {
            const low = this.coefficients[row + tap];
            const high = this.coefficients[row + this.taps + tap];
            const coefficient = low + (high - low) * mix;
            const offset = (index + tap) * channels;
            sum += coefficient * this.samples[offset];
            if (channels === 2) sumQ += coefficient * this.samples[offset + 1];
        }
        output[count] = sum;
        if (channels === 2) outputQ[count] = sumQ;
        count++;
        position += this.inputRate;
    }
    this.position = position - limit;
    this.history.set(this.samples.subarray(length, used));
    return count;
};

function zynqflashC2Prepare(data, data_len, seq, flags, smeter)
{
	var resample_new_decomp = resample_new && audio_compression && comp_lpf_taps_length;

	//console.log("audio_prepare :: "+data_len.toString());
	//console.log("data.len = "+data_len.toString());

	var dopush = function()
	{
		audio_prepared_buffers.push(audio_last_output_buffer);
		if (audio_channels == 2) audio_prepared_buffers2.push(audio_last_output_buffer2);
		audio_prepared_seq.push(seq);

		// delay changing LPF until point at which buffered audio changed
		// don't miss any SND_FLAG_LPF flags because dopush() isn't invoked for every call to audio_prepare()
		if (audio_change_LPF_latch) {
		   audio_change_LPF_latch = false;
			flags |= audio.SND_FLAG_LPF;
		}

		// don't miss any SND_FLAG_NEW_FREQ flags because dopush() isn't invoked for every call to audio_prepare()
		if (audio_change_freq_latch) {
		   audio_change_freq_latch = false;
			flags |= audio.SND_FLAG_NEW_FREQ;
		}
		
		// don't miss any SND_FLAG_SQUELCH_UI flags because dopush() isn't invoked for every call to audio_prepare()
		if (audio_change_sq_UI_latch) {
		   audio_change_sq_UI_latch = false;
			flags |= audio.SND_FLAG_SQUELCH_UI;
		}
		
		if (audio.cur_flags2) {
		   flags |= audio.cur_flags2;
		   audio.cur_flags2 = 0;
		}
		
		audio_prepared_flags.push(flags);

		audio_prepared_smeter.push(smeter);
		audio_last_output_offset = 0;
		audio_last_output_buffer = new Float32Array(audio_buffer_size);
		if (audio_channels == 2) audio_last_output_buffer2 = new Float32Array(audio_buffer_size);
		//if (audio_push_ct < 16) console.log('AUDIO push='+ audio_push_ct); audio_push_ct++;
	};

	var copy = function(d, di, s, si, len)
	{
		var i;
		for (i=0; i<len; i++) d[di+i] = s[si+i];
	};
	
	var idata, idata2, idata_length;
	if (data_len == 0) return;
	
	// --- Resampling ---
	
    if (audio_resample_ratio != 1 && audio_input_rate === 12000) {
        if (!audio_fractional_resampler || audio_fractional_resampler.channels !== audio_channels) {
            audio_fractional_resampler = new AudioFractionalResampler(audio_input_rate, audio_output_rate, audio_channels);
        }
        idata_length = audio_fractional_resampler.process(data, data_len, resample_output_buffer, resample_output_buffer2);
        idata = resample_output_buffer;
        idata2 = resample_output_buffer2;
    } else if (audio_resample_ratio != 1) {
	
		// setup LPF for rational resampler
		if (!resample_init1) {
			resample_taps_length = Math.round(4.0/audio_transition_bw);
			if (resample_taps_length%2 == 0) resample_taps_length++;	// number of symmetric FIR filter taps should be odd
			rational_resampler_get_lowpass_f(resample_taps, resample_taps_length, audio_interpolation, audio_decimation);
			//console.log("audio_resample_ratio "+audio_resample_ratio+" resample_taps_length "+resample_taps_length+" osize "+data_len+'/'+Math.round(data_len * audio_resample_ratio));
			//var middle=Math.floor(resample_taps_length/2); for(var i=middle; i<=middle+64; i++) console.log("tap"+i+": "+resample_taps[i]);
			//console.log('AUDIO INIT rational resampler: resample_taps_length='+ resample_taps_length);

			resample_init1 = true;
		}

		// Need a convolver-based LPF in two cases:
		//		1) filter high-frequency artifacts from using decompression with new resampler
		//			(built-in LPF of new resampler without compression is, by definition, sufficient)
		//		2) filter high-frequency artifacts from using old resampler (interpolator), independent of decompression
		//       (old resampler is currently used with IQ mode)
		// LPF must track passband in all cases via audio_recompute_LPF().
		// Use the firdes_lowpass_f() routine of the new resampler code to construct the filter for the convolver.
	
		if (!resample_init2 && resample_init1 && (resample_new_decomp || resample_old) && (audio_source != undefined)) {
			var lpf_taps, lpf_taps_length;
			
         audio_recompute_LPF(1);
         lpf_taps = comp_lpf_taps;
         lpf_taps_length = comp_lpf_taps_length;
			//console.log('AUDIO INIT convolver: resample_new_decomp='+ resample_new_decomp +' lpf_taps_length='+ lpf_taps_length);
			audio_convolver = audio_context.createConvolver();
			audio_convolver.normalize = false;
			audio_reload_convolver_buffer(lpf_taps, lpf_taps_length);
			
			// splice the convolver in-between the audio source and destination
			//console.log(audio_source);
			//console.log(audio_convolver);
			//console.log(audio_context);
			if (audio.d) console.log('AUDIO splice in convolver');
			audio_source.disconnect();
			audio_source.connect(audio_convolver);
		   audio_connect_destination(audio_convolver);
			
			if (kiwi_isFirefox()) {
				//audio_source.connect(audio_watchdog);
				audio_convolver.connect(audio_watchdog);
			}
			
			audio_convolver_running = true;

			resample_init2 = true;
		}

		if (resample_old) {
		
			// Our traditional linear interpolator.
			// Because this is an interpolator, and not a decimator, the post-LPF is only needed
			// to clean up the high-frequency junk left above the input passband (input sample rate).
			if (audio_channels == 2) {
            resample_output_size = Math.round(data_len/2 * audio_resample_ratio);
            var incr = 1.0 / audio_resample_ratio;
            var di = 0;
            var frac = 0;
            var xc, xc2, xl;
            for (i=0; i < resample_output_size; i++) {
            
               // new = cur*frac + last*(1-frac)  [0 <= frac <= 1]  i.e. incr = old/new
               // new = cur*frac + last - last*frac
               // new = (cur-last)*frac + last  [only one multiply]
               //assert(di < data_len);
               xc = data[di*2];
               xl = resample_last;
               resample_output_buffer[i] = (xc-xl)*frac + xl;
               xc2 = data[di*2+1];
               xl = resample_last2;
               resample_output_buffer2[i] = (xc2-xl)*frac + xl;
               frac += incr;
               if (frac >= 1) {
                  frac -= 1;
                  resample_last = xc;
                  resample_last2 = xc2;
                  di++;
               }
            }
            resample_last = xc;
            resample_last2 = xc2;
			} else {
            resample_output_size = Math.round(data_len * audio_resample_ratio);
            var incr = 1.0 / audio_resample_ratio;
            var di = 0;
            var frac = 0;
            var xc, xl;
            for (i=0; i < resample_output_size; i++) {
            
               // new = cur*frac + last*(1-frac)  [0 <= frac <= 1]  i.e. incr = old/new
               // new = cur*frac + last - last*frac
               // new = (cur-last)*frac + last  [only one multiply]
               //assert(di < data_len);
               xc = data[di];
               xl = resample_last;
               resample_output_buffer[i] = (xc-xl)*frac + xl;
               frac += incr;
               if (frac >= 1) {
                  frac -= 1;
                  resample_last = xc;
                  di++;
               }
            }
            resample_last = xc;
         }
		} else {
			if (resample_input_processed != 0) {
				var new_available = resample_input_available - resample_input_processed;
				copy(resample_input_buffer, 0, resample_input_buffer, resample_input_processed, new_available);
				resample_input_available = new_available;
				resample_input_processed = 0;
			}
			copy(resample_input_buffer, resample_input_available, data, 0, data_len);
			resample_input_available += data_len;
			
			if (audio_channels == 2) {
			   rational_resampler_cc(resample_input_buffer, resample_output_buffer, resample_output_buffer2, resample_input_available,
			      audio_interpolation, audio_decimation, resample_taps, resample_taps_length, resample_last_taps_delay);
			} else {
			   rational_resampler_ff(resample_input_buffer, resample_output_buffer, resample_input_available,
			      audio_interpolation, audio_decimation, resample_taps, resample_taps_length, resample_last_taps_delay);
			}
		}
		
		idata = resample_output_buffer;
		idata2 = resample_output_buffer2;
		idata_length = resample_output_size;
	} else {
		idata = data;
		idata_length = data_len;
	}
	
   if (flags & audio.SND_FLAG_LPF) {
      audio_change_LPF_latch = true;
   }

	// reduce latency during freq or mode change by trimming most recent buffers back to minimum
   if ((flags & audio.SND_FLAG_NEW_FREQ) || audio.trim_bufs) {
      audio_change_freq_latch = true;
      audio.trim_bufs = false;
      //console.log('NEW_FREQ audio_meas_dly_ena='+ audio_meas_dly_ena +' audio_meas_dly_start='+ audio_meas_dly_start);
      var len = audio_prepared_buffers.length;
      var min = audio_min_nbuf;
      var pop = (len > min)? (len - min) : 0;
      //if (audio_meas_dly_ena) console.log('AUDIO NEW_FREQ Qlen='+ len +' min='+ min +' pop='+ pop);

      while (audio_prepared_buffers.length > min) {
         audio_prepared_buffers.pop();
		   if (audio_channels == 2) audio_prepared_buffers2.pop();
         audio_prepared_seq.pop();
         audio_prepared_flags.pop();
         audio_prepared_smeter.pop();
      }
   }
	
   if (flags & audio.SND_FLAG_SQUELCH_UI) {
      audio_change_sq_UI_latch = true;
   }

    // Keep both channels aligned even when a packet spans playback buffers.
    for (let read = 0; read < idata_length;) {
        const count = Math.min(idata_length - read, audio_buffer_size - audio_last_output_offset);
        for (let i = 0; i < count; i++) {
            const write = audio_last_output_offset + i;
            audio_last_output_buffer[write] = idata[read + i] / 32768 * kiwi.volume_f;
            if (audio_channels === 2) {
                audio_last_output_buffer2[write] = idata2[read + i] / 32768 * kiwi.volume_f;
            }
        }
        read += count;
        audio_last_output_offset += count;
        if (audio_last_output_offset === audio_buffer_size) dopush();
    }

	if (audio_buffering) {
	   var enough_buffered = audio_prepared_buffers.length > audio_min_nbuf;
	   //console.log('BUFFERING eb='+ enough_buffered +' len='+ audio_prepared_buffers.length +' audio_started='+ audio_started);
	   if (enough_buffered) {
	      //console.log('AUDIO BUFFERING ('+ audio_min_nbuf +') complete');
		   audio_buffering = false;
		}
	}
}

(() => {
    const prepareC = audio_prepare;
    const rateC = audio_rate;
    const connectC = audio_connect;
    audio_prepare = function(data, length, seq, flags, smeter) {
        if (audio_input_rate !== 12000 || audio_output_rate === audio_input_rate)
            return prepareC(data, length, seq, flags, smeter);
        return zynqflashC2Prepare(data, length, seq, flags, smeter);
    };
    audio_rate = function(inputRate) {
        audio_fractional_resampler = null;
        return rateC(inputRate);
    };
    audio_connect = function(reconnect) {
        audio_fractional_resampler = null;
        return connectC(reconnect);
    };
    window.zynqflashC2 = 'c2-12k-fir-a2';
})();
