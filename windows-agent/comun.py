"""Conexion con el cerebro. Solo usa la libreria estandar de Python."""
import json
import os
import urllib.error
import urllib.request

URL = os.environ.get("JARVIS_URL", "https://jarvis-brain.pachekito145.workers.dev")


def llamar(metodo, ruta, clave, datos=None):
    cuerpo = json.dumps(datos or {}).encode() if metodo == "POST" else None
    peticion = urllib.request.Request(URL + ruta, data=cuerpo, method=metodo, headers={
        "Authorization": "Bearer " + clave,
        "Content-Type": "application/json",
        "User-Agent": "jarvis-agente/0.1",
    })
    try:
        with urllib.request.urlopen(peticion, timeout=20) as respuesta:
            return json.load(respuesta)
    except urllib.error.HTTPError as error:
        texto = error.read().decode(errors="replace")[:200]
        raise RuntimeError(f"HTTP {error.code}: {texto}") from None
