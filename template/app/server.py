#!/usr/bin/env python3
"""Librarian web app: http://127.0.0.1:8080 (127.0.0.1 only). Stdlib HTTP server + numpy.

  server.py --data DIR [--port 8080] [--kiwix URL] [--llm URL] [--emb URL]

Pages: /books  (library list, word search per book)   /cards/  (emergency quick cards)
       /  (ask a question)   /ask?q=..  (same, rendered on the server: text browsers, no JavaScript)
       /api/card?q=..[&format=text]  (matching quick cards, at once, no AI)
       /api/ask?q=..&setup=A|B|C[&format=text]   /api/status
Article links point at kiwix-serve, which the launcher starts next to this app.
"""
import argparse, html, json, os, re, sys, threading, traceback, urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from librarian import Librarian  # noqa: E402
from cards import Cards  # noqa: E402

PAGE = """<!doctype html><html lang="cs"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Survival Drive — knihovník</title>
<style>
body{font:17px/1.5 system-ui,sans-serif;max-width:52rem;margin:2rem auto;padding:0 1rem;color:#1d1d1f;background:#fafaf7}
h1{font-size:1.4rem;margin:0 0 .3rem} .sub{color:#555;margin:0 0 1.2rem}
form{display:flex;gap:.5rem} input{flex:1;font:inherit;padding:.6rem .8rem;border:1px solid #bbb;border-radius:8px}
button{font:inherit;padding:.6rem 1rem;border:0;border-radius:8px;background:#2d5a27;color:#fff;cursor:pointer}
#out{margin-top:1.5rem} .ans{background:#fff;border:1px solid #ddd;border-radius:10px;padding:1rem 1.2rem;white-space:pre-wrap}
.src{margin:.8rem 0 0;padding-left:1.2rem} .src li{margin:.3rem 0} .muted{color:#666;font-size:.9rem}
.notice{background:#fff4d6;border:1px solid #e5c96a;border-radius:8px;padding:.5rem .8rem;margin:.5rem 0;font-size:.9rem}
.card{background:#fff;border:2px solid #b3261e;border-radius:10px;padding:.8rem 1.2rem;margin:0 0 1.2rem}
.card h2{margin:0 0 .5rem;font-size:1.25rem;color:#b3261e} .card h3{margin:.9rem 0 .3rem;font-size:1.05rem} .card li{margin:.35rem 0}
.card small{color:#888} .card ul{margin:.3rem 0;padding-left:1.3rem}
@media print{form,.nav,.sub,h1{display:none} .card{break-inside:avoid}}
.warn{color:#8a1c1c} .nav{margin:0 0 1rem;font-size:.95rem}
</style></head><body>
<p class="nav"><a href="/">Zeptat se / Ask</a> · <a href="/books">Knihovna / Library</a> · <a href="/cards/">Nouzové karty / Quick cards</a></p>
<h1>Survival Drive — knihovník / librarian</h1>
<p class="sub">Offline knihovna a asistent. Odpovědi jsou z knihovny na tomto disku a odkazují na zdroje.
Při ohrožení života volejte 112. / Offline library and assistant; answers cite their sources.</p>
<form id="f" action="/ask" method="get"><input id="q" name="q" autofocus value="QVAL" placeholder="Zeptejte se… / Ask a question…"><button>Hledat</button></form>
<div id="out">OUT</div>
<script>
const f=document.getElementById('f'),out=document.getElementById('out');
f.onsubmit=async e=>{e.preventDefault();const q=document.getElementById('q').value.trim();if(!q)return;
 out.innerHTML='';let top='';
 try{top=(await(await fetch('/api/card?q='+encodeURIComponent(q))).json()).html||''}catch(e){}
 out.innerHTML=top+'<p class="muted">Hledám v knihovně… (obvykle 10–30 s)</p>';
 try{const r=await fetch('/api/ask?q='+encodeURIComponent(q));const d=await r.json();
  if(d.error){out.innerHTML=top+'<p class="warn">'+d.error+'</p>';return}
  let h=top+(top?'<h3>Články z knihovny / Articles from the library</h3>':'')+(d.notices||[]).map(n=>'<div class="notice">'+esc(n)+'</div>').join('');
  let a=esc(d.answer).replace(/\\[(\\d)\\]/g,(m,n)=>d.links[n-1]?'<a href="'+K+d.links[n-1]+'" target="_blank">['+n+']</a>':m);
  h+='<div class="ans">'+a+'</div><ol class="src">';
  (d.sections||[]).forEach((s,i)=>{h+='<li><a href="'+K+d.links[i]+'" target="_blank">'+esc(s.title)+(s.section?' — '+esc(s.section):'')+'</a></li>'});
  h+='</ol>';
  if(!d.found){h+='<p class="muted">Nejbližší články:</p><ul>'+(d.articles||[]).map(a=>'<li><a target="_blank" href="'+K+'/content/'+a.stem+'/'+encodeURI(a.path)+'">'+esc(a.title)+'</a></li>').join('')+'</ul>'}
  h+='<p class="muted">'+Object.entries(d.timing).map(([k,v])=>k+' '+v+' s').join(' · ')+'</p>';
  out.innerHTML=h}catch(err){out.innerHTML=top+'<p class="warn">Chyba: '+err+'</p>'}};
function esc(s){return (s||'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]))}
const K=KIWIX;
</script></body></html>"""


def esc(s):
    return html.escape(s or "", quote=True)


def render_html(d, K):
    """Answer as plain HTML (no JavaScript), mirrors the page script."""
    if d.get("error"):
        return f'<p class="warn">{esc(d["error"])}</p>'
    links = d.get("links") or []
    h = "".join(f'<div class="notice">{esc(n)}</div>' for n in d.get("notices") or [])
    a = re.sub(r"\[(\d+)\]", lambda m: (f'<a href="{esc(K + links[int(m[1]) - 1])}">[{m[1]}]</a>'
                                          if 0 < int(m[1]) <= len(links) else m[0]), esc(d.get("answer")))
    h += f'<div class="ans">{a}</div><ol class="src">'
    for i, sct in enumerate(d.get("sections") or []):
        t = esc(sct["title"]) + (" — " + esc(sct["section"]) if sct.get("section") else "")
        h += f'<li><a href="{esc(K + links[i])}">{t}</a></li>'
    h += "</ol>"
    if not d.get("found"):
        h += '<p class="muted">Nejbližší články / closest articles:</p><ul>' + "".join(
            f'<li><a href="{esc(K)}/content/{esc(x["stem"])}/{esc(urllib.parse.quote(x["path"]))}">{esc(x["title"])}</a></li>'
            for x in d.get("articles") or []) + "</ul>"
    h += '<p class="muted">' + " · ".join(f"{k} {v} s" for k, v in (d.get("timing") or {}).items()) + "</p>"
    return h


def render_text(d, K):
    """Answer for the terminal client: answer, then numbered sources with their URLs."""
    if d.get("error"):
        return "Chyba / error: " + d["error"] + "\n"
    links = d.get("links") or []
    out = [f"! {n}" for n in d.get("notices") or []] + [d.get("answer") or "", ""]
    for i, sct in enumerate(d.get("sections") or []):
        t = sct["title"] + (" — " + sct["section"] if sct.get("section") else "")
        out.append(f"[{i + 1}] {t}\n    {K}{links[i]}")
    if not d.get("found"):
        out.append("Nejbližší články / closest articles:")
        for j, x in enumerate(d.get("articles") or [], len(links) + 1):
            out.append(f"[{j}] {x['title']}\n    {K}/content/{x['stem']}/{urllib.parse.quote(x['path'])}")
    return "\n".join(out) + "\n"


def render_books(lib, K):
    h = ['<h2>Knihovna / Library</h2><form action="' + esc(K) + '/search" method="get">'
         '<select name="content">']
    items = sorted(lib.books.values(), key=lambda b: b["title"].lower())
    h += [f'<option value="{esc(b["stem"])}">{esc(b["title"])}</option>' for b in items]
    h.append('</select> <input name="pattern" placeholder="slovo / word"> <button>Hledat / Search</button></form><ul>')
    h += [f'<li><a href="{esc(K)}/content/{esc(b["stem"])}/">{esc(b["title"])}</a></li>' for b in items]
    return "".join(h) + "</ul>"


def make_handler(lib, kiwix_public):
    cards = Cards(lib.data)
    stems = lambda: [b["stem"] for b in lib.books.values()]

    def card_html(q):
        return "".join(cards.html(i, l, kiwix_public, stems()) for i, l in cards.match(q))

    def card_text(q):
        return "\n".join(cards.text(i, l) for i, l in cards.match(q))

    lock = threading.Lock()     # one question at a time: the tier 0 model is single-slot

    class H(BaseHTTPRequestHandler):
        def send(self, code, body, ctype="application/json; charset=utf-8"):
            b = body.encode() if isinstance(body, str) else body
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers(); self.wfile.write(b)

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(u.query)
            page = lambda q="", out="": self.send(200, PAGE.replace("KIWIX", json.dumps(kiwix_public))
                                                  .replace("QVAL", esc(q)).replace("OUT", out), "text/html; charset=utf-8")
            if u.path == "/":
                return page()
            if u.path == "/books":
                return page("", render_books(lib, kiwix_public))
            if u.path == "/cards/":
                return page("", cards.page(kiwix_public, stems()))
            if u.path == "/api/card":
                q = (qs.get("q") or [""])[0].strip()[:500]
                if (qs.get("format") or [""])[0] == "text":
                    return self.send(200, card_text(q), "text/plain; charset=utf-8")
                return self.send(200, json.dumps({"cards": cards.match(q), "html": card_html(q)}, ensure_ascii=False))
            if u.path.startswith("/cards/"):
                return self.static(os.path.join(lib.data, "quickcards"), u.path[len("/cards/"):] or "index.html")
            if u.path == "/ask":
                q = (qs.get("q") or [""])[0].strip()[:500]
                return page(q, card_html(q) + render_html(self.answer(q, "C"), kiwix_public) if q else "")
            if u.path == "/api/status":
                return self.send(200, json.dumps({
                    "books": {k: {"title": v["title"], "index": sorted(v["index"]), "notice": v["notice"]}
                              for k, v in lib.books.items()}}))
            if u.path == "/api/ask":
                q = (qs.get("q") or [""])[0].strip()[:500]
                res = self.answer(q, (qs.get("setup") or ["C"])[0]) if q else {"error": "empty question"}
                if (qs.get("format") or [""])[0] == "text":
                    return self.send(200, card_text(q) + "\n" + render_text(res, kiwix_public), "text/plain; charset=utf-8")
                return self.send(400 if not q else 500 if "error" in res else 200, json.dumps(res, ensure_ascii=False))
            self.send(404, json.dumps({"error": "not found"}))

        def static(self, root, rel):
            root = os.path.realpath(root); f = os.path.realpath(os.path.join(root, urllib.parse.unquote(rel)))
            if os.path.isdir(f):
                f = os.path.join(f, "index.html")
            if not f.startswith(root + os.sep) or not os.path.isfile(f):
                return self.send(404, "<p>Karty nejsou na tomto disku / no quick cards on this drive</p>",
                                 "text/html; charset=utf-8")
            ct = {".html": "text/html; charset=utf-8", ".css": "text/css", ".png": "image/png", ".jpg": "image/jpeg",
                  ".svg": "image/svg+xml", ".pdf": "application/pdf"}.get(os.path.splitext(f)[1].lower(),
                                                                        "application/octet-stream")
            with open(f, "rb") as fh:
                return self.send(200, fh.read(), ct)

        def answer(self, q, setup):
            try:
                with lock:
                    return lib.ask(q, setup)
            except Exception as e:
                traceback.print_exc()
                return {"error": f"{type(e).__name__}: {e}"}

        def log_message(self, fmt, *a):
            sys.stderr.write("%s\n" % (fmt % a))
    return H


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True); ap.add_argument("--port", type=int, default=8080)
    ap.add_argument("--kiwix", default="http://127.0.0.1:8090")
    ap.add_argument("--llm", default="http://127.0.0.1:8082")
    ap.add_argument("--emb", default="http://127.0.0.1:8083")
    ap.add_argument("--topics")
    a = ap.parse_args()
    lib = Librarian(a.data, a.kiwix, a.llm, a.emb, a.topics)
    print(f"librarian on http://127.0.0.1:{a.port}  ({len(lib.books)} books)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(lib, a.kiwix)).serve_forever()


if __name__ == "__main__":
    main()
