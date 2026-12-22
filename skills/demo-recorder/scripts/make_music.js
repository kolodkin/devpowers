#!/usr/bin/env node
// Generate soft, royalty-free background music as a WAV.
//
//   node make_music.js -d 45 -o music.wav [--mood calm|bright|ambient|lofi|bounce|steps] [--bpm 92]
const fs = require('fs');

const SR = 44100;
const TAU = 2 * Math.PI;
// MIDI note to Hz, as a table because it is read several times per sample
const NOTES = Float64Array.from({ length: 128 }, (_, m) => 440 * 2 ** ((m - 69) / 12));
const note = (m) => NOTES[m];

// Instruments: f in Hz, t seconds since the note began, d the note's length.
// pad: three slightly detuned sines plus a quiet octave
const pad = (f, t) => (Math.sin(TAU * f * 0.997 * t) + Math.sin(TAU * f * t) + Math.sin(TAU * f * 1.003 * t)) / 3 +
  0.25 * Math.sin(TAU * f * 2 * t);
const bell = (f, t) => Math.exp(-t / 1.2) * Math.sin(TAU * f * t + 1.5 * Math.exp(-t / 0.6) * Math.sin(TAU * 3.5 * f * t));
const epiano = (f, t, d) => Math.min(1, t / 0.01, (d - t) / 0.1) * Math.exp(-t / 1.4) *
  (Math.sin(TAU * f * t + 0.8 * Math.exp(-t / 0.3) * Math.sin(TAU * 2 * f * t)) + 0.3 * Math.sin(TAU * f * 1.004 * t)) / 1.3;
const bass = (f, t, d) => Math.min(1, t / 0.005, (d - t) / 0.03) * Math.exp(-t / 0.5) *
  (Math.sin(TAU * f * t) + 0.3 * Math.sin(TAU * 2 * f * t));
const marimba = (f, t) => Math.exp(-t / 0.16) * (Math.sin(TAU * f * t) + 0.35 * Math.exp(-t / 0.03) * Math.sin(TAU * 4 * f * t));
const kick = (t) => Math.exp(-t / 0.12) * Math.sin(TAU * (45 * t + 3 * (1 - Math.exp(-t / 0.04)))); // 120 Hz sweeping to 45
const hat = (t) => Math.exp(-t / 0.025) * (Math.random() - Math.random());
const snap = (t) => Math.exp(-t / 0.06) * (Math.random() - Math.random());

// fn(u, d) while t is inside a note that starts at s and lasts d, else silence
const at = (t, s, d, fn) => (t >= s && t < s + d ? fn(t - s, d) : 0);
const sum = (xs, fn) => xs.reduce((acc, x) => acc + fn(x), 0);

// shorthands for drum moods: an electric-piano chord, a bass note, one drum sound on several beats
const ep = (ch, t, s, d, g) => g * sum(ch, (m) => at(t, s, d, (u, dd) => epiano(note(m), u, dd)));
const bs = (m, t, s, d, g) => g * at(t, s, d, (u, dd) => bass(note(m), u, dd));
const hits = (t, q, beats, len, g, fn) => g * sum(beats, (b) => at(t, b * q, len * q, fn));

// warm chord with a soft 8th-note pulse on the root, two octaves up
const padPulse = (ch, t, q) => 0.8 * sum(ch, (m) => pad(note(m), t)) / ch.length +
  0.18 * Math.exp(-(t % (q / 2)) / 0.09) * Math.sin(TAU * note(ch[0] + 24) * t);

// drums need hard bar edges, and `drive` squashes their peaks so the rest of the mix is not left quiet.
// Bass, kick and drive are tuned so every mood is about as loud as calm, on headphones and on small speakers.
const DRUMS = { over: 0, fade: 0, drive: 3 };
// the marimba line of `steps`, per bar: [beat, MIDI note]
const STEPS_TUNE = [[[0, 76], [1.5, 72], [2.5, 74]], [[0, 77], [1.5, 74], [3, 72]], [[0, 74], [1, 71], [2.5, 67]], [[0, 72], [1.5, 76], [2.5, 79]]];

// A mood is MIDI chords, one per bar, and bar(chord, t, q, barIndex): the bar's sound at t seconds in,
// q being one beat. Bars overlap by `over` seconds and fade in and out over `fade`.
const MOODS = {
  // I–vi–IV–V style, voiced low and open
  calm: { chords: [[48, 55, 64, 71], [45, 52, 60, 67], [41, 48, 57, 64], [43, 50, 59, 62]], bar: padPulse },
  bright: { chords: [[50, 57, 66, 69], [47, 54, 62, 66], [43, 50, 59, 62], [45, 52, 61, 64]], bar: padPulse },
  // slow evolving pad over a sub octave, sparse bells, no rhythm
  ambient: {
    chords: [[41, 48, 57, 64], [45, 52, 60, 67], [48, 55, 64, 71], [40, 47, 55, 62]], bpm: 60, over: 1, fade: 1,
    bar: (ch, t, q, i) => 0.8 * sum(ch, (m) => pad(note(m), t)) / ch.length + 0.25 * pad(note(ch[0] - 12), t) +
      0.12 * at(t, q, 9, (u) => bell(note(ch[3] + 12), u)) +
      0.07 * at(t, (2.5 + (i % 2)) * q, 9, (u) => bell(note(ch[2] + 24), u)),
  },
  // jazzy electric-piano chords, lazy kick, soft late hats
  lofi: {
    chords: [[50, 57, 60, 64, 65], [43, 53, 57, 59, 64], [48, 55, 59, 62, 64], [45, 52, 55, 59, 60]],
    ...DRUMS, bpm: 74, lowpass: 0.25,
    bar: (ch, t, q) => ep(ch, t, 0, 2.4 * q, 0.2) + ep(ch.slice(1), t, 2.5 * q, 1.5 * q, 0.15) +
      bs(ch[0] - 12, t, 0, 2 * q, 0.3) + 0.63 * at(t, 0, q, kick) + 0.49 * at(t, 2.5 * q, q, kick) +
      hits(t, q, [0.58, 1.58, 2.58, 3.58], 0.3, 0.12, hat) + hits(t, q, [1, 3], 0.3, 0.2, hat),
  },
  // marimba skipping in 3-3-2 over a held chord, shaker, soft kick
  bounce: {
    chords: [[48, 55, 60, 64], [45, 52, 57, 60], [41, 48, 53, 57], [43, 50, 55, 59]],
    ...DRUMS, drive: 2.3, bpm: 112, lowpass: 0.5,
    bar: (ch, t, q) => ep(ch, t, 0, 4 * q, 0.1) +
      0.3 * sum([[0, 2], [0.75, 3], [1.5, 1], [2.5, 3], [3.25, 2]], ([b, n]) => at(t, b * q, q, (u) => marimba(note(ch[n] + 12), u))) +
      bs(ch[0] - 12, t, 0, 1.5 * q, 0.28) + bs(ch[0] - 12, t, 2.5 * q, q, 0.22) +
      hits(t, q, [0, 2], 1, 0.49, kick) + hits(t, q, [3.5], 0.5, 0.28, kick) +
      hits(t, q, [0, 0.25, 0.75, 1, 1.25, 1.75, 2, 2.25, 2.75, 3, 3.25, 3.75], 0.2, 0.04, hat) +
      hits(t, q, [0.5, 1.5, 2.5, 3.5], 0.2, 0.09, hat),
  },
  // walking bass, offbeat electric-piano chords, a marimba tune on top
  steps: {
    chords: [[45, 52, 55, 60], [50, 53, 57, 60], [43, 50, 55, 59], [48, 52, 55, 59]],
    ...DRUMS, drive: 2, bpm: 116, lowpass: 0.45,
    bar: (ch, t, q, i) => sum([0.5, 1.5, 2.5, 3.5], (b) => ep(ch, t, b * q, 0.35 * q, 0.14)) +
      [ch[0], ch[1], ch[2], ch[1]].reduce((acc, n, b) => acc + bs(n - 12, t, b * q, q, b ? 0.18 : 0.19), 0) +
      0.28 * sum(STEPS_TUNE[i % 4], ([b, n]) => at(t, b * q, q, (u) => marimba(note(n), u))) +
      hits(t, q, [0, 2], 1, 0.49, kick) + hits(t, q, [1, 3], 0.5, 0.12, snap) +
      hits(t, q, [0, 0.5, 1, 1.5, 2, 2.5, 3, 3.5], 0.3, 0.06, hat),
  },
};

function makeMusic({ duration = 30, output = 'music.wav', mood = 'calm', bpm } = {}) {
  const m = Object.hasOwn(MOODS, mood) && MOODS[mood];
  if (!m) throw new Error(`unknown mood: ${mood} (${Object.keys(MOODS).join(', ')})`);
  const q = 60 / (bpm ?? m.bpm ?? 92);
  const nBar = Math.floor(4 * q * SR);
  const total = Math.floor(duration * SR);
  const over = Math.floor((m.over ?? 0.4) * SR);
  const fade = Math.floor((m.fade ?? 0.4) * SR);
  const out = new Float64Array(total);

  for (let bar = 0, pos = 0; pos < total; bar++, pos += nBar) {
    const ch = m.chords[bar % m.chords.length];
    for (let k = 0; k < nBar + over && pos + k < total; k++) {
      const env = fade ? Math.min(1, k / fade, (nBar + over - k) / fade) : 1;
      out[pos + k] += m.bar(ch, k / SR, q, bar) * env;
    }
  }

  // one-pole lowpass for warmth, then normalize
  const lp = m.lowpass ?? 0.18;
  let acc = 0;
  let peak = 1e-9;
  for (let k = 0; k < total; k++) {
    acc += lp * (out[k] - acc);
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
  const shape = m.drive ? (x) => Math.tanh(m.drive * x) / Math.tanh(m.drive) : (x) => x;
  const sample = (k) => Math.round(shape(out[(k + total) % total] / peak) * 0.8 * 32767);
  for (let k = 0; k < total; k++) {
    pcm.writeInt16LE(sample(k), 44 + k * 4);
    pcm.writeInt16LE(sample(k - delay), 46 + k * 4);
  }
  fs.writeFileSync(output, pcm);
  return output;
}

module.exports = { makeMusic, MOODS };

if (require.main === module) {
  const argv = process.argv.slice(2);
  const opt = (names, dflt) => {
    const i = argv.findIndex((v) => names.includes(v));
    return i < 0 ? dflt : argv[i + 1];
  };
  console.log(makeMusic({ duration: Number(opt(['-d', '--duration'], 30)), output: opt(['-o', '--output'], 'music.wav'),
    mood: opt(['--mood'], 'calm'), bpm: Number(opt(['--bpm'])) || undefined }));
}
