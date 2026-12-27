// Renders every sound offline and checks loudness, clipping and volume. Needs:  npm i node-web-audio-api   then  node tests/audio_test.js
const { OfflineAudioContext } = require('node-web-audio-api');
const FA = require('../sentinel/web/focus_audio.js');
const SR = 44100, DUR = 10;
async function render(ids, level, dur = DUR) {
  const ctx = new OfflineAudioContext(1, SR * dur, SR);
  const eng = FA.createEngine(ctx);
  ids.forEach(id => eng.start(id, level));
  eng.scheduleRange(0, dur);
  const buf = await ctx.startRendering();
  return buf.getChannelData(0);
}
function stats(d) {
  let sum = 0, sq = 0, peak = 0, nan = 0, zc = 0, prev = 0;
  for (let i = 0; i < d.length; i++) {
    const x = d[i]; if (!Number.isFinite(x)) { nan++; continue; }
    sum += x; sq += x * x; if (Math.abs(x) > peak) peak = Math.abs(x);
    if ((x >= 0) !== (prev >= 0)) zc++; prev = x;
  }
  const n = d.length, win = SR / 2, rs = [];
  for (let s = 0; s + win <= n; s += win) { let a = 0; for (let i = s; i < s + win; i++) a += d[i] * d[i]; rs.push(Math.sqrt(a / win)); }
  const m = rs.reduce((a, b) => a + b, 0) / rs.length, sd = Math.sqrt(rs.reduce((a, b) => a + (b - m) ** 2, 0) / rs.length);
  return { rms: Math.sqrt(sq / n), peak, nan, dc: sum / n, bright: zc / (n / SR) / 2, vary: m ? sd / m : 0 };
}
(async () => {
  const bad = []; console.log('id           rms     peak    dc       brightHz  variation');
  for (const s of FA.SOUNDS) {
    const st = stats(await render([s.id], 1));
    const ok = st.nan === 0 && st.rms > 0.004 && st.rms < 0.4 && st.peak < 0.98 && Math.abs(st.dc) < 0.02;
    console.log(s.id.padEnd(14), st.rms.toFixed(4).padEnd(7), st.peak.toFixed(3).padEnd(7), st.dc.toFixed(4).padEnd(8), String(Math.round(st.bright)).padEnd(9), st.vary.toFixed(2), ok ? '' : ' <-- CHECK');
    if (!ok) bad.push(s.id);
  }
  for (let i = 0; i < 3; i++) {
    const all = stats(await render(FA.SOUNDS.map(s => s.id), 1));
    console.log('ALL AT ONCE, full volume: rms', all.rms.toFixed(3), 'peak', all.peak.toFixed(3), 'nan', all.nan);
    if (all.peak >= 1.0 || all.nan) bad.push('mix-clips-run' + i);
  }
  const lo = stats(await render(['pink'], 0.3)), hi = stats(await render(['pink'], 1));
  console.log('pink at 30% vs 100% rms:', lo.rms.toFixed(4), hi.rms.toFixed(4), hi.rms > lo.rms * 3 ? 'volume works' : 'VOLUME PROBLEM');
  if (!(hi.rms > lo.rms * 3)) bad.push('volume');
  for (const a of FA.ALARMS) {
    const ctx = new OfflineAudioContext(1, SR * 4, SR); const dur = FA.playAlarm(ctx, a.id, 0.8);
    const st = stats((await ctx.startRendering()).getChannelData(0));
    const ok = a.id === 'none' ? st.rms < 1e-6 : (st.rms > 0.003 && st.peak < 0.99 && st.nan === 0);
    console.log('alarm', a.id.padEnd(9), 'dur', String(dur).padEnd(4), 'rms', st.rms.toFixed(4), 'peak', st.peak.toFixed(3), ok ? '' : '<-- CHECK'); if (!ok) bad.push('alarm-' + a.id);
  }
  { const ctx = new OfflineAudioContext(1, SR * 2, SR); FA.playCompletion(ctx, 0.8); const st = stats((await ctx.startRendering()).getChannelData(0)); console.log('completion ding rms', st.rms.toFixed(4), 'peak', st.peak.toFixed(3)); if (!(st.rms > 0.003 && st.peak < 0.99)) bad.push('completion'); }
  console.log(bad.length ? '\nPROBLEMS: ' + bad.join(', ') : '\nALL AUDIO CHECKS PASSED');
  process.exit(bad.length ? 1 : 0);
})();
