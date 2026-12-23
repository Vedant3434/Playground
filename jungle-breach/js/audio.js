// All sound is synthesised with Web Audio: no audio files to load.
const Sound = {
  ctx: null, muted: false, song: null, step: 0, next: 0,

  start() { // must be called from a user gesture
    if (!this.ctx) {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (!AC) return;
      try {
        this.ctx = new AC();
        this.master = this.ctx.createGain();
        const comp = this.ctx.createDynamicsCompressor();
        this.master.connect(comp); comp.connect(this.ctx.destination);
        this.music = this.ctx.createGain(); this.music.gain.value = 0.34; this.music.connect(this.master);
        this.fx = this.ctx.createGain(); this.fx.gain.value = 0.5; this.fx.connect(this.master);
        const n = this.ctx.sampleRate, buf = this.ctx.createBuffer(1, n, n), d = buf.getChannelData(0);
        for (let i = 0; i < n; i++) d[i] = Math.random() * 2 - 1;
        this.noiseBuf = buf;
        this.setMuted(this.muted);
      } catch { this.ctx = null; return; }
    }
    if (this.ctx.state === 'suspended') this.ctx.resume().catch(() => {});
  },

  setMuted(m) { this.muted = m; if (this.ctx) this.master.gain.value = m ? 0 : 0.8; },

  tone(type, f0, f1, dur, vol, at = 0, out = this.fx) {
    if (!this.ctx) return;
    const t = Math.max(this.ctx.currentTime, at), o = this.ctx.createOscillator(), g = this.ctx.createGain();
    o.type = type; o.frequency.setValueAtTime(f0, t);
    if (f1 !== f0) o.frequency.exponentialRampToValueAtTime(Math.max(20, f1), t + dur);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
    o.connect(g); g.connect(out); o.start(t); o.stop(t + dur + 0.02);
  },

  noise(dur, vol, freq, type = 'lowpass', at = 0, out = this.fx) {
    if (!this.ctx) return;
    const t = Math.max(this.ctx.currentTime, at), s = this.ctx.createBufferSource(), f = this.ctx.createBiquadFilter(), g = this.ctx.createGain();
    s.buffer = this.noiseBuf; f.type = type; f.frequency.setValueAtTime(freq, t);
    if (type === 'lowpass') f.frequency.exponentialRampToValueAtTime(Math.max(60, freq * 0.15), t + dur);
    g.gain.setValueAtTime(vol, t); g.gain.exponentialRampToValueAtTime(0.001, t + dur);
    s.connect(f); f.connect(g); g.connect(out); s.start(t, Math.random() * 0.5); s.stop(t + dur + 0.02);
  },

  play(name) {
    if (!this.ctx || this.muted) return;
    switch (name) {
      case 'rifle': this.tone('square', 620, 140, 0.07, 0.16); this.noise(0.05, 0.2, 3500); break;
      case 'spread': this.tone('sawtooth', 420, 90, 0.11, 0.18); this.noise(0.09, 0.3, 2600); break;
      case 'laser': this.tone('sawtooth', 1900, 260, 0.2, 0.15); this.tone('sine', 950, 130, 0.2, 0.2); break;
      case 'homing': this.noise(0.22, 0.25, 1500); this.tone('triangle', 180, 520, 0.18, 0.18); break;
      case 'enemy': this.tone('square', 300, 150, 0.1, 0.09); break;
      case 'jump': this.tone('triangle', 240, 520, 0.13, 0.22); break;
      case 'land': this.noise(0.06, 0.2, 500); break;
      case 'hit': this.tone('square', 1100, 700, 0.04, 0.09); break;
      case 'clink': this.tone('triangle', 2400, 1900, 0.06, 0.12); break;
      case 'boom': this.noise(0.4, 0.6, 1500); this.tone('sine', 150, 35, 0.35, 0.5); break;
      case 'bigboom': this.noise(1.2, 0.9, 1100); this.tone('sine', 110, 24, 1.1, 0.8); break;
      case 'power': [523, 659, 784, 1047].forEach((f, i) => this.tone('square', f, f, 0.1, 0.14, this.ctx.currentTime + i * 0.06)); break;
      case 'die': this.tone('sawtooth', 500, 60, 0.6, 0.3); this.noise(0.4, 0.4, 900); break;
      case 'ui': this.tone('square', 660, 880, 0.07, 0.12); break;
      case 'warn': for (let i = 0; i < 3; i++) this.tone('sawtooth', 330, 220, 0.35, 0.2, this.ctx.currentTime + i * 0.5); break;
    }
  },

  // Songs: 32 sixteenth-note steps per bar pair; numbers are semitones from the root, '.' is a rest.
  songs: {
    jungle: { bpm: 150, root: 45, bass: '0.00.0030.00.050.0.00.0030.77.55', lead: ['c.a.c..f..e.c...', 'a.c.f.h.f...c...', 'c.a.c..f..h.j...', 'o.m.j.h.f.h.j...'], drive: 1 },
    foundry: { bpm: 138, root: 41, bass: '0000300000005300000030007700550', lead: ['c...f...g.f.c...', 'a...c...f.......', 'c...f...j.h.g...', 'f.g.f.c.a...c...'], drive: 1 },
    hive: { bpm: 126, root: 38, bass: '0..1..0...3.1...0..1..0...6.3...', lead: ['c.......d.......', 'i.....g.....d...', 'c...d...g...i...', 'o...n...i.......'], drive: 0 },
    boss: { bpm: 172, root: 40, bass: '0010003000100060001000300061030', lead: ['c.d.c.g.c.d.c.i.', 'c.d.f.g.i.g.f.d.', 'o.n.i.g.o.n.i.g.', 'c.d.g.i.o.p.o.i.'], drive: 1 },
  },
  setSong(name) { if (this.song !== name) { this.song = name; this.step = 0; this.next = 0; } },

  tick() { // called every frame; schedules slightly ahead of the clock
    if (!this.ctx || !this.song || this.muted) return;
    const s = this.songs[this.song], len = 60 / s.bpm / 4, now = this.ctx.currentTime;
    if (this.next < now) this.next = now + 0.03;
    while (this.next < now + 0.12) {
      const i = this.step++, t = this.next, hz = n => 440 * 2 ** ((s.root + n - 69) / 12);
      const b = s.bass[i % 32];
      if (b && b !== '.') this.tone('sawtooth', hz(+b), hz(+b) * 0.99, len * 1.5, 0.3, t, this.music);
      const l = s.lead[(i >> 4) % 4][i % 16];
      if ((i >> 6) % 3 !== 0 && l !== '.') {
        const f = hz(parseInt(l, 36) + 12);
        this.tone('square', f, f, len * 3, 0.13, t, this.music); this.tone('triangle', f * 1.005, f, len * 4, 0.14, t, this.music);
      }
      if (i % 8 === 0 || (s.drive && i % 16 === 10)) this.tone('sine', 150, 42, 0.13, 0.8, t, this.music);
      if (i % 8 === 4) this.noise(0.12, 0.45, 5000, 'lowpass', t, this.music);
      if (s.drive ? i % 2 === 0 : i % 4 === 2) this.noise(0.03, 0.14, 7000, 'highpass', t, this.music);
      this.next += len;
    }
  },
};
