// Stage data. Units: the screen is always 360 units tall; the hero is about 45 tall and jumps about 74 high and 100 across.
// ground:    [x0, x1, topY]           solid down to the bottom of the screen; anything not covered is a deadly pit
// platforms: [x, y, width, move?]     one-way ledges; move = {dx, dy, t} swings the ledge over t seconds
// spawns:    [type, x, extra]         appears when x scrolls into view; '^' stands it on the highest ledge at x
// waves:     [x0, x1, seconds, type]  keeps sending that enemy while the hero is between x0 and x1
// jets:      [x, period, phase]       timed columns of fire or acid
const LEVELS = [
  {
    name: 'Canopy landing', theme: 'jungle', length: 5400, boss: 'gate',
    ground: [[0, 760, 300], [830, 1300, 300], [1300, 1560, 256], [1560, 2060, 300], [2560, 3040, 300], [3040, 3240, 262], [3240, 3420, 224], [3420, 3700, 300], [3775, 4180, 300], [4250, 5400, 300]],
    platforms: [
      [420, 240, 130], [560, 186, 110], [900, 240, 120], [1050, 186, 150], [1660, 244, 120], [1810, 190, 140],
      [2095, 268, 80], [2215, 226, 90], [2340, 268, 80], [2455, 230, 80], [2660, 240, 150], [2850, 190, 110],
      [3480, 238, 120], [3620, 184, 100], [3900, 240, 130], [4060, 186, 120], [4340, 240, 110], [4500, 188, 120], [4860, 236, 110],
    ],
    spawns: [
      ['runner', 520], ['runner', 640], ['rifle', 600, '^'], ['carrier', 700, 'spread'], ['runner', 860], ['turret', 1120], ['rifle', 1110, '^'],
      ['runner', 1240], ['rifle', 1480], ['carrier', 1420, 'rapid'], ['grenadier', 1860, '^'], ['runner', 1900], ['turret', 2010], ['rifle', 2255, '^'],
      ['drone', 2300], ['drone', 2420], ['rifle', 2495, '^'], ['carrier', 2600, 'shield'], ['turret', 2780], ['grenadier', 2900, '^'], ['runner', 2980],
      ['rifle', 3160], ['turret', 3340], ['drone', 3420], ['carrier', 3500, 'laser'], ['rifle', 3660, '^'], ['runner', 3680], ['turret', 3860],
      ['rifle', 3960, '^'], ['grenadier', 4110, '^'], ['drone', 4150], ['drone', 4230], ['turret', 4400], ['rifle', 4550, '^'], ['carrier', 4480, 'homing'], ['grenadier', 4660],
    ],
    waves: [[300, 1250, 3, 'runner'], [1600, 2000, 2.6, 'runner'], [2600, 3000, 2.4, 'runner'], [3800, 4550, 2.2, 'runner']],
    jets: [],
  },
  {
    name: 'Foundry line', theme: 'foundry', length: 5900, boss: 'walker',
    ground: [[0, 700, 300], [775, 1150, 300], [1150, 1380, 258], [1380, 1700, 300], [2140, 2560, 300], [2635, 2900, 270], [2900, 3130, 230], [3130, 3420, 300], [3960, 4420, 300], [4490, 4760, 264], [4760, 5900, 300]],
    platforms: [
      [380, 240, 130], [540, 186, 120], [840, 240, 110], [980, 188, 120], [1450, 240, 130],
      [1730, 270, 70, { dx: 40, dy: 0, t: 3.4 }], [1890, 236, 70, { dx: 0, dy: 34, t: 3 }], [2030, 262, 70, { dx: 26, dy: 0, t: 2.8 }],
      [2220, 240, 130], [2380, 186, 140], [3200, 240, 120], [3330, 186, 90],
      [3455, 262, 70], [3580, 240, 70, { dx: 0, dy: 36, t: 2.8 }], [3705, 248, 70, { dx: 28, dy: 0, t: 3 }], [3850, 256, 76],
      [4060, 240, 140], [4240, 188, 130], [4900, 240, 110], [5420, 232, 100],
    ],
    spawns: [
      ['turret', 500], ['rifle', 590, '^'], ['runner', 560], ['carrier', 640, 'laser'], ['drone', 800], ['grenadier', 1040, '^'], ['turret', 1100], ['rifle', 1260], ['grenadier', 1340],
      ['carrier', 1360, 'spread'], ['turret', 1640], ['drone', 1760], ['drone', 1880], ['drone', 2000], ['rifle', 2280, '^'], ['grenadier', 2450, '^'], ['turret', 2500], ['carrier', 2420, 'shield'],
      ['rifle', 2760], ['turret', 2860], ['grenadier', 3040], ['drone', 3080], ['rifle', 3250, '^'], ['turret', 3380], ['carrier', 3400, 'homing'], ['drone', 3560], ['drone', 3700], ['drone', 3820],
      ['turret', 4040], ['rifle', 4130, '^'], ['grenadier', 4300, '^'], ['runner', 4350], ['carrier', 4300, 'rapid'], ['rifle', 4620], ['turret', 4720], ['grenadier', 4950, '^'], ['turret', 5020], ['drone', 5050], ['carrier', 5000, 'spread'],
    ],
    waves: [[300, 1100, 2.4, 'runner'], [1400, 1680, 2.2, 'runner'], [2160, 3100, 2.2, 'runner'], [3980, 5000, 1.9, 'runner']],
    jets: [[960, 3, 0], [1540, 3, 1], [2340, 2.8, 0], [3170, 2.6, 0.6], [4180, 2.6, 0], [4840, 2.6, 0.8]],
  },
  {
    name: 'The hive', theme: 'hive', length: 5700, boss: 'heart',
    ground: [[0, 620, 300], [695, 1080, 300], [1080, 1260, 258], [1260, 1420, 216], [1420, 1780, 300], [2260, 2700, 300], [2770, 3000, 268], [3070, 3400, 300], [3870, 4300, 300], [4300, 4480, 256], [4550, 5700, 300]],
    platforms: [
      [340, 240, 120], [480, 188, 110], [780, 240, 130], [930, 190, 110], [1500, 240, 120], [1640, 186, 120],
      [1815, 262, 76], [1930, 222, 76], [2045, 254, 72, { dx: 0, dy: 30, t: 2.6 }], [2160, 262, 76],
      [2340, 240, 120], [2500, 188, 130], [3140, 240, 120], [3280, 188, 100],
      [3430, 262, 70, { dx: 24, dy: 0, t: 2.6 }], [3560, 232, 76], [3680, 262, 70, { dx: 0, dy: 36, t: 2.6 }], [3785, 250, 70],
      [3960, 240, 120], [4120, 188, 130], [4680, 240, 120], [5080, 236, 100],
    ],
    spawns: [
      ['egg', 460], ['crawler', 520], ['carrier', 580, 'homing'], ['drone', 720], ['egg', 900], ['egg', 980, '^'], ['crawler', 1040], ['spitter', 1180], ['spitter', 1360], ['carrier', 1400, 'spread'],
      ['egg', 1560, '^'], ['egg', 1700], ['drone', 1840], ['drone', 1960], ['drone', 2100], ['carrier', 2200, 'shield'], ['spitter', 2420], ['egg', 2560, '^'], ['egg', 2640], ['drone', 2720],
      ['spitter', 2900], ['egg', 3200, '^'], ['spitter', 3320, '^'], ['carrier', 3340, 'laser'], ['drone', 3480], ['drone', 3620], ['drone', 3760], ['egg', 4020], ['spitter', 4060, '^'], ['egg', 4180, '^'],
      ['spitter', 4390], ['carrier', 4420, 'spread'], ['egg', 4620], ['spitter', 4740, '^'], ['egg', 4800], ['drone', 4780],
    ],
    waves: [[200, 1050, 2.2, 'crawler'], [1450, 1760, 1.9, 'crawler'], [2280, 2980, 1.9, 'crawler'], [3100, 3380, 1.7, 'crawler'], [3900, 4750, 1.6, 'crawler']],
    jets: [[620 - 60, 2.8, 0], [860, 2.8, 1], [1470, 2.6, 0], [2300, 2.5, 0.5], [3110, 2.5, 0], [4240, 2.4, 0.4]],
  },
];
