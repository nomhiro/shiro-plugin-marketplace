// 専用の非表示ブラウザの「ページの中身だけ」を、連続で記録する。デスクトップや窓は撮らない。
// ポインターは軌跡だけを記録し、compose_lines.py で重ねる。実証: 2026-12-29、実践15本。
//   const {session} = require('./rec.js');
//   session('p01', 'https://…', async h => { /* 録画の前の準備 */ }, async h => { await h.line(3, async () => { await h.v.click(h.p.getByRole('button', {name: '保存'})); }); });
const fs = require('fs'), path = require('path'), {execFileSync} = require('child_process');
const {chromium} = require(process.env.PLAYWRIGHT || path.join(process.env.APPDATA || '', 'npm/node_modules/playwright'));
const sleep = ms => new Promise(r => setTimeout(r, ms));
const W = 1920, H = 1080;

class Rec {
  constructor(page, cdp, dir, scale) { Object.assign(this, {page, cdp, dir, scale, frames: [], cur: [], ev: [], w: [], x: 600, y: 330, n: 0}); }
  async start() {
    if (fs.existsSync(path.join(this.dir, 'log.json'))) throw new Error('同じ名前の録画がある（上書きしない）: ' + this.dir);
    fs.mkdirSync(this.dir, {recursive: true});
    this.cdp.on('Page.screencastFrame', f => { const name = `f${String(this.n++).padStart(5, '0')}.jpg`;
      this.frames.push([f.metadata.timestamp, name]); this.w.push(fs.promises.writeFile(path.join(this.dir, name), Buffer.from(f.data, 'base64')));
      this.cdp.send('Page.screencastFrameAck', {sessionId: f.sessionId}).catch(() => {}); });
    await this.cdp.send('Page.startScreencast', {format: 'jpeg', quality: 93, maxWidth: W, maxHeight: H, everyNthFrame: 1});
    this.t0 = Date.now() / 1000; this.log();
  }
  log() { this.cur.push([Date.now() / 1000, this.x, this.y]); }
  mark(k, d) { this.ev.push([Date.now() / 1000, k, d || '']); }
  // 人の手に近い、緩急のある弧で動かす
  async move(x, y) { const x0 = this.x, y0 = this.y, d = Math.hypot(x - x0, y - y0); if (d < 2) return;
    const T = Math.min(1100, 320 + d * .75), bend = (Math.random() - .5) * d * .12, s = Date.now();
    for (;;) { const u = Math.min(1, (Date.now() - s) / T), e = u * u * u * (10 - 15 * u + 6 * u * u), b = Math.sin(Math.PI * e) * bend;
      this.x = x0 + (x - x0) * e - (y - y0) / d * b; this.y = y0 + (y - y0) * e + (x - x0) / d * b; this.log();
      await this.page.mouse.move(this.x, this.y); if (u >= 1) break; await sleep(12); } }
  async to(loc) { const b = await loc.boundingBox(); if (!b) throw new Error('画面に無い ' + loc); await this.move(b.x + Math.min(b.width * .5, 220), b.y + b.height * .55); await sleep(260); }
  async click(loc) { await this.to(loc); this.log(); this.mark('click', [this.x, this.y]); await this.page.mouse.down(); await sleep(80); await this.page.mouse.up(); }
  async type(s) { for (const c of s) { if (/[\x20-\x7e]/.test(c)) await this.page.keyboard.type(c); else await this.page.keyboard.insertText(c); await sleep(55 + Math.random() * 90); } }
  async scroll(dy) { const n = Math.max(1, Math.round(Math.abs(dy) / 14)); let done = 0;
    for (let i = 1; i <= n; i++) { const u = i / n, t = dy * u * u * (3 - 2 * u); await this.page.mouse.wheel(0, t - done); done = t; await sleep(16); } }
  async stop() { this.log(); this.t1 = Date.now() / 1000; await this.cdp.send('Page.stopScreencast'); await Promise.all(this.w);
    fs.writeFileSync(path.join(this.dir, 'log.json'), JSON.stringify({scale: this.scale, t0: this.t0, t1: this.t1, frames: this.frames, cur: this.cur, ev: this.ev})); }
}

async function open(profile, {scale = 2, locale = 'ja-JP', args = []} = {}) {
  const ctx = await chromium.launchPersistentContext(profile, {channel: 'chrome', headless: true, viewport: null, locale, timezoneId: 'Asia/Tokyo',
    args: [`--force-device-scale-factor=${scale}`, `--window-size=${W / scale + 17},${H / scale + 94}`, '--hide-scrollbars', ...args]});
  const page = ctx.pages()[0] || await ctx.newPage(), cdp = await ctx.newCDPSession(page);
  // 画面の中身をちょうど 1920x1080 にする。ずれると、組み立てるときの拡大縮小で字がぼける
  for (let i = 0; ; i++) { const [w, h] = await page.evaluate(() => [innerWidth, innerHeight]); if (w === W / scale && h === H / scale) break;
    if (i === 5) { await ctx.close(); throw new Error(`画面の大きさが合わない ${w}x${h}`); }
    const {windowId, bounds: b} = await cdp.send('Browser.getWindowForTarget');
    await cdp.send('Browser.setWindowBounds', {windowId, bounds: {width: Math.round(b.width + W / scale - w), height: Math.round(b.height + H / scale - h)}}); await sleep(500); }
  return {ctx, page, cdp};
}

// 塗る語は、講座の leak_rules.yaml（ocr_mask.py・leak_check_ocr.py と同じファイル）から読む。このフォルダーには書かない
function guardOptions(cfg) {
  const py = 'import json,sys,yaml\nr=yaml.safe_load(open(sys.argv[1],encoding="utf-8")) or {}\n'
    + 'p=[w["pattern"] for w in r.get("words") or []]+list((r.get("check") or {}).get("extra") or [])\n'
    + 'g=r.get("guid") or {}\nprint(json.dumps({"words":p,"guid":bool(g.get("enabled")),"price":bool(r.get("price"))}))';
  const r = JSON.parse(execFileSync(cfg.python || 'python', ['-c', py, cfg.rules], {encoding: 'utf8'}));
  if (!r.words.length || r.words.some(w => w.includes('<'))) throw new Error('塗る語が無いか、雛形のまま: ' + cfg.rules);
  r.words.forEach(w => new RegExp(w, 'i')); // JavaScript で読めない書き方なら、撮る前に止める
  const src = [...r.words, ...(r.guid ? ['[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-'] : []), ...(r.price ? ['[￥¥$]\\s*\\d[\\d,.]*'] : [])].map(w => `(?:${w})`).join('|');
  return {src, lists: cfg.lists || []};
}

async function session(take, url, prep, main, opt = {}) {
  const cfg = JSON.parse(fs.readFileSync(opt.config || path.join(__dirname, 'rec.config.json'), 'utf8')), g = guardOptions(cfg);
  const {ctx, page: p, cdp} = await open(cfg.profile, opt), v = new Rec(p, cdp, path.join(cfg.takes, take), opt.scale || 2);
  await ctx.addInitScript(require('./guard.js'), g); p.setDefaultTimeout(20000);
  const h = {p, v, ctx, sleep,
    line: async (n, f) => { v.mark('line', n); await f(); v.log(); v.mark('end', n); await sleep(60); },      // 語りの1行ぶんの操作
    beat: async q => { await sleep(120); v.mark('beat', q); await sleep(40); },                               // 語りがその割合（0〜1）に来るまで、画面を止めて待つ
    wait: async (f, sec) => { v.mark('wait0', sec || 0); await f(); v.mark('wait1'); },                       // 待ち時間。動画では sec 秒に詰める
    cut: async f => { v.mark('cut0'); await f(); v.mark('cut1'); }};                                          // この間は動画に入れない
  try { await p.goto(url, {waitUntil: 'domcontentloaded'}); if (prep) await prep(h); await v.start(); await main(h); }
  catch (e) { process.exitCode = 1; console.log('ERR', e.message.slice(0, 500)); }
  finally { if (v.t0) { await v.stop(); console.log('sec', (v.t1 - v.t0).toFixed(1), 'frames', v.frames.length); } await ctx.close(); }
}
module.exports = {Rec, open, session, guardOptions, sleep};
