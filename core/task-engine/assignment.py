"""Assignment Engine — who should do this task, and why (SPEC-1.0 S5).

Formula (00101.docx §3, weights frozen here for Phase 2):
    score = 0.40*skill + 0.25*availability + 0.20*quality
            - 0.10*load - 0.05*cost

- skill: fraction of the task's required_capabilities the agent has
  (1.0 when the task names none). 0 with required capabilities means
  the agent is ineligible.
- availability: IDLE 1.0, BUSY 0.3, UNAVAILABLE 0 (ineligible).
- quality: the agent's recorded quality_score (mock agents start at
  0.8; QA verdicts move it: approve +0.02, rework -0.05).
- load: running tasks / 5, capped at 1.0.
- cost: 0.0 for every mock agent in Phase 2 (all providers cost the
  same here); the term is recorded so provider routing in Phase 3+
  can price real executions without changing the formula.

Ineligible, always: AGT-001 Muse Admin (can_execute False — it
proposes, it never executes), AGT-006 Muse QA (the reviewer; it never
owns execution work), any agent with can_execute False, UNAVAILABLE
agents, and agents missing every required capability.

The reason for every assignment is stored on the task_assignments
record, so a routing decision is always explainable and reviewable.
"""

WEIGHTS = {"skill": 0.40, "availability": 0.25, "quality": 0.20,
           "load": 0.10, "cost": 0.05}

MAX_LOAD_TASKS = 5

# Agents that may never own execution work, whatever the score says.
NEVER_EXECUTE = {"AGT-001", "AGT-006"}


def skill_match(agent: dict, required: list[str]) -> float:
    if not required:
        return 1.0
    caps = set(agent.get("capabilities") or [])
    return len([c for c in required if c in caps]) / len(required)


def availability_score(agent: dict) -> float:
    return {"IDLE": 1.0, "BUSY": 0.3, "UNAVAILABLE": 0.0}.get(
        agent.get("operational_status", "IDLE"), 0.0)


def load_factor(running_tasks: int) -> float:
    return min(max(running_tasks, 0) / MAX_LOAD_TASKS, 1.0)


def score_agent(agent: dict, required: list[str], running_tasks: int) -> dict | None:
    """Score one agent, or None when it is ineligible. Never raises."""
    if agent.get("agent_code") in NEVER_EXECUTE:
        return None
    if not (agent.get("permissions") or {}).get("can_execute", False):
        return None
    avail = availability_score(agent)
    if avail <= 0.0:
        return None
    skill = skill_match(agent, required)
    if required and skill <= 0.0:
        return None
    quality = float(agent.get("quality_score", 0.8))
    load = load_factor(running_tasks)
    cost = 0.0  # Phase 2: mock agents, uniform cost.
    total = (WEIGHTS["skill"] * skill + WEIGHTS["availability"] * avail
             + WEIGHTS["quality"] * quality - WEIGHTS["load"] * load
             - WEIGHTS["cost"] * cost)
    return {
        "agent_code": agent["agent_code"],
        "agent_id": agent["id"],
        "score": round(total, 4),
        "components": {"skill": round(skill, 4), "availability": avail,
                       "quality": round(quality, 4), "load": round(load, 4),
                       "cost": cost},
        "weights": dict(WEIGHTS),
        "reason": (
            f"skill {skill:.2f} (required: {required or 'none'}), "
            f"availability {avail:.2f} ({agent.get('operational_status')}), "
            f"quality {quality:.2f}, load {load:.2f} "
            f"({running_tasks} running), cost {cost:.2f}"),
    }


def rank_agents(agents: list[dict], required: list[str],
                running_counts: dict[str, int]) -> list[dict]:
    """All eligible agents, best score first. Ties break on agent_code."""
    scored = []
    for agent in agents:
        result = score_agent(agent, required,
                             running_counts.get(agent["id"], 0))
        if result is not None:
            scored.append(result)
    scored.sort(key=lambda r: (-r["score"], r["agent_code"]))
    return scored
