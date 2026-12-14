// Browser worker. Python sends one JSON command per line on stdin and gets one
// JSON reply per line on stdout. It holds no knowledge of any site: it only
// reports what is on the page and performs the action the agent chose.
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const readline = require('readline');

let browser, context, page;
let downloadDir = process.argv[2] || '.';
let shotDir = process.argv[3] || '.';
let pendingDownloads = [];

// Label every visible element a person could interact with, and return them as
// numbered refs ([e1], [e2], ...) plus the readable text of the page.
const SNAPSHOT_JS = () => {
  document.querySelectorAll('[data-agent-ref]').forEach((el) => el.removeAttribute('data-agent-ref'));
  const visible = (el) => {
    if (el.checkVisibility && !el.checkVisibility({ checkOpacity: true, checkVisibilityCSS: true })) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };
  // the nearest heading above an element, so repeated labels like "Run report" stay distinguishable
  const contextOf = (el) => {
    let node = el;
    for (let i = 0; i < 5 && node; i += 1) {
      node = node.parentElement;
      const h = node && node.querySelector('h1,h2,h3,h4,legend');
      if (h && !h.contains(el)) return h.innerText.trim().slice(0, 60);
    }
    return '';
  };
  const nameOf = (el) => {
    const aria = el.getAttribute('aria-label');
    if (aria) return aria.trim();
    if (el.id) {
      const lab = document.querySelector(`label[for="${el.id}"]`);
      if (lab) return lab.innerText.trim();
    }
    const wrap = el.closest('label');
    if (wrap) return wrap.innerText.trim();
    return (el.innerText || el.value || el.placeholder || el.title || el.name || '').trim().replace(/\s+/g, ' ').slice(0, 80);
  };
  const sel = 'a[href], button, input, select, textarea, summary, [role=button], [role=link], [role=tab], [onclick]';
  const out = [];
  const names = {};
  let n = 0;
  document.querySelectorAll(sel).forEach((el) => {
    if (!visible(el) || (el.type === 'hidden')) return;
    n += 1;
    el.setAttribute('data-agent-ref', `e${n}`);
    const tag = el.tagName.toLowerCase();
    let role = el.getAttribute('role') || ({ a: 'link', button: 'button', select: 'select', textarea: 'textbox', summary: 'menu-toggle' })[tag] || tag;
    let extra = '';
    if (tag === 'input') {
      const t = (el.type || 'text').toLowerCase();
      role = ({ submit: 'button', button: 'button', radio: 'radio', checkbox: 'checkbox' })[t] || 'textbox';
      if (t === 'radio' || t === 'checkbox') extra = el.checked ? ' (checked)' : ' (unchecked)';
      else if (role === 'textbox') extra = ` type=${t} value="${t === 'password' ? (el.value ? '********' : '') : el.value}"`;
    }
    if (tag === 'select') {
      const opts = [...el.options].map((o) => o.text.trim());
      const shown = opts.length > 30 ? opts.slice(0, 30).concat([`... ${opts.length - 30} more`]) : opts;
      extra = ` selected="${el.options[el.selectedIndex]?.text || ''}" options=[${shown.join(' | ')}]`;
    }
    if (tag === 'a') extra = ` href=${el.getAttribute('href')}`;
    const nm = nameOf(el);
    names[nm] = (names[nm] || 0) + 1;
    out.push({ n, line: `[e${n}] ${role} "${nm}"${extra}`, nm, el });
  });
  const lines = out.map((o) => {
    if ((o.role === 'radio') || names[o.nm] < 2) return o.line;
    const ctx = contextOf(o.el);
    return ctx ? `${o.line} (under "${ctx}")` : o.line;
  });
  const text = document.body.innerText.replace(/\n{3,}/g, '\n\n').trim();
  return { url: location.href, title: document.title, elements: lines, text };
};

async function ensure() {
  if (page) return;
  browser = await chromium.launch();
  context = await browser.newContext({ acceptDownloads: true, viewport: { width: 1200, height: 760 } });
  page = await context.newPage();
  page.on('download', async (dl) => {
    const name = dl.suggestedFilename();
    const dest = path.join(downloadDir, name);
    fs.mkdirSync(downloadDir, { recursive: true });
    pendingDownloads.push(dl.saveAs(dest).then(() => name));
  });
}

async function settle() {
  try { await page.waitForLoadState('domcontentloaded', { timeout: 8000 }); } catch (e) { /* page may not navigate */ }
  await page.waitForTimeout(250);
}

async function shot(label) {
  fs.mkdirSync(shotDir, { recursive: true });
  const file = path.join(shotDir, `${Date.now()}_${label.replace(/[^a-z0-9_-]/gi, '_').slice(0, 40)}.png`);
  await page.screenshot({ path: file });
  return file;
}

async function snapshot(maxText) {
  const s = await page.evaluate(SNAPSHOT_JS);
  const downloads = await Promise.all(pendingDownloads);
  pendingDownloads = [];
  if (s.text.length > maxText) s.text = s.text.slice(0, maxText) + `\n... [${s.text.length - maxText} more characters]`;
  return { ...s, downloads };
}

const loc = (ref) => page.locator(`[data-agent-ref="${ref}"]`);

const ops = {
  async config(a) { downloadDir = a.download_dir; shotDir = a.shot_dir; return {}; },
  async goto(a) { await ensure(); await page.goto(a.url); await settle(); return {}; },
  async look(a) { await ensure(); return {}; },
  async click(a) {
    await loc(a.ref).click({ timeout: 8000 });
    await settle();
    await page.waitForTimeout(600); // let a download start if the click triggers one
    return {};
  },
  async type(a) { await loc(a.ref).fill(a.text, { timeout: 8000 }); return {}; },
  async select(a) { await loc(a.ref).selectOption({ label: a.option }, { timeout: 8000 }); return {}; },
  async press(a) { await page.keyboard.press(a.key); await settle(); return {}; },
  async back() { await page.goBack(); await settle(); return {}; },
  async close() { if (browser) await browser.close(); browser = null; page = null; return {}; },
};

const rl = readline.createInterface({ input: process.stdin });
rl.on('close', async () => { try { if (browser) await browser.close(); } finally { process.exit(0); } });
rl.on('line', async (line) => {
  let msg;
  try { msg = JSON.parse(line); } catch (e) { return; }
  const reply = { id: msg.id };
  try {
    const res = await ops[msg.op](msg.args || {});
    if (msg.op !== 'close' && msg.op !== 'config') {
      reply.screenshot = await shot(msg.label || msg.op);
      reply.snapshot = await snapshot(msg.max_text || 6000);
    }
    Object.assign(reply, res, { ok: true });
  } catch (e) {
    reply.ok = false;
    reply.error = String(e.message || e).split('\n')[0];
    try { reply.screenshot = await shot('error'); reply.snapshot = await snapshot(msg.max_text || 6000); } catch (e2) { /* no page */ }
  }
  process.stdout.write(JSON.stringify(reply) + '\n');
});
