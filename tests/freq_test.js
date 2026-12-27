// Verifies the binaural/isochronic/8D tracks actually do what they claim (stereo difference, pulsing, rotation), not just that they run. Needs: npm i node-web-audio-api   then  node tests/freq_test.js
const { OfflineAudioContext } = require('node-web-audio-api');
const FA = require('../sentinel/web/focus_audio.js');
const SR = 44100, DUR = 6;
async function renderStereo(ids, level, dur = DUR) {
  const ctx = new OfflineAudioContext(2, SR * dur, SR);
  const eng = FA.createEngine(ctx);
  ids.forEach(id => eng.start(id, level));
  eng.scheduleRange(0, dur);
  const buf = await ctx.startRendering();
  return [buf.getChannelData(0), buf.getChannelData(1)];
}
function rms(d, a, b) { let s = 0; for (let i = a; i < b; i++) s += d[i] * d[i]; return Math.sqrt(s / (b - a)); }
function corr(a, b) {
  let ma = 0, mb = 0; for (let i = 0; i < a.length; i++) { ma += a[i]; mb += b[i]; } ma /= a.length; mb /= a.length;
  let num = 0, da = 0, db = 0;
  for (let i = 0; i < a.length; i++) { const x = a[i] - ma, y = b[i] - mb; num += x * y; da += x * x; db += y * y; }
  return num / Math.sqrt(da * db);
}
function peakNan(d) { let p = 0, n = 0; for (const x of d) { if (!Number.isFinite(x)) n++; else p = Math.max(p, Math.abs(x)); } return [p, n]; }
(async () => {
  const bad = [];
  let [l, r] = await renderStereo(['gamma_binaural'], 1);
  let [pl, nl] = peakNan(l), [pr, nr] = peakNan(r);
  const c = corr(l, r);
  console.log('binaural: peakL', pl.toFixed(3), 'peakR', pr.toFixed(3), 'nan', nl + nr, '| L/R correlation', c.toFixed(3));
  if (nl || nr || pl > 0.95 || pr > 0.95 || pl < 0.02 || pr < 0.02) bad.push('binaural-level');
  if (c > 0.97) bad.push('binaural-L-R-identical');
  function zc(d) { let n = 0; for (let i = 1; i < d.length; i++) if ((d[i] >= 0) !== (d[i - 1] >= 0)) n++; return n / (d.length / SR) / 2; }
  const fl = zc(l), fr = zc(r);
  console.log('binaural: approx freq L', fl.toFixed(1), 'Hz, R', fr.toFixed(1), 'Hz (expect R - L near 40Hz)');
  if (Math.abs((fr - fl) - 40) > 6) bad.push('binaural-beat-frequency-off');
  async function checkIso(id, rate) {
    const [a] = await renderStereo([id], 1, 4);
    const win = Math.floor(SR / rate / 4);
    const env = [];
    for (let i = 0; i + win <= a.length; i += win) env.push(rms(a, i, i + win));
    const mn = Math.min(...env), mx = Math.max(...env);
    const depthRatio = (mx - mn) / mx;
    console.log(id, ': modulation depth', (depthRatio * 100).toFixed(0) + '%');
    if (depthRatio < 0.25) bad.push(id + '-not-pulsing');
    const [p, n] = peakNan(a); if (n || p > 0.95) bad.push(id + '-clips');
  }
  await checkIso('alpha_iso', 10);
  await checkIso('theta_iso', 6);
  await checkIso('schumann_iso', 7.83);
  let [el, er] = await renderStereo(['eightd'], 1, 16);
  const segs = 8, segLen = Math.floor(el.length / segs), balances = [];
  for (let s = 0; s < segs; s++) {
    const a = s * segLen, b = a + segLen;
    const L = rms(el, a, b), R = rms(er, a, b);
    balances.push((R - L) / (R + L + 1e-9));
  }
  console.log('8D pan balance over time:', balances.map(x => x.toFixed(2)).join(', '));
  const spread = Math.max(...balances) - Math.min(...balances);
  if (spread < 0.5) bad.push('eightd-not-rotating');
  const [pe, ne] = peakNan(el); const [pe2, ne2] = peakNan(er);
  if (ne || ne2 || pe > 0.95 || pe2 > 0.95) bad.push('eightd-clips');
  const ALL = FA.SOUNDS.map(s => s.id);
  let [al, ar] = await renderStereo(ALL, 1, 5);
  const [pa, na] = peakNan(al), [pa2, na2] = peakNan(ar);
  console.log('all sounds together: peakL', pa.toFixed(3), 'peakR', pa2.toFixed(3), 'nan', na + na2);
  if (na || na2 || pa >= 1.0 || pa2 >= 1.0) bad.push('full-mix-clips');
  console.log(bad.length ? '\nPROBLEMS: ' + bad.join(', ') : '\nALL FREQUENCY-TRACK CHECKS PASSED');
  process.exit(bad.length ? 1 : 0);
})();
