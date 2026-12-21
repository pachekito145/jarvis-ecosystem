"""JARVIS: interfaz de escritorio con voz."""
import json
import math
import sys
import threading
import time
import urllib.parse
import webbrowser

from PySide6.QtCore import QLocale, QObject, QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import (QApplication, QHBoxLayout, QInputDialog, QLineEdit, QMessageBox,
                               QPushButton, QTextEdit, QVBoxLayout, QWidget)

import agente
import ollama
from entender import entender

try:
    from PySide6.QtTextToSpeech import QTextToSpeech, QVoice
except ImportError:
    QTextToSpeech = None

RECORDATORIOS = agente.CARPETA / "recordatorios.json"
AYUDA = ("Puedo abrir aplicaciones, buscar en internet, decirte la hora, darte el estado del equipo, "
         "recordarte algo en unos minutos y ejecutar comandos con tu permiso.")
COLORES = {"reposo": "#35d6ff", "pensando": "#ffb84d", "hablando": "#7df3ff", "parado": "#ff4d5e"}


class Puente(QObject):
    """Lleva resultados de los hilos secundarios a la ventana."""
    decir = Signal(str)
    respuesta = Signal(str, object, object)
    anotar = Signal(str)


class Reactor(QWidget):
    def __init__(self):
        super().__init__()
        self.estado, self.fase = "reposo", 0.0
        self.setMinimumSize(360, 320)
        reloj = QTimer(self)
        reloj.timeout.connect(self.avanzar)
        reloj.start(30)

    def avanzar(self):
        self.fase += {"reposo": 0.6, "pensando": 4.0, "hablando": 2.0, "parado": 0.0}[self.estado]
        self.update()

    def paintEvent(self, _evento):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.translate(self.width() / 2, self.height() / 2)
        r = min(self.width(), self.height()) / 2 - 12
        color = QColor(COLORES[self.estado])
        latido = math.sin(self.fase / (4 if self.estado == "hablando" else 18))
        brillo = QRadialGradient(QPointF(0, 0), r * (0.62 + 0.06 * latido))
        centro = QColor(color)
        centro.setAlpha(230)
        medio = QColor(color)
        medio.setAlpha(60)
        fuera = QColor(color)
        fuera.setAlpha(0)
        brillo.setColorAt(0, centro)
        brillo.setColorAt(0.35, medio)
        brillo.setColorAt(1, fuera)
        p.setPen(Qt.NoPen)
        p.setBrush(brillo)
        p.drawEllipse(QPointF(0, 0), r * 0.7, r * 0.7)
        p.setBrush(Qt.NoBrush)
        for radio, grosor, trozos, arco, giro in ((1.0, 2, 3, 80, 1), (0.86, 7, 10, 24, -0.6),
                                                  (0.70, 2, 4, 60, 1.6), (0.40, 4, 6, 40, -2)):
            p.setPen(QPen(color, grosor, Qt.SolidLine, Qt.FlatCap))
            caja = QRectF(-r * radio, -r * radio, 2 * r * radio, 2 * r * radio)
            for i in range(trozos):
                inicio = i * 360 / trozos + self.fase * giro
                p.drawArc(caja, int(inicio * 16), arco * 16)
        p.setPen(QColor("white"))
        p.setFont(QFont("Segoe UI", 13, QFont.Bold))
        p.drawText(QRectF(-r, -15, 2 * r, 30), Qt.AlignCenter, "J A R V I S")


class Jarvis(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("JARVIS")
        self.resize(560, 720)
        self.setStyleSheet("QWidget{background:#050b14;color:#cfefff;font:11pt 'Segoe UI';}"
                           "QTextEdit,QLineEdit{border:1px solid #16445e;border-radius:8px;padding:8px;}"
                           "QPushButton{border:1px solid #35d6ff;border-radius:8px;padding:8px 14px;}"
                           "QPushButton:checked{border-color:#ff4d5e;color:#ff4d5e;}")
        self.parado = threading.Event()
        self.modelo, self.historial = None, []
        self.puente = Puente()
        self.puente.decir.connect(self.decir)
        self.puente.respuesta.connect(self.respuesta_ia)
        self.puente.anotar.connect(self.escribir)

        self.reactor = Reactor()
        self.chat = QTextEdit(readOnly=True)
        self.entrada = QLineEdit(placeholderText="Dime algo...  (Windows + H para dictar)")
        self.entrada.returnPressed.connect(self.enviar)
        self.boton = QPushButton("PARAR", checkable=True)
        self.boton.toggled.connect(self.alternar_parada)
        fila = QHBoxLayout()
        fila.addWidget(self.entrada)
        fila.addWidget(self.boton)
        caja = QVBoxLayout(self)
        caja.addWidget(self.reactor, 3)
        caja.addWidget(self.chat, 2)
        caja.addLayout(fila)

        self.voz = None
        if QTextToSpeech:
            self.voz = QTextToSpeech(self)
            self.voz.setLocale(QLocale(QLocale.Spanish, QLocale.Spain))
            hombres = [v for v in self.voz.availableVoices() if v.gender() == QVoice.Male]
            if hombres:
                self.voz.setVoice(hombres[0])
            self.voz.stateChanged.connect(self.cambio_voz)

        self.recordatorios = self.cargar_recordatorios()
        reloj = QTimer(self)
        reloj.timeout.connect(self.revisar_recordatorios)
        reloj.start(1000)
        threading.Thread(target=self.buscar_modelo, daemon=True).start()
        QTimer.singleShot(600, self.arrancar)

    # --- voz y texto
    def escribir(self, texto):
        self.chat.append(texto)

    def decir(self, texto):
        self.escribir("JARVIS: " + texto)
        if self.voz:
            self.voz.say(texto)

    def cambio_voz(self, estado):
        if not self.parado.is_set():
            self.reactor.estado = "hablando" if estado == QTextToSpeech.State.Speaking else "reposo"

    def arrancar(self):
        hora = time.localtime().tm_hour
        saludo = "Buenos dias" if 6 <= hora < 13 else "Buenas tardes" if 13 <= hora < 21 else "Buenas noches"
        self.decir(saludo + ", Francisco. Sistemas en linea.")
        self.conectar_cerebro()

    # --- ordenes remotas desde la nube
    def conectar_cerebro(self):
        if agente.FICHERO_CLAVE.exists():
            clave = agente.FICHERO_CLAVE.read_text(encoding="utf-8").strip()
        else:
            clave, ok = QInputDialog.getText(self, "JARVIS", "AGENT_TOKEN (opcional):", QLineEdit.Password)
            clave = clave.strip()
            if not ok or not clave:
                return
            agente.FICHERO_CLAVE.write_text(clave, encoding="utf-8")
        threading.Thread(target=self.escuchar_nube, args=(clave,), daemon=True).start()

    def escuchar_nube(self, clave):
        while True:
            try:
                if not self.parado.is_set() and agente.una_vuelta(clave):
                    self.puente.anotar.emit("· Orden remota atendida")
            except Exception as error:
                if "HTTP 401" in str(error):
                    agente.FICHERO_CLAVE.unlink(missing_ok=True)
                    self.puente.anotar.emit("· AGENT_TOKEN rechazado. Reinicia y pega el correcto.")
                    return
            time.sleep(10)

    # --- IA local
    def buscar_modelo(self):
        self.modelo = ollama.modelo()
        self.puente.anotar.emit("· IA local: " + (self.modelo or "no disponible, uso ordenes basicas"))

    def pensar(self):
        try:
            apps = json.loads((agente.CARPETA / "apps.json").read_text(encoding="utf-8-sig"))
            self.puente.respuesta.emit(*ollama.preguntar(self.modelo, self.historial, apps))
        except Exception as error:
            self.puente.respuesta.emit(f"La IA local ha fallado: {error}", None, None)

    def respuesta_ia(self, texto, accion, dato):
        self.reactor.estado = "parado" if self.parado.is_set() else "reposo"
        if self.parado.is_set():
            return
        self.historial.append({"role": "assistant", "content": texto})
        if texto:
            self.decir(texto)
        if accion in ("abrir", "buscar", "cmd") and dato:
            self.hacer(accion, str(dato), propuesto=True)

    # --- acciones
    def enviar(self):
        frase = self.entrada.text().strip()
        if not frase:
            return
        self.entrada.clear()
        self.escribir("TU: " + frase)
        if self.parado.is_set():
            self.decir("Estoy detenido. Pulsa reanudar.")
            return
        accion, dato = entender(frase)
        if accion:
            self.hacer(accion, dato)
        elif self.modelo:
            self.historial.append({"role": "user", "content": frase})
            self.reactor.estado = "pensando"
            threading.Thread(target=self.pensar, daemon=True).start()
        else:
            self.decir("Eso aun no lo entiendo. Escribe ayuda.")

    def hacer(self, accion, dato, propuesto=False):
        if accion == "abrir":
            try:
                self.decir(agente.abrir_app({"app": dato})[1])
            except Exception as error:
                self.decir(f"No he podido abrirlo: {error}")
        elif accion == "buscar":
            webbrowser.open("https://www.google.com/search?q=" + urllib.parse.quote(dato))
            self.decir("Buscando " + dato)
        elif accion == "cmd":
            self.comando(dato)
        elif accion == "hora":
            self.decir(time.strftime("Son las %H:%M."))
        elif accion == "fecha":
            self.decir(time.strftime("Hoy es %d/%m/%Y."))
        elif accion == "info":
            self.decir(agente.info_sistema({})[1].replace("|", ","))
        elif accion == "recordar":
            texto, segundos = dato
            self.recordatorios.append({"texto": texto, "cuando": time.time() + segundos})
            self.guardar_recordatorios()
            self.decir("Anotado. Te avisare.")
        elif accion == "callar":
            if self.voz:
                self.voz.stop()
        elif accion == "saludo":
            self.decir("A tu servicio.")
        elif accion == "ayuda":
            self.decir(AYUDA)

    def comando(self, orden):
        aviso = QMessageBox(QMessageBox.Warning, "Confirmar comando", "Ejecutar en tu PC:\n\n" + orden,
                            QMessageBox.Yes | QMessageBox.No, self)
        aviso.setTextFormat(Qt.PlainText)
        aviso.setDefaultButton(QMessageBox.No)
        if aviso.exec() != QMessageBox.Yes or self.parado.is_set():
            self.decir("Cancelado.")
            return

        def trabajo():
            try:
                ok, salida = agente.ejecutar_comando({"cmd": orden})
            except Exception as error:
                ok, salida = False, str(error)
            self.puente.anotar.emit(salida or "(sin salida)")
            self.puente.decir.emit("Hecho." if ok else "El comando ha fallado.")

        threading.Thread(target=trabajo, daemon=True).start()

    def alternar_parada(self, parar):
        (self.parado.set if parar else self.parado.clear)()
        self.boton.setText("REANUDAR" if parar else "PARAR")
        if parar and self.voz:
            self.voz.stop()
        self.reactor.estado = "parado" if parar else "reposo"

    # --- recordatorios
    def cargar_recordatorios(self):
        try:
            return json.loads(RECORDATORIOS.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def guardar_recordatorios(self):
        RECORDATORIOS.write_text(json.dumps(self.recordatorios), encoding="utf-8")

    def revisar_recordatorios(self):
        if self.parado.is_set():
            return
        vencidos = [r for r in self.recordatorios if r["cuando"] <= time.time()]
        if vencidos:
            self.recordatorios = [r for r in self.recordatorios if r not in vencidos]
            self.guardar_recordatorios()
            for r in vencidos:
                self.showNormal()
                self.activateWindow()
                self.decir("Recordatorio: " + r["texto"])


if __name__ == "__main__":
    app = QApplication(sys.argv)
    ventana = Jarvis()
    ventana.show()
    sys.exit(app.exec())
