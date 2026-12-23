// Main loop, camera, collisions, rounds and menus.
const $ = id => document.getElementById(id);
const Store = { get(k, d) { try { return JSON.parse(localStorage.getItem('jungle-breach.' + k)) ?? d; } catch { return d; } }, set(k, v) { try { localStorage.setItem('jungle-breach.' + k, JSON.stringify(v)); } catch { /* storage may be blocked */ } } };

const Game = {
  mode: 'title', time: 0, cam: 0, vw: 640, stage: 0, score: 0, lives: 5, weapon: 'rifle', shield: 0, easy: true, god: false,
  shots: [], enemyShots: [], enemies: [], items: [], quake: 0, freeze: 0, quality: 1,
  calm: matchMedia('(prefers-reduced-motion: reduce)').matches,

  // ---- Set-up ----
  init() {
    this.canvas = $('view'); this.c = this.canvas.getContext('2d', { alpha: false }); this.high = Store.get('high', 0); this.easy = Store.get('easy', true);
    const touch = matchMedia('(pointer: coarse)').matches; document.body.classList.toggle('touch', touch); addEventListener('touchstart', () => { if (!document.body.classList.contains('touch')) { document.body.classList.add('touch'); this.resize(); } }, { once: true, passive: true });
    Input.autoFire = Store.get('auto', touch); Sound.muted = Store.get('muted', false); Input.init(cmd => this.command(cmd));
    new ResizeObserver(() => this.resize()).observe($('stage')); document.fonts?.ready.then(() => this.resize());
    document.addEventListener('click', e => { const b = e.target.closest('[data-do]'); if (b) { Sound.start(); Sound.play('ui'); this.command(b.dataset.do); } });
    this.load(0); this.resize(); this.menu('title'); let last = performance.now(), acc = 0;
    let slow = 0; const loop = now => { requestAnimationFrame(loop); const ms = now - last;
      // Slow device: after a run of long frames, render fewer pixels.
      slow = ms > 23 && ms < 200 ? slow + 1 : Math.max(0, slow - 2); if (slow > 45 && this.quality > 0.45) { slow = 0; this.quality *= 0.8; this.resize(); }
      acc += Math.min(0.1, (now - last) / 1000); last = now; Input.poll(c => this.command(c)); while (acc >= 1 / 60) { acc -= 1 / 60; this.step(1 / 60, Input.read()); } this.draw(); Sound.tick(); };
    if (!this.manual) requestAnimationFrame(loop);
  },
  resize() {
    const st = $('stage'), W = st.clientWidth, H = st.clientHeight; if (!W || !H) return;
    const asp = clamp(W / H, 1.4, 2.25), h = Math.min(H, W / asp), w = h * asp, d = Math.min(devicePixelRatio || 1, 2.5), px = Math.round(Math.min(1080, h * d) * this.quality), scale = px / 360;
    $('frame').style.width = w + 'px'; $('frame').style.height = h + 'px'; $('frame').style.fontSize = clamp(h / 24, 13, 26) + 'px';
    this.canvas.height = px; this.vw = 360 * asp; this.canvas.width = Math.round(this.vw * scale); this.scale = scale;
    if (!this.sceneScale || Math.abs(this.sceneScale - scale) > 0.15) { this.sceneScale = scale; Art.buildScenery(this.level.theme, scale); }
    this.draw();
  },

  load(i) {
    const D = LEVELS[i], ground = D.ground.map(([a, b, y]) => ({ x: a, w: b - a, y, py: y, px: a })), plats = D.platforms.map(([x, y, w, move]) => ({ x, y, w, thin: true, px: x, py: y, x0: x, y0: y, move })), pits = [];
    for (let k = 1; k < ground.length; k++) { const a = ground[k - 1].x + ground[k - 1].w; if (ground[k].x > a) pits.push([a, ground[k].x]); }
    this.level = { ...D, ground, plats, pits, surfaces: [...ground, ...plats], waves: D.waves.map(w => ({ a: w[0], b: w[1], every: w[2], type: w[3], t: 1.5 })) };
    this.queue = [...D.spawns].sort((a, b) => a[1] - b[1]); this.stage = i; this.cam = 0; this.boss = null; this.bossIntro = 0; this.won = 0; this.respawn = 0; this.wipe();
    if (this.scale) { Art.buildScenery(D.theme, this.scale); this.sceneScale = this.scale; } this.stageTime = 0;
  },
  wipe() { this.shots = []; this.enemyShots = []; this.enemies = []; this.items = []; FX.list = []; },

  // ---- Rounds ----
  begin(stage, fresh) {
    if (fresh) { this.score = 0; this.lives = this.easy ? 5 : 3; this.weapon = 'rifle'; this.shield = 0; this.nextLife = 20000; }
    this.load(stage); Hero.spawn(90); this.mode = 'play'; this.menu(null); Store.set('run', { stage, easy: this.easy }); Sound.setSong(this.level.theme); this.banner(`Stage ${stage + 1}`, this.level.name); this.hud(); Input.clear();
  },
  lostLife() { this.lives--; this.weapon = this.easy ? this.weapon : 'rifle'; this.shield = 0; this.respawn = 1.7; this.hud(); },
  revive() {
    if (this.lives <= 0) { this.saveHigh(); this.mode = 'over'; Sound.setSong(null); $('over-score').textContent = this.score.toLocaleString(); this.menu('over'); return; }
    const want = clamp(Hero.x, this.cam + 40, this.cam + this.vw * 0.6), s = this.level.surfaces.filter(s => s.x + s.w > this.cam + 30 && s.x < this.cam + this.vw - 30 && !s.move).map(s => { const x = clamp(want, Math.max(s.x + 14, this.cam + 24), s.x + s.w - 14); return { x, d: Math.abs(x - want) }; }).sort((a, b) => a.d - b.d)[0];
    this.enemyShots = []; Hero.spawn(s ? s.x : want); this.hud();
  },
  clear() {
    this.saveHigh(); const last = this.stage === LEVELS.length - 1; this.mode = last ? 'win' : 'clear'; Sound.play('power'); $(last ? 'win-score' : 'clear-score').textContent = this.score.toLocaleString(); if (!last) $('clear-next').textContent = `Next: ${LEVELS[this.stage + 1].name}`; else Sound.setSong(null);
    Store.set('run', last ? null : { stage: this.stage + 1, easy: this.easy }); this.menu(this.mode);
  },
  saveHigh() { if (this.score > this.high) { this.high = this.score; Store.set('high', this.high); } },
  points(n, x, y) { this.score += n; if (this.score >= this.nextLife) { this.nextLife += 30000; this.lives++; Sound.play('power'); FX.add({ k: 'text', text: 'Extra life', x: Hero.x, y: Hero.y - 56, vy: -22, life: 1.4, color: '#b6ff6a' }); } if (n >= 500 && x) FX.add({ k: 'text', text: n, x, y, vy: -26, life: 0.9, color: '#ffe27a' }); this.hud(); },

  command(cmd) {
    const m = this.mode;
    if (cmd === 'start') this.begin(0, true); else if (cmd === 'resume-run') { const r = Store.get('run'); this.easy = r?.easy ?? true; this.begin(clamp(r?.stage | 0, 0, LEVELS.length - 1), true); }
    else if (cmd === 'pause') { if (m === 'play') { this.mode = 'pause'; this.menu('pause'); } else if (m === 'pause') this.command('resume'); } else if (cmd === 'blur') { if (m === 'play') this.command('pause'); }
    else if (cmd === 'resume') { this.mode = 'play'; this.menu(null); Input.clear(); } else if (cmd === 'retry') this.begin(this.stage, true); else if (cmd === 'next') this.begin(this.stage + 1, false);
    else if (cmd === 'quit') { this.saveHigh(); this.mode = 'title'; Sound.setSong(null); this.load(0); this.menu('title'); }
    else if (cmd === 'mute') { Sound.setMuted(!Sound.muted); Store.set('muted', Sound.muted); this.options(); } else if (cmd === 'auto') { Input.autoFire = !Input.autoFire; Store.set('auto', Input.autoFire); this.options(); } else if (cmd === 'easy' || cmd === 'hard') { this.easy = cmd === 'easy'; Store.set('easy', this.easy); this.options(); }
  },

  // ---- DOM: menus and HUD ----
  menu(id) {
    for (const el of document.querySelectorAll('.menu')) el.hidden = el.id !== id; Input.active = !id; document.body.classList.toggle('playing', !id); this.options(); if (!id) return;
    if (id === 'title') { $('high').textContent = this.high.toLocaleString(); const r = Store.get('run'); $('go-on').hidden = !(r && r.stage > 0); if (r?.stage) $('go-on').textContent = `Continue stage ${r.stage + 1}`; }
    $(id).querySelector('.main')?.focus({ preventScroll: true });
  },
  options() { for (const b of document.querySelectorAll('[data-do=mute]')) b.textContent = Sound.muted ? 'Sound off' : 'Sound on'; for (const b of document.querySelectorAll('[data-do=auto]')) b.textContent = Input.autoFire ? 'Auto-fire on' : 'Auto-fire off'; for (const k of ['easy', 'hard']) for (const b of document.querySelectorAll(`[data-do=${k}]`)) b.setAttribute('aria-pressed', String(this.easy === (k === 'easy'))); $('t-fire').hidden = Input.autoFire; },
  hud() {
    $('score').textContent = this.score.toLocaleString(); $('lives').textContent = Math.max(0, this.lives); $('weapon').textContent = WEAPONS[this.weapon].label; $('weapon').style.color = WEAPONS[this.weapon].color;
    $('hp').innerHTML = this.easy ? [0, 1, 2].map(i => `<i class="${i < Hero.hp ? 'on' : ''}"></i>`).join('') : ''; $('boss').hidden = !this.boss || !!this.won; if (this.boss) { $('boss-name').textContent = this.boss.label; const s = k => this.boss.parts.reduce((a, p) => a + Math.max(0, p[k]), 0); $('boss-bar').style.width = s('hp') / s('max') * 100 + '%'; }
  },
  banner(a, b) { const el = $('banner'); $('banner-a').textContent = a; $('banner-b').textContent = b; el.classList.remove('show'); void el.offsetWidth; el.classList.add('show'); },
  shake(n) { if (!this.calm) this.quake = Math.min(10, Math.max(this.quake, n)); },
  stop(t) { this.freeze = Math.max(this.freeze, t); },

  // ---- Entities ----
  add(e) { e.max = e.hp; e.t = 0; e.flash = 0; this.enemies.push(e); return e; },
  spawn(type, x, extra, y) {
    const K = ENEMIES[type], under = this.level.surfaces.filter(s => x >= s.x && x <= s.x + s.w), s = under.sort((a, b) => a.y - b.y)[extra === '^' ? 0 : under.length - 1];
    const e = { type, x, y: y ?? (s ? s.y : 200), hp: K.hp, w: K.w, h: K.h, score: K.score, contact: K.contact, metal: K.metal, fly: K.fly, on: null, update: K.update, draw(c) { K.draw(c, this); } }; K.init(e, extra === '^' ? null : extra); return this.add(e);
  },
  hit(e, dmg, x, y) {
    if (e.armor) { FX.spark(x, y, '#cfd8ff', 3); Sound.play('clink'); return; } e.hp -= dmg * (e.soft ?? 1); e.flash = 0.07; FX.spark(x, y, e.metal ? '#ffe08a' : e.type === 'crawler' || this.level.theme === 'hive' ? '#8affb0' : '#ff9a7a', 4); Sound.play('hit');
    if (e.hp <= 0) this.kill(e); if (e.type === 'part') this.hud();
  },
  kill(e) {
    if (e.dead) return; e.dead = true; e.hp = 0; const y = e.y - e.h / 2, big = e.type === 'part' && e.max > 5; this.points(e.score, e.x, y); const hive = this.level.theme === 'hive' && !e.metal;
    FX.boom(e.x, y, big ? 1.8 : e.metal || e.max > 4 ? 1.2 : 0.7, hive ? '#48d8a0' : '#ff8a3a'); Sound.play(big ? 'bigboom' : 'boom'); if (e.max > 3) this.stop(0.05);
    if (e.type === 'carrier') this.items.push({ kind: e.item, x: e.x, y, vy: -150, vx: 34, t: 0 });
    if (e.core && this.boss) { this.won = 0.001; this.enemyShots = []; for (const o of this.enemies) if (o !== e && !o.dead) this.kill(o); this.shake(10); Sound.setSong(null); this.hud(); }
  },

  // ---- Simulation ----
  step(dt, I) {
    this.time += dt; if (this.mode === 'title') { this.cam = (this.time * 26) % (this.level.length - this.vw - 700); this.moveLedges(dt); return; }
    if (this.mode !== 'play') return; if (this.freeze > 0) { this.freeze -= dt; if (I.jumpPressed) Input.jumpQueued = true; return; }
    this.quake = Math.max(0, this.quake - dt * 22); this.stageTime += dt; const L = this.level, end = L.length - this.vw;
    this.moveLedges(dt); if (this.won) I = { x: 0, y: 0 }; Hero.update(dt, I); FX.update(dt); if (this.mode !== 'play') return;
    if (this.shield) { this.shield = Math.max(0, this.shield - dt); }
    if (Hero.dead && (this.respawn -= dt) <= 0) { this.revive(); if (this.mode !== 'play') return; }
    if (!Hero.dead) this.cam = clamp(Math.max(this.cam, lerp(this.cam, Hero.x - this.vw * 0.4, Math.min(1, dt * 7))), 0, end);

    // Spawning
    const edge = this.cam + this.vw + 24; while (this.queue.length && this.queue[0][1] < edge) { const [t, x, extra] = this.queue.shift(); this.spawn(t, x, extra); }
    if (!this.boss && !Hero.dead) for (const w of L.waves) if (Hero.x > w.a && Hero.x < w.b && (w.t -= dt) <= 0) { w.t = w.every * (this.easy ? 1.45 : 1) * (0.7 + Math.random() * 0.6); const back = Math.random() < 0.18 && this.cam > 60, x = back ? this.cam - 14 : edge, s = L.surfaces.filter(s => x > s.x && x < s.x + s.w); if (s.length && this.enemies.length < 14) this.spawn(w.type, x, Math.random() < 0.35 ? '^' : null); }
    if (!this.boss && this.cam >= end - 1) { const K = BOSSES[L.boss]; this.boss = { label: K.label, t: 0 }; K.make(this.boss, L.length - K.width); this.bossIntro = 1.6; this.banner('Warning', K.label); Sound.play('warn'); Sound.setSong('boss'); this.hud(); }
    if (this.boss) { const B = this.boss, K = BOSSES[L.boss]; B.t += dt; if ((this.bossIntro -= dt) <= 0 && !this.won) K.update(B, dt); if (K.width && !this.won) Hero.x = Math.min(Hero.x, L.length - K.width - 24 - (L.boss === 'heart' ? 60 : 0)); if (this.won) { const p = this.won; this.won += dt; if (p < 2.2 && Math.floor(p * 7) !== Math.floor(this.won * 7)) { const h = B.parts[B.parts.length - 1]; FX.boom(h.x + (Math.random() - 0.5) * 120, h.y - Math.random() * 130, 1.2, L.theme === 'hive' ? '#48d8a0' : '#ff8a3a'); Sound.play('boom'); } if (this.won > 3.6) { this.clear(); return; } } }

    // Enemies
    const hb = Hero.hitbox(); for (const e of [...this.enemies]) { if (e.dead) continue; e.t += dt; e.flash = Math.max(0, e.flash - dt); if (e.type !== 'part' || this.bossIntro <= 0) e.update(e, dt); if (e.contact && !e.dead && !Hero.dead && !this.won && hits(hb, box(e.x, e.y - 3, e.w * 0.7, e.h * 0.8))) { Hero.hurt(); if (e.max <= 2 && !Hero.dead) this.kill(e); } if (e.type !== 'part' && (e.x < this.cam - 50 || e.y > 380 || (e.dir > 0 && e.x > edge + 60))) e.gone = true; }
    this.enemies = this.enemies.filter(e => !e.dead && !e.gone);

    // Hero shots
    for (const s of this.shots) {
      s.t += dt; if (s.kind === 'homing') { let best = null, bd = 260; for (const e of this.enemies) { const d = Math.hypot(e.x - s.x, e.y - e.h / 2 - s.y); if (!e.armor && d < bd && inView(e)) { bd = d; best = e; } } if (best) { const a = Math.atan2(s.vy, s.vx), w = Math.atan2(best.y - best.h / 2 - s.y, best.x - s.x), n = a + clamp(Math.atan2(Math.sin(w - a), Math.cos(w - a)), -7 * dt, 7 * dt), v = Math.hypot(s.vx, s.vy); s.vx = Math.cos(n) * v; s.vy = Math.sin(n) * v; } if (Math.random() < 0.5) FX.add({ k: 'smoke', x: s.x, y: s.y, r: 2, life: 0.25, light: true }); }
      s.x += s.vx * dt; s.y += s.vy * dt; if (s.t > s.life || s.x < this.cam - 10 || s.x > this.cam + this.vw + 10 || s.y < -10 || s.y > 365) { s.dead = true; continue; }
      const b = [s.x - s.r, s.y - s.r, s.x + s.r, s.y + s.r]; for (const e of this.enemies) if (!e.dead && !s.pierce?.has(e) && hits(b, box(e.x, e.y, e.w + 4, e.h + 2)) && inView(e, 10)) { this.hit(e, s.dmg, s.x, s.y); if (s.pierce) s.pierce.add(e); else { s.dead = true; break; } }
      if (!s.dead) for (const g of L.ground) if (s.x > g.x && s.x < g.x + g.w && s.y > g.y + 2) { s.dead = true; FX.spark(s.x, g.y, s.color, 3, 90); break; }
    }
    this.shots = this.shots.filter(s => !s.dead);

    // Enemy shots
    for (const s of this.enemyShots) {
      s.t += dt; s.vy += (s.g || 0) * dt; s.x += s.vx * dt; s.y += s.vy * dt; if (s.t > s.life || s.x < this.cam - 30 || s.x > this.cam + this.vw + 60 || s.y > 370 || s.y < -160) { s.dead = true; continue; }
      if (s.k === 'grenade' && s.vy > 0 && L.surfaces.some(g => s.x > g.x && s.x < g.x + g.w && s.y >= g.y - 2 && s.y < g.y + 12)) { s.dead = true; FX.boom(s.x, s.y - 4, 0.8, s.color || '#ff8a3a'); Sound.play('boom'); if (!Hero.dead && Math.hypot(Hero.x - s.x, Hero.y - 14 - s.y) < 34) Hero.hurt(); continue; }
      if (s.k === 'orb' && L.ground.some(g => s.x > g.x && s.x < g.x + g.w && s.y > g.y + 1)) { s.dead = true; continue; }
      const b = s.k === 'wave' ? [s.x - 8, s.y - 20, s.x + 8, s.y] : [s.x - s.r * 0.7, s.y - s.r * 0.7, s.x + s.r * 0.7, s.y + s.r * 0.7]; if (!Hero.dead && !this.won && hits(b, hb)) { Hero.hurt(); s.dead = s.k !== 'wave'; }
    }
    this.enemyShots = this.enemyShots.filter(s => !s.dead);

    for (const [x, per, ph] of L.jets) { const p = ((this.time / per + ph) % 1); if (p > 0.62 && !Hero.dead && hits(hb, [x - 7, this.groundAt(x) - 88, x + 7, this.groundAt(x)])) Hero.hurt(); }

    // Pick-ups
    for (const p of this.items) { p.t += dt; const oy = p.y; if (!p.rest) { p.vy += 420 * dt; p.x += p.vx * dt; p.y += p.vy * dt; const s = p.vy > 0 && L.surfaces.find(s => p.x > s.x - 4 && p.x < s.x + s.w + 4 && oy <= s.y - 10 + 2 && p.y >= s.y - 10); if (s) { p.y = s.y - 10; p.rest = true; } } if (!Hero.dead && hits(hb, [p.x - 14, p.y - 12, p.x + 14, p.y + 12])) { p.dead = true; if (p.kind === 'shield') this.shield = 14; else this.weapon = p.kind; FX.add({ k: 'text', text: WEAPONS[p.kind].label, x: p.x, y: p.y - 24, vy: -28, life: 1.1, color: WEAPONS[p.kind].color }); FX.add({ k: 'ring', x: p.x, y: p.y, r: 30, life: 0.35, color: WEAPONS[p.kind].color }); Sound.play('power'); this.points(250); } if (p.y > 380 || p.x < this.cam - 30) p.dead = true; }
    this.items = this.items.filter(p => !p.dead);
  },
  groundAt(x) { return this.level.ground.find(g => x >= g.x && x <= g.x + g.w)?.y ?? 400; },
  moveLedges() { for (const p of this.level.plats) if (p.move) { const k = Math.sin(this.time / p.move.t * TAU); p.px = p.x; p.py = p.y; p.x = p.x0 + p.move.dx * k; p.y = p.y0 + p.move.dy * k; } },

  // ---- Drawing ----
  draw() {
    const c = this.c, S = this.scale, L = this.level, vw = this.vw; if (!S) return; const t = this.time, T = THEMES[L.theme], q = this.mode === 'play' ? this.quake : 0, sx = q ? (Math.random() - 0.5) * q : 0, sy = q ? (Math.random() - 0.5) * q : 0;
    c.setTransform(S, 0, 0, S, 0, 0); c.lineCap = c.lineJoin = 'round'; Art.drawScenery(c, this.cam, vw, sx, sy); const cam = Math.round(this.cam * S) / S; c.setTransform(S, 0, 0, S, (-cam + sx) * S, sy * S);
    if (this.boss) BOSSES[L.boss].draw(c, this.boss); Art.pits(c, L, cam, vw, t); Art.drawTerrain(c, L, cam, vw); for (const p of L.plats) if (p.x + p.w > cam - 10 && p.x < cam + vw + 10) Art.platform(c, p, L.theme); this.drawJets(c, cam, vw);
    for (const e of this.enemies) if (e.x > cam - 60 && e.x < cam + vw + 60) { e.draw(c); if (e.flash > 0) Art.glow(c, e.x, e.y - e.h / 2, Math.max(e.w, e.h) * (e.type === 'part' ? 0.6 : 0.9), '#ffffff', e.type === 'part' ? 0.3 : 0.75); }
    for (const p of this.items) this.drawItem(c, p); if (this.mode !== 'title') Hero.draw(c); this.drawShots(c); FX.draw(c);
    for (let i = 0; i < 26; i++) { const x = ((i * 137.5 + t * (6 + i % 5 * 4) - this.cam * (0.8 + i % 3 * 0.2)) % (vw + 40) + vw + 40) % (vw + 40) - 20 + cam, y = ((i * 71 - t * (5 + i % 4 * 5)) % 320 + 320) % 320 + 10; Art.glow(c, x + Math.sin(t + i) * 8, y, 2.4 + i % 3, T.mote, 0.45 + Math.sin(t * 3 + i * 2) * 0.35); }
    c.setTransform(S, 0, 0, S, 0, 0); this.drawFore(c, vw, L.theme); c.drawImage(Art.vignette, 0, 0, vw, 360);
    if (this.mode === 'title') { c.save(); c.translate(vw * 0.8, 372); c.scale(5.4, 5.4); Art.glow(c, 10, -34, 44, '#ff9a4a', 0.45); Art.soldier(c, { x: 0, y: 0, face: 1, phase: 0, pose: 'stand', aim: 0.08, pal: PAL.hero, t }); c.restore(); }
  },
  drawFore(c, vw, theme) { // close silhouettes that slide past faster than the world
    c.fillStyle = theme === 'jungle' ? '#0f1730' : theme === 'foundry' ? '#070e16' : '#0b0418'; const W = 900; for (let k = 0; k < 2; k++) for (let i = 0; i < 3; i++) { const x = ((i * 300 + 90 - this.cam * 1.35) % W + W) % W + k * W - 150; if (x > vw + 80) continue; if (theme === 'jungle') for (let n = 0; n < 7; n++) { const a = -2.8 + n * 0.42, l = 34 + n * 17 % 22; c.beginPath(); c.moveTo(x, 372); c.quadraticCurveTo(x + Math.cos(a) * l * 0.4 - 6, 366 + Math.sin(a) * l * 0.9, x + Math.cos(a) * l * 1.3, 366 + Math.sin(a) * l * 0.75); c.quadraticCurveTo(x + Math.cos(a) * l * 0.5 + 8, 370 + Math.sin(a) * l * 0.5, x + 5, 372); c.fill(); } else if (theme === 'foundry') { c.fillRect(x - 50, 348, 120, 14); c.fillRect(x, 338, 9, 24); c.fillRect(x + 34, 342, 14, 20); } else for (let n = 0; n < 4; n++) { c.beginPath(); c.moveTo(x + n * 17 - 6, 362); c.quadraticCurveTo(x + n * 17, 345, x + n * 17 + Math.sin(this.time * 1.5 + n) * 5, 330 + n * 7 % 14); c.quadraticCurveTo(x + n * 17 + 8, 348, x + n * 17 + 9, 362); c.fill(); } }
  },
  drawJets(c, cam, vw) {
    const hive = this.level.theme === 'hive', col = hive ? '#4affb0' : '#ff7a2a'; for (const [x, per, ph] of this.level.jets) { if (x < cam - 40 || x > cam + vw + 40) continue; const y = this.groundAt(x), p = (this.time / per + ph) % 1; c.fillStyle = OUT; c.beginPath(); c.roundRect(x - 13, y - 5, 26, 7, 2); c.fill(); c.fillStyle = hive ? '#c2688f' : '#7d929c'; c.fillRect(x - 11, y - 4, 22, 2); if (p > 0.42 && p <= 0.62) Art.glow(c, x, y - 5, 18, col, 0.9); if (p > 0.62) { const k = Math.min(1, (p - 0.62) * 14, (1 - p) * 14); for (let i = 0; i < 9; i++) { const o = (i / 9 + this.time * 2.4) % 1; Art.glow(c, x + Math.sin(o * 9 + this.time * 20) * 3, y - o * 90 * k, 17 - o * 5, col, 1 - o * 0.6); c.globalAlpha = 1 - o; c.fillStyle = '#fff6c8'; c.beginPath(); c.arc(x, y - o * 78 * k, 5 - o * 3, 0, TAU); c.fill(); c.globalAlpha = 1; } } }
  },
  drawItem(c, p) { const W = WEAPONS[p.kind], y = p.y + (p.rest ? Math.sin(p.t * 4) * 2 - 2 : 0); Art.glow(c, p.x, y, 32, W.color, 0.6 + Math.sin(p.t * 6) * 0.2); c.fillStyle = OUT; c.beginPath(); c.roundRect(p.x - 13, y - 10, 26, 20, 5); c.fill(); c.fillStyle = W.color; c.beginPath(); c.roundRect(p.x - 11.4, y - 8.4, 22.8, 16.8, 4); c.fill(); c.fillStyle = '#ffffff88'; c.fillRect(p.x - 9, y - 7.4, 18, 2); c.fillStyle = OUT; c.font = '13px "Black Ops One", Impact, sans-serif'; c.textAlign = 'center'; c.fillText(p.kind === 'shield' ? 'B' : { rapid: 'R', spread: 'S', laser: 'L', homing: 'H' }[p.kind], p.x, y + 5.4); },
  drawShots(c) {
    for (const s of this.shots) { const v = Math.hypot(s.vx, s.vy), ux = s.vx / v, uy = s.vy / v, l = s.kind === 'laser' ? 34 : s.kind === 'spread' ? 5 : 12; Art.glow(c, s.x, s.y, s.kind === 'laser' ? 20 : 12, s.color, 0.85); c.strokeStyle = s.color; c.lineWidth = s.kind === 'laser' ? 5 : s.kind === 'spread' ? 7 : 3.6; c.beginPath(); c.moveTo(s.x - ux * l, s.y - uy * l); c.lineTo(s.x, s.y); c.stroke(); c.strokeStyle = '#fffbe6'; c.lineWidth *= 0.45; c.beginPath(); c.moveTo(s.x - ux * l * 0.7, s.y - uy * l * 0.7); c.lineTo(s.x, s.y); c.stroke(); }
    for (const s of this.enemyShots) {
      if (s.k === 'grenade') { c.save(); c.translate(s.x, s.y); c.rotate(s.t * 9); c.fillStyle = OUT; c.beginPath(); c.arc(0, 0, 5.6, 0, TAU); c.fill(); c.fillStyle = '#7fa35a'; c.beginPath(); c.arc(0, 0, 4.2, 0, TAU); c.fill(); c.fillStyle = '#ffd24a'; c.fillRect(-1.5, -7, 3, 3.5); c.restore(); if (Math.floor(s.t * 12) % 2) Art.glow(c, s.x, s.y, 14, '#ff5a4a', 0.9); }
      else if (s.k === 'wave') for (let i = 0; i < 4; i++) { Art.glow(c, s.x - Math.sign(s.vx) * i * 6, s.y - 9 + i * 2, 18 - i * 3, '#ff8a3a', 0.9 - i * 0.2); }
      else { Art.glow(c, s.x, s.y, 13, s.color || '#ff5a7a', 1); c.fillStyle = OUT; c.beginPath(); c.arc(s.x, s.y, s.r + 1.6, 0, TAU); c.fill(); c.fillStyle = s.color || '#ff5a7a'; c.beginPath(); c.arc(s.x, s.y, s.r + 0.5, 0, TAU); c.fill(); c.fillStyle = '#fff'; c.beginPath(); c.arc(s.x, s.y, s.r * 0.55, 0, TAU); c.fill(); }
    }
  },
};
Game.manual = location.hash === '#manual'; // lets the test drive the simulation itself
Game.init();
