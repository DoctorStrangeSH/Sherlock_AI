"""Sherlock for Windows. Local-only app window, private API and tray lifecycle."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import http.client
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
import tempfile
import threading
import webbrowser

from desktop_engine import Engine
from desktop_profile import Profile, profile_dir, erase_old, old_app_dir
from telegram_pilot import ApiError

ASSETS = Path(__file__).with_name("assets")
FILES = {"/": ("index.html", "text/html"), "/ui.css": ("ui.css", "text/css"),
         "/ui.js": ("ui.js", "text/javascript"), "/sky.svg": ("sky.svg", "image/svg+xml"),
         "/mark.png": ("mark.png", "image/png")}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def respond(self, code, body=b"", mime="application/json"):
        self.send_response(code)
        self.send_header("Content-Type", mime + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Content-Security-Policy", "default-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'; object-src 'none'")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.headers.get("Host") != self.server.host or self.path not in FILES:
            return self.respond(404)
        name, mime = FILES[self.path]
        self.respond(200, (ASSETS / name).read_bytes(), mime)

    def do_POST(self):
        if (self.path != "/api" or self.headers.get("Host") != self.server.host
                or self.headers.get("Origin") != "http://" + self.server.host
                or self.headers.get("X-Sherlock") != self.server.secret
                or self.headers.get_content_type() != "application/json"):
            return self.respond(403)
        try:
            n = int(self.headers["Content-Length"])
            if not 0 < n <= 20000:
                return self.respond(413)
            data = json.loads(self.rfile.read(n))
            op = data["op"]
            if op == "exit":
                self.respond(200, b'{}')
                self.server.quit_app()
                return
            result = self.server.engine.action(op, data)
        except ApiError as exc:
            result = {"error": str(exc)}
        except Exception:
            result = {"error": "Операция не удалась. Проверь подключение и доступ к профилю."}
        self.respond(200, json.dumps(result, ensure_ascii=False).encode())


def serve(engine):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.host = "127.0.0.1:" + str(srv.server_port)
    srv.secret = secrets.token_urlsafe(32)
    srv.engine = engine
    srv.quit_app = engine.stop.set
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def launch(srv):
    url = "http://" + srv.host + "/#" + srv.secret
    if os.name == "nt":
        for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA"):
            exe = Path(os.getenv(key, "C:/")) / "Microsoft/Edge/Application/msedge.exe"
            if exe.exists():
                subprocess.Popen([str(exe), "--app=" + url, "--no-first-run", "--disable-extensions",
                                  "--user-data-dir=" + str(profile_dir() / "Window"),
                                  "--window-size=1280,860", "--no-default-browser-check"])
                return
    webbrowser.open(url)


def self_test():
    from datetime import date
    from desktop_brain import fallback
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "profile.dat" if os.name == "nt" else None
        e = Engine(Profile(path))
        e.capture(fallback("Завтра нужно забрать заказ", date.today()))
        e.profile.save()
        if path:
            assert Profile(path).data["items"][0]["kind"] == "task"
            import pystray
            import pystray._win32
            from PIL import Image
            Image.open(ASSETS / "mark.png").verify()
        srv = serve(e)
        try:
            def check(method, route, body=None, headers=None):
                c = http.client.HTTPConnection(srv.host, timeout=5)
                c.request(method, route, body, headers or {})
                r = c.getresponse()
                val = r.status, r.read()
                c.close()
                return val
            for route in FILES:
                code, data = check("GET", route)
                assert code == 200 and data
            assert check("POST", "/api", "{}")[0] == 403
            headers = {"Content-Type": "application/json", "X-Sherlock": srv.secret, "Origin": "http://" + srv.host}
            code, data = check("POST", "/api", '{"op":"state"}', headers)
            assert code == 200 and json.loads(data)["items"][0]["due"]
        finally:
            srv.shutdown()
            srv.server_close()


def message(text):
    if os.name == "nt":
        import ctypes
        ctypes.windll.user32.MessageBoxW(None, text, "Sherlock", 0x40)
    else:
        print(text)


def run():
    if "--self-test" in sys.argv or "--gui-self-test" in sys.argv:
        self_test()
        return
    if os.name == "nt":
        import ctypes
        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel.CreateMutexW.restype = ctypes.c_void_p
        mutex = kernel.CreateMutexW(None, False, "Local\\SherlockAI_Companion_v2")
        if not mutex or ctypes.get_last_error() == 183:
            message("Sherlock уже работает. Открой его через значок в трее.")
            return
    if "--clean-start" in sys.argv:
        try:
            count = erase_old(profile_dir(), old_app_dir())
        except Exception:
            message("Очистка не завершена. Закрой старый Sherlock и проверь доступ к его базе.")
            return
        message(f"Старая база Sherlock очищена. Удалено записей · {count}.")
    e = Engine(Profile(profile_dir() / "companion.dat" if os.name == "nt" else None))
    srv = serve(e)
    try:
        if os.name == "nt":
            import pystray
            import pystray._win32
            from PIL import Image
            def quit_app():
                e.stop.set()
                tray.stop()
            tray = pystray.Icon("Sherlock", Image.open(ASSETS / "mark.png"), "Sherlock",
                menu=pystray.Menu(pystray.MenuItem("Открыть Sherlock", lambda: launch(srv), default=True),
                                  pystray.MenuItem("Остановить автоответы", lambda: e.action(
                                      "config", {"key": "auto", "value": False})),
                                  pystray.MenuItem("Выйти", quit_app)))
            srv.quit_app = quit_app
            def setup(icon):
                icon.visible = True
                e.notify = lambda text: icon.notify(text, "Sherlock")
                e.start()
                launch(srv)
            tray.run(setup)
        else:
            e.start()
            launch(srv)
            e.stop.wait()
    finally:
        e.stop.set()
        srv.shutdown()
        srv.server_close()


if __name__ == "__main__":
    try:
        run()
    except Exception:
        if "--self-test" in sys.argv or "--gui-self-test" in sys.argv:
            raise
        message("Не удалось открыть приложение. Проверь доступ к профилю Windows и папке SherlockAI.")
        sys.exit(1)
