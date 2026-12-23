// Everything on screen is drawn in code: scenery is painted once to tiles, characters are posed skeletons drawn every frame.
const TAU = Math.PI * 2;
const lerp = (a, b, t) => a + (b - a) * t, clamp = (v, a, b) => Math.max(a, Math.min(b, v));
function rng(seed) { return () => { seed = (seed + 0x6d2b79f5) | 0; let t = Math.imul(seed ^ (seed >>> 15), 1 | seed); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296; }; }

const THEMES = {
  jungle: {
    sky: ['#1b2458', '#7a3a7c', '#f0705a', '#ffc46b'], sun: [660, 176, 46, '#fff0b8', '#ff9a4a'],
    top: '#9ed04f', topDark: '#3f7a3a', rock: '#5b3a46', rockDark: '#2c1c30', rockLight: '#8f5a55', pit: ['#4f8fa8', '#1a2c52'], pitGlow: null, edge: '#ffb066', mote: '#ffd98a',
  },
  foundry: {
    sky: ['#0a1526', '#143a4c', '#34626a', '#d9703c'], sun: null,
    top: '#8fa3ad', topDark: '#4a5d69', rock: '#2f3f4b', rockDark: '#141d27', rockLight: '#5c7280', pit: ['#ffb347', '#c0341d'], pitGlow: '#ff7a2a', edge: '#ff9c5a', mote: '#ff9a4a',
  },
  hive: {
    sky: ['#0b0618', '#26103f', '#4b1a55', '#1a6a70'], sun: null,
    top: '#c2688f', topDark: '#74305f', rock: '#45204f', rockDark: '#180b26', rockLight: '#7d3f77', pit: ['#7dffcf', '#12785f'], pitGlow: '#38e0a8', edge: '#6ff0d0', mote: '#7dffe0',
  },
};

const Art = {
  glows: {}, TILE: 960,

  glow(c, x, y, r, color, alpha = 1) {
    let g = this.glows[color];
    if (!g) {
      g = this.glows[color] = document.createElement('canvas'); g.width = g.height = 64;
      const k = g.getContext('2d'), gr = k.createRadialGradient(32, 32, 0, 32, 32, 32);
      gr.addColorStop(0, color); gr.addColorStop(0.35, color + '88'); gr.addColorStop(1, color + '00');
      k.fillStyle = gr; k.fillRect(0, 0, 64, 64);
    }
    c.globalCompositeOperation = 'lighter'; c.globalAlpha = clamp(alpha, 0, 1);
    c.drawImage(g, x - r, y - r, r * 2, r * 2);
    c.globalAlpha = 1; c.globalCompositeOperation = 'source-over';
  },

  tile(w, h, s, paint) {
    const cv = document.createElement('canvas'); cv.width = Math.ceil(w * s); cv.height = Math.ceil(h * s);
    const c = cv.getContext('2d'); c.scale(cv.width / w, cv.height / h); c.lineCap = c.lineJoin = 'round'; paint(c); return cv;
  },

  // ---- Parallax scenery ----
  buildScenery(theme, scale) {
    const T = THEMES[theme], W = this.TILE, s = Math.min(scale, 2), r = rng(theme.length * 77);
    const wrap = (c, x, w, f) => { for (const o of [0, -W, W]) if (x + o + w > 0 && x + o - w < W) { c.save(); c.translate(x + o, 0); f(c); c.restore(); } };
    const grad = (c, y0, y1, ...cols) => { const g = c.createLinearGradient(0, y0, 0, y1); cols.forEach((k, i) => g.addColorStop(i / (cols.length - 1), k)); return g; };
    // A ridge that joins up at the tile edge, made from whole-number sine waves.
    const ridge = (c, base, amp, fill, seed, rough = 1) => {
      const q = rng(seed), w = [2, 3, 5, 9, 17, 31].map((n, i) => [n, q() * TAU, amp / (i * rough + 1)]);
      c.beginPath(); c.moveTo(0, 360);
      for (let x = 0; x <= W; x += 4) c.lineTo(x, base - w.reduce((a, [n, p, k]) => a + Math.sin(x / W * TAU * n + p) * k, 0) * 0.5);
      c.lineTo(W, 360); c.fillStyle = fill; c.fill();
    };
    const layers = [];
    const add = (f, paint) => layers.push({ f, cv: this.tile(W, 360, s, paint) });
    this.sky = this.tile(960, 360, s, c => {
      c.fillStyle = grad(c, 0, 300, ...T.sky); c.fillRect(0, 0, 960, 360);
      if (T.sun) {
        const [x, y, R, a, b] = T.sun, g = c.createRadialGradient(x, y, 0, x, y, 300);
        g.addColorStop(0, '#ffe7a8cc'); g.addColorStop(0.3, '#ffab5c66'); g.addColorStop(1, '#ff8a5a00'); c.fillStyle = g; c.fillRect(0, 0, 960, 360);
        c.fillStyle = grad(c, y - R, y + R, a, b); c.beginPath(); c.arc(x, y, R, 0, TAU); c.fill();
        for (let i = 0; i < 9; i++) { c.fillStyle = i % 2 ? '#ffb27a55' : '#6b356f55'; const cx = r() * 960, cy = 50 + r() * 130, w = 60 + r() * 130; c.beginPath(); c.ellipse(cx, cy, w, 4 + r() * 6, 0, 0, TAU); c.ellipse(cx + w * 0.3, cy - 5, w * 0.5, 5, 0, 0, TAU); c.fill(); }
      }
      if (theme !== 'jungle') for (let i = 0; i < 70; i++) { c.fillStyle = `rgba(255,255,255,${r() * 0.5})`; c.fillRect(r() * 960, r() * 150, 1, 1); }
      if (theme === 'foundry') { c.fillStyle = '#e6eef0'; c.beginPath(); c.arc(700, 78, 30, 0, TAU); c.fill(); c.fillStyle = '#c3d2d6'; for (const [x, y, k] of [[690, 70, 7], [712, 88, 9], [708, 64, 4]]) { c.beginPath(); c.arc(x, y, k, 0, TAU); c.fill(); } }
    });

    if (theme === 'jungle') {
      add(0.08, c => { ridge(c, 210, 70, grad(c, 130, 300, '#a14f78', '#f08a62'), 5); });
      add(0.16, c => {
        ridge(c, 240, 60, grad(c, 170, 320, '#74406f', '#c9606a'), 11);
        for (const x of [210, 640]) wrap(c, x, 30, c => { c.fillStyle = grad(c, 215, 330, '#ffe2c0', '#f0a08a'); c.beginPath(); c.moveTo(-5, 226); c.lineTo(6, 224); c.lineTo(11, 340); c.lineTo(-10, 340); c.fill(); c.strokeStyle = '#ffffff88'; c.lineWidth = 1.4; for (const o of [-3, 1, 4]) { c.beginPath(); c.moveTo(o * 0.7, 230); c.lineTo(o * 1.5, 338); c.stroke(); } });
      });
      const canopy = (c, base, fill, lit, n, size, seed) => { const q = rng(seed); for (let i = 0; i < n; i++) wrap(c, (i + q() * 0.7) / n * W, size * 3, c => { const y = base + q.y; for (const [dx, dy, k] of q.b) { c.fillStyle = fill; c.beginPath(); c.arc(dx, y + dy, k, 0, TAU); c.fill(); } for (const [dx, dy, k] of q.b) { c.fillStyle = lit; c.beginPath(); c.ellipse(dx + k * 0.3, y + dy - k * 0.55, k * 0.5, k * 0.2, 0.4, 0, TAU); c.fill(); } c.fillStyle = fill; c.fillRect(-size * 1.6, y, size * 3.2, 360); }, q.y = q() * 24 - 12, q.b = Array.from({ length: 6 }, () => [(q() - 0.5) * size * 2.6, (q() - 0.6) * size, size * (0.5 + q() * 0.5)])); };
      add(0.28, c => { canopy(c, 262, '#5a3a68', '#9a5674', 15, 26, 3); });
      const palm = (c, x, h, lean, col, lit, k) => wrap(c, x, 130, c => {
        const tx = lean, ty = 350 - h; c.strokeStyle = col; c.lineWidth = 9 * k; c.beginPath(); c.moveTo(0, 360); c.quadraticCurveTo(lean * 0.2, 360 - h * 0.6, tx, ty); c.stroke();
        c.strokeStyle = lit; c.lineWidth = 1.6 * k; c.beginPath(); c.moveTo(3.5 * k, 360); c.quadraticCurveTo(lean * 0.2 + 3.5 * k, 360 - h * 0.6, tx + 3 * k, ty); c.stroke();
        for (let i = 0; i < 9; i++) {
          const a = -Math.PI * (0.02 + i / 8 * 0.96), L = (50 + (i * 37 % 20)) * k, ex = tx + Math.cos(a) * L, ey = ty + Math.sin(a) * L * 0.5 + 24 * k, mx = tx + Math.cos(a) * L * 0.6, my = ty + Math.sin(a) * L * 0.8 - 8 * k;
          c.fillStyle = col; c.beginPath(); c.moveTo(tx, ty); c.quadraticCurveTo(mx, my - 6 * k, ex, ey); c.quadraticCurveTo(mx, my + 9 * k, tx, ty); c.fill();
          c.strokeStyle = lit; c.lineWidth = 1.1 * k; c.beginPath(); c.moveTo(tx, ty); c.quadraticCurveTo(mx, my - 5 * k, ex, ey); c.stroke();
        }
      });
      add(0.42, c => { const q = rng(9); for (let i = 0; i < 8; i++) palm(c, (i + q() * 0.6) * 120, 130 + q() * 80, (q() - 0.5) * 60, '#3b2f5c', '#b0607a', 0.85); canopy(c, 292, '#33305a', '#7b4a70', 16, 24, 21); });
      add(0.62, c => {
        const q = rng(31);
        for (let i = 0; i < 5; i++) { const w = 16 + q() * 14, k = q() * 40; wrap(c, i * 192 + k, 90, c => {
          c.fillStyle = '#1d2646'; c.beginPath(); c.moveTo(-w, 0); c.quadraticCurveTo(-w * 0.5, 180, -w * 1.7, 360); c.lineTo(w * 1.8, 360); c.quadraticCurveTo(w * 0.5, 180, w, 0); c.fill();
          c.strokeStyle = '#8d5272'; c.lineWidth = 2; c.beginPath(); c.moveTo(w - 1, 0); c.quadraticCurveTo(w * 0.5 - 1, 180, w * 1.7, 356); c.stroke();
          c.strokeStyle = '#18203c'; c.lineWidth = 2.4; for (const o of [30, 48]) { c.beginPath(); c.moveTo(w, 10 + o); c.bezierCurveTo(w + 10, 90 + o, w + 50, 100 + o, w + 60, -10); c.stroke(); }
        }); }
        canopy(c, 326, '#1c2a48', '#3f5a62', 18, 22, 77);
        c.fillStyle = '#17223f'; for (let i = 0; i < 26; i++) { const x = i / 26 * W, k = 16 + q() * 20; wrap(c, x, 40, c => { c.beginPath(); c.arc(0, -4, k, 0, TAU); c.fill(); }); }
      });
    } else if (theme === 'foundry') {
      add(0.08, c => ridge(c, 232, 60, grad(c, 180, 320, '#1f4654', '#b7603f'), 4));
      const block = (c, n, base, hmin, hmax, col, lit, win, seed) => {
        const q = rng(seed);
        for (let i = 0; i < n; i++) { const w = W / n * (0.6 + q() * 0.6), h = hmin + q() * (hmax - hmin), kind = q(), z = q(); wrap(c, i / n * W, w + 40, c => {
          c.fillStyle = col; c.fillRect(0, base - h, w, 400); c.fillStyle = lit; c.fillRect(w - 2, base - h, 2, 400); c.fillRect(0, base - h, w, 1.2);
          if (kind < 0.35) for (const o of [0.2, 0.6]) { c.fillStyle = col; c.beginPath(); c.moveTo(w * o, base - h); c.lineTo(w * o + 3, base - h - 60); c.lineTo(w * o + 13, base - h - 60); c.lineTo(w * o + 16, base - h); c.fill(); c.fillStyle = lit; c.fillRect(w * o + 11, base - h - 58, 1.5, 56); c.fillStyle = '#e8573a'; c.fillRect(w * o + 3, base - h - 62, 10, 2.5); }
          else if (kind < 0.6) { c.fillStyle = col; c.beginPath(); c.ellipse(w / 2, base - h, w / 2, 18, 0, Math.PI, TAU); c.fill(); c.strokeStyle = lit; c.lineWidth = 1.2; c.beginPath(); c.ellipse(w / 2, base - h, w / 2, 18, 0, Math.PI * 1.4, TAU); c.stroke(); }
          else if (kind < 0.8) { c.strokeStyle = col; c.lineWidth = 2.5; c.beginPath(); c.moveTo(w / 2, base - h); c.lineTo(w / 2, base - h - 70); c.moveTo(w / 2 - 30, base - h - 58); c.lineTo(w / 2 + 60, base - h - 58); c.lineTo(w / 2, base - h - 74); c.lineTo(w / 2 - 30, base - h - 58); c.stroke(); }
          for (let a = 7; a < w - 8; a += 9) for (let b = 12; b < h; b += 13) if ((Math.sin(a * 12.9 + b * 78.2 + z * 99) * 437) % 1 > 0.55) { c.fillStyle = win; c.fillRect(a, base - h + b, 4, 5); }
        }); }
      };
      add(0.18, c => block(c, 11, 300, 40, 120, '#1b3f4e', '#5f7f80', '#e6925a66', 5));
      add(0.32, c => block(c, 9, 330, 60, 150, '#142d3c', '#48646c', '#ffb36699', 8));
      add(0.55, c => {
        const q = rng(12); c.fillStyle = '#0d1c29';
        for (let i = 0; i < 4; i++) wrap(c, i * 240 + 30, 120, c => {
          c.fillStyle = '#0e1e2b'; c.fillRect(0, 0, 18, 360); c.fillStyle = '#3c5560'; c.fillRect(16, 0, 2, 360); c.fillStyle = '#0a1620'; for (let y = 10; y < 360; y += 34) c.fillRect(-4, y, 26, 7);
          c.strokeStyle = '#122635'; c.lineWidth = 5; for (let y = 40; y < 340; y += 80) { c.beginPath(); c.moveTo(18, y); c.lineTo(80, y + 40); c.lineTo(18, y + 80); c.stroke(); }
        });
        for (const [y, w, k] of [[62, 13, '#14303f'], [88, 7, '#1b3b49'], [262, 17, '#122a38']]) { c.fillStyle = k; c.fillRect(0, y, W, w); c.fillStyle = '#5b7a80aa'; c.fillRect(0, y + 1.5, W, 1.5); c.fillStyle = '#0a1722'; for (let x = 20; x < W; x += 96) c.fillRect(x, y - 2, 8, w + 4); }
        c.fillStyle = grad(c, 250, 360, '#0d1c2900', '#ff6a2a55'); c.fillRect(0, 250, W, 110);
      });
    } else {
      add(0.1, c => { ridge(c, 190, 110, grad(c, 90, 330, '#3a1650', '#1e5560'), 6); });
      const ribs = (c, n, col, lit, w, seed) => { const q = rng(seed); for (let i = 0; i < n; i++) { const k = q(), x = (i + k * 0.4) / n * W; wrap(c, x, 200, c => { for (const [a, b, o] of [[col, w, 0], [lit, w * 0.14, w * 0.36]]) { c.strokeStyle = a; c.lineWidth = b; c.beginPath(); c.moveTo(o, 370); c.bezierCurveTo(-60 + o, 240, -50 + k * 50 + o, 90, 70 + k * 40 + o, -10); c.stroke(); } }); } };
      add(0.2, c => { ribs(c, 9, '#32164a', '#8a4a8a', 22, 2); ridge(c, 292, 34, '#2c1444', 14); });
      add(0.36, c => {
        ribs(c, 6, '#24103a', '#4aa79a', 30, 5); ridge(c, 312, 34, '#1f0e34', 24); const q = rng(6);
        for (let i = 0; i < 22; i++) { const x = q() * W, y = 40 + q() * 240, k = 3 + q() * 8; wrap(c, x, 40, c => { const g = c.createRadialGradient(0, y, 0, 0, y, k * 3); g.addColorStop(0, '#6ff5d8aa'); g.addColorStop(1, '#6ff5d800'); c.fillStyle = g; c.fillRect(-k * 3, y - k * 3, k * 6, k * 6); c.fillStyle = '#c8fff0'; c.beginPath(); c.ellipse(0, y, k * 0.5, k * 0.7, 0, 0, TAU); c.fill(); }); }
      });
      add(0.6, c => {
        const q = rng(19); for (let i = 0; i < 26; i++) { const x = q() * W, h = 30 + q() * 90, w = 7 + q() * 12; wrap(c, x, 40, c => { c.fillStyle = '#150a28'; c.beginPath(); c.moveTo(-w, -4); c.quadraticCurveTo(-w * 0.2, h * 0.5, 0, h); c.quadraticCurveTo(w * 0.2, h * 0.5, w, -4); c.fill(); c.strokeStyle = '#a14f8a88'; c.lineWidth = 1.3; c.beginPath(); c.moveTo(w - 2, 0); c.quadraticCurveTo(w * 0.2 - 1, h * 0.5, 0, h - 3); c.stroke(); c.fillStyle = '#7dffe0'; c.beginPath(); c.arc(0, h, 1.4, 0, TAU); c.fill(); }); }
        ridge(c, 338, 24, '#150a28', 44);
      });
    }
    this.layers = layers;
    this.vignette = this.tile(480, 180, 1, c => { const g = c.createRadialGradient(240, 90, 90, 240, 90, 270); g.addColorStop(0, '#00000000'); g.addColorStop(1, '#080414aa'); c.fillStyle = g; c.fillRect(0, 0, 480, 180); });
    this.chunks = {}; this.chunkScale = scale;
  },

  drawScenery(c, cam, vw, sx, sy) {
    const k = this.sky.width / 960; c.drawImage(this.sky, (960 - vw) / 2 * k, 0, vw * k, this.sky.height, 0, 0, vw, 360);
    for (const { f, cv } of this.layers) {
      const W = this.TILE; let x = -((cam * f) % W) + sx * f;
      if (x > 0) x -= W;
      for (; x < vw; x += W) c.drawImage(cv, x, sy * f, W, 360);
    }
  },

  // ---- Terrain, painted in 400-unit chunks on demand ----
  CH: 400,
  drawTerrain(c, level, cam, vw) {
    const a = Math.floor(cam / this.CH), b = Math.floor((cam + vw) / this.CH);
    for (const k in this.chunks) if (+k < a || +k > b + 1) delete this.chunks[k];
    for (let i = a; i <= b; i++) c.drawImage(this.chunk(level, i), i * this.CH, 150, this.CH + 0.4, 210);
    if (!this.chunks[b + 1]) this.chunk(level, b + 1);
  },
  chunk(level, i) { return this.chunks[i] ||= this.tile(this.CH, 210, this.chunkScale, c => { c.translate(-i * this.CH, -150); for (const g of level.ground) if (g.x < (i + 1) * this.CH + 30 && g.x + g.w > i * this.CH - 30) this.paintGround(c, g, level.theme); }); },

  paintGround(c, g, theme) {
    const T = THEMES[theme], { x, y, w } = g, R = x + w, h = 364 - y, q = rng((x * 7 + 13) | 0);
    c.save(); c.beginPath(); c.rect(x, y - 12, w, 400); c.clip();
    const gr = c.createLinearGradient(0, y, 0, 360); gr.addColorStop(0, T.rock); gr.addColorStop(1, T.rockDark); c.fillStyle = gr; c.fillRect(x, y, w, h);
    if (theme === 'jungle') {
      for (let a = x + 6; a < R; a += 20 + q() * 18) for (let b = y + 20; b < 360; b += 17 + q() * 12) {
        const k = 9 + q() * 11, d = 6 + q() * 5; c.fillStyle = T.rockDark; c.beginPath(); c.ellipse(a + 1.5, b + 2, k, d, 0, 0, TAU); c.fill();
        c.fillStyle = q() > 0.5 ? '#6b4550' : '#5f3c4a'; c.beginPath(); c.ellipse(a, b, k, d, 0, 0, TAU); c.fill(); c.strokeStyle = T.rockLight; c.lineWidth = 1; c.beginPath(); c.ellipse(a, b, k - 1, d - 1, 0, -1.9, -0.2); c.stroke();
      }
      c.fillStyle = '#3a2836'; c.fillRect(x, y + 6, w, 7);
      c.fillStyle = T.topDark; c.beginPath(); c.moveTo(x, y); for (let a = x; a <= R + 8; a += 7) c.quadraticCurveTo(a + 2, y + 13 + q() * 11, a + 7, y + 6); c.lineTo(R, y); c.fill();
      c.fillStyle = '#6aa844'; c.beginPath(); c.moveTo(x, y); for (let a = x; a <= R + 8; a += 6) c.quadraticCurveTo(a + 2, y + 7 + q() * 6, a + 6, y + 3); c.lineTo(R, y); c.fill();
      c.fillStyle = T.top; c.fillRect(x, y - 1, w, 3); c.fillStyle = '#e8f08a'; c.fillRect(x, y - 1, w, 1);
      for (let a = x + 3; a < R - 3; a += 5 + q() * 12) { c.strokeStyle = q() > 0.5 ? T.top : '#5f9c43'; c.lineWidth = 1.3; const k = 4 + q() * 6; for (const o of [-3, 0, 3]) { c.beginPath(); c.moveTo(a, y); c.quadraticCurveTo(a + o * 0.3, y - k * 0.7, a + o, y - k); c.stroke(); } }
    } else if (theme === 'foundry') {
      for (let a = x; a < R; a += 56) for (let b = y + 14; b < 360; b += 40) {
        c.fillStyle = (Math.floor(a / 56) + Math.floor(b / 40)) % 2 ? '#334552' : '#2b3a46'; c.fillRect(a + 1, b + 1, 54, 38); c.fillStyle = '#5f7682'; c.fillRect(a + 1, b + 1, 54, 1); c.fillStyle = '#131c25'; c.fillRect(a + 1, b + 38, 54, 1.5);
        c.fillStyle = '#7d929c'; for (const [m, n] of [[5, 5], [50, 5], [5, 33], [50, 33]]) { c.beginPath(); c.arc(a + m, b + n, 1.2, 0, TAU); c.fill(); }
        const k = q(); if (k > 0.8) { c.fillStyle = '#121a22'; c.fillRect(a + 12, b + 10, 32, 19); c.fillStyle = '#ff8a3c'; for (let n = 0; n < 4; n++) c.fillRect(a + 14, b + 12.5 + n * 4.3, 28, 1.6); } else if (k < 0.2) { c.fillStyle = '#7a4a35'; c.globalAlpha = 0.4; c.beginPath(); c.ellipse(a + 30, b + 20, 14, 9, 0.5, 0, TAU); c.fill(); c.globalAlpha = 1; }
      }
      c.fillStyle = '#1a242d'; c.fillRect(x, y, w, 14); c.save(); c.beginPath(); c.rect(x, y + 4, w, 7); c.clip(); c.fillStyle = '#e0a52e'; for (let a = x - 10; a < R; a += 18) { c.beginPath(); c.moveTo(a, y + 11); c.lineTo(a + 8, y + 4); c.lineTo(a + 16, y + 4); c.lineTo(a + 8, y + 11); c.fill(); } c.restore();
      c.fillStyle = T.top; c.fillRect(x, y - 1, w, 4); c.fillStyle = '#e2eef2'; c.fillRect(x, y - 1, w, 1);
    } else {
      for (let a = x; a < R; a += 16 + q() * 10) { c.strokeStyle = q() > 0.5 ? '#5d2c62' : '#331640'; c.lineWidth = 6 + q() * 6; c.beginPath(); c.moveTo(a, y + 4); c.bezierCurveTo(a + 14 - q() * 28, y + 40, a + 20 - q() * 40, 330, a, 364); c.stroke(); }
      for (let i = 0; i < w / 60; i++) { const a = x + q() * w, b = y + 24 + q() * 70, k = 3 + q() * 5; const gl = c.createRadialGradient(a, b, 0, a, b, k * 3.5); gl.addColorStop(0, '#5ff0c899'); gl.addColorStop(1, '#5ff0c800'); c.fillStyle = gl; c.fillRect(a - 28, b - 28, 56, 56); c.fillStyle = '#d5fff0'; c.beginPath(); c.arc(a, b, k * 0.5, 0, TAU); c.fill(); }
      c.fillStyle = T.topDark; c.beginPath(); c.moveTo(x, y); for (let a = x; a <= R + 12; a += 13) c.quadraticCurveTo(a + 5, y + 18 + q() * 16, a + 13, y + 7); c.lineTo(R, y); c.fill();
      c.fillStyle = T.top; c.beginPath(); c.moveTo(x, y); for (let a = x; a <= R + 12; a += 11) c.quadraticCurveTo(a + 4, y + 8 + q() * 6, a + 11, y + 3); c.lineTo(R, y); c.fill(); c.fillStyle = '#ffc0da'; c.fillRect(x, y - 1, w, 1.3);
    }
    const sh = c.createLinearGradient(x, 0, x + 22, 0); sh.addColorStop(0, '#0a0618aa'); sh.addColorStop(1, '#0a061800'); c.fillStyle = sh; c.fillRect(x, y + 3, 22, h);
    c.fillStyle = T.edge; c.globalAlpha = 0.55; c.fillRect(R - 2, y + 3, 2, h); c.restore();
  },

  platform(c, p, theme) {
    const { x, y, w } = p, T = THEMES[theme];
    if (theme === 'jungle') {
      c.fillStyle = '#2c1c30'; c.beginPath(); c.moveTo(x, y); c.lineTo(x + w, y); c.quadraticCurveTo(x + w - 5, y + 16, x + w * 0.7, y + 15); c.quadraticCurveTo(x + w * 0.5, y + 24, x + w * 0.28, y + 15); c.quadraticCurveTo(x + 4, y + 15, x, y); c.fill();
      c.fillStyle = '#6b4550'; c.beginPath(); c.moveTo(x + 3, y); c.lineTo(x + w - 2, y); c.quadraticCurveTo(x + w - 8, y + 11, x + w * 0.7, y + 11); c.quadraticCurveTo(x + w * 0.5, y + 18, x + w * 0.3, y + 11); c.quadraticCurveTo(x + 8, y + 11, x + 3, y); c.fill();
      c.strokeStyle = T.topDark; c.lineWidth = 1.6; for (let a = 9; a < w - 6; a += 21) { c.beginPath(); c.moveTo(x + a, y + 2); c.quadraticCurveTo(x + a + 3, y + 14, x + a - 1 + Math.sin(Game.time * 1.3 + a) * 2, y + 17 + a % 13); c.stroke(); }
      c.fillStyle = '#5f9c43'; c.beginPath(); c.moveTo(x - 2, y - 1); for (let a = 0; a < w; a += 9) c.quadraticCurveTo(x + a + 4, y + 9 + a % 5, x + Math.min(a + 9, w + 2), y + 3); c.lineTo(x + w + 2, y - 1); c.fill();
      c.fillStyle = T.top; c.fillRect(x - 2, y - 1, w + 4, 2.4); c.fillStyle = '#e8f08a'; c.fillRect(x - 2, y - 1, w + 4, 0.8);
    } else if (theme === 'foundry') {
      c.fillStyle = '#121b24'; c.fillRect(x, y, w, 13); c.strokeStyle = '#4c626f'; c.lineWidth = 1.8; c.beginPath(); for (let a = 2; a + 12 <= w; a += 12) { c.moveTo(x + a, y + 11); c.lineTo(x + a + 6, y + 4); c.lineTo(x + a + 12, y + 11); } c.stroke();
      c.fillStyle = '#6f8792'; c.fillRect(x - 1, y - 1, w + 2, 4); c.fillStyle = '#e2eef2'; c.fillRect(x - 1, y - 1, w + 2, 1); c.fillStyle = '#3e525e'; c.fillRect(x, y + 10.5, w, 2.5);
      if (p.move) { c.fillStyle = '#e0a52e'; c.fillRect(x, y + 3, 7, 7); c.fillRect(x + w - 7, y + 3, 7, 7); this.glow(c, x + w / 2, y + 16, 16, '#5fd0ff', 0.7); }
    } else {
      c.fillStyle = '#26103a'; c.beginPath(); c.moveTo(x - 3, y); c.quadraticCurveTo(x + w / 2, y + 30, x + w + 3, y); c.fill();
      c.fillStyle = '#74305f'; c.beginPath(); c.moveTo(x - 2, y); c.quadraticCurveTo(x + w / 2, y + 20, x + w + 2, y); c.fill(); c.strokeStyle = '#d98ab0'; c.lineWidth = 1; for (let a = 14; a < w - 8; a += 15) { c.beginPath(); c.moveTo(x + a, y + 1); c.quadraticCurveTo(x + a + 2, y + 5, lerp(x + a, x + w / 2, 0.25), y + 8); c.stroke(); }
      c.fillStyle = T.top; c.beginPath(); c.roundRect(x - 4, y - 1, w + 8, 4, 2); c.fill(); c.fillStyle = '#ffc0da'; c.fillRect(x - 2, y - 1, w + 4, 1); this.glow(c, x + w / 2, y + 12, 15, '#5ff0c8', 0.6);
    }
  },

  pits(c, level, cam, vw, t) {
    const T = THEMES[level.theme], y = 334, g = c.createLinearGradient(0, y, 0, 360); g.addColorStop(0, T.pit[0]); g.addColorStop(1, T.pit[1]);
    for (const [a, b] of level.pits) {
      if (b < cam || a > cam + vw) continue;
      c.fillStyle = g; c.beginPath(); c.moveTo(a, 362); for (let x = a; x <= b; x += 6) c.lineTo(x, y + Math.sin(x * 0.09 + t * 2.2) * 1.8 + Math.sin(x * 0.21 - t * 3) * 0.9); c.lineTo(b, 362); c.fill();
      c.strokeStyle = level.theme === 'jungle' ? '#ffd9a0' : '#fff2c0'; c.lineWidth = 1.2; c.beginPath(); for (let x = a; x <= b; x += 6) c.lineTo(x, y + Math.sin(x * 0.09 + t * 2.2) * 1.8 + Math.sin(x * 0.21 - t * 3) * 0.9); c.stroke();
      if (T.pitGlow) for (let x = a + 30; x < b; x += 60) this.glow(c, x, y + 6, 60, T.pitGlow, 0.35 + Math.sin(t * 2 + x) * 0.1);
      else { c.strokeStyle = '#ffffff55'; for (let x = a + 14; x < b - 14; x += 34) { const o = Math.sin(t + x) * 6; c.beginPath(); c.moveTo(x + o, y + 9 + x % 9); c.lineTo(x + o + 12, y + 9 + x % 9); c.stroke(); } }
    }
  },

  // ---- Characters ----
  limb(c, ax, ay, bx, by, l1, l2, bend, w, col, dark, w2 = w) { // two-bone limb; returns the joint
    let dx = bx - ax, dy = by - ay, d = Math.hypot(dx, dy) || 0.01; const m = l1 + l2 - 0.2;
    if (d > m) { dx *= m / d; dy *= m / d; bx = ax + dx; by = ay + dy; d = m; }
    const a = Math.atan2(dy, dx) + bend * Math.acos(clamp((l1 * l1 + d * d - l2 * l2) / (2 * l1 * d), -1, 1)), jx = ax + Math.cos(a) * l1, jy = ay + Math.sin(a) * l1;
    c.strokeStyle = OUT; c.lineWidth = w + 2.2; c.beginPath(); c.moveTo(ax, ay); c.lineTo(jx, jy); c.lineTo(bx, by); c.stroke();
    c.strokeStyle = dark; c.lineWidth = w; c.beginPath(); c.moveTo(ax, ay); c.lineTo(jx, jy); c.stroke(); c.lineWidth = w2; c.beginPath(); c.moveTo(jx, jy); c.lineTo(bx, by); c.stroke();
    c.strokeStyle = col; c.lineWidth = w * 0.55; c.beginPath(); c.moveTo(ax + 0.7, ay - 0.6); c.lineTo(jx + 0.7, jy - 0.6); c.lineTo(bx + 0.7, by - 0.6); c.stroke();
    return [bx, by, jx, jy];
  },

  soldier(c, o) { // o: x, y (feet), face, phase, pose, aim (screen angle), pal, t, spin, recoil
    const P = o.pal, pose = o.pose; c.save(); c.translate(o.x, o.y); c.scale(o.face, 1);
    let aim = Math.atan2(Math.sin(o.aim), Math.cos(o.aim) * o.face); // aim in the mirrored frame
    let hipY = -19, lean = 0, f1, f2, knee = -1;
    const run = pose === 'run', ph = o.phase;
    if (pose === 'spin') { c.translate(0, -20); c.rotate(o.spin); c.translate(0, 18); hipY = -15; lean = 5; f1 = [7, -9]; f2 = [3, -5]; aim = 0.5; }
    else if (pose === 'prone') { c.translate(0, -1); hipY = -5; }
    else if (pose === 'crouch') { hipY = -12; f1 = [8, 0]; f2 = [-7, 0]; lean = 2; }
    else if (run) { hipY = -18.5 + Math.abs(Math.sin(ph)) * -1.6; lean = 4; const F = p => [Math.cos(p) * 11 + 1, -Math.max(0, -Math.sin(p)) * 9]; f1 = F(ph); f2 = F(ph + Math.PI); }
    else if (pose === 'fall') { f1 = [7, -4]; f2 = [-6, 1]; lean = 1; }
    else { const b = Math.sin(o.t * 3) * 0.4; hipY = -18.5 + b; f1 = [6, 0]; f2 = [-6, 0]; lean = 0.5; }
    const boot = ([x, y], a = 0) => { c.save(); c.translate(x, y - 2.4); c.rotate(a); c.fillStyle = OUT; c.beginPath(); c.roundRect(-4.4, -4.4, 11.4, 7.6, 2.6); c.fill(); c.fillStyle = P.boot; c.beginPath(); c.roundRect(-3.3, -3.4, 9.2, 5.4, 2); c.fill(); c.fillStyle = P.rim; c.fillRect(-1.5, -3, 4, 1); c.restore(); };
    const fa = p => (run ? Math.max(0, -Math.sin(p)) * 0.7 : 0);
    let sx, sy;
    if (pose === 'prone') {
      const k = Math.sin(o.t * 2) * 0.5; let e = this.limb(c, -8, -5, -25, -3 + k, 9, 9, 1, 6, P.legD, P.legDD, 5); boot([e[0] - 1, e[1] + 1], 1.2); e = this.limb(c, -8, -4, -23, -2, 9, 9, -1, 6.5, P.leg, P.legD, 5.5); boot([e[0] - 1, e[1] + 1], 1.2);
      c.save(); c.translate(-8, -5); c.rotate(1.35); this.torso(c, P, 0); c.restore(); sx = 5; sy = -9;
      this.head(c, 11, -13, P, o, 0.05); aim = 0;
    } else {
      const g = clamp(aim, -1.3, 1.3), hx = lean + 1.5 + Math.cos(g), hy = hipY - 21;
      let e = this.limb(c, -1.5, hipY, f2[0], f2[1] - 3, 9.5, 9.5, knee, 6.4, P.legD, P.legDD, 5.4); boot([e[0], e[1] + 3], fa(ph + Math.PI));
      sx = lean; sy = hipY - 13;
      const bx = Math.cos(aim), by = Math.sin(aim), rc = -(o.recoil || 0) * 2.5;
      if (!P.alien) this.limb(c, sx + 3, sy + 0.5, sx + bx * (15 + rc), sy + 2 + by * (15 + rc), 8, 8.5, 1, 4.6, P.armD, P.armDD, 4); // far arm supports the barrel
      e = this.limb(c, 1.5, hipY, f1[0], f1[1] - 3, 9.5, 9.5, knee, 7, P.leg, P.legD, 5.8); boot([e[0], e[1] + 3], fa(ph));
      c.save(); c.translate(0, hipY); c.rotate(lean * 0.055); this.torso(c, P, o.t); c.restore();
      this.head(c, hx, hy, P, o, g * 0.35);
    }
    const bx = Math.cos(aim), by = Math.sin(aim), rc = -(o.recoil || 0) * 3;
    this.gun(c, sx + bx * (4 + rc), sy + 2 + by * (4 + rc), aim, P);
    this.limb(c, sx - 1.5, sy, sx + bx * (7 + rc) - by * -1.5, sy + 3.5 + by * (7 + rc), 7, 7, 1, 5.2, P.arm, P.armD, 4.4);
    c.fillStyle = P.glove; c.beginPath(); c.arc(sx + bx * (7 + rc), sy + 3.5 + by * (7 + rc), 2.7, 0, TAU); c.fill();
    c.restore();
  },

  torso(c, P) { // origin at the hip, up is -y
    c.fillStyle = OUT; c.beginPath(); c.moveTo(-6, 2); c.lineTo(-7.8, -15); c.quadraticCurveTo(0, -19, 8.6, -15); c.lineTo(6.4, 2); c.closePath(); c.fill();
    c.fillStyle = P.bodyD; c.beginPath(); c.moveTo(-4.8, 1); c.lineTo(-6.5, -14.2); c.quadraticCurveTo(0, -17.6, 7.4, -14.2); c.lineTo(5.3, 1); c.closePath(); c.fill();
    c.fillStyle = P.body; c.beginPath(); c.moveTo(0, 1); c.quadraticCurveTo(-3, -8, -1, -16); c.quadraticCurveTo(4, -17, 7.4, -14.2); c.lineTo(5.3, 1); c.fill();
    c.strokeStyle = P.strap; c.lineWidth = 2.6; c.beginPath(); c.moveTo(-5, -13.5); c.lineTo(5, -2.5); c.stroke(); c.strokeStyle = P.rim; c.lineWidth = 1; c.setLineDash([1, 1.7]); c.beginPath(); c.moveTo(-5, -13.5); c.lineTo(5, -2.5); c.stroke(); c.setLineDash([]);
    c.fillStyle = P.belt; c.fillRect(-5.2, -1.6, 10.8, 3.2); c.fillStyle = P.rim; c.fillRect(-0.6, -1.1, 2.6, 2.2);
    c.strokeStyle = P.rim; c.lineWidth = 1.1; c.beginPath(); c.moveTo(7, -13.4); c.lineTo(5.3, -2); c.stroke();
  },

  head(c, x, y, P, o, tilt) {
    c.save(); c.translate(x, y); c.rotate(tilt);
    if (P.band) { // headband tails stream behind
      const w = Math.sin(o.t * 13) * 2, v = o.pose === 'run' ? 1 : 0.45; c.strokeStyle = OUT; c.lineWidth = 4; for (let k = 0; k < 2; k++) { c.beginPath(); c.moveTo(-5, -1.6); c.quadraticCurveTo(-11, -2 + w + k * 3, -9 - 9 * v, 6 - 6 * v - w + k * 4); c.stroke(); if (!k) { c.strokeStyle = P.band; c.lineWidth = 2.2; } }
    }
    c.fillStyle = OUT; c.beginPath(); c.ellipse(0, 0, 7.3, 7.9, 0, 0, TAU); c.fill();
    if (P.helmet) {
      c.fillStyle = P.skin; c.beginPath(); c.ellipse(0.6, 1.4, 5.6, 5.4, 0, 0, TAU); c.fill();
      c.fillStyle = P.helmetD; c.beginPath(); c.moveTo(-7, 2.5); c.quadraticCurveTo(-7.6, -7.6, 0.5, -7.4); c.quadraticCurveTo(7.4, -7, 7.4, -1); c.lineTo(-2, 0); c.lineTo(-3, 4); c.closePath(); c.fill();
      c.fillStyle = P.helmet; c.beginPath(); c.moveTo(-2, -1.6); c.quadraticCurveTo(-3, -6.8, 1, -6.8); c.quadraticCurveTo(6.6, -6.4, 6.8, -1.6); c.closePath(); c.fill();
      c.fillStyle = P.visor; c.fillRect(1, -0.6, 6, 2.8); c.fillStyle = '#ffffffcc'; c.fillRect(4, -0.3, 2.2, 0.9);
    } else {
      c.fillStyle = P.skinD; c.beginPath(); c.ellipse(0, 0.4, 6.1, 6.6, 0, 0, TAU); c.fill(); c.fillStyle = P.skin; c.beginPath(); c.ellipse(1.7, 0.7, 4.5, 5.8, 0, 0, TAU); c.fill();
      c.fillStyle = P.hair; c.beginPath(); c.moveTo(-6.3, 3.6); c.quadraticCurveTo(-9, -8, 0, -8.6); c.quadraticCurveTo(6.6, -9, 6.4, -2.4); c.lineTo(-1, -2.2); c.lineTo(-2.4, 3.2); c.closePath(); c.fill();
      c.strokeStyle = '#ffffff44'; c.lineWidth = 1; c.beginPath(); c.arc(0, -1, 6, -1.6, -0.6); c.stroke();
      c.fillStyle = P.band; c.beginPath(); c.moveTo(-6.6, -2.8); c.lineTo(6.6, -3.6); c.lineTo(6.6, -0.8); c.lineTo(-6.4, 0.3); c.fill();
      c.fillStyle = '#1a1020'; c.fillRect(3.2, 0.2, 2, 1.8); c.fillStyle = P.skinD; c.fillRect(5.4, 0.8, 1.6, 2); c.fillRect(2.6, 4, 3, 0.9);
    }
    c.strokeStyle = P.rim; c.lineWidth = 1; c.beginPath(); c.ellipse(0, 0, 6.4, 7, 0, -0.9, 0.4); c.stroke(); c.restore();
  },

  gun(c, x, y, a, P) {
    c.save(); c.translate(x, y); c.rotate(a); if (Math.abs(a) > Math.PI / 2) c.scale(1, -1);
    c.fillStyle = OUT; c.beginPath(); c.roundRect(-9, -4, 20, 7.6, 2); c.roundRect(8, -2.6, 13, 4.4, 1); c.fill(); c.fillRect(-2, 2, 6, 7);
    c.fillStyle = '#39404f'; c.beginPath(); c.roundRect(-8, -3, 18, 5.6, 1.4); c.fill(); c.fillRect(9, -1.6, 11, 2.4); c.fillRect(-1, 2, 4, 6);
    c.fillStyle = '#8d98ab'; c.fillRect(-7, -3, 16, 1.4); c.fillRect(9, -1.6, 11, 0.8); c.fillStyle = P.gun; c.fillRect(1, -0.8, 6, 1.8); c.restore();
  },
};

const OUT = '#120c1e';
const PAL = {
  hero: { skin: '#f0b083', skinD: '#b56a55', hair: '#4a2a2a', band: '#e8322f', body: '#3f7f86', bodyD: '#234a5c', strap: '#4b2f2a', belt: '#2a1d25', leg: '#4c6fae', legD: '#2d437c', legDD: '#1d2c56', arm: '#f0b083', armD: '#b56a55', armDD: '#8a4a48', boot: '#4a3036', glove: '#33222c', rim: '#ffd59a', gun: '#ffcf4a' },
  runner: { helmet: '#8d5a8a', helmetD: '#553360', visor: '#ff5a5a', skin: '#c48a78', body: '#80517c', bodyD: '#4c2f58', strap: '#2b1b36', belt: '#241630', leg: '#6b4a70', legD: '#432c50', legDD: '#2e1d3a', arm: '#80517c', armD: '#4c2f58', armDD: '#38223f', boot: '#2a1c33', glove: '#1f1428', rim: '#ffb0a0', gun: '#ff5a5a' },
  rifle: { helmet: '#b5534a', helmetD: '#702c38', visor: '#ffd24a', skin: '#c48a78', body: '#a8483f', bodyD: '#662833', strap: '#33171f', belt: '#2a141c', leg: '#5a4a5e', legD: '#393043', legDD: '#272030', arm: '#a8483f', armD: '#662833', armDD: '#4a1c26', boot: '#241a28', glove: '#1c1320', rim: '#ffd0a0', gun: '#ffd24a' },
  grenadier: { helmet: '#5f8a5c', helmetD: '#34553f', visor: '#ffa53a', skin: '#c48a78', body: '#56804f', bodyD: '#2f4d3a', strap: '#22301f', belt: '#1c2618', leg: '#4e5a4a', legD: '#323c33', legDD: '#222a24', arm: '#56804f', armD: '#2f4d3a', armDD: '#21382a', boot: '#1f241f', glove: '#161c17', rim: '#ffe0a0', gun: '#ffa53a' },
};
