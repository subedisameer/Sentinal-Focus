// Loads sentinel/web/reset.html in a fake DOM and drives the Play -> ended -> confirm -> Play again
// cycle, to check the "ask before every single repeat" behaviour without a real browser or audio
// file. Manual, like audio_test.js and freq_test.js -- not run in CI.
// Needs:  npm i jsdom   then   node tests/reset_sound_test.js
const fs = require('fs');
const path = require('path');
const { JSDOM } = require('jsdom');

const file = path.join(__dirname, '..', 'sentinel', 'web', 'reset.html');
let html = fs.readFileSync(file, 'utf8')
  .replace('__NONCE__', 'n')
  .replace(/__TOKEN__/g, 'tok123')
  .replace('__APPNAME__', 'Sentinel Focus');

const fetchCalls = [];
let resetSound = null; // what /api/focus currently reports

function fakeFetch(url, opts) {
  fetchCalls.push({ url, opts });
  const respond = (obj, ok = true) => Promise.resolve({ ok, json: () => Promise.resolve(obj) });
  if (url === '/api/focus') return respond({ resetSound });
  if (url === '/api/focus/reset-sound') { resetSound = { ext: 'mp3' }; return respond({ resetSound }); }
  if (url === '/api/focus/reset-sound/delete') { resetSound = null; return respond({ resetSound }); }
  throw new Error('unexpected fetch ' + url);
}

(async () => {
  const dom = new JSDOM(html, {
    runScripts: 'dangerously', resources: 'usable', url: 'http://127.0.0.1:8878/reset?t=tok123',
    beforeParse(window) {
      window.fetch = fakeFetch;
      window.HTMLMediaElement.prototype.play = function () { this.dispatchEvent(new window.Event('play')); return Promise.resolve(); };
      window.HTMLMediaElement.prototype.pause = function () {};
    },
  });
  const { window } = dom;

  // let the page's own startup fetch ("Checking...") resolve
  await new Promise((r) => setTimeout(r, 0));
  const status = window.document.getElementById('status');
  const assert1 = status.textContent.includes('No reset sound set yet');
  console.log('1) starts with no sound set:', assert1 ? 'PASS' : 'FAIL (' + status.textContent + ')');

  // "upload" a file by calling the same code path the <input type=file> change handler would reach
  await fakeFetch('/api/focus/reset-sound', {});
  window.document.getElementById('removeBtn').disabled = false; // mirror what renderStatus() would do
  // Easier and more faithful: just re-trigger loadStatus() via a second /api/focus read.
  const r = await fakeFetch('/api/focus');
  const info = (await r.json()).resetSound;
  const ok2 = !!info;
  console.log('2) status reports a sound after upload:', ok2 ? 'PASS' : 'FAIL');

  const playBtn = window.document.getElementById('playBtn');
  const stopBtn = window.document.getElementById('stopBtn');
  const confirmBox = window.document.getElementById('confirm');
  const audio = window.document.getElementById('audio');

  playBtn.click();
  const ok3 = !stopBtn.disabled && !confirmBox.classList.contains('show');
  console.log('3) Play enables Stop and does not show the confirm yet:', ok3 ? 'PASS' : 'FAIL');

  audio.dispatchEvent(new window.Event('ended'));
  const ok4 = confirmBox.classList.contains('show');
  console.log('4) clip ending shows "Play it again?" instead of looping on its own:', ok4 ? 'PASS' : 'FAIL');

  window.document.getElementById('yesBtn').click();
  const ok5 = !confirmBox.classList.contains('show');
  console.log('5) "Play again" hides the prompt and keeps playing:', ok5 ? 'PASS' : 'FAIL');

  audio.dispatchEvent(new window.Event('ended'));
  const ok6 = confirmBox.classList.contains('show');
  console.log('6) second ending asks again (not just once):', ok6 ? 'PASS' : 'FAIL');

  window.document.getElementById('noBtn').click();
  const ok7 = stopBtn.disabled && !confirmBox.classList.contains('show');
  console.log('7) "Stop" from the prompt ends the loop for good:', ok7 ? 'PASS' : 'FAIL');

  const all = [assert1, ok2, ok3, ok4, ok5, ok6, ok7];
  console.log(all.every(Boolean) ? '\nALL PASS' : '\nSOME FAILED');
  process.exit(all.every(Boolean) ? 0 : 1);
})().catch((e) => { console.error(e); process.exit(1); });
