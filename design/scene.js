// Cut-paper scene for the Home page, one per month, day and night.
// Run design/render.py to turn these into static/img/months/*.webp.
const GREEN = ['#2E6E40', '#3F8A4A', '#235735'];
const M = {
  1: { sky: '#A9C4D6', disc: '#FFFFFF', far: '#86A8BF', mid: '#3F6B7A', ground: '#F8F8F5', leaf: [], n: 0, snow: 1, flakes: 1.5 },
  2: { sky: '#D9C3CE', disc: '#FFF3E6', far: '#B79AAD', mid: '#6A5674', ground: '#F6F3F4', leaf: [], n: 0, snow: 1, flakes: .6 },
  3: { sky: '#C6D6D6', disc: '#FFF6DA', far: '#A3B7AC', mid: '#667F62', ground: '#B5B36C', leaf: ['#9DB84F', '#B9CC6A'], n: 3, size: .5, rain: .6 },
  4: { sky: '#C9DBD3', disc: '#FFF6DA', far: '#9BBBA4', mid: '#5E8C61', ground: '#A9C45C', leaf: ['#F29CAE', '#F7C2CB', '#E57791'], n: 6, size: .72, rain: 1 },
  5: { sky: '#BBDDE0', disc: '#FFF2C2', far: '#93BFA9', mid: '#4F9160', ground: '#9CC653', leaf: ['#7FB548', '#A2CB5E', '#F7C2CB'], n: 8, size: .85 },
  6: { sky: '#9ED2E4', disc: '#FFD95A', far: '#7DB7A6', mid: '#3F8757', ground: '#8DBB45', leaf: ['#4E9A4B', '#6DB455', '#37803F'], n: 9, size: 1 },
  7: { sky: '#FFCB47', disc: '#EE5430', far: '#E9A13A', mid: '#4C8A4C', ground: '#86A93C', leaf: GREEN, n: 9, size: 1.05, big: 1 },
  8: { sky: '#F8D58F', disc: '#F2823A', far: '#DDA95B', mid: '#7C8B3F', ground: '#D3B04A', leaf: ['#55803A', '#6F953F', '#3E6B34'], n: 9, size: 1.05, big: 1 },
  9: { sky: '#CFE0D4', disc: '#FFE9B0', far: '#B5B886', mid: '#7B8345', ground: '#C2AC4C', leaf: ['#6F8F3E', '#D9A62E', '#A9A23A', '#E08A2C'], n: 8, size: 1.05, fall: .5 },
  10: { sky: '#F0C39A', disc: '#FFF0CF', far: '#C9805A', mid: '#8E4230', ground: '#CF8A35', leaf: ['#DC4A1E', '#F2A32C', '#B73318'], n: 6, size: 1.05, fall: 1 },
  11: { sky: '#C9C3BB', disc: '#F6EEDD', far: '#A2978C', mid: '#5E564F', ground: '#A98B5B', leaf: ['#A5552A', '#C98A3A'], n: 1, size: 1, fall: .8 },
  12: { sky: '#8DB4C9', disc: '#FBF1DC', far: '#6A97AF', mid: '#2C5A5F', ground: '#F6F5F0', leaf: [], n: 0, snow: 1, flakes: 1 },
};
const mix = (a, b, t) => '#' + [1, 3, 5].map((i) => Math.round(parseInt(a.substr(i, 2), 16) * (1 - t) + parseInt(b.substr(i, 2), 16) * t).toString(16).padStart(2, '0')).join('');
function palette(month, night) {
  const p = { ...M[month], soil: '#63402F', trunk: '#3B261D', sq: ['#C9551F', '#E98A45', '#F4D3A6'], flake: '#FFFFFF' };
  if (!night) return p;
  const N = '#0C1524';
  Object.assign(p, {
    sky: mix(p.sky, '#182A40', .86), disc: '#F3E9CF', far: mix(p.far, N, .68), mid: mix(p.mid, N, .62),
    ground: mix(p.ground, N, p.snow ? .42 : .55), leaf: p.leaf.map((c) => mix(c, N, .38)),
    soil: '#2E1F19', trunk: '#1C1310', sq: ['#B24A1B', '#D57A3A', '#E0BD90'], flake: '#C9D4DE',
  });
  return p;
}
// W x H image; the composition sits in the middle `w` pixels; G = ground line.
function scene(month, W, H, G, w, night) {
  const p = palette(month, night), ph = w < 600, X0 = (W - w) / 2, s = ph ? .62 : 1;
  let sd = 42 + (ph ? 0 : 0); const r = () => (sd = sd * 16807 % 2147483647) / 2147483647;
  const f = ' filter="url(#sh)"';
  const P = (d, c, x = '') => `<path d="${d}" fill="${c}" ${x}/>`;
  const wave = (x, y, a, k, q) => y + Math.sin((x - X0) / k + q) * a + Math.sin((x - X0) / k * 2.3 + q) * a * .35;
  const hill = (y, a, k, q) => { let d = `M-20 ${H}`; for (let x = -20; x <= W + 20; x += 20) d += `L${x} ${wave(x, y, a, k, q).toFixed(1)}`; return d + `L${W + 20} ${H}Z`; };
  const cx = X0 + w * (ph ? .8 : .6), cy = G - (ph ? 150 : 215), R = (p.big && !night ? 105 : 78) * s;
  let o = `<rect width="${W}" height="${H}" fill="${p.sky}"/>`;
  if (night) for (let i = 0; i < W / 9; i++) o += `<circle cx="${r() * W}" cy="${r() * (G - 90)}" r="${.7 + r() * 1.1}" fill="#E9E2CC" opacity="${.35 + r() * .5}"/>`;
  o += `<circle cx="${cx}" cy="${cy}" r="${R}" fill="${p.disc}"${f}/>`;
  const far = G - (ph ? 62 : 95), mid = G - (ph ? 26 : 42), tx = X0 + w * (ph ? .74 : .8);
  o += P(hill(far, ph ? 14 : 26, ph ? 60 : 130, 1), p.far, f);
  const pine = (x, y, h) => { let t = ''; for (let k = 0; k < 4; k++) { const b = h * (.15 + k * .07), yy = y - h + k * h * .2; t += P(`M${x} ${yy}L${x + b} ${yy + h * .36}Q${x} ${yy + h * .28} ${x - b} ${yy + h * .36}Z`, p.mid, f); if (p.snow) t += P(`M${x} ${yy}L${x + b * .55} ${yy + h * .2}Q${x + b * .1} ${yy + h * .14} ${x - b * .5} ${yy + h * .19}Z`, p.ground); } return t; };
  for (let x = 10; x < W; x += (ph ? 34 : 58) + r() * (ph ? 26 : 60)) { if (Math.abs(x - tx) < (ph ? 34 : 70)) continue; o += pine(x, wave(x, mid, 10, ph ? 70 : 170, 2) + 12, (ph ? 54 : 88) * (.75 + r() * .6)); }
  o += P(hill(mid, 10, ph ? 70 : 170, 2), p.mid, f);
  const leaf = (x, y, a, z, c) => `<path transform="translate(${x.toFixed(1)} ${y.toFixed(1)}) rotate(${a.toFixed(0)}) scale(${z.toFixed(2)})" d="M0 0C9 -5 9 -17 0 -26C-9 -17 -9 -5 0 0Z" fill="${c}"/>`;
  let br = '', lf = '', sn = ''; let td = 7; const t = () => (td = td * 16807 % 2147483647) / 2147483647; // same tree every month
  (function b(x, y, a, l, v0, d) {
    const X = x + Math.cos(a) * l, Y = y + Math.sin(a) * l, nx = Math.sin(a), ny = -Math.cos(a), v = v0 * .68, q = (t() - .5) * l * .22, mx = (x + X) / 2 + nx * q, my = (y + Y) / 2 + ny * q;
    br += `<path d="M${x + nx * v0 / 2} ${y + ny * v0 / 2}Q${mx + nx * v0 * .4} ${my + ny * v0 * .4} ${X + nx * v / 2} ${Y + ny * v / 2}L${X - nx * v / 2} ${Y - ny * v / 2}Q${mx - nx * v0 * .4} ${my - ny * v0 * .4} ${x - nx * v0 / 2} ${y - ny * v0 / 2}Z"/><circle cx="${X}" cy="${Y}" r="${v / 2}"/>`;
    if (p.snow && d < 5 && Math.abs(Math.cos(a)) > .35) sn += `<path d="M${x} ${y - v0 * .4}Q${mx} ${my - v0 * .55 - 2} ${X} ${Y - v * .4}" stroke="${p.ground}" stroke-width="${Math.max(1.6, v0 * .38)}" fill="none" stroke-linecap="round"/>`;
    if (p.n && d <= 2) for (let i = 0; i < p.n; i++) lf += leaf(X + (r() - .5) * 52 * s, Y + (r() - .5) * 46 * s, r() * 360, (.62 + r() * .55) * s * p.size, p.leaf[r() * p.leaf.length | 0]);
    if (d) { const g1 = t(), g2 = t(), g3 = t(), g4 = t(); b(X, Y, a - .28 - g1 * .42, l * (.7 + g2 * .16), v, d - 1); b(X, Y, a + .28 + g3 * .42, l * (.7 + g4 * .16), v, d - 1); }
  })(tx, G + 6, -1.6, ph ? 56 : 90, ph ? 20 : 34, 5);
  o += `<g fill="${p.trunk}"${f}>${br}</g>${sn}<g${f}>${lf}</g>`;
  const gy = (x) => G + Math.sin((x - X0) / (ph ? 80 : 210) + .5) * 6;
  o += `<rect y="${G + 16}" width="${W}" height="${H}" fill="${p.soil}"/>`;
  let g = `M-20 ${G + 34}`; for (let x = -20; x <= W + 20; x += 20) g += `L${x} ${gy(x)}`; for (let x = W + 20; x >= -20; x -= 14) g += `L${x} ${G + 24 + r() * 9}`;
  o += P(g + 'Z', p.ground, f);
  const q = ph ? .98 : 1.62, sx = X0 + w * (ph ? .3 : .5), sy = gy(sx) - 93 * q + 6;
  o += `<g transform="translate(${sx} ${sy}) scale(${q})">${squirrel(p.sq, f)}</g>`;
  for (let i = 0; i < W / (ph ? 10 : 11); i++) {
    const x = r() * W, y = r() * (G - 10), k = r(); if (x < X0 + (ph ? w : 540) && y < (ph ? H - 300 : 290)) continue;
    if (p.flakes && k < p.flakes / 1.5) o += `<circle cx="${x}" cy="${y}" r="${1.8 + r() * 3}" fill="${p.flake}"/>`;
    if (p.fall && i % 5 == 0 && k < p.fall) o += leaf(x, y, r() * 360, .7 * s, p.leaf[i % p.leaf.length]);
    if (p.rain && i % 2 && k < p.rain) o += `<path transform="translate(${x} ${y}) rotate(104)" d="M0 0Q8 -1.2 16 0Q8 1.2 0 0Z" fill="${night ? '#6C8794' : '#7FA5A0'}"/>`;
  }
  return `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" xmlns="http://www.w3.org/2000/svg"><defs>${shadow(night)}</defs>${o}</svg>`;
}
const shadow = (night) => `<filter id="sh" x="-20%" y="-20%" width="140%" height="140%"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="2" seed="4" result="n"/><feDisplacementMap in="SourceGraphic" in2="n" scale="4" result="d"/><feDropShadow in="d" dx="1.5" dy="3.5" stdDeviation="2.6" flood-color="#1a0f08" flood-opacity="${night ? .6 : .38}"/></filter>`;
function squirrel(c, f) {
  return `<path d="M46 94H88V84H76C84 72 82 62 74 56H88C96 54 97 44 90 38L86 34V22L76 31C64 33 60 42 61 50C54 54 50 60 49 68C44 54 54 42 50 26C46 8 22 2 9 16C2 25 5 38 15 40C13 30 22 24 29 30C38 40 20 54 24 74C26 87 34 94 46 94Z" fill="${c[0]}"${f || ''}/>`
    + `<path d="M12 33C10 20 26 10 38 20C50 33 30 50 33 72C35 82 40 87 46 90C30 88 24 80 26 68C28 50 42 38 31 27C24 21 14 24 12 33Z" fill="${c[1]}"/><path d="M62 58C56 64 56 76 64 84H74C82 74 80 64 73 58Z" fill="${c[2]}"/><circle cx="80" cy="43" r="2.8" fill="#1E120D"/>`
    + `<g transform="translate(86 61) rotate(-12) scale(.72)"><path d="M-8 0C-8 11 -3 15 0 18C3 15 8 11 8 0Z" fill="#D98A3D"/><path d="M-10 1C-10 -8 10 -8 10 1Z" fill="#8C5629"/><path d="M-1.3 -5L1 -11L3 -10L1.5 -5Z" fill="#8C5629"/></g>`;
}
