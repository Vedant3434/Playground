// Hero, enemies, bosses, shots and particles. Positions are at the feet unless noted.
const WEAPONS = {
  rifle: { label: 'Rifle', rate: 0.14, color: '#ffe27a' }, rapid: { label: 'Rapid', rate: 0.075, color: '#ffb84a' }, spread: { label: 'Spread', rate: 0.23, color: '#ff6a4a' },
  laser: { label: 'Laser', rate: 0.27, color: '#6ae4ff' }, homing: { label: 'Homing', rate: 0.25, color: '#b6ff6a' }, shield: { label: 'Shield', color: '#8fb8ff' },
};
const box = (x, y, w, h) => [x - w / 2, y - h, x + w / 2, y]; // feet-centred box
const hits = (a, b) => a[0] < b[2] && a[2] > b[0] && a[1] < b[3] && a[3] > b[1];

// ---------------------------------------------------------------- Particles
const FX = {
  list: [],
  add(p) { if (this.list.length < 420) this.list.push({ vx: 0, vy: 0, g: 0, drag: 0, r: 3, t: 0, life: 0.5, ...p }); },
  spark(x, y, color, n = 5, v = 160) { for (let i = 0; i < n; i++) { const a = Math.random() * TAU, k = v * (0.3 + Math.random()); this.add({ k: 'spark', x, y, vx: Math.cos(a) * k, vy: Math.sin(a) * k, g: 260, life: 0.15 + Math.random() * 0.25, color }); } },
  boom(x, y, size = 1, color = '#ff8a3a') {
    this.add({ k: 'flash', x, y, r: 46 * size, life: 0.16, color: '#fff2c0' }); this.add({ k: 'ring', x, y, r: 34 * size, life: 0.3, color });
    for (let i = 0; i < 9 * size; i++) { const a = Math.random() * TAU, v = 70 * size * Math.random(); this.add({ k: 'fire', x: x + Math.cos(a) * 6 * size, y: y + Math.sin(a) * 6 * size, vx: Math.cos(a) * v, vy: Math.sin(a) * v - 20, drag: 3, r: (8 + Math.random() * 9) * size, life: 0.3 + Math.random() * 0.35, color }); }
    for (let i = 0; i < 5 * size; i++) this.add({ k: 'smoke', x, y, vx: (Math.random() - 0.5) * 70 * size, vy: -20 - Math.random() * 45, drag: 1.5, r: (8 + Math.random() * 9) * size, life: 0.7 + Math.random() * 0.6 });
    for (let i = 0; i < 6 * size; i++) this.add({ k: 'chunk', x, y, vx: (Math.random() - 0.5) * 300, vy: -80 - Math.random() * 220, g: 620, r: 1.5 + Math.random() * 2.5, life: 0.6 + Math.random() * 0.4, spin: Math.random() * 20 });
    this.spark(x, y, '#ffe08a', 8 * size, 260 * size); Game.shake(3.5 * size);
  },
  dust(x, y, n = 4) { for (let i = 0; i < n; i++) this.add({ k: 'smoke', x: x + (Math.random() - 0.5) * 10, y: y - 2, vx: (Math.random() - 0.5) * 60, vy: -Math.random() * 18, drag: 3, r: 3 + Math.random() * 3, life: 0.35, light: true }); },
  update(dt) { this.list = this.list.filter(p => { p.t += dt; p.vy += p.g * dt; const d = Math.exp(-p.drag * dt); p.vx *= d; p.vy *= d; p.x += p.vx * dt; p.y += p.vy * dt; return p.t < p.life; }); },
  draw(c) {
    for (const p of this.list) {
      const k = p.t / p.life, q = 1 - k;
      if (p.k === 'smoke') { c.globalAlpha = q * (p.light ? 0.35 : 0.45); c.fillStyle = p.light ? '#e8cdb8' : '#3a2c3c'; c.beginPath(); c.arc(p.x, p.y, p.r * (0.7 + k), 0, TAU); c.fill(); }
      else if (p.k === 'chunk') { c.globalAlpha = Math.min(1, q * 3); c.save(); c.translate(p.x, p.y); c.rotate(p.spin * p.t); c.fillStyle = '#2a1f2e'; c.fillRect(-p.r, -p.r, p.r * 2, p.r * 1.4); c.fillStyle = '#c98a5a'; c.fillRect(-p.r, -p.r, p.r * 2, 0.8); c.restore(); }
      else if (p.k === 'text') { c.globalAlpha = Math.min(1, q * 2); c.font = '700 11px "Saira Condensed", sans-serif'; c.textAlign = 'center'; c.lineWidth = 3; c.strokeStyle = OUT; c.strokeText(p.text, p.x, p.y); c.fillStyle = p.color; c.fillText(p.text, p.x, p.y); }
      c.globalAlpha = 1;
    }
    for (const p of this.list) {
      const k = p.t / p.life, q = 1 - k;
      if (p.k === 'fire') { Art.glow(c, p.x, p.y, p.r * (1.5 + k), p.color, q); c.globalAlpha = q; c.fillStyle = k < 0.3 ? '#fff3c4' : k < 0.6 ? '#ffc04a' : p.color; c.beginPath(); c.arc(p.x, p.y, p.r * q * 0.8, 0, TAU); c.fill(); c.globalAlpha = 1; }
      else if (p.k === 'flash') Art.glow(c, p.x, p.y, p.r * (1 + k), p.color, q);
      else if (p.k === 'ring') { c.globalAlpha = q; c.strokeStyle = p.color; c.lineWidth = 3 * q; c.beginPath(); c.arc(p.x, p.y, p.r * Math.sqrt(k) * 1.4, 0, TAU); c.stroke(); c.globalAlpha = 1; }
      else if (p.k === 'spark') { c.globalAlpha = q; c.strokeStyle = p.color; c.lineWidth = 1.5; c.beginPath(); c.moveTo(p.x, p.y); c.lineTo(p.x - p.vx * 0.03, p.y - p.vy * 0.03); c.stroke(); c.globalAlpha = 1; }
    }
  },
};

// ---------------------------------------------------------------- Shared walking physics
function walk(e, dt, grav = 900) { // moves e, resolves terrain; sets e.on to the surface underfoot
  const L = Game.level, oy = e.y; e.x += e.vx * dt; e.hitWall = false;
  for (const g of L.ground) if (e.y > g.y + 7 && e.x + 7 > g.x && e.x - 7 < g.x + g.w) { e.x = e.x < g.x + g.w / 2 ? g.x - 7 : g.x + g.w + 7; e.hitWall = true; }
  if (e.on?.move) { e.x += e.on.x - e.on.px; }
  e.vy = Math.min(e.vy + grav * dt, 560); e.y += e.vy * dt;
  const was = e.on; e.on = null; e.drop = Math.max(0, (e.drop || 0) - dt);
  if (e.vy >= 0) for (const s of L.surfaces) {
    if (e.x < s.x - 4 || e.x > s.x + s.w + 4 || (s.thin && e.drop > 0)) continue;
    const slack = was === s ? 8 : 1.5; // stay glued to moving ledges
    if (oy <= s.py + slack && e.y >= s.y - (was === s && s.move ? 6 : 0)) { if (!e.on || s.y < e.on.y) e.on = s; }
  }
  if (e.on) { e.y = e.on.y; e.vy = 0; }
}

// ---------------------------------------------------------------- Hero
const Hero = {
  spawn(x) {
    Object.assign(this, { x, y: -10, vx: 0, vy: 0, face: 1, aim: 0, drawAim: 0, phase: 0, t: 0, on: null, drop: 0, cool: 0, recoil: 0, coyote: 0, buffer: 0, jumping: false, spin: 0, pose: 'fall', safe: 2.6, dead: 0, wasAir: true });
    this.hp = Game.easy ? 3 : 1;
  },
  hitbox() { return this.pose === 'prone' ? box(this.x, this.y - 1, 30, 11) : this.pose === 'spin' ? box(this.x, this.y - 10, 14, 20) : box(this.x, this.y - 3, 11, 35); },

  update(dt, I) {
    this.t += dt; this.safe = Math.max(0, this.safe - dt); this.cool -= dt; this.recoil = Math.max(0, this.recoil - dt * 9);
    if (this.dead) { this.dead += dt; this.vy += 700 * dt; this.x += this.vx * dt; const oy = this.y; this.y += this.vy * dt; for (const s of Game.level.surfaces) if (this.vy > 0 && this.x > s.x && this.x < s.x + s.w && oy <= s.y + 1 && this.y >= s.y) { this.y = s.y; this.vy = 0; this.vx = 0; } return; }
    const grounded = !!this.on; let prone = false;
    this.buffer = I.jumpPressed ? 0.12 : this.buffer - dt; this.coyote = grounded ? 0.09 : this.coyote - dt;
    if (I.x) this.face = I.x;
    if (grounded && I.y > 0 && !I.x) prone = true;
    let speed = prone || (grounded && I.lock) ? 0 : I.x * 128;
    this.vx = grounded ? speed : lerp(this.vx, speed, Math.min(1, dt * 14));
    if (this.buffer > 0 && this.coyote > 0) {
      if (prone && this.on?.thin) { this.drop = 0.22; this.on = null; this.y += 2; this.buffer = this.coyote = 0; prone = false; }
      else { this.vy = -368; this.on = null; this.jumping = true; this.buffer = this.coyote = 0; this.spin = 0; prone = false; Sound.play('jump'); FX.dust(this.x, this.y); }
    }
    if (this.jumping && !I.jump && this.vy < -150) this.vy = -150; // a short press makes a short hop
    walk(this, dt); this.x = clamp(this.x, Game.cam + 12, Game.cam + Game.vw - 12);
    if (this.on) { if (this.wasAir) { FX.dust(this.x, this.y, 5); Sound.play('land'); } this.jumping = false; } this.wasAir = !this.on;
    // Eight-way aim
    if (I.y < 0) this.aim = I.x ? -Math.PI / 4 : -Math.PI / 2; else if (I.y > 0 && !prone) this.aim = I.x ? Math.PI / 4 : this.on ? 0 : Math.PI / 2; else this.aim = 0;
    const world = this.face > 0 ? this.aim : Math.PI - this.aim; this.dir = world;
    this.pose = prone ? 'prone' : !this.on ? (this.jumping && !I.fire && !I.y ? 'spin' : 'fall') : Math.abs(this.vx) > 5 ? 'run' : 'stand';
    this.drawAim = lerp(this.drawAim, this.aim, Math.min(1, dt * 26));
    if (this.pose === 'run') { const p = this.phase; this.phase += dt * 13; if (Math.floor(p / Math.PI) !== Math.floor(this.phase / Math.PI)) FX.dust(this.x - this.face * 4, this.y, 1); }
    this.spin += dt * 15;
    if (I.fire && this.cool <= 0) this.shoot();
    if (this.y > 352) this.die(true);
  },

  muzzle() { const a = this.dir; return this.pose === 'prone' ? [this.x + this.face * 28, this.y - 8.5, this.face > 0 ? 0 : Math.PI] : [this.x + Math.cos(a) * 24, this.y - 29 + Math.sin(a) * 24, a]; },
  shoot() {
    const w = Game.weapon, W = WEAPONS[w], [x, y, a] = this.muzzle(), S = (o) => Game.shots.push({ x, y, t: 0, life: 1.2, dmg: 1, r: 3, color: W.color, kind: w, vx: Math.cos(a) * 470, vy: Math.sin(a) * 470, ...o });
    this.cool = W.rate; this.recoil = 1;
    if (w === 'spread') for (let i = -2; i <= 2; i++) S({ vx: Math.cos(a + i * 0.15) * 430, vy: Math.sin(a + i * 0.15) * 430, r: 4 });
    else if (w === 'laser') S({ vx: Math.cos(a) * 760, vy: Math.sin(a) * 760, dmg: 3, r: 5, pierce: new Set() });
    else if (w === 'homing') S({ vx: Math.cos(a) * 330, vy: Math.sin(a) * 330, dmg: 2.4, r: 4, life: 1.8 });
    else { const j = w === 'rapid' ? (Math.random() - 0.5) * 0.07 : 0; S({ vx: Math.cos(a + j) * 490, vy: Math.sin(a + j) * 490 }); }
    FX.add({ k: 'flash', x: x + Math.cos(a) * 3, y: y + Math.sin(a) * 3, r: 17, life: 0.07, color: W.color }); Sound.play(w === 'rapid' ? 'rifle' : w);
  },

  hurt() {
    if (this.safe > 0 || this.dead || Game.god) return;
    if (Game.shield) { Game.shield = 0; this.safe = 1.2; FX.add({ k: 'ring', x: this.x, y: this.y - 20, r: 40, life: 0.4, color: '#8fb8ff' }); Sound.play('clink'); Game.hud(); return; }
    if (--this.hp > 0) { this.safe = 1.5; this.vy = -180; this.on = null; Game.shake(5); Game.stop(0.07); FX.spark(this.x, this.y - 22, '#ff5a4a', 12, 240); Sound.play('die'); Game.hud(); return; }
    this.die(false);
  },
  die(fell) {
    if (this.dead || (Game.god && !fell)) return;
    if (Game.god) { this.y = -10; this.vy = 0; const s = Game.level.surfaces.filter(s => s.x + s.w > this.x - 20).sort((a, b) => a.x - b.x)[0]; if (s) this.x = Math.max(this.x, s.x + 12); return; }
    this.dead = 0.001; this.hp = 0; this.vx = fell ? 0 : -this.face * 75; this.vy = fell ? 0 : -230; this.pose = 'fall'; Game.shake(8); Game.stop(0.12); Sound.play('die');
    if (fell) FX.spark(this.x, 335, THEMES[Game.level.theme].pit[0], 18, 280); else FX.spark(this.x, this.y - 22, '#ff5a4a', 18, 280);
    Game.lostLife();
  },
  draw(c) {
    if (this.dead) { if (this.y < 380) { c.save(); c.translate(this.x, this.y - 6); c.rotate(-this.face * Math.min(1.45, this.dead * 5)); Art.soldier(c, { x: 0, y: 6, face: this.face, phase: 0, pose: 'fall', aim: -0.8, pal: PAL.hero, t: this.t }); c.restore(); } return; }
    if (this.safe > 0 && Math.floor(this.t * 16) % 2) return;
    const a = this.drawAim, w = this.face > 0 ? a : Math.PI - a;
    if (this.on) { c.fillStyle = '#0a061855'; c.beginPath(); c.ellipse(this.x, this.y + 1, 15, 2.6, 0, 0, TAU); c.fill(); }
    Art.soldier(c, { x: this.x, y: this.y, face: this.face, phase: this.phase, pose: this.pose, aim: w, pal: PAL.hero, t: this.t, spin: this.spin, recoil: this.recoil });
    if (Game.shield) { const y = this.y - (this.pose === 'prone' ? 8 : 22), k = 1 + Math.sin(this.t * 6) * 0.04; Art.glow(c, this.x, y, 44 * k, '#5f90ff', Game.shield < 3 && Math.floor(this.t * 8) % 2 ? 0.1 : 0.45); c.strokeStyle = '#b8d0ff'; c.lineWidth = 1.2; c.beginPath(); c.arc(this.x, y, 28 * k, 0, TAU); c.stroke(); }
  },
};

// ---------------------------------------------------------------- Enemy fire
const Fire = {
  orb(x, y, a, v = 135, o = {}) { Game.enemyShots.push({ k: 'orb', x, y, vx: Math.cos(a) * v, vy: Math.sin(a) * v, r: 3.4, t: 0, life: 5, ...o }); },
  at(x, y) { return Math.atan2(Hero.y - 20 - y, Hero.x - x); },
  grenade(x, y, tx) { const T = 1.05; Game.enemyShots.push({ k: 'grenade', x, y, vx: clamp((tx - x) / T, -190, 190), vy: -270, g: 520, r: 4, t: 0, life: 4 }); },
  wave(x, y, dir) { Game.enemyShots.push({ k: 'wave', x, y, vx: dir * 175, vy: 0, r: 9, t: 0, life: 3 }); },
};

// ---------------------------------------------------------------- Regular enemies
const inView = (e, m = 0) => e.x > Game.cam - m && e.x < Game.cam + Game.vw + m;
const glide = dt => Math.min(1, dt * 6);
const trooper = (pal, hp, score, update) => ({ hp, score, w: 15, h: 40, contact: true, init(e) { e.vx = 0; e.vy = 0; e.face = -1; e.phase = 0; e.pose = 'stand'; e.aim = Math.PI; e.cool = 0.9; }, update, draw(c, e) { c.fillStyle = '#0a061855'; if (e.on) { c.beginPath(); c.ellipse(e.x, e.y + 1, 14, 2.5, 0, 0, TAU); c.fill(); } Art.soldier(c, { ...e, pal: PAL[pal] }); if (e.warn) Art.glow(c, e.x + Math.cos(e.aim) * 24, e.y - 29 + Math.sin(e.aim) * 24, 14, '#ff6a7a', 0.9); } });

const ENEMIES = {
  runner: trooper('runner', 1, 100, (e, dt) => {
    e.dir ||= Hero.x < e.x ? -1 : 1; e.face = e.dir; e.vx = e.dir * 98; e.aim = e.dir > 0 ? 0.25 : Math.PI - 0.25; e.phase += dt * 12;
    if (e.on) { const ahead = e.x + e.dir * 16, s = Game.level.surfaces.some(s => ahead > s.x && ahead < s.x + s.w && s.y >= e.y - 4 && s.y < e.y + 70); if (!s || e.hitWall) { e.vy = -340; e.on = null; } }
    walk(e, dt); e.pose = e.on ? 'run' : 'fall';
  }),
  rifle: trooper('rifle', 2, 200, (e, dt) => {
    walk(e, dt); e.face = Hero.x < e.x ? -1 : 1; const a = Fire.at(e.x, e.y - 29); e.aim = Math.round(a / (Math.PI / 4)) * Math.PI / 4; if (e.aim > 2.2 || e.aim < 0.8) { /* natural angle */ } else e.aim = e.face > 0 ? 0.785 : 2.356;
    if (inView(e, -8)) e.cool -= dt; e.warn = e.cool < 0.32;
    if (e.cool <= 0) { e.cool = Game.easy ? 2.2 : 1.6; Fire.orb(e.x + Math.cos(e.aim) * 24, e.y - 29 + Math.sin(e.aim) * 24, e.aim, 165); e.recoil = 1; Sound.play('enemy'); } e.recoil = Math.max(0, (e.recoil || 0) - dt * 6);
  }),
  grenadier: trooper('grenadier', 4, 300, (e, dt) => {
    walk(e, dt); e.face = Hero.x < e.x ? -1 : 1; e.aim = e.face > 0 ? -0.8 : Math.PI + 0.8; e.pose = e.cool > 0.7 ? 'crouch' : 'stand'; if (inView(e, -8)) e.cool -= dt; e.warn = e.cool < 0.32;
    if (e.cool <= 0) { e.cool = Game.easy ? 2.8 : 2.1; Fire.grenade(e.x + e.face * 12, e.y - 40, Hero.x); e.recoil = 1; Sound.play('homing'); } e.recoil = Math.max(0, (e.recoil || 0) - dt * 6);
  }),
  turret: {
    hp: 9, score: 500, w: 32, h: 34, metal: true, init(e) { e.a = Math.PI; e.cool = 1.4; e.n = 0; },
    update(e, dt) { const w = Fire.at(e.x, e.y - 22), d = Math.atan2(Math.sin(w - e.a), Math.cos(w - e.a)); e.a += clamp(d, -1.7 * dt, 1.7 * dt); e.cool -= dt; if (e.cool <= 0 && inView(e, -8) && Math.sin(e.a) < 0.5) { Fire.orb(e.x + Math.cos(e.a) * 24, e.y - 22 + Math.sin(e.a) * 24, e.a, 150); e.kick = 1; Sound.play('enemy'); e.cool = ++e.n % 3 ? 0.2 : Game.easy ? 2.3 : 1.6; } e.kick = Math.max(0, (e.kick || 0) - dt * 7); },
    draw(c, e) {
      drawCannon(c, e.x, e.y - 22, e.a, e.kick || 0, 1);
      c.fillStyle = OUT; c.beginPath(); c.moveTo(e.x - 20, e.y); c.lineTo(e.x - 13, e.y - 15); c.lineTo(e.x + 13, e.y - 15); c.lineTo(e.x + 20, e.y); c.fill(); c.fillStyle = '#4a5262'; c.beginPath(); c.moveTo(e.x - 18, e.y); c.lineTo(e.x - 12, e.y - 13.5); c.lineTo(e.x + 12, e.y - 13.5); c.lineTo(e.x + 18, e.y); c.fill();
      c.fillStyle = '#8792a5'; c.fillRect(e.x - 12, e.y - 13.5, 24, 1.5); c.fillStyle = '#e0a52e'; for (let i = -1; i < 2; i++) c.fillRect(e.x + i * 9 - 2, e.y - 8, 4, 4);
    },
  },
  drone: {
    hp: 2, score: 200, w: 26, h: 18, fly: true, contact: true, init(e, h) { e.y = h || 90 + (e.x * 7 % 70); e.by = e.y; e.cool = 1.3; e.t = e.x; e.vx = -70; },
    update(e, dt) { const want = Hero.x + Math.sin(e.t * 0.9) * 110; e.vx = lerp(e.vx, clamp(want - e.x, -95, 95), dt * 1.6); e.x += e.vx * dt; e.y = e.by + Math.sin(e.t * 2.6) * 16; e.cool -= dt; e.warn = e.cool < 0.35; if (e.cool <= 0 && inView(e, -8)) { e.cool = Game.easy ? 2.6 : 1.9; Fire.orb(e.x, e.y - 2, Fire.at(e.x, e.y), 125); Sound.play('enemy'); } },
    draw(c, e) {
      const hive = Game.level.theme === 'hive', y = e.y - 9; c.save(); c.translate(e.x, y); c.rotate(clamp(e.vx * 0.003, -0.3, 0.3));
      if (hive) { // a moth-like thing with beating wings
        const f = Math.sin(e.t * 34) * 8; for (const s of [-1, 1]) { c.fillStyle = '#7dffe088'; c.beginPath(); c.moveTo(s * 3, -4); c.quadraticCurveTo(s * 18, -16 - f, s * 23, -2 - f); c.quadraticCurveTo(s * 14, 5, s * 3, 1); c.fill(); }
        c.fillStyle = OUT; c.beginPath(); c.ellipse(0, 1, 9, 11, 0, 0, TAU); c.fill(); c.fillStyle = '#8a3a72'; c.beginPath(); c.ellipse(0, 1, 7.6, 9.6, 0, 0, TAU); c.fill(); c.fillStyle = '#d06a9a'; c.beginPath(); c.ellipse(2, -2, 4.4, 5, 0, 0, TAU); c.fill();
      } else {
        const f = Math.abs(Math.sin(e.t * 40)); for (const s of [-1, 1]) { c.strokeStyle = OUT; c.lineWidth = 3; c.beginPath(); c.moveTo(0, -2); c.lineTo(s * 16, -7); c.stroke(); c.fillStyle = '#d8e4ff66'; c.beginPath(); c.ellipse(s * 16, -10, 4 + f * 8, 1.6, 0, 0, TAU); c.fill(); c.fillStyle = '#6a7488'; c.fillRect(s * 16 - 2, -10, 4, 5); }
        c.fillStyle = OUT; c.beginPath(); c.roundRect(-12, -7, 24, 15, 7); c.fill(); c.fillStyle = '#4c5568'; c.beginPath(); c.roundRect(-10.6, -5.6, 21.2, 12.2, 6); c.fill(); c.fillStyle = '#929db2'; c.beginPath(); c.roundRect(-8, -5, 16, 4, 2); c.fill();
      }
      c.fillStyle = e.warn ? '#fff' : '#ff4a5a'; c.beginPath(); c.arc(0, 2, 3.4, 0, TAU); c.fill(); c.restore(); Art.glow(c, e.x, y + 2, e.warn ? 20 : 12, '#ff5a6a', 0.8);
    },
  },
  crawler: {
    hp: 1, score: 100, w: 26, h: 17, contact: true, init(e) { e.vx = 0; e.vy = 0; },
    update(e, dt) { e.dir ||= Hero.x < e.x ? -1 : 1; e.vx = e.dir * (e.on ? 125 : 150); if (e.on && ((Math.abs(Hero.x - e.x) < 85 && !e.leapt) || e.hitWall || !Game.level.surfaces.some(s => e.x + e.dir * 14 > s.x && e.x + e.dir * 14 < s.x + s.w && s.y >= e.y - 4))) { e.vy = -295; e.on = null; e.leapt = true; } walk(e, dt); },
    draw(c, e) {
      c.save(); c.translate(e.x, e.y); c.scale(e.dir || -1, 1); if (!e.on) c.rotate(clamp(e.vy * 0.002, -0.5, 0.5));
      for (let i = 0; i < 4; i++) { const p = e.t * 24 + i * 1.7, x = -7 + i * 4.5, k = e.on ? Math.sin(p) * 4 : 5; for (const [w, s] of [[3.6, OUT], [1.7, '#9a4a80']]) { c.strokeStyle = s; c.lineWidth = w; c.beginPath(); c.moveTo(x, -7); c.lineTo(x + k * 0.6 + (i - 1.5) * 3, -14); c.lineTo(x + k + (i - 1.5) * 5, 0); c.stroke(); } }
      c.fillStyle = OUT; c.beginPath(); c.ellipse(-3, -9, 13, 7, -0.1, 0, TAU); c.ellipse(9, -8, 7.5, 6, 0, 0, TAU); c.fill(); c.fillStyle = '#6a2a62'; c.beginPath(); c.ellipse(-3, -9, 11.6, 5.7, -0.1, 0, TAU); c.fill(); c.fillStyle = '#b0528a'; c.beginPath(); c.ellipse(-3, -11.4, 8.5, 2.6, -0.1, 0, TAU); c.fill();
      c.fillStyle = '#8a3a72'; c.beginPath(); c.ellipse(9, -8, 6.2, 4.7, 0, 0, TAU); c.fill(); c.fillStyle = '#fff0e0'; for (const y of [-5, -8]) { c.beginPath(); c.moveTo(13, y); c.lineTo(19, y + 2); c.lineTo(13, y + 2.6); c.fill(); } c.fillStyle = '#d8ff6a'; c.beginPath(); c.arc(10.5, -10, 1.8, 0, TAU); c.fill(); c.restore();
    },
  },
  egg: {
    hp: 7, score: 400, w: 28, h: 36, init(e) { e.cool = 1; e.n = 0; },
    update(e, dt) { if (!inView(e, -10)) return; e.cool -= dt; if (e.cool <= 0 && e.n < 5) { e.n++; e.cool = Game.easy ? 2.8 : 2; Game.spawn('crawler', e.x, null, e.y - 20); FX.spark(e.x, e.y - 34, '#7dffcf', 8); } },
    draw(c, e) {
      const k = 1 + Math.sin(e.t * 5) * 0.04 + (e.cool < 0.4 ? 0.08 : 0); c.save(); c.translate(e.x, e.y); c.scale(k, 2 - k); Art.glow(c, 0, -18, 38, '#38e0a8', 0.5);
      c.fillStyle = OUT; c.beginPath(); c.moveTo(-17, 1); c.bezierCurveTo(-19, -26, -8, -39, 0, -39); c.bezierCurveTo(8, -39, 19, -26, 17, 1); c.fill(); const g = c.createRadialGradient(3, -20, 2, 0, -17, 24); g.addColorStop(0, '#c8ffe0'); g.addColorStop(0.4, '#48b894'); g.addColorStop(1, '#4a1f58'); c.fillStyle = g; c.beginPath(); c.moveTo(-15.5, 0); c.bezierCurveTo(-17, -25, -7, -37, 0, -37); c.bezierCurveTo(7, -37, 17, -25, 15.5, 0); c.fill();
      c.fillStyle = '#2a103c99'; c.beginPath(); c.ellipse(Math.sin(e.t * 4) * 2, -15, 6, 9, Math.sin(e.t * 3) * 0.4, 0, TAU); c.fill(); c.strokeStyle = '#d0709a'; c.lineWidth = 2; for (const s of [-1, 1]) { c.beginPath(); c.moveTo(s * 15, 0); c.quadraticCurveTo(s * 13, -20, s * 5, -30); c.stroke(); } c.restore();
    },
  },
  spitter: {
    hp: 5, score: 400, w: 24, h: 42, contact: true, init(e) { e.vx = e.vy = 0; e.cool = 1.2; },
    update(e, dt) { walk(e, dt); e.face = Hero.x < e.x ? -1 : 1; if (inView(e, -8)) e.cool -= dt; e.warn = e.cool < 0.4; if (e.cool <= 0) { e.cool = Game.easy ? 2.6 : 1.9; const a = Fire.at(e.x, e.y - 36); for (const d of [-0.2, 0, 0.2]) Fire.orb(e.x + e.face * 12, e.y - 36, a + d, 140, { color: '#7dff9a' }); Sound.play('enemy'); } },
    draw(c, e) {
      const s = Math.sin(e.t * 2.6) * 3; c.save(); c.translate(e.x, e.y); c.scale(e.face || -1, 1); for (const [w, k, o] of [[19, OUT, 0], [16, '#5a2358', 0], [6, '#b0528a', 3]]) { c.strokeStyle = k; c.lineWidth = w; c.beginPath(); c.moveTo(o - 2, -5); c.bezierCurveTo(-12 + o, -16, -8 + s + o, -28, 2 + s + o * 0.6, -36); c.stroke(); }
      c.translate(4 + s, -38); const m = e.warn ? 0.5 : 0.16; for (const [a, k] of [[-m, 1], [m, -1]]) { c.save(); c.rotate(a); c.fillStyle = OUT; c.beginPath(); c.ellipse(5, -3 * k, 15, 7, 0, 0, TAU); c.fill(); c.fillStyle = k > 0 ? '#a0467e' : '#6a2a62'; c.beginPath(); c.ellipse(5, -3 * k, 13.4, 5.5, 0, 0, TAU); c.fill(); c.fillStyle = '#fff0e0'; for (let i = 0; i < 4; i++) { c.beginPath(); c.moveTo(6 + i * 3, -k); c.lineTo(8 + i * 3, 3.2 * k); c.lineTo(9 + i * 3, -k); c.fill(); } c.restore(); }
      c.fillStyle = '#d8ff6a'; for (const [x, y, r] of [[2, -7, 2.4], [8, -7.5, 1.7]]) { c.beginPath(); c.arc(x, y, r, 0, TAU); c.fill(); } if (e.warn) Art.glow(c, 14, 0, 18, '#7dff9a', 0.9); c.restore();
    },
  },
  carrier: { // flying supply capsule; shoot it to drop its contents
    hp: 1, score: 100, w: 34, h: 18, fly: true, init(e, item) { e.item = item; e.x = Game.cam - 20; e.by = 105; e.y = 105; },
    update(e, dt) { e.x += 118 * dt; e.y = e.by + Math.sin(e.t * 3) * 26; if (e.x > Game.cam + Game.vw + 40) e.gone = true; },
    draw(c, e) { const y = e.y - 9, col = WEAPONS[e.item].color; for (const s of [-1, 1]) { c.fillStyle = OUT; c.beginPath(); c.moveTo(e.x + s * 8, y - 4); c.lineTo(e.x + s * 24, y - 13 + Math.sin(e.t * 22) * 3); c.lineTo(e.x + s * 21, y + 2); c.fill(); c.fillStyle = '#c4cbd8'; c.beginPath(); c.moveTo(e.x + s * 9, y - 3); c.lineTo(e.x + s * 22, y - 11 + Math.sin(e.t * 22) * 3); c.lineTo(e.x + s * 20, y); c.fill(); } c.fillStyle = OUT; c.beginPath(); c.roundRect(e.x - 15, y - 9, 30, 18, 9); c.fill(); c.fillStyle = '#dfe4ec'; c.beginPath(); c.roundRect(e.x - 13.5, y - 7.5, 27, 15, 7.5); c.fill(); c.fillStyle = '#8d97a8'; c.beginPath(); c.roundRect(e.x - 12, y + 1, 24, 6, 5); c.fill(); c.fillStyle = col; c.fillRect(e.x - 5, y - 7.5, 10, 15); Art.glow(c, e.x, y, 26, col, 0.55); },
  },
};

function drawCannon(c, x, y, a, kick, k) {
  c.save(); c.translate(x, y); c.rotate(a); c.scale(k, k); const r = -kick * 4;
  c.fillStyle = OUT; c.beginPath(); c.roundRect(4 + r, -5.5, 24, 11, 2); c.fill(); c.fillStyle = '#5c667a'; c.fillRect(5 + r, -4, 21, 8); c.fillStyle = '#a4afc2'; c.fillRect(5 + r, -4, 21, 2); c.fillStyle = '#2a303d'; c.fillRect(21 + r, -5, 5, 10); c.rotate(-a);
  c.fillStyle = OUT; c.beginPath(); c.arc(0, 0, 13.5, 0, TAU); c.fill(); const g = c.createLinearGradient(-8, 10, 8, -10); g.addColorStop(0, '#343c4c'); g.addColorStop(1, '#95a1b6'); c.fillStyle = g; c.beginPath(); c.arc(0, 0, 12, 0, TAU); c.fill(); c.fillStyle = '#ff4a4a'; c.beginPath(); c.arc(0, 0, 4, 0, TAU); c.fill(); c.restore(); Art.glow(c, x, y, 13 * k, '#ff5a4a', 0.7);
}

// ---------------------------------------------------------------- Bosses
// Each boss puts hittable parts into Game.enemies; Game.boss tracks the health bar and the finish.
const BOSSES = {
  gate: {
    label: 'Canopy gate', width: 130,
    make(B, X) {
      B.X = X; B.guns = [[X + 14, 128], [X + 4, 200]].map(([x, y], i) => Game.add({ type: 'part', x, y: y + 16, hp: 24, w: 34, h: 34, score: 1000, metal: true, a: Math.PI, cool: 1.5 + i, n: 0, draw(c) { drawCannon(c, x, y, this.a, this.kick || 0, 1.25); }, update(e, dt) { ENEMIES.turret.update.call(0, Object.assign(e, { y: y + 22 }), dt); e.y = y + 16; } }));
      B.core = Game.add({ type: 'part', x: X + 8, y: 290, hp: 62, w: 34, h: 40, score: 5000, core: true, draw() {}, update() {} }); B.cool = 2.5; B.parts = [...B.guns, B.core];
    },
    update(B, dt) {
      B.open = B.guns.every(g => g.dead); B.core.armor = !B.open; B.gate = lerp(B.gate || 0, B.open ? 1 : 0, glide(dt)); B.cool -= dt;
      if (B.cool <= 0) { if (B.open) { const a = Fire.at(B.X - 8, 270); for (const d of [-0.3, 0, 0.3]) Fire.orb(B.X - 10, 270, a + d, 150); B.n = (B.n || 0) + 1; if (B.n % 2) Fire.grenade(B.X + 10, 80, Hero.x); B.cool = Game.easy ? 1.9 : 1.35; Sound.play('enemy'); } else { Fire.grenade(B.X + 10, 80, Hero.x); B.cool = Game.easy ? 3.4 : 2.5; Sound.play('homing'); } }
    },
    draw(c, B) {
      const X = B.X, g = c.createLinearGradient(X, 0, X + 160, 0); g.addColorStop(0, '#6d6577'); g.addColorStop(0.3, '#463f55'); g.addColorStop(1, '#231d33'); c.fillStyle = OUT; c.beginPath(); c.moveTo(X - 10, 300); c.lineTo(X + 4, 74); c.lineTo(X + 24, 60); c.lineTo(X + 200, 60); c.lineTo(X + 200, 300); c.fill();
      c.fillStyle = g; c.beginPath(); c.moveTo(X - 8, 300); c.lineTo(X + 6, 76); c.lineTo(X + 25, 62); c.lineTo(X + 200, 62); c.lineTo(X + 200, 300); c.fill();
      c.strokeStyle = '#1d182b'; c.lineWidth = 2; for (const y of [104, 162, 236]) { c.beginPath(); c.moveTo(X + 6 - (y - 76) * 0.06, y); c.lineTo(X + 200, y); c.stroke(); } for (const x of [58, 104, 150]) { c.beginPath(); c.moveTo(X + x, 62); c.lineTo(X + x - 6, 300); c.stroke(); }
      c.fillStyle = '#a79bb0'; for (let i = 0; i < 24; i++) { c.beginPath(); c.arc(X + 48 + (i % 8) * 18, 110 + Math.floor(i / 8) * 58, 1.4, 0, TAU); c.fill(); }
      c.fillStyle = '#ffb066'; for (const [x, y] of [[74, 84], [92, 84], [120, 132], [74, 190], [120, 190], [92, 262]]) c.fillRect(X + x, y, 11, 6); c.fillStyle = '#ffd7a0'; c.beginPath(); c.moveTo(X - 8, 300); c.lineTo(X + 6, 76); c.lineTo(X + 25, 62); c.lineTo(X + 27, 62); c.lineTo(X + 8, 77); c.lineTo(X - 5.5, 300); c.fill();
      c.strokeStyle = OUT; c.lineWidth = 3; c.beginPath(); c.moveTo(X + 60, 60); c.lineTo(X + 60, 20); c.stroke(); Art.glow(c, X + 60, 20, 16, '#ff5a4a', Math.sin(B.t * 6) * 0.5 + 0.5);
      for (const y of [92, 256, 290]) { c.fillStyle = '#4d8040'; c.beginPath(); c.ellipse(X + 34 + y % 40, y + 6, 20, 7, 0.3, 0, TAU); c.fill(); c.fillStyle = '#8fc04f'; c.beginPath(); c.ellipse(X + 38 + y % 40, y + 3, 12, 3, 0.3, 0, TAU); c.fill(); }
      const y = 270, k = B.gate; c.fillStyle = OUT; c.beginPath(); c.roundRect(X - 13, y - 25, 44, 48, 6); c.fill(); if (!B.core.dead) { const p = 0.8 + Math.sin(B.t * 8) * 0.2; c.fillStyle = '#ff4a3a'; c.beginPath(); c.arc(X + 9, y, 15, 0, TAU); c.fill(); c.fillStyle = '#ffe0a0'; c.beginPath(); c.arc(X + 9, y, 8 * p, 0, TAU); c.fill(); Art.glow(c, X + 9, y, 42 * p, '#ff5a3a', k * 0.9); c.fillStyle = '#7d7489'; c.fillRect(X - 11, y - 23, 40, 22 * (1 - k) + 2); c.fillRect(X - 11, y + 21 - 22 * (1 - k), 40, 22 * (1 - k)); c.fillStyle = '#e0a52e'; c.fillRect(X - 11, y - 3 - 20 * k, 40, 2.4); c.fillRect(X - 11, y + 20 * k, 40, 2.4); }
    },
  },

  walker: {
    label: 'Goliath walker', width: 0,
    make(B, X) {
      B.home = X; B.hull = Game.add({ type: 'part', x: X - 40, y: 215, hp: 130, w: 92, h: 62, score: 8000, core: true, metal: true, contact: true, draw() {}, update() {} }); B.parts = [B.hull];
      Object.assign(B, { x: X + 90, y: 0, vy: 0, dir: -1, mode: 'walk', timer: 2.4, step: 0, a: Math.PI, n: 0 });
    },
    update(B, dt) {
      const L = Game.cam + 150, R = Game.cam + Game.vw - 62, rage = B.hull.hp < 75; B.timer -= dt; const d = Fire.at(B.x - 20, 176 + B.y) - B.a; B.a += clamp(Math.atan2(Math.sin(d), Math.cos(d)), -1.8 * dt, 1.8 * dt); B.kick = Math.max(0, (B.kick || 0) - dt * 6);
      if (B.mode === 'walk') { B.x += B.dir * (rage ? 62 : 42) * dt; B.step += dt * (rage ? 6 : 4); if (B.x < L) B.dir = 1; if (B.x > R) B.dir = -1; if (B.timer <= 0) { B.mode = ['cannon', 'leap', 'missile'][B.n++ % 3]; B.timer = B.mode === 'leap' ? 0.55 : 0.4; B.shots = 0; } }
      else if (B.mode === 'cannon') { if (B.timer <= 0) { for (const s of B.shots % 2 ? [-0.12, 0.12] : [-0.25, 0, 0.25]) Fire.orb(B.x - 20 + Math.cos(B.a) * 40, 176 + Math.sin(B.a) * 40, B.a + s, 170); B.kick = 1; Sound.play('enemy'); B.timer = 0.34; if (++B.shots >= (rage ? 5 : 3)) this.rest(B, rage); } }
      else if (B.mode === 'missile') { if (B.timer <= 0) { Game.add({ type: 'part', x: B.x + 20, y: 148, hp: 1, w: 16, h: 14, score: 50, contact: true, fly: true, a: -Math.PI / 2, life: 4.2, update: missile, draw: drawMissile }); Sound.play('homing'); B.timer = 0.4; if (++B.shots >= (rage ? 4 : 3)) this.rest(B, rage); } }
      else if (B.mode === 'leap') { B.squat = clamp(1 - B.timer / 0.55, 0, 1); if (B.timer <= 0) { B.mode = 'air'; B.vy = -430; B.vx = clamp((Hero.x - B.x) / 0.95, -150, 150); B.squat = 0; Sound.play('jump'); } }
      else if (B.mode === 'air') { B.vy += 900 * dt; B.y += B.vy * dt; B.x = clamp(B.x + B.vx * dt, L - 60, R); if (B.y >= 0) { B.y = 0; Game.shake(9); Sound.play('boom'); FX.dust(B.x - 40, 300, 10); FX.dust(B.x + 40, 300, 10); Fire.wave(B.x - 44, 300, -1); Fire.wave(B.x + 44, 300, 1); this.rest(B, rage); } }
      B.hull.x = B.x; B.hull.y = 212 + B.y; if (!B.hull.dead && B.hull.hp < 75 && Math.random() < dt * 14) FX.add({ k: 'smoke', x: B.x + 20, y: 160 + B.y, vy: -50, r: 7, life: 0.9 });
    },
    rest(B, rage) { B.mode = 'walk'; B.timer = rage ? 1 : 1.9; B.dir = B.x > Game.cam + Game.vw / 2 ? -1 : 1; },
    draw(c, B) {
      if (B.hull.dead) return; const x = B.x, bob = B.mode === 'walk' ? Math.abs(Math.sin(B.step)) * 4 : 0, y = 196 + B.y - bob + (B.squat || 0) * 18, leg = (ph, back) => { const w = B.mode === 'walk', fx = x + (back ? 24 : -20) + (w ? Math.cos(ph) * 22 : 0), fy = 292 + Math.min(0, B.y) - (w ? Math.max(0, Math.sin(ph)) * 14 : 0) + (B.mode === 'air' ? 6 : 0); const col = back ? '#39424f' : '#5c687b', dk = back ? '#232a35' : '#363f4e'; Art.limb(c, x + (back ? 14 : -10), y + 12, fx, fy - 6, 46, 50, 1, 17, col, dk, 13); c.fillStyle = OUT; c.beginPath(); c.roundRect(fx - 25, fy - 9, 46, 18, 5); c.fill(); c.fillStyle = dk; c.beginPath(); c.roundRect(fx - 23, fy - 7, 42, 14, 4); c.fill(); c.fillStyle = back ? '#6c7a8c' : '#a9b7c8'; c.fillRect(fx - 20, fy - 7, 36, 2.4); };
      leg(B.step + Math.PI, true);
      c.fillStyle = OUT; c.beginPath(); c.roundRect(x + 4, y - 58, 40, 24, 4); c.fill(); c.fillStyle = '#6b3b34'; c.beginPath(); c.roundRect(x + 6, y - 56, 36, 20, 3); c.fill(); c.fillStyle = '#ffb347'; for (let i = 0; i < 3; i++) { c.beginPath(); c.arc(x + 13 + i * 11, y - 46, 3.6, 0, TAU); c.fill(); }
      const hull = k => { c.beginPath(); c.moveTo(x - 56 + k, y - 12); c.lineTo(x - 36 + k * 0.6, y - 40 + k); c.lineTo(x + 34 - k * 0.6, y - 42 + k); c.lineTo(x + 54 - k, y - 14); c.lineTo(x + 40 - k * 0.6, y + 20 - k); c.lineTo(x - 38 + k * 0.6, y + 20 - k); c.closePath(); c.fill(); }; c.fillStyle = OUT; hull(0); const g = c.createLinearGradient(x, y - 42, x, y + 20); g.addColorStop(0, '#c55b3c'); g.addColorStop(0.5, '#8a3530'); g.addColorStop(1, '#431c26'); c.fillStyle = g; hull(2);
      c.fillStyle = '#ffc49a'; c.beginPath(); c.moveTo(x - 34, y - 37); c.lineTo(x + 32, y - 39); c.lineTo(x + 33, y - 36.5); c.lineTo(x - 36, y - 34.5); c.fill(); c.strokeStyle = '#33141d'; c.lineWidth = 1.6; c.beginPath(); c.moveTo(x - 50, y - 10); c.lineTo(x + 50, y - 12); c.moveTo(x + 14, y - 38); c.lineTo(x + 18, y + 18); c.stroke(); c.fillStyle = '#e0a52e'; for (let i = 0; i < 4; i++) c.fillRect(x + 22 + i * 7, y + 2, 4, 9);
      c.fillStyle = '#160d18'; c.beginPath(); c.moveTo(x - 46, y - 16); c.lineTo(x - 34, y - 31); c.lineTo(x - 8, y - 32); c.lineTo(x - 6, y - 17); c.fill(); c.fillStyle = B.hull.hp < 75 ? '#ff4a3a' : '#ffd24a'; c.fillRect(x - 38, y - 26, 27, 5); Art.glow(c, x - 25, y - 24, 30, '#ff8a3a', 0.7); drawCannon(c, x - 20, y - 4, B.a, B.kick || 0, 1.5); leg(B.step, false);
    },
  },

  heart: {
    label: 'Hive heart', width: 110,
    make(B, X) { B.X = X; B.head = Game.add({ type: 'part', x: X + 6, y: 224, hp: 190, w: 92, h: 104, score: 12000, core: true, contact: true, draw() {}, update() {} }); B.parts = [B.head]; Object.assign(B, { mode: 'shut', timer: 2, jaw: 0, n: 0, spin: 0 }); },
    update(B, dt) {
      const rage = B.head.hp < 95, X = B.X, y = 176 + Math.sin(B.t * 1.1) * 26; B.y = y; B.head.y = y + 50; B.timer -= dt; B.jaw = lerp(B.jaw, B.mode === 'open' ? 1 : 0, glide(dt)); B.head.soft = B.jaw > 0.4 ? 1 : 0.35;
      if (B.mode === 'shut') { if (B.timer <= 0) { B.mode = 'open'; B.timer = rage ? 3.6 : 3; B.tick = 0.5; B.n++; } else if (rage || Game.enemies.filter(e => e.type === 'crawler').length < 2) { B.brood = (B.brood ?? 1) - dt; if (B.brood <= 0) { B.brood = rage ? 1.4 : 1.8; Game.spawn('crawler', Game.cam + Game.vw + 10, null, 290); } } }
      else {
        if (B.timer <= 0) { B.mode = 'shut'; B.timer = rage ? 1.5 : 2.4; }
        B.tick -= dt; if (B.tick <= 0) { const mx = X - 34, my = y + 14, C = { color: '#ff8ad0' }; if (B.n % 3 === 1) { const a = Fire.at(mx, my); for (const s of rage ? [-0.4, -0.2, 0, 0.2, 0.4] : [-0.24, 0, 0.24]) Fire.orb(mx, my, a + s, 160, C); B.tick = 0.75; } else if (B.n % 3 === 2) { B.spin += 0.42; Fire.orb(mx, my, Math.PI + Math.sin(B.spin) * 1.05, 150, C); B.tick = rage ? 0.12 : 0.17; } else { Fire.grenade(mx, my - 20, Hero.x + (Math.random() - 0.5) * 90); B.tick = rage ? 0.42 : 0.6; } Sound.play('enemy'); }
      }
    },
    draw(c, B) {
      const X = B.X, y = B.y || 176, dead = B.head.dead; for (let i = 0; i < 6; i++) { const by = [18, 60, 340, 300, 110, 250][i]; for (const [w, k] of [[22 - i * 2, OUT], [18 - i * 2, i % 2 ? '#5a2358' : '#74305f'], [4, '#c2688f']]) { c.strokeStyle = k; c.lineWidth = w; c.beginPath(); c.moveTo(X + 180, by); c.bezierCurveTo(X + 110, by + Math.sin(B.t * 2 + i) * 14, X + 90, y, X + 44, y); c.stroke(); } }
      if (dead) return; const J = B.jaw, p = 1 + Math.sin(B.t * 7) * 0.015; c.save(); c.translate(X + 8, y); c.scale(p, p); Art.glow(c, 10, 0, 120, '#b0388a', 0.5);
      c.save(); c.translate(16, 16); c.rotate(-J * 0.5); c.fillStyle = OUT; c.beginPath(); c.moveTo(14, -8); c.quadraticCurveTo(-34, 2, -62, 8); c.quadraticCurveTo(-46, 42, 22, 38); c.fill(); c.fillStyle = '#6a2a62'; c.beginPath(); c.moveTo(14, -5); c.quadraticCurveTo(-34, 5, -58, 10); c.quadraticCurveTo(-42, 38, 20, 35); c.fill(); c.fillStyle = '#ffeedd'; for (let i = 0; i < 6; i++) { c.beginPath(); c.moveTo(-56 + i * 11, 9 - i * 1.5); c.lineTo(-52 + i * 11, -7 - i); c.lineTo(-47 + i * 11, 7 - i * 1.5); c.fill(); } c.restore();
      if (J > 0.1) { c.fillStyle = '#ffb0e0'; c.globalAlpha = J; c.beginPath(); c.ellipse(-22, 14, 20, 9 * J, 0, 0, TAU); c.fill(); c.globalAlpha = 1; Art.glow(c, -28, 14, 50, '#ff5ab8', J); }
      c.fillStyle = OUT; c.beginPath(); c.moveTo(-66, 10); c.bezierCurveTo(-70, -34, -34, -66, 18, -62); c.bezierCurveTo(66, -58, 74, 20, 36, 34); c.bezierCurveTo(10, 20, -26, 8, -66, 10); c.fill(); const g = c.createRadialGradient(-10, -42, 6, 4, -8, 76); g.addColorStop(0, '#f09ac0'); g.addColorStop(0.35, '#b0528a'); g.addColorStop(1, '#3c1546'); c.fillStyle = g; c.beginPath(); c.moveTo(-63, 7); c.bezierCurveTo(-66, -32, -33, -63, 18, -59); c.bezierCurveTo(62, -55, 70, 18, 35, 31); c.bezierCurveTo(10, 17, -26, 5, -63, 7); c.fill();
      c.strokeStyle = '#5a1f52'; c.lineWidth = 3; for (let i = 0; i < 4; i++) { c.beginPath(); c.moveTo(-14 + i * 14, -58 + i * 2); c.quadraticCurveTo(-2 + i * 16, -34, -4 + i * 14, -14 + i * 7); c.stroke(); } c.fillStyle = '#ffeedd'; for (let i = 0; i < 6; i++) { c.beginPath(); c.moveTo(-61 + i * 11, 6); c.lineTo(-56 + i * 11, 21); c.lineTo(-52 + i * 11, 6 + i); c.fill(); }
      const lit = B.head.hp < 95 ? '#ff5a4a' : '#d8ff6a'; for (const [ex, ey, r] of [[-36, -22, 8], [-18, -32, 6], [-47, -10, 4.4]]) { c.fillStyle = OUT; c.beginPath(); c.arc(ex, ey, r + 2, 0, TAU); c.fill(); c.fillStyle = lit; c.beginPath(); c.arc(ex, ey, r, 0, TAU); c.fill(); c.fillStyle = OUT; c.beginPath(); c.ellipse(ex - 1.5, ey + 1, r * 0.25, r * 0.7, 0, 0, TAU); c.fill(); Art.glow(c, ex, ey, r * 3, lit, 0.5); } c.restore();
    },
  },
};
function missile(e, dt) { if ((e.life -= dt) <= 0) { e.hp = 0; Game.kill(e); return; } const t = 4.2 - e.life, d = Fire.at(e.x, e.y) - e.a; if (t > 0.5) e.a += clamp(Math.atan2(Math.sin(d), Math.cos(d)), -2.1 * dt, 2.1 * dt); e.x += Math.cos(e.a) * 135 * dt; e.y += Math.sin(e.a) * 135 * dt; if (e.y > 298) Game.kill(e); if (Math.random() < dt * 30) FX.add({ k: 'smoke', x: e.x, y: e.y - 7, r: 3, life: 0.5, light: true }); }
function drawMissile(c) { c.save(); c.translate(this.x, this.y - 7); c.rotate(this.a); c.fillStyle = OUT; c.beginPath(); c.roundRect(-10, -5, 21, 10, 5); c.fill(); c.fillStyle = '#e2dcd2'; c.beginPath(); c.roundRect(-8.5, -3.5, 18, 7, 3.5); c.fill(); c.fillStyle = '#e8322f'; c.fillRect(3, -3.5, 4, 7); c.restore(); Art.glow(c, this.x - Math.cos(this.a) * 12, this.y - 7 - Math.sin(this.a) * 12, 14, '#ffa04a', 0.9); }
