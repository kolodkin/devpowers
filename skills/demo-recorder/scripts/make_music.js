#!/usr/bin/env node
// Generate a soft, royalty-free background pad (warm chords + gentle pulse) as a WAV.
//
//   node make_music.js -d 45 -o music.wav [--bpm 92] [--mood calm|bright]
const fs = require('fs');

const SR = 44100;
const note = (m) => 440 * 2 ** ((m - 69) / 12);

// MIDI chords (I–vi–IV–V style, voiced low and open)
const PROGRESSIONS = {
  calm: [[48, 55, 64, 71], [45, 52, 60, 67], [41, 48, 57, 64], [43, 50, 59, 62]],
  bright: [[50, 57, 66, 69], [47, 54, 62, 66], [43, 50, 59, 62], [45, 52, 61, 64]],
};

function makeMusic({ duration = 30, output = 'music.wav', bpm = 92, mood = 'calm' } = {}) {
  const chords = PROGRESSIONS[mood];
  if (!chords) throw new Error(`unknown mood: ${mood}`);
  const nBar = Math.floor(((4 * 60) / bpm) * SR);
  const total = Math.floor(duration * SR);
  const xf = Math.floor(0.4 * SR); // crossfade between bars
  const beat = 60 / bpm / 2;
  const out = new Float64Array(total);
  const TAU = 2 * Math.PI;

  for (let bar = 0, pos = 0; pos < total; bar++, pos += nBar) {
    const ch = chords[bar % chords.length];
    const freqs = ch.map(note);
    const pulse = note(ch[0] + 24); // soft 8th-note pulse on the root, two octaves up
    for (let k = 0; k < nBar + xf && pos + k < total; k++) {
      const t = k / SR;
      let pad = 0;
      for (const f of freqs) {
        // three slightly detuned sines plus a quiet octave
        pad += (Math.sin(TAU * f * 0.997 * t) + Math.sin(TAU * f * t) + Math.sin(TAU * f * 1.003 * t)) / 3 +
          0.25 * Math.sin(TAU * f * 2 * t);
      }
      const env = Math.min(1, k / xf, (nBar + xf - k) / xf);
      const v = 0.8 * (pad / freqs.length) + 0.18 * Math.exp(-(t % beat) / 0.09) * Math.sin(TAU * pulse * t);
      out[pos + k] += v * env;
    }
  }

  // one-pole lowpass for warmth, then normalize
  let acc = 0;
  let peak = 1e-9;
  for (let k = 0; k < total; k++) {
    acc += 0.18 * (out[k] - acc);
    out[k] = acc;
    peak = Math.max(peak, Math.abs(acc));
  }

  const delay = Math.floor(0.012 * SR); // the right channel trails the left, for width
  const pcm = Buffer.alloc(44 + total * 4);
  pcm.write('RIFF', 0);
  pcm.writeUInt32LE(36 + total * 4, 4);
  pcm.write('WAVEfmt ', 8);
  pcm.writeUInt32LE(16, 16);
  pcm.writeUInt16LE(1, 20); // PCM
  pcm.writeUInt16LE(2, 22); // stereo
  pcm.writeUInt32LE(SR, 24);
  pcm.writeUInt32LE(SR * 4, 28);
  pcm.writeUInt16LE(4, 32);
  pcm.writeUInt16LE(16, 34);
  pcm.write('data', 36);
  pcm.writeUInt32LE(total * 4, 40);
  const sample = (k) => Math.round((out[(k + total) % total] / peak) * 0.8 * 32767);
  for (let k = 0; k < total; k++) {
    pcm.writeInt16LE(sample(k), 44 + k * 4);
    pcm.writeInt16LE(sample(k - delay), 46 + k * 4);
  }
  fs.writeFileSync(output, pcm);
  return output;
}

module.exports = { makeMusic };

if (require.main === module) {
  const argv = process.argv.slice(2);
  const opt = (names, dflt) => {
    const i = argv.findIndex((v) => names.includes(v));
    return i < 0 ? dflt : argv[i + 1];
  };
  console.log(makeMusic({ duration: Number(opt(['-d', '--duration'], 30)), output: opt(['-o', '--output'], 'music.wav'),
    bpm: Number(opt(['--bpm'], 92)), mood: opt(['--mood'], 'calm') }));
}
