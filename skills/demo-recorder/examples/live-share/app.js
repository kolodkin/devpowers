#!/usr/bin/env node
// Demo target for scenario.yaml: a note whose state lives only in the tab (an unsaved draft,
// an id made in the page, a live event stream). Comments arrive through POST /api/notes/:id/comments.
//   node app.js            # http://127.0.0.1:4173/
const http = require('http');

const listeners = new Map(); // note id -> open event streams

const page = `<!doctype html><html><head><title>Notes</title><style>
body{margin:0;font:18px system-ui,sans-serif;background:#f4f5f8;color:#1c2333}
main{max-width:760px;margin:48px auto;background:#fff;border-radius:14px;padding:28px 34px;box-shadow:0 4px 18px #0001}
h1{margin:0 0 6px;font-size:28px} .meta{color:#778;font-size:15px;margin-bottom:18px}
textarea{width:100%;height:90px;font:inherit;padding:10px;border:1px solid #ccd;border-radius:8px;box-sizing:border-box}
button{font:600 16px system-ui;padding:9px 18px;border:0;border-radius:8px;background:#3b5bdb;color:#fff;cursor:pointer}
#comments{list-style:none;padding:0;margin:18px 0 0} #comments li{background:#eef2ff;border-radius:8px;padding:10px 14px;margin-top:8px}
#toast{position:fixed;top:24px;right:24px;background:#1c2333;color:#fff;padding:12px 18px;border-radius:10px;display:none}
</style></head><body><main id="note">
<h1>Release checklist</h1><div class="meta">Live <span id="live">connecting…</span> · draft not saved</div>
<textarea id="draft" aria-label="Draft" placeholder="Write a note…"></textarea>
<p><button id="share">Share</button></p><ul id="comments"></ul></main><div id="toast">Link copied</div>
<script>
const id = Math.random().toString(36).slice(2, 8); // lives only in this tab: a reload makes a new note
document.getElementById('note').dataset.id = id;
const es = new EventSource('/api/notes/' + id + '/events');
es.onopen = () => { live.textContent = 'connected · note ' + id; };
es.onmessage = (e) => { const li = document.createElement('li'); li.textContent = e.data; comments.append(li); };
share.onclick = async () => {
  await navigator.clipboard.writeText(location.origin + '/n/' + id);
  toast.style.display = 'block';
  const hide = () => (toast.matches(':hover') ? setTimeout(hide, 500) : (toast.style.display = 'none'));
  setTimeout(hide, 2500);
};
</script></body></html>`;

http.createServer((req, res) => {
  const m = req.url.match(/^\/api\/notes\/(\w+)\/(events|comments)$/);
  if (m && m[2] === 'events') {
    res.writeHead(200, { 'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache' });
    res.write(':\n\n');
    if (!listeners.has(m[1])) listeners.set(m[1], new Set());
    listeners.get(m[1]).add(res);
    req.on('close', () => listeners.get(m[1]).delete(res));
  } else if (m && req.method === 'POST') {
    let body = '';
    req.on('data', (c) => (body += c));
    req.on('end', () => {
      const streams = listeners.get(m[1]) || new Set();
      for (const s of streams) s.write(`data: ${body.replace(/\n/g, ' ')}\n\n`);
      res.writeHead(streams.size ? 200 : 404).end(); // 404: no tab holds this note
    });
  } else {
    res.writeHead(200, { 'Content-Type': 'text/html; charset=utf-8' }).end(page);
  }
}).listen(Number(process.env.PORT || 4173), '127.0.0.1');
