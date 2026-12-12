// Optional browser regression. Run from the repo root with Node 22, playwright-core and Chromium.
import assert from 'node:assert/strict';
import { execFileSync } from 'node:child_process';
import { mkdtempSync, readFileSync, rmSync } from 'node:fs';
import { createRequire } from 'node:module';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const { chromium } = createRequire(import.meta.url)('playwright-core');
const dir = mkdtempSync(join(tmpdir(), 'planwatch-browser-'));
const html = join(dir, 'demo.html'), json = join(dir, 'demo.json');
let browser;
try {
  for (const out of [html, json]) {
    const flags = out === json ? ['--json'] : [];
    execFileSync('python3', ['-B', '-m', 'planwatch', 'demo', ...flags, '-o', out]);
  }
  const { groups, metrics, days } = JSON.parse(readFileSync(json, 'utf8'));
  browser = await chromium.launch({ args: ['--disable-gpu'] });
  const page = await browser.newPage({ colorScheme: 'light', offline: true });
  page.setDefaultTimeout(5000);
  const issues = [];
  page.on('pageerror', e => issues.push(e.message));
  page.on('console', msg => { if (msg.type() === 'error') issues.push(msg.text()); });
  page.on('request', req => { if (/^https?:/.test(req.url())) issues.push(req.url()); });
  page.on('websocket', ws => issues.push(ws.url()));
  await page.goto(pathToFileURL(html).href);
  assert.deepEqual(issues, []);

  async function counts(selector) {
    const texts = await page.locator(selector).allTextContents();
    return texts.map(text => text.replaceAll(',', '').split('/').map(Number));
  }
  async function checkWindow(group, period) {
    const w = group.periods[period];
    assert.equal(await page.textContent('#modelName'), group.model);
    assert.equal(await page.getAttribute('#ranges [aria-pressed=true]', 'data-p'), String(period));
    assert.deepEqual(await counts('#rows small'), metrics.flatMap((_, i) => [w.before.metrics[i], w.now.metrics[i]]));
    assert.ok(await page.locator('#chart .trace.prior').count());
    assert.ok(await page.locator('#chart .trace:not(.prior)').count());
  }
  await checkWindow(groups[0], days);
  assert.doesNotMatch(await page.innerText('body'), /示例|演示|模拟|\bDemo\b|example-(pro|mini)/i);
  const rows = page.locator('#rows button');
  assert.equal(await rows.count(), metrics.length);
  for (const [i, metric] of metrics.entries()) {
    await rows.nth(i).click();
    assert.equal(await page.textContent('#heading'), await rows.nth(i).textContent());
    assert.equal(await rows.nth(i).getAttribute('aria-pressed'), 'true');
    const { now, points, split } = groups[0].periods[days];
    const [n, d] = now.metrics[i];
    const expected = (n / d * (metric[3] === '%' ? 100 : 1)).toFixed(1);
    assert.equal(parseFloat(await page.textContent('#value')), Number(expected));
    await page.locator('#plot').press('Home');
    assert.deepEqual(await counts('#tip .subtle'), [points[split].metrics[i], points[0].metrics[i]]);
    await page.locator('#plot').press('Escape');
    assert.ok(await page.isHidden('#tip'));
  }

  assert.ok(groups.length > 1, 'Need a second model for switching');
  const group = groups[1];
  await page.selectOption('#model', { index: 1 });
  await checkWindow(group, days);
  for (const p of Object.keys(group.periods)) {
    await page.locator('#ranges button[data-p="' + p + '"]').click();
    await checkWindow(group, p);
  }

  const heading = await page.textContent('#heading');
  const background = () => page.evaluate(() => getComputedStyle(document.body).backgroundColor);
  const light = await background();
  await page.click('#theme');
  assert.equal(await page.getAttribute('html', 'data-theme'), 'dark');
  assert.notEqual(await background(), light);
  await page.setViewportSize({ width: 320, height: 700 });
  const fits = () => page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth);
  assert.ok(await fits(), 'Horizontal overflow at 320px');
  await page.click('#language');
  assert.equal(await page.getAttribute('html', 'lang'), 'en');
  assert.notEqual(await page.textContent('#heading'), heading);
  assert.ok(await fits(), 'Horizontal overflow in English');
  await page.click('#help');
  assert.ok(await page.isVisible('#guide'));
  await page.click('#dismiss');

  const [download] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
  const csv = readFileSync(await download.path(), 'utf8').trim().split(/\r?\n/);
  const w = group.periods[await page.getAttribute('#ranges [aria-pressed=true]', 'data-p')];
  const fields = csv.shift().split(',');
  const expected = [w.before, w.now, ...w.points];
  assert.equal(csv.length, expected.length);
  assert.equal(new Set(fields).size, fields.length);
  for (const [index, p] of expected.entries()) {
    const row = csv[index].split(',');
    assert.equal(row.length, fields.length);
    const get = key => row[fields.indexOf(key)];
    assert.deepEqual([get('start'), get('end'), +get('active_days'), +get('turns')], [p.start, p.end, p.active, p.turns]);
    assert.deepEqual(metrics.map(([num, den]) => [+get(num), +get(den)]), p.metrics);
  }
  assert.deepEqual(issues, []);
  console.log('Dashboard OK:', metrics.length, 'metrics,', Object.keys(group.periods).length,
    'ranges,', expected.length, 'CSV rows, offline, dark mode, English, 320px');
  // Treat message contents as untrusted. The test fixture contains closing script tags.
  const source = join(dir,'history.jsonl');
  execFileSync('python3', ['-B','-c',
    "import sys; from pathlib import Path; from tests.test_cli import fake_history; Path(sys.argv[1]).write_text(fake_history(), encoding='utf-8')",
    source]);
  async function generate(command, ...flags) {
    const file = join(dir,command+'.html');
    execFileSync('python3', ['-B','-m','planwatch',command,'--claude',source,...flags,'-o',file]);
    await page.goto(pathToFileURL(file).href);
  }
  await generate('scan','--include-cases');
  assert.equal(await page.locator('#entries details').count(),2);
  await page.locator('#entries summary').first().click();
  assert.match(await page.locator('#entries pre').first().innerText(), /<img src=x/);
  assert.equal(await page.locator('img').count(),0);
  await page.click('[data-p="7"]');
  assert.equal(await page.textContent('#delta'),'');
  assert.ok(await page.isVisible('#low'));
  await generate('replay');
  assert.ok(await page.isDisabled('#reveal'));
  assert.ok(await fits());
  for (const flip of [true,false]) {
    await page.evaluate(flip => { Math.random = () => flip ? 0.1 : 0.9; },flip);
    await page.fill('#candidate','new entry');
    await page.click('#reveal');
    assert.equal(await page.textContent(flip?'#a':'#b'),'new entry');
    await page.click(flip?'[data-pass="01"]':'[data-pass="10"]');
    assert.match(await page.innerText('#verdict'),/仅旧回答通过/);
    await page.click('#edit');
  }
  await page.click('#reveal');
  await page.click('[data-pass="01"]');
  await page.click('#next');
  await page.fill('#candidate','new entry 2');
  await page.click('#reveal');
  await page.click('[data-pass="11"]');
  await page.click('#next');
  await page.click('#skip');
  await page.click('#language');
  assert.ok(await fits());
  assert.deepEqual(await page.locator('#score strong').allTextContents(),['2 / 3','1','50.0%','100.0%','0','1']);
  const [scores] = await Promise.all([page.waitForEvent('download'), page.click('#download')]);
  assert.deepEqual(readFileSync(await scores.path(),'utf8').trim().split(/\r?\n/),
    ['number,skipped,old_pass,new_pass','1,0,0,1','2,0,1,1','3,1,,']);
  assert.deepEqual(issues, []);
  console.log('Private pages OK: literal HTML, both A/B orders, edit, skip, tally, score-only CSV');
} finally {
  await browser?.close();
  rmSync(dir, { recursive: true, force: true });
}
