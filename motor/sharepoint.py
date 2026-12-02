"""
Carpeta «Desarrollo GD» de SharePoint a través de la Ruta de desarrollo GD, para el Evaluador en la nube.

El contenedor no tiene la carpeta sincronizada con OneDrive: para crear la carpeta de un proyecto en E1 y guardar sus
entregables le pide a la Ruta (que tiene las credenciales de Microsoft Graph) que lo haga en SharePoint:

    POST <origen de la Ruta>/api/interno/sharepoint   {op, ruta, datos?}
    X-GD-Fecha: segundos Unix · X-GD-Firma: HMAC-SHA256 hex de «sp1⏎fecha⏎cuerpo» con GD_PORTAL_SECRETO

La Ruta solo acepta rutas dentro de «Desarrollo GD» y nunca borra ni sobrescribe (un nombre repetido se renombra).
La dirección se toma de EVALUADOR_SP_PUENTE o, si no está, del origen de EVALUADOR_URL_PUBLICA.
"""
import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

RAIZ = "Desarrollo GD"


class ErrorSharePoint(Exception):
    pass


def _secreto():
    return os.environ.get("GD_PORTAL_SECRETO", "").strip().strip("﻿")


def _url():
    u = os.environ.get("EVALUADOR_SP_PUENTE", "").strip()
    if u:
        return u
    pub = os.environ.get("EVALUADOR_URL_PUBLICA", "").strip()
    if pub.startswith(("http://", "https://")):
        s = urlsplit(pub)
        return f"{s.scheme}://{s.netloc}/api/interno/sharepoint"
    return ""


def disponible():
    return bool(_url() and _secreto())


def _pedir(op, ruta, datos=None):
    d = dict(op=op, ruta=ruta.replace("\\", "/"))
    if datos is not None:
        d["datos"] = base64.b64encode(datos).decode("ascii")
    cuerpo = json.dumps(d).encode("utf-8")  # solo ASCII: la Ruta firma el mismo texto que recibe
    for intento in range(3):
        fecha = str(int(time.time()))
        firma = hmac.new(_secreto().encode("utf-8"), b"sp1\n" + fecha.encode() + b"\n" + cuerpo, hashlib.sha256).hexdigest()
        req = urllib.request.Request(_url(), data=cuerpo, method="POST", headers={
            "Content-Type": "application/json", "X-GD-Fecha": fecha, "X-GD-Firma": firma, "User-Agent": "EvaluadorGD/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                msg = json.loads(e.read().decode("utf-8")).get("error") or ""
            except ValueError:
                msg = ""
            if e.code in (429, 502, 503, 504) and intento < 2:
                time.sleep(2 * (intento + 1))
                continue
            raise ErrorSharePoint(f"SharePoint (por la Ruta) respondió {e.code}: {msg or e.reason}") from None
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            if intento < 2:
                time.sleep(2 * (intento + 1))
                continue
            raise ErrorSharePoint(f"No se pudo llegar a SharePoint por la Ruta ({e})") from None


def listar(ruta):
    """Hijos de una carpeta: [{nombre, ruta, carpeta, url}] (vacío si no existe)."""
    return _pedir("listar", ruta)["elementos"]


def info(ruta):
    """{nombre, ruta, carpeta, url} o None si no existe."""
    return _pedir("info", ruta)["elemento"]


def crear_carpeta(ruta):
    return _pedir("crear_carpeta", ruta)["elemento"]


def escribir(ruta, datos):
    """Sube un archivo; si el nombre ya existe, SharePoint lo renombra. Devuelve {nombre, ruta, …} del archivo guardado."""
    return _pedir("escribir", ruta, datos)["elemento"]
