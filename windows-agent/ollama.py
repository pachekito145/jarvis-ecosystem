"""IA local opcional. Si Ollama no esta abierto o no tiene modelos, Jarvis usa solo las reglas."""
import json
import urllib.request

BASE = "http://127.0.0.1:11434"
SIN_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))
SISTEMA = """Eres JARVIS, asistente de escritorio. Respondes en espanol, breve y con cortesia.
Contesta SOLO un JSON: {"decir": "texto", "accion": null, "dato": null}
accion puede ser "abrir" (dato: nombre de app entre %s), "buscar" (dato: texto a buscar)
o "cmd" (dato: un comando de PowerShell). El usuario confirma los comandos antes de ejecutarlos."""


def modelo():
    try:
        with SIN_PROXY.open(BASE + "/api/tags", timeout=3) as r:
            modelos = json.load(r).get("models", [])
        nombres = [m["name"] for m in modelos if "embed" not in m["name"] and "cloud" not in m["name"]]
        return nombres[0] if nombres else None
    except (OSError, ValueError):
        return None


def preguntar(nombre, historial, apps):
    cuerpo = {"model": nombre, "stream": False, "format": "json",
              "messages": [{"role": "system", "content": SISTEMA % ", ".join(apps)}] + historial[-8:]}
    peticion = urllib.request.Request(BASE + "/api/chat", json.dumps(cuerpo).encode(),
                                      {"Content-Type": "application/json"})
    with SIN_PROXY.open(peticion, timeout=180) as r:
        texto = json.load(r)["message"]["content"]
    datos = json.loads(texto)
    return str(datos.get("decir") or ""), datos.get("accion"), datos.get("dato")
