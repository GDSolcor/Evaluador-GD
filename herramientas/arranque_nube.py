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


def diagnostico_red():
    """Qué tanto llega el contenedor a Supabase: nombre, puerto, salida a internet y el error real de Postgres."""
    import socket
    import time
    import urllib.parse
    import urllib.request

    import re

    def sin_clave(texto):
        # Nunca deja ver la contraseña, aunque la cadena venga mal formada
        return re.sub(r"(://[^:/@\s]*:)[^@\s]*@", r"\1***@", str(texto))

    url = os.environ.get("EVALUADOR_DB_URL", "").strip().lstrip("﻿")
    lineas = [f"EVALUADOR_DB_URL: {'definida' if url else 'VACÍA'} ({len(url)} caracteres, "
              f"empieza con {'postgresql://' if url.startswith(('postgresql://', 'postgres://')) else 'algo distinto de postgresql://'})"]
    if not url:
        return "\n".join(lineas)
    u = urllib.parse.urlsplit(url)
    host, puerto = u.hostname or "", u.port or 5432
    lineas.append(f"servidor: {host}:{puerto}  usuario: {u.username}")
    try:
        ips = sorted({a[4][0] for a in socket.getaddrinfo(host, puerto, proto=socket.IPPROTO_TCP)})
        lineas.append(f"DNS: {', '.join(ips)}")
    except Exception as e:
        lineas.append(f"DNS: FALLA {e!r}")
        ips = []
    for ip in ips[:3]:
        t = time.time()
        try:
            socket.create_connection((ip, puerto), timeout=8).close()
            lineas.append(f"TCP {ip}:{puerto}: abre ({(time.time() - t) * 1000:.0f} ms)")
        except Exception as e:
            lineas.append(f"TCP {ip}:{puerto}: FALLA {e!r}")
    try:
        r = urllib.request.urlopen("https://supabase.com", timeout=8)
        lineas.append(f"HTTPS a internet: {r.status}")
    except Exception as e:
        lineas.append(f"HTTPS a internet: FALLA {e!r}")
    try:
        import psycopg

        with psycopg.connect(url, connect_timeout=10) as c:
            lineas.append("Postgres: conecta (" + c.execute("select version()").fetchone()[0][:40] + ")")
    except Exception as e:
        lineas.append("Postgres: FALLA " + str(e).replace(u.password or "\0", "***"))
    return sin_clave("\n".join(lineas))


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
    try:
        motivo = "Diagnóstico de red:\n" + diagnostico_red() + "\n\n" + motivo
        # el traceback de Postgres también podría citar la cadena de conexión
        clave = __import__("urllib.parse").parse.urlsplit(os.environ.get("EVALUADOR_DB_URL", "").strip().lstrip("﻿")).password
        if clave:
            motivo = motivo.replace(clave, "***")
    except Exception:
        motivo += "\n\n(el diagnóstico de red también falló)\n" + traceback.format_exc()
    print(motivo, file=sys.stderr, flush=True)
    servir_error(motivo)
