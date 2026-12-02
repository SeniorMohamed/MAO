"""Phase 3 end-to-end adapter flow: ASSIGNED -> claim -> mock
execute -> submit -> IN_QA_REVIEW. Adapter output is evidence, not
a state change: the engine still moves IN_PROGRESS -> IN_QA_REVIEW
on submit, and QA still gates."""

from tests.task_helpers import (agent_headers, complete, drive_to_claimed,
                               execute, make_project, make_task, review)


def test_adapter_flow_to_qa_review(client, headers):
    project = make_project(client, headers)
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["code_generation"])
    assert task["status"] == "IN_PROGRESS"

    result = execute(client, headers, task["id"], owner)
    assert result["status"] == "ok"
    assert result["provider"] == "muse"
    assert result["output_ref"].startswith("mock://muse/tasks/")
    assert result["task_status"] == "IN_PROGRESS"
    assert result["evidence"]

    # Deterministic: executing the same claimed task again returns
    # the identical result and does not duplicate evidence.
    again = execute(client, headers, task["id"], owner)
    assert again == result
    after = client.get(f"/api/v1/tasks/{task['id']}", headers=headers).json()
    assert after["status"] == "IN_PROGRESS"
    assert after["result_ref"] == result["output_ref"]
    assert after["result_summary"] == result["summary"]
    assert after["evidence"] == result["evidence"]
    events = client.get(f"/api/v1/tasks/{task['id']}/events",
                        headers=headers).json()["items"]
    assert [e["event_type"] for e in events] == [
        "TASK_CREATED", "TASK_READY", "TASK_ASSIGNED", "TASK_CLAIMED",
        "ADAPTER_EXECUTED"]
    assert events[-1]["payload"]["provider"] == "muse"
    assert events[-1]["payload"]["output_ref"] == result["output_ref"]

    # Submit with the adapter's output as evidence: the engine still
    # moves IN_PROGRESS -> IN_QA_REVIEW, and QA still gates.
    completed = client.post(
        f"/api/v1/tasks/{task['id']}/complete",
        json={"result_ref": result["output_ref"],
              "result_summary": result["summary"],
              "evidence": result["evidence"]},
        headers={**headers, **agent_headers(owner)})
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "IN_QA_REVIEW"
    reviewed = review(client, headers, task["id"], "APPROVED")
    assert reviewed["status"] == "AWAITING_APPROVAL"
    assert reviewed["approval"]["status"] == "PENDING"


def test_hermes_fallback_flow_to_qa_review(client, headers):
    project = make_project(client, headers)
    # code_generation assigns AGT-002 (muse); the task explicitly
    # records hermes as fallback, so Hermes may execute it.
    task, owner = drive_to_claimed(
        client, headers, project["id"],
        required_capabilities=["code_generation"],
        fallback_provider="hermes")
    assert owner == "AGT-002"
    result = execute(client, headers, task["id"], owner, provider="hermes")
    assert result["status"] == "ok"
    assert result["provider"] == "hermes"
    assert result["output_ref"].startswith("mock://hermes/tasks/")
    completed = complete(client, headers, task["id"], owner)
    assert completed["status"] == "IN_QA_REVIEW"
