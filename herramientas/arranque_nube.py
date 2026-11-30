"""Arranque del Evaluador en el contenedor (Cloudflare Containers).

Corre servidor.py igual que el CMD de antes; si se cae al arrancar, en lugar de salir (y dejar solo «the
container just exited» en Cloudflare) atiende el puerto con una página 503 que lleva el error, para que se vea
en el registro del Worker evaluador-gd y en el navegador.
"""
import os
import runpy
import sys
import traceback
from http.server import BaseHTTPRequestHandler, HTTPServer

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PUERTO = 8765


def servir_error(texto):
    cuerpo = ("El Evaluador GD no pudo arrancar en el contenedor.\n\n" + texto).encode("utf-8")

    class Error(BaseHTTPRequestHandler):
        def _responder(self):
            self.send_response(503)
            self.send_header("Content-Type", "text/plain; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.send_header("X-Evaluador-Arranque", "fallido")
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(cuerpo)

        do_GET = do_POST = do_HEAD = do_PUT = do_DELETE = _responder

        def log_message(self, *a):
            pass

    HTTPServer(("0.0.0.0", PUERTO), Error).serve_forever()


if __name__ == "__main__":
    os.chdir(RAIZ)
    sys.path.insert(0, RAIZ)
    sys.argv = [os.path.join(RAIZ, "servidor.py"), "--red", "--puerto", str(PUERTO), "--sin-navegador"]
    try:
        runpy.run_path(sys.argv[0], run_name="__main__")
        motivo = "servidor.py terminó sin error, pero dejó de atender."
    except SystemExit as e:
        motivo = f"servidor.py salió con código {e.code!r}.\n\n{traceback.format_exc()}"
    except BaseException:
        motivo = traceback.format_exc()
    print(motivo, file=sys.stderr, flush=True)
    servir_error(motivo)
