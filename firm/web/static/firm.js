const esc = (s) => String(s ?? '').replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const J = (u, o) => fetch(u, o).then((r) => r.json());
const post = (u, b) => J(u, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(b || {}) });

// ---------------- client desk
function Chat(root, client, onJob) {
  root.innerHTML = `<div class=chat><div class=msgs></div><div class=compose>
    <textarea placeholder="Message the desk"></textarea><button class=btn>Send</button></div></div>`;
  const msgs = root.querySelector('.msgs'), ta = root.querySelector('textarea');
  let n = -1, typing = null, lastJob = null;
  const send = () => { const t = ta.value.trim(); if (!t) return; ta.value = ''; post(`/api/thread/${client}`, { text: t }).then(tick); };
  root.querySelector('button').onclick = send;
  ta.onkeydown = (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); send(); } };
  async function tick() {
    const t = await J(`/api/thread/${client}`);
    if (t.messages.length !== n || t.typing !== typing) {
      n = t.messages.length; typing = t.typing;
      msgs.innerHTML = t.messages.map((m) => `<div class="msg ${m.from}"><div class=who>${m.from === 'client' ? 'You' : (m.from === 'desk' ? 'Desk' : m.from)}</div>
        ${esc(m.text)}${m.attachment ? `<div style="margin-top:8px"><a class=btn href="${m.attachment}">Download pack</a></div>` : ''}</div>`).join('')
        + (t.typing ? '<div class="msg"><div class=who>Desk</div><span class=muted>typing...</span></div>' : '');
      msgs.scrollTop = msgs.scrollHeight;
    }
    if (t.latest_job && t.latest_job.id !== lastJob) { lastJob = t.latest_job.id; onJob && onJob(lastJob); }
  }
  tick(); setInterval(tick, 1200);
}

// ---------------- ops floor
function Ops(root, jid) {
  root.innerHTML = `<div class=ops><div class=head>
      <div class=stat><b data-k=status>-</b><span>Status</span></div>
      <div class=stat><b data-k=steps>0</b><span>Actions</span></div>
      <div class=stat><b data-k=screens>0</b><span>Screens captured</span></div>
      <div class=stat><b data-k=receipts>0</b><span>Numbers with receipts</span></div>
      <div class=stat><b data-k=cost>$0</b><span>Model spend</span></div>
      <div style="margin-left:auto" data-k=links></div></div>
    <div class=body><div class=screen><div class=url></div><img alt=""><div data-k=outbox></div></div><div class=log></div></div></div>`;
  const q = (k) => root.querySelector(`[data-k=${k}]`), log = root.querySelector('.log'), img = root.querySelector('img'), url = root.querySelector('.url');
  let after = 0, steps = 0, shots = 0, done = false;
  const label = { lead: 'Associate agent', reviewer: 'Reviewer agent', gates: 'Gates', system: 'Firm', outbox: 'Outbox', cpa: 'CPA', browser: 'Browser' };
  function line(e) {
    const d = e.data, a = `<div class=a>${label[e.agent] || e.agent}</div>`;
    if (e.kind === 'screen') { img.src = `/jobs/${jid}/${d.file}`; url.textContent = d.url; shots++; return ''; }
    if (e.kind === 'tool') { steps++; if (d.name === 'report_progress') return ''; return `<div class=ev>${a}${esc(d.says)}</div>`; }
    if (e.kind === 'result') return d.error ? `<div class="ev err">${a}${esc(d.preview.slice(0, 300))}</div>` : '';
    if (e.kind === 'thinking') return `<div class="ev thinking">${a}${esc(d.slice(0, 600))}</div>`;
    if (e.kind === 'says') return `<div class=ev>${a}${esc(d.slice(0, 600))}</div>`;
    if (e.kind === 'progress') return `<div class="ev progress">${a}${esc(d)}</div>`;
    if (e.kind === 'stage') return `<div class="ev stage">${a}${esc(d)}</div>`;
    if (e.kind === 'rejected') return `<div class="ev err">${a}Pack rejected:<br>${d.map(esc).join('<br>')}</div>`;
    if (e.kind === 'draft') return `<div class="ev progress">${a}Drafted email to ${esc(d.to)}: ${esc(d.subject)}</div>`;
    if (e.kind === 'sent') return `<div class=ev>${a}Released by ${esc(d.released_by)} and sent to ${esc(d.to)}</div>`;
    if (e.kind === 'approved') return `<div class="ev stage">${a}Approved by ${esc(d.by)}</div>`;
    if (e.kind === 'error') return `<div class="ev err">${a}<pre class=mono>${esc(d)}</pre></div>`;
    return '';
  }
  async function tick() {
    if (done) return;
    const r = await J(`/api/job/${jid}?after=${after}`);
    const html = r.events.map(line).join('');
    after += r.events.length;
    if (html) { log.insertAdjacentHTML('beforeend', html); log.scrollTop = log.scrollHeight; }
    q('status').textContent = r.job.status.replaceAll('_', ' ');
    q('steps').textContent = steps; q('screens').textContent = shots; q('receipts').textContent = r.receipts;
    q('cost').textContent = '$' + (r.job.cost || 0).toFixed(2);
    q('outbox').innerHTML = r.outbox.map((d) => `<div class=card style="margin-top:12px"><div class=small>Draft to ${esc(d.to)} &middot;
      <span class="pill ${d.status === 'sent' ? 'pass' : 'flag'}">${d.status.replaceAll('_', ' ')}</span></div>
      <b>${esc(d.subject)}</b><div class=small style="white-space:pre-wrap">${esc(d.body)}</div>
      ${d.status === 'awaiting_release' ? `<button class=btn onclick="post('/api/job/${jid}/release/${d.id}')">Release</button>` : ''}</div>`).join('');
    if (['awaiting_cpa', 'delivered', 'returned_by_cpa'].includes(r.job.status)) q('links').innerHTML = `<a class=btn href="/review/${jid}" target=_blank>Open CPA review</a>`;
    if (['delivered', 'failed'].includes(r.job.status)) done = r.events.length === 0;
  }
  tick(); return setInterval(tick, 1000);
}
