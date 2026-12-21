// JARVIS - cerebro en la nube (fase 1)
// Dos claves distintas: OWNER_TOKEN (tu: crear, aprobar, parar) y AGENT_TOKEN (el PC: recoger y responder).

// Solo estos tipos se ejecutan sin preguntar. Todo lo demas espera tu aprobacion.
const SAFE_TYPES = new Set(["reminder", "pc.open_app", "pc.system_info"]);
const LEASE_MINUTES = 10;

const json = (data, status = 200) =>
  new Response(JSON.stringify(data), { status, headers: { "content-type": "application/json; charset=utf-8" } });

const now = () => new Date().toISOString();

const log = (db, event, detail = "") =>
  db.prepare("INSERT INTO logs (at, event, detail) VALUES (?, ?, ?)").bind(now(), event, String(detail).slice(0, 500)).run();

const isStopped = async (db) =>
  (await db.prepare("SELECT value FROM settings WHERE key = 'stopped'").first())?.value === "1";

async function sameSecret(a, b) {
  if (!a || !b) return false;
  const enc = new TextEncoder();
  const [x, y] = await Promise.all([a, b].map((v) => crypto.subtle.digest("SHA-256", enc.encode(v))));
  const u = new Uint8Array(x), v = new Uint8Array(y);
  let diff = 0;
  for (let i = 0; i < u.length; i++) diff |= u[i] ^ v[i];
  return diff === 0;
}

async function roleOf(request, env) {
  const token = (request.headers.get("authorization") || "").replace(/^Bearer /, "");
  if (await sameSecret(token, env.OWNER_TOKEN)) return "owner";
  if (await sameSecret(token, env.AGENT_TOKEN)) return "agent";
  return null;
}

async function createTask(db, body) {
  const { type, payload = {}, run_at } = body;
  if (typeof type !== "string" || !/^[a-z_]+(\.[a-z_]+)?$/.test(type)) return json({ error: "type no valido" }, 400);
  const when = run_at ? new Date(run_at) : new Date();
  if (Number.isNaN(when.getTime())) return json({ error: "run_at no valido" }, 400);
  const status = SAFE_TYPES.has(type) ? "pending" : "awaiting_approval";
  const t = now();
  const row = await db
    .prepare("INSERT INTO tasks (type, payload, status, run_at, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?) RETURNING id")
    .bind(type, JSON.stringify(payload), status, when.toISOString(), t, t)
    .first();
  await log(db, "task.created", "#" + row.id + " " + type + " " + status);
  return json({ id: row.id, status }, 201);
}

async function changeStatus(db, id, from, to) {
  const marks = from.map(() => "?").join(",");
  const r = await db
    .prepare("UPDATE tasks SET status = ?, updated_at = ? WHERE id = ? AND status IN (" + marks + ")")
    .bind(to, now(), id, ...from)
    .run();
  if (!r.meta.changes) return json({ error: "no existe o no esta en ese estado" }, 409);
  await log(db, "task." + to, "#" + id);
  return json({ id, status: to });
}

// El PC recoge la siguiente tarea. Es una sola sentencia para que no se entregue dos veces.
async function claim(db) {
  if (await isStopped(db)) return json({ stopped: true, task: null });
  const t = now();
  const task = await db
    .prepare(
      "UPDATE tasks SET status = 'running', updated_at = ?1 " +
        "WHERE id = (SELECT id FROM tasks WHERE status = 'pending' AND type LIKE 'pc.%' AND run_at <= ?1 ORDER BY run_at, id LIMIT 1) " +
        "RETURNING id, type, payload"
    )
    .bind(t)
    .first();
  if (task) await log(db, "task.claimed", "#" + task.id);
  return json({ stopped: false, task: task ? { ...task, payload: JSON.parse(task.payload) } : null });
}

async function finish(db, id, body) {
  const status = body.ok ? "done" : "failed";
  const r = await db
    .prepare("UPDATE tasks SET status = ?, result = ?, updated_at = ? WHERE id = ? AND status = 'running'")
    .bind(status, String(body.result ?? "").slice(0, 4000), now(), id)
    .run();
  if (!r.meta.changes) return json({ error: "la tarea no estaba en ejecucion" }, 409);
  await log(db, "task." + status, "#" + id);
  return json({ id, status });
}

async function handle(request, env) {
  const { pathname } = new URL(request.url);
  const method = request.method;
  const db = env.DB;

  if (pathname === "/health") return json({ ok: true });

  const role = await roleOf(request, env);
  if (!role) return json({ error: "no autorizado" }, 401);

  const body = method === "POST" ? await request.json().catch(() => ({})) : {};
  if (body === null || typeof body !== "object") return json({ error: "JSON no valido" }, 400);

  if (method === "POST" && pathname === "/agent/claim") return claim(db);
  let m = pathname.match(/^\/agent\/tasks\/(\d+)\/result$/);
  if (method === "POST" && m) return finish(db, Number(m[1]), body);

  if (role !== "owner") return json({ error: "solo el propietario" }, 403);

  if (method === "GET" && pathname === "/status") {
    const counts = await db.prepare("SELECT status, COUNT(*) AS n FROM tasks GROUP BY status").all();
    return json({ stopped: await isStopped(db), tasks: counts.results });
  }
  if (method === "GET" && pathname === "/tasks")
    return json((await db.prepare("SELECT * FROM tasks ORDER BY id DESC LIMIT 50").all()).results);
  if (method === "GET" && pathname === "/logs")
    return json((await db.prepare("SELECT * FROM logs ORDER BY id DESC LIMIT 100").all()).results);
  if (method === "POST" && pathname === "/tasks") return createTask(db, body);

  m = pathname.match(/^\/tasks\/(\d+)\/(approve|cancel)$/);
  if (method === "POST" && m) {
    return m[2] === "approve"
      ? changeStatus(db, Number(m[1]), ["awaiting_approval"], "pending")
      : changeStatus(db, Number(m[1]), ["awaiting_approval", "pending", "running"], "cancelled");
  }
  if (method === "POST" && (pathname === "/stop" || pathname === "/resume")) {
    const value = pathname === "/stop" ? "1" : "0";
    await db.prepare("UPDATE settings SET value = ? WHERE key = 'stopped'").bind(value).run();
    await log(db, pathname.slice(1));
    return json({ stopped: value === "1" });
  }
  return json({ error: "no encontrado" }, 404);
}

// Se ejecuta cada 5 minutos: dispara recordatorios y marca como fallidas las tareas colgadas.
async function tick(env) {
  const db = env.DB;
  if (await isStopped(db)) return;
  const t = now();
  const due = await db
    .prepare("UPDATE tasks SET status = 'due', updated_at = ?1 WHERE status = 'pending' AND type = 'reminder' AND run_at <= ?1 RETURNING id")
    .bind(t)
    .all();
  for (const r of due.results) await log(db, "reminder.due", "#" + r.id);
  const limit = new Date(Date.now() - LEASE_MINUTES * 60000).toISOString();
  await db
    .prepare("UPDATE tasks SET status = 'failed', result = 'sin respuesta del PC', updated_at = ? WHERE status = 'running' AND updated_at < ?")
    .bind(t, limit)
    .run();
}

export default {
  fetch: handle,
  async scheduled(_event, env, ctx) {
    ctx.waitUntil(tick(env));
  },
};
