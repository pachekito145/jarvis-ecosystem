"""Panel del propietario: dar ordenes, aprobar, parar. La clave no se guarda en disco."""
import time

from comun import llamar

AYUDA = """
  abrir <app>     abre una app de apps.json
  info            datos del PC
  cmd <comando>   comando de PowerShell (pide aprobacion)
  tareas          ultimas tareas
  parar / reanudar
  salir
"""


def esperar(clave, numero):
    for _ in range(45):
        time.sleep(2)
        tarea = next((t for t in llamar("GET", "/tasks", clave) if t["id"] == numero), None)
        if tarea and tarea["status"] in ("done", "failed", "cancelled"):
            print(f"[{tarea['status']}] {tarea['result'] or ''}")
            return
    print("Sin respuesta todavia. Esta abierto agente.py?")


def crear(clave, tipo, datos):
    r = llamar("POST", "/tasks", clave, {"type": tipo, "payload": datos})
    if r["status"] == "awaiting_approval":
        print(f"Tarea #{r['id']}: {datos.get('cmd')}")
        if input("Aprobar? (s/n): ").strip().lower() != "s":
            llamar("POST", f"/tasks/{r['id']}/cancel", clave)
            print("Cancelada.")
            return
        llamar("POST", f"/tasks/{r['id']}/approve", clave)
    esperar(clave, r["id"])


def atender(clave, linea):
    orden, _, resto = linea.strip().partition(" ")
    orden = orden.lower()
    if orden == "abrir" and resto:
        crear(clave, "pc.open_app", {"app": resto.strip()})
    elif orden == "info":
        crear(clave, "pc.system_info", {})
    elif orden == "cmd" and resto:
        crear(clave, "pc.run_command", {"cmd": resto})
    elif orden == "tareas":
        for t in llamar("GET", "/tasks", clave)[:10]:
            print(f"#{t['id']} {t['type']} {t['status']}")
    elif orden in ("parar", "reanudar"):
        llamar("POST", "/stop" if orden == "parar" else "/resume", clave)
        print("Hecho.")
    else:
        print(AYUDA)


def main():
    clave = input("Pega el OWNER_TOKEN (clic derecho) y pulsa Enter: ").strip()
    llamar("GET", "/status", clave)
    print("\n" * 50 + "Clave correcta." + AYUDA)
    while True:
        linea = input("jarvis> ")
        if linea.strip().lower() == "salir":
            break
        try:
            atender(clave, linea)
        except RuntimeError as error:
            print(error)


if __name__ == "__main__":
    try:
        main()
    except (KeyboardInterrupt, EOFError):
        pass
    except Exception as error:
        print("No se pudo conectar:", error)
