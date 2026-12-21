"""Agente de Windows: recoge tareas del cerebro, las ejecuta y devuelve el resultado.
Parar: Ctrl+C, o 'parar' desde ordenar.py."""
import json
import os
import platform
import shutil
import subprocess
import time
from pathlib import Path

from comun import llamar

CARPETA = Path(__file__).resolve().parent
FICHERO_CLAVE = CARPETA / "agente.clave"
REGISTRO = CARPETA / "agente.log"
SEGUNDOS = 10


def anotar(texto):
    linea = time.strftime("%Y-%m-%d %H:%M:%S ") + texto
    print(linea, flush=True)
    with open(REGISTRO, "a", encoding="utf-8") as f:
        f.write(linea + "\n")


def abrir_app(datos):
    # 'abrir' no pide aprobacion, por eso solo abre lo que este en apps.json
    apps = json.loads((CARPETA / "apps.json").read_text(encoding="utf-8-sig"))
    nombre = str(datos.get("app", "")).lower()
    if nombre not in apps:
        return False, "App no permitida. Disponibles: " + ", ".join(sorted(apps))
    os.startfile(apps[nombre])
    return True, "Abierto: " + nombre


def info_sistema(_datos):
    disco = shutil.disk_usage(Path.home().anchor)
    return True, (f"{platform.node()} | {platform.system()} {platform.release()} | "
                  f"disco libre {disco.free // 2**30} GB de {disco.total // 2**30} GB")


def ejecutar_comando(datos):
    # El cerebro solo entrega esto despues de que el propietario lo apruebe
    orden = str(datos.get("cmd", "")).strip()
    if not orden:
        return False, "Comando vacio"
    anotar("Ejecutando: " + orden)
    try:
        r = subprocess.run(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command",
             "[Console]::OutputEncoding=[Text.Encoding]::UTF8; " + orden],
            capture_output=True, encoding="utf-8", errors="replace", timeout=120,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except subprocess.TimeoutExpired:
        return False, "El comando tardo mas de 120 segundos"
    return r.returncode == 0, (r.stdout + r.stderr).strip()[:4000]


ACCIONES = {"pc.open_app": abrir_app, "pc.system_info": info_sistema, "pc.run_command": ejecutar_comando}


def una_vuelta(clave):
    tarea = llamar("POST", "/agent/claim", clave).get("task")
    if not tarea:
        return False
    anotar(f"Tarea #{tarea['id']} {tarea['type']}")
    accion = ACCIONES.get(tarea["type"])
    try:
        ok, resultado = accion(tarea["payload"]) if accion else (False, "Tipo de tarea desconocido")
    except Exception as error:  # el fallo se devuelve al cerebro, el agente sigue vivo
        ok, resultado = False, f"Error: {error}"
    llamar("POST", f"/agent/tasks/{tarea['id']}/result", clave, {"ok": ok, "result": resultado})
    anotar(f"Tarea #{tarea['id']} " + ("hecha" if ok else "fallida"))
    return True


def leer_clave():
    if FICHERO_CLAVE.exists():
        return FICHERO_CLAVE.read_text(encoding="utf-8").strip()
    clave = input("Pega el AGENT_TOKEN (clic derecho) y pulsa Enter: ").strip()
    FICHERO_CLAVE.write_text(clave, encoding="utf-8")
    return clave


def main():
    clave = leer_clave()
    anotar("Agente en marcha. Ctrl+C para salir.")
    while True:
        try:
            if not una_vuelta(clave):
                time.sleep(SEGUNDOS)
        except KeyboardInterrupt:
            break
        except Exception as error:
            if "HTTP 401" in str(error):
                FICHERO_CLAVE.unlink(missing_ok=True)
                anotar("Clave rechazada. Vuelve a ejecutar y pega el AGENT_TOKEN correcto.")
                break
            anotar(f"Sin conexion o error: {error}")
            time.sleep(30)
    anotar("Agente detenido.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
