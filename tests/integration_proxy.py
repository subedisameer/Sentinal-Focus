"""End-to-end test: real mitmproxy engine + a local HTTPS origin standing in for the real sites.
Edition-aware (see SENTINEL_EDITION). Needs root on Linux (binds :443, edits /etc/hosts).
Run:  python tests/integration_proxy.py"""
import atexit, http.server, json, os, re, socket, ssl, subprocess, sys, tempfile, threading, time
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from sentinel.edition import EDITION
from sentinel.engine import Engine
from sentinel.runtime import Runtime

HOSTS = ["www.youtube.com", "www.google.com", "accounts.google.com", "example-plain.test",
         "www.instagram.com", "www.facebook.com", "www.tiktok.com", "www.bing.com"]
tmp = tempfile.mkdtemp()
subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-keyout", f"{tmp}/k.pem", "-out", f"{tmp}/c.pem",
                "-days", "2", "-subj", "/CN=origin", "-addext", "subjectAltName=" + ",".join(f"DNS:{h}" for h in HOSTS)],
               check=True, capture_output=True)
orig_hosts = open("/etc/hosts").read()
atexit.register(lambda: open("/etc/hosts", "w").write(orig_hosts))
open("/etc/hosts", "a").write("\n" + "\n".join(f"127.0.0.1 {h}" for h in HOSTS) + "\n")

class H(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        body = f"<!doctype html><html><head><title>origin</title></head><body>ECHO {json.dumps({'path': self.path, 'host': self.headers.get('Host')})}</body></html>".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self' 'nonce-orig'; style-src 'self'")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def log_message(self, *a): pass

ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER); ctx.load_cert_chain(f"{tmp}/c.pem", f"{tmp}/k.pem")
srv = http.server.ThreadingHTTPServer(("127.0.0.1", 443), H); srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()

rt = Runtime(os.path.join(tmp, "home"))
cfg = rt.config()
cfg["social"]["instagram"]["features"].update(reels=True, feed=True)
cfg["social"]["instagram"]["blur"] = True
cfg["social"]["facebook"]["gray"] = "off"
cfg["social"]["facebook"]["features"]["marketplace"] = True
cfg["social"]["tiktok"]["features"]["foryou"] = True
cfg["social"]["tiktok"]["gray"] = "on"
cfg["custom_pages"] = [{"host": "www.bing.com", "path": "/images", "effect": "blur", "blur_px": 14}]
cfg["youtube"]["page_effect"] = "both"
rt.update_config(cfg)
PORT = 18877
eng = Engine(rt, port=PORT, ssl_insecure=True); eng.start()
fails = []

def curl(url, *extra, method="GET", data=None, ca=True):
    cmd = ["curl", "-sS", "-m", "15", "-x", f"http://127.0.0.1:{PORT}", "-i"]
    if ca: cmd += ["--cacert", eng.ca_pem_path]
    cmd += list(extra) + ["-X", method]
    if data is not None: cmd += ["--data", data]
    cmd.append(url)
    r = subprocess.run(cmd, capture_output=True, text=True)
    return r.stdout, r.stderr, r.returncode

def status(out):
    return re.findall(r"^HTTP/\S+ (\d+)", out, re.M)[-1] if re.search(r"^HTTP/", out, re.M) else ""

def check(name, cond, detail=""):
    print(("PASS " if cond else "FAIL ") + name + ("" if cond else f"  -> {detail[:300]}"))
    if not cond: fails.append(name)

def abort_handshake(host):
    sk = socket.create_connection(("127.0.0.1", PORT), timeout=5)
    sk.sendall(f"CONNECT {host}:443 HTTP/1.1\r\nHost: {host}:443\r\n\r\n".encode()); sk.recv(4096)
    inb, outb = ssl.MemoryBIO(), ssl.MemoryBIO()
    c = ssl.create_default_context(); c.check_hostname = False; c.verify_mode = ssl.CERT_NONE
    obj = c.wrap_bio(inb, outb, server_hostname=host)
    try: obj.do_handshake()
    except ssl.SSLWantReadError: pass
    sk.sendall(outb.read()); time.sleep(0.3); sk.close(); time.sleep(0.5)

HTML = ("-H", "Accept: text/html")
EDGE = ("-A", "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36 Edg/126.0")
print(f"== edition: {EDITION}")
try:
    # ---------------- both editions
    out, err, rc = curl("https://check.sentinel.test/", *HTML, *EDGE)
    check("browser check page loads (cert trusted) and names Edge", "This browser is protected" in out and "Microsoft Edge" in out, out + err)
    out, err, rc = curl("https://www.youtube.com/results?search_query=cats", *HTML)
    check("youtube page decrypted + injected", "data-sentinel" in out and "ECHO" in out, out + err)
    m = re.search(r"content-security-policy: (.*)", out, re.I)
    check("CSP gained a nonce for our inline code", m and "'nonce-orig'" in m.group(1) and m.group(1).count("nonce-") >= 3, out)
    check("hide-shorts CSS injected", "ytd-reel-shelf-renderer" in out)
    check("original page intact", "<title>origin</title>" in out)
    check("YouTube whole-page effect reaches the page", '"e":"both"' in out, out)
    out, err, rc = curl("https://www.google.com/search?q=weather", *HTML)
    check("Google is NOT greyed or changed by default", "data-sentinel" not in out and "grayscale" not in out, out)
    out, err, rc = curl("https://www.bing.com/images/search?q=cats", *HTML)
    check("a page the user picked gets its blur rule", '"p":"/images","e":"blur"' in out and '"b":14' in out, out + err)

    out, err, rc = curl("https://www.instagram.com/reels/abc123/", *HTML)
    check("instagram reels path -> hidden page, origin not contacted", "Hidden by your settings" in out and "ECHO" not in out, out + err)
    out, err, rc = curl("https://www.instagram.com/reels/abc123/", "-H", "Accept: image/*", "-H", "Sec-Fetch-Dest: image")
    check("same path as a sub-request is left alone", "ECHO" in out, out + err)
    out, err, rc = curl("https://www.instagram.com/", *HTML)
    check("instagram home gets feed CSS + home marker rule", "html[data-sentinel-home] article" in out and "ECHO" in out, out)
    check("instagram blur CSS present", "data-sentinel-blur" in out)
    check("instagram is NOT grey by default (only the sites in the grey list are)", '"gray":{"on":false' in out, out)
    out, err, rc = curl("https://www.instagram.com/accounts/login/", *HTML)
    check("sign-in page passes through with NO injected code", "ECHO" in out and "data-sentinel" not in out, out)
    out, err, rc = curl("https://www.facebook.com/marketplace/item/1", *HTML)
    check("facebook marketplace -> hidden page", "Hidden by your settings" in out, out)
    out, err, rc = curl("https://www.facebook.com/", *HTML)
    check("facebook per-site grey override 'off' respected", '"gray":{"on":false' in out and "data-sentinel" in out, out)
    out, err, rc = curl("https://www.tiktok.com/", *HTML)
    check("tiktok For You (path /) -> hidden page", "Hidden by your settings" in out, out)
    out, err, rc = curl("https://www.tiktok.com/@someone", *HTML)
    check("tiktok profile still opens", "ECHO" in out, out)
    check("tiktok per-site 'always grey' override turns the veil on", '"gray":{"on":true' in out, out)

    out, err, rc = curl("https://accounts.google.com/signin", *HTML)
    check("sign-in host is NOT decrypted", rc != 0 and "ECHO" not in out, f"rc={rc} {out} {err}")
    out, err, rc = curl("https://example-plain.test/", *HTML)
    check("unlisted host is a blind tunnel", rc != 0 and "ECHO" not in out, f"rc={rc} {out}")
    for _ in range(3):
        abort_handshake("www.instagram.com"); abort_handshake("www.youtube.com")
    out, err, rc = curl("https://www.instagram.com/reels/zzz/", *HTML)
    check("aborted speculative connections do not disable filtering", "Hidden by your settings" in out, out + err)
    seen = [b["name"] for b in rt.browsers_seen()]
    check("browsers-seen indicator recorded Edge", "Microsoft Edge" in seen, str(seen))

    rt.pause_for(5)
    out, err, rc = curl("https://www.instagram.com/reels/abc123/", *HTML)
    check("paused -> everything tunnels", rc != 0 and "Hidden by your settings" not in out, out)
    out, err, rc = curl("https://check.sentinel.test/", *HTML, *EDGE)
    check("check page still works while paused and says Paused", "Paused" in out, out + err)
    rt.resume()

finally:
    eng.stop(); srv.shutdown()
print("\nFAILED:" if fails else "\nALL PASSED", fails or "")
sys.exit(1 if fails else 0)
