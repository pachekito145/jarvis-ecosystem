#!/bin/bash
# Prueba local. Uso: bash test.sh  (con 'wrangler dev --test-scheduled' en el puerto 8787)
B=http://127.0.0.1:8787; fail=0
call(){ curl -s -X "$1" "$B$2" -H "authorization: Bearer $3" -H 'content-type: application/json' ${4:+-d "$4"}; }
check(){ if echo "$2" | grep -qF -- "$3"; then echo "OK    $1"; else echo "FALLO $1 -> $2"; fail=1; fi; }
O=owner-test; A=agent-test
check "salud" "$(curl -s $B/health)" '"ok":true'
check "sin clave" "$(curl -s $B/status)" 'no autorizado'
check "comando espera aprobacion" "$(call POST /tasks $O '{"type":"pc.run_command","payload":{"cmd":"dir"}}')" 'awaiting_approval'
check "PC no lo recibe sin aprobar" "$(call POST /agent/claim $A)" '"task":null'
check "PC no puede aprobar" "$(call POST /tasks/1/approve $A)" 'solo el propietario'
check "aprobar" "$(call POST /tasks/1/approve $O)" '"status":"pending"'
check "parar" "$(call POST /stop $O)" '"stopped":true'
check "parado no entrega" "$(call POST /agent/claim $A)" '"stopped":true'
check "reanudar" "$(call POST /resume $O)" '"stopped":false'
check "PC recoge" "$(call POST /agent/claim $A)" '"type":"pc.run_command"'
check "no se entrega dos veces" "$(call POST /agent/claim $A)" '"task":null'
check "PC responde" "$(call POST /agent/tasks/1/result $A '{"ok":true,"result":"hecho"}')" '"status":"done"'
check "crear recordatorio" "$(call POST /tasks $O '{"type":"reminder","payload":{"text":"agua"}}')" '"status":"pending"'
curl -s "$B/__scheduled" >/dev/null; sleep 1
check "cron dispara recordatorio" "$(call GET /tasks $O)" '"status":"due"'
check "queda registrado" "$(call GET /logs $O)" 'reminder.due'
exit $fail
