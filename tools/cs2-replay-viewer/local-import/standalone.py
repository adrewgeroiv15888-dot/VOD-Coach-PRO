"""Pack the static app into one offline file. No match is a build input."""
import base64
import gzip
import hashlib
import html
import json
from pathlib import Path

dist = Path(__file__).parent / "dist"


def text(name):
    return (dist / name).read_text(encoding="utf-8")


def b64(data):
    return base64.b64encode(data).decode()


def digest(data):
    return "'sha256-" + b64(hashlib.sha256(data.encode()).digest()) + "'"


wasm = b64(gzip.compress((dist / "parser.wasm").read_bytes(), compresslevel=5, mtime=0))
worker = text("worker.js").replace("importScripts('./wasm_exec.js');", text("wasm_exec.js"))
start = worker.index("const response=await fetch(")
end = worker.index("const {instance}", start)
worker = worker[:start] + """
    const packed=Uint8Array.from(atob('""" + wasm + """'),x=>x.charCodeAt(0));
    const response=new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip')));
    """ + worker[end:]
assert "fetch(" not in worker and "importScripts(" not in worker
app = text("app.js")
assert app.count('new Worker("./worker.js")') == 1
script = ("const localWorker=URL.createObjectURL(new Blob([" + json.dumps(worker) +
          "],{type:'text/javascript'}));\n" + app.replace('new Worker("./worker.js")', 'new Worker(localWorker)'))
style = text("review.css") + "\n" + text("local.css")
assert "</script" not in script.lower() and "</style" not in style.lower()
doc = text("index.html")
doc = doc.replace("script-src 'self'","script-src "+digest(script)).replace(
    "style-src 'self'", "style-src "+digest(style))
doc = doc.replace("worker-src 'self'", "worker-src blob:").replace("connect-src 'self' blob:", "connect-src blob:")
doc = doc[:doc.index('<link')] + '<style>' + style + '</style>\n' + doc[doc.index('<header>'):]
notices = html.escape(text('Go-LICENSE.txt') + '\n' + text('licenses.txt'))
doc = doc[:doc.index('<script')] + '<template><pre>'+ notices +'</pre></template><script type="module">' + script + '</script></html>'
(dist / 'Replay-Local.html').write_bytes(doc.encode())
