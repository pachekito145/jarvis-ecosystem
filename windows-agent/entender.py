"""Traduce frases en espanol a acciones. Sin IA: reglas sencillas y predecibles."""
import re
import unicodedata

ALIAS = {"bloc de notas": "notas", "notepad": "notas", "calc": "calculadora", "archivos": "explorador",
         "explorador de archivos": "explorador", "internet": "navegador", "google": "navegador"}


def limpiar(texto):
    texto = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in texto if unicodedata.category(c) != "Mn").strip(" \t¿?¡!.")


def entender(frase):
    """Devuelve (accion, dato). accion None = no lo entiendo."""
    original = frase.strip()
    f = re.sub(r"^(oye |hey )?jarvis[ ,:]*", "", limpiar(original))
    if m := re.match(r"(?:cmd|ejecuta)\s+", original, re.I):
        return "cmd", original[m.end():]
    if m := re.match(r"(?:recuerdame|avisame)\s+(?:(?:que|de)\s+)?(.+?)\s+en\s+(\d+)\s*(segundo|minuto|hora)s?$", f):
        factor = {"segundo": 1, "minuto": 60, "hora": 3600}[m[3]]
        return "recordar", (m[1], int(m[2]) * factor)
    if m := re.match(r"(?:abre|abrir|abreme)\s+(?:el |la |los |las )?(.+)", f):
        return "abrir", ALIAS.get(m[1], m[1])
    if m := re.match(r"busca(?:me)?\s+(.+?)(?:\s+en (?:google|internet))?$", f):
        return "buscar", m[1]
    if re.search(r"\bque hora\b", f):
        return "hora", None
    if re.search(r"\bque (dia|fecha)\b", f):
        return "fecha", None
    if f == "info" or re.search(r"(estado|informacion|datos) (del |de mi )?(pc|sistema|equipo|ordenador)", f):
        return "info", None
    if f in ("callate", "silencio"):
        return "callar", None
    if f in ("hola", "buenas", "buenos dias", "buenas tardes", "buenas noches", "estas ahi"):
        return "saludo", None
    if f in ("ayuda", "que puedes hacer"):
        return "ayuda", None
    return None, original
