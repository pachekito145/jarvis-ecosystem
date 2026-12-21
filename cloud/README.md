# JARVIS - cerebro en la nube (fase 1)

Hace: guarda tareas, exige aprobación para las sensibles, registra acciones, botón de parada
y dispara recordatorios cada 5 minutos (de momento solo los marca; todavía no avisa al móvil).

No hace todavía: controlar el PC, avisos, llamadas, Gmail ni Calendar.

Dos claves secretas, puestas como secretos del Worker: OWNER_TOKEN (tú) y AGENT_TOKEN (el PC).
Sin ellas, todo responde "no autorizado" salvo /health.
