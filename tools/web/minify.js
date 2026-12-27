// Minifies the shipped web assets (dashboard.html, focus.html, inject.js, focus_audio.js) in place.
// Usage: node minify.js <path-to-sentinel/web-directory>
//
// Two of these files carry a literal placeholder that Python string-replaces at serve time with
// real values (__NONCE__, __TOKEN__, __APPNAME__ in the .html files; "/*__CONFIG__*/null" in
// inject.js). A JS-aware minifier can misread "/*__CONFIG__*/null" as a real `null` value and
// delete the "dead" code that follows it - so that one placeholder is swapped for an opaque,
// non-foldable stand-in before minifying, then swapped back to the exact original text afterward.
// Every placeholder's occurrence count is checked before and after, for every file, as a hard gate:
// if any count differs, the script exits non-zero and writes nothing.
const fs = require('fs');
const path = require('path');
const { minify: minifyHTML } = require('html-minifier-terser');
const { minify: minifyJS } = require('terser');

const HTML_OPTS = {
  collapseWhitespace: true,
  conservativeCollapse: false,
  removeComments: true,
  removeEmptyAttributes: false,
  removeRedundantAttributes: false,
  minifyCSS: true,
  minifyJS: true,
  caseSensitive: true,
  keepClosingSlash: true,
};
const JS_OPTS = { compress: { passes: 2 }, mangle: true, format: { comments: false } };
const CONFIG_PLACEHOLDER = '/*__CONFIG__*/null';
const CONFIG_STANDIN = 'window.__SENTINEL_CFG_STANDIN__';

async function run() {
  const dir = process.argv[2];
  if (!dir) { console.error('Usage: node minify.js <path-to-sentinel/web-directory>'); process.exit(2); }
  const report = [];

  for (const name of ['dashboard.html', 'focus.html']) {
    const file = path.join(dir, name);
    if (!fs.existsSync(file)) continue;
    const before = fs.readFileSync(file, 'utf8');
    const markers = ['__NONCE__', '__TOKEN__', '__APPNAME__'];
    const beforeCounts = Object.fromEntries(markers.map(m => [m, before.split(m).length - 1]));
    let after;
    try { after = await minifyHTML(before, HTML_OPTS); }
    catch (e) { console.error('MINIFY FAILED for', name, ':', e.message); process.exit(1); }
    const afterCounts = Object.fromEntries(markers.map(m => [m, after.split(m).length - 1]));
    for (const m of markers) {
      if (afterCounts[m] !== beforeCounts[m]) {
        console.error('MARKER MISMATCH in', name, m, 'before', beforeCounts[m], 'after', afterCounts[m]);
        process.exit(1);
      }
    }
    fs.writeFileSync(file, after);
    report.push([name, before.length, after.length]);
  }

  for (const name of ['inject.js', 'focus_audio.js']) {
    const file = path.join(dir, name);
    if (!fs.existsSync(file)) continue;
    let before = fs.readFileSync(file, 'utf8');
    const hasPlaceholder = before.includes(CONFIG_PLACEHOLDER);
    const beforeLen = before.length;
    const toMinify = hasPlaceholder ? before.split(CONFIG_PLACEHOLDER).join(CONFIG_STANDIN) : before;
    let result;
    try { result = await minifyJS(toMinify, JS_OPTS); }
    catch (e) { console.error('MINIFY FAILED for', name, ':', e.message); process.exit(1); }
    let code = result.code || '';
    if (hasPlaceholder) {
      const standinCount = code.split(CONFIG_STANDIN).length - 1;
      if (standinCount !== 1) { console.error('CONFIG PLACEHOLDER LOST while minifying', name, '- found', standinCount, 'times'); process.exit(1); }
      code = code.split(CONFIG_STANDIN).join(CONFIG_PLACEHOLDER);
    }
    if (code.length < beforeLen * 0.2) { console.error('SUSPICIOUSLY SMALL OUTPUT for', name, ':', beforeLen, '->', code.length); process.exit(1); }
    fs.writeFileSync(file, code);
    report.push([name, beforeLen, code.length]);
  }

  let tb = 0, ta = 0;
  for (const [name, b, a] of report) {
    tb += b; ta += a;
    console.log(name.padEnd(18), String(b).padStart(8), '->', String(a).padStart(8), '  (' + Math.round(100 * (1 - a / b)) + '% smaller)');
  }
  if (tb) console.log('TOTAL'.padEnd(18), String(tb).padStart(8), '->', String(ta).padStart(8), '  (' + Math.round(100 * (1 - ta / tb)) + '% smaller)');
}
run();
