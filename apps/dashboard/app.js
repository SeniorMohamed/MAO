/* AI Company dashboard — Phase 6, read-only.
 *
 * Fetches ONLY GET /api/v1/... endpoints, with the tenant header.
 * No POST/PUT/PATCH/DELETE anywhere in this file, no direct database
 * access, no auth system: the tenant id is typed in by the reviewer
 * (local use only, never deployed publicly).
 */

const TASK_STATES = [
  "NEW", "READY", "ASSIGNED", "IN_PROGRESS", "BLOCKED",
  "IN_QA_REVIEW", "AWAITING_APPROVAL", "REWORK", "DONE", "CANCELLED",
];

async function api(path) {
  const orgId = document.getElementById("org-id").value.trim();
  const resp = await fetch(path, {
    headers: { "X-Organization-Id": orgId },
  });
  if (!resp.ok) {
    const body = await resp.json().catch(() => ({}));
    throw new Error(
      `${resp.status} ${path}: ${(body.error && body.error.message) || resp.statusText}`);
  }
  return resp.json();
}

function esc(value) {
  return String(value == null ? "" : value).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  }[c]));
}

async function refresh() {
  const errorEl = document.getElementById("error");
  errorEl.textContent = "";
  try {
    const [health, tasks, agents, events, approvals] = await Promise.all([
      api("/api/v1/health/agents"),
      api("/api/v1/tasks"),
      api("/api/v1/agents"),
      api("/api/v1/events/stream?limit=50"),
      api("/api/v1/approvals"),
    ]);

    document.getElementById("health-summary").textContent =
      `${health.agents_total} agents — ` +
      `${health.by_operational_status.IDLE || 0} IDLE, ` +
      `${health.by_operational_status.BUSY || 0} BUSY, ` +
      `${health.by_operational_status.UNAVAILABLE || 0} UNAVAILABLE; ` +
      `${health.stale_agents} with stale heartbeat, ` +
      `${health.stale_lease_count} stale lease(s). ` +
      `Lease ${health.lease_minutes} min, heartbeat every ` +
      `${health.heartbeat_interval_seconds}s. Checked ${health.checked_at}.`;

    document.querySelector("#agents-table tbody").innerHTML = health.agents
      .map((a) => `<tr><td>${esc(a.agent_code)}</td><td>${esc(a.name)}</td>` +
        `<td>${esc(a.department)}</td><td>${esc(a.operational_status)}</td>` +
        `<td>${esc(a.last_seen_at || "never")}</td>` +
        `<td class="${a.heartbeat_stale ? "stale" : ""}">` +
        `${a.heartbeat_stale ? "STALE" : "ok"}</td>` +
        `<td>${a.stale_lease_count}</td></tr>`).join("");

    const byState = Object.fromEntries(TASK_STATES.map((s) => [s, []]));
    for (const t of tasks.items || []) {
      (byState[t.status] || (byState[t.status] = [])).push(t);
    }
    document.getElementById("board").innerHTML = TASK_STATES.map((s) =>
      `<div class="column"><h3>${s} (${byState[s].length})</h3><ul>` +
      byState[s].map((t) =>
        `<li>${esc(t.title)} <small>${esc(t.id.slice(0, 8))}</small></li>`).join("") +
      "</ul></div>").join("");

    const agentById = Object.fromEntries(
      (agents.items || []).map((a) => [a.id, a.agent_code]));
    const pending = (approvals.items || []).filter((a) => a.status === "PENDING");
    const decided = (approvals.items || []).filter((a) => a.status !== "PENDING");
    document.getElementById("approvals-pending").innerHTML =
      pending.map((a) => `<li>${esc(a.action)} on ${esc(a.target_resource)} ` +
        `(level ${a.governance_level}, requested by ${esc(a.requested_by)}, ` +
        `expires ${esc(a.expires_at)})</li>`).join("") || "<li>None pending.</li>";
    document.getElementById("approvals-decided").innerHTML =
      decided.map((a) => `<li>${esc(a.status)}: ${esc(a.action)} on ` +
        `${esc(a.target_resource)} — decided by ${esc(a.decided_by || "?")} ` +
        `at ${esc(a.decided_at || "?")}</li>`).join("") || "<li>None decided yet.</li>";

    document.getElementById("activity").innerHTML =
      (events.items || []).map((e) =>
        `<li>${esc(e.created_at)} — ${esc(e.event_type)} ` +
        `${e.from_status ? `${esc(e.from_status)} → ${esc(e.to_status)}` : ""} ` +
        `${e.task_id ? `(task ${esc(e.task_id.slice(0, 8))})` : ""} ` +
        `${e.agent_id ? `by ${esc(agentById[e.agent_id] || e.agent_id)}` : ""}</li>`).join("")
      || "<li>No activity yet.</li>";
  } catch (err) {
    errorEl.textContent = String(err.message || err);
  }
}

document.getElementById("refresh").addEventListener("click", refresh);
refresh();
