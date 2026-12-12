import socket
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from threading import Event

import pytest

from src.fabric.notebook_orchestration import (
    LocalNotebookJournal,
    NotebookBusyError,
    NotebookProtocolError,
    PollPolicy,
    run_notebook,
)
from src.fabric.notebook_simulation import (
    LocalNotebookRunner,
    NotebookSubmissionUnknown,
    NotebookTarget,
)
from src.fabric.retry import TransientReadError
from src.fabric.simulation import FabricScope


RUN_ID = "run-1"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("L'orchestration simulée ne doit ouvrir aucune connexion réseau.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def target():
    scope = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")
    return NotebookTarget(scope, "notebook-test")


@pytest.fixture
def journal(target):
    return LocalNotebookJournal(allowed_target=target)


class FakeTime:
    def __init__(self):
        self.now = 0.0
        self.delays = []

    def clock(self):
        return self.now

    def sleep(self, seconds):
        self.delays.append(seconds)
        self.now += seconds


def track_calls(monkeypatch, runner):
    calls = []

    def tracked(name, operation):
        def invoke(*args, **kwargs):
            calls.append(name)
            return operation(*args, **kwargs)

        return invoke

    for name in ("submit", "find", "observe"):
        monkeypatch.setattr(runner, name, tracked(name, getattr(runner, name)))
    return calls


@pytest.mark.parametrize("final_status", ["SUCCEEDED", "FAILED", "CANCELLED"])
def test_notebook_reports_terminal_state_and_preserves_job(
    target, journal, final_status, monkeypatch,
):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "RUNNING", final_status))
    calls = track_calls(monkeypatch, runner)

    first = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
    )
    previous_calls = tuple(calls)
    replay = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
    )

    assert first.status == replay.status == final_status
    assert first.job_id == replay.job_id
    assert first.job_id
    assert previous_calls.count("submit") == 1
    assert tuple(calls) == previous_calls
    history = journal.history(target, RUN_ID)
    assert history[0].stage == "SUBMISSION_STARTED"
    assert history[-1].stage == final_status
    assert history[-1].job_id == first.job_id


@pytest.mark.parametrize("different_target", [False, True])
def test_notebook_checks_approval_and_scope_before_runner(
    target, journal, different_target, monkeypatch,
):
    runner = LocalNotebookRunner(allowed_target=target)
    calls = track_calls(monkeypatch, runner)
    requested = replace(target, notebook_id="other-notebook") if different_target else target

    with pytest.raises(PermissionError):
        run_notebook(runner, journal, requested, RUN_ID, approved=different_target)

    assert calls == []
    assert not journal.history(target, RUN_ID)


def test_notebook_recovers_a_lost_submission_response_without_second_submit(
    target, journal, monkeypatch,
):
    timer = FakeTime()
    runner = LocalNotebookRunner(
        allowed_target=target, statuses=("PENDING", "SUCCEEDED"), lose_submit_response=True,
    )
    calls = track_calls(monkeypatch, runner)

    result = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
    )

    assert result.status == "SUCCEEDED"
    assert result.job_id
    assert calls.count("submit") == 1
    assert calls.index("submit") < calls.index("find")
    assert "SUBMISSION_UNKNOWN" in [event.stage for event in journal.history(target, RUN_ID)]


def test_unknown_submission_absent_from_history_is_not_resubmitted(
    target, journal, monkeypatch,
):
    runner = LocalNotebookRunner(allowed_target=target)
    calls = []
    timer = FakeTime()

    def submit(*args, **kwargs):
        calls.append("submit")
        raise NotebookSubmissionUnknown("réponse perdue sans association disponible")

    def find(*args, **kwargs):
        calls.append("find")
        return ()

    def observe(*args, **kwargs):
        pytest.fail("La soumission incertaine ne fournit aucun identifiant de job.")

    monkeypatch.setattr(runner, "submit", submit)
    monkeypatch.setattr(runner, "find", find)
    monkeypatch.setattr(runner, "observe", observe)
    for _ in range(2):
        result = run_notebook(
            runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
        )
        assert result.status == "SUBMISSION_UNKNOWN"
        assert result.job_id is None

    assert calls.count("submit") == 1
    assert calls.count("find") >= 2


def test_notebook_does_not_choose_between_multiple_reconciliation_matches(
    target, journal, monkeypatch,
):
    runner = LocalNotebookRunner(allowed_target=target, lose_submit_response=True)
    original_find = runner.find
    timer = FakeTime()

    def ambiguous(*args, **kwargs):
        (job,) = original_find(*args, **kwargs)
        return job, replace(job, job_id="other-job")

    monkeypatch.setattr(runner, "find", ambiguous)
    calls = track_calls(monkeypatch, runner)

    with pytest.raises(NotebookProtocolError):
        run_notebook(
            runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
        )

    assert calls.count("submit") == 1
    assert "observe" not in calls


def test_notebook_exhausts_observation_budget_and_resumes_existing_job(
    target, journal, monkeypatch,
):
    timer = FakeTime()
    runner = LocalNotebookRunner(
        allowed_target=target, statuses=("PENDING", "RUNNING", "SUCCEEDED"),
    )
    calls = track_calls(monkeypatch, runner)

    initial = run_notebook(
        runner, journal, target, RUN_ID, approved=True, policy=PollPolicy(max_observations=1),
        clock=timer.clock, sleep=timer.sleep,
    )
    assert initial.job_id
    assert initial.status == "PENDING"
    assert calls.count("observe") == 1
    assert timer.delays == []

    resumed = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
    )

    assert resumed.status == "SUCCEEDED"
    assert resumed.job_id == initial.job_id
    assert calls.count("submit") == 1


def test_notebook_does_not_sleep_or_poll_beyond_deadline(target, journal, monkeypatch):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "RUNNING", "SUCCEEDED"))
    calls = track_calls(monkeypatch, runner)

    result = run_notebook(
        runner, journal, target, RUN_ID, approved=True,
        policy=PollPolicy(max_observations=3, timeout_seconds=1.0, poll_interval_seconds=1.0),
        clock=timer.clock, sleep=timer.sleep,
    )

    assert result.job_id
    assert result.status == "PENDING"
    assert calls.count("observe") <= 1
    assert timer.delays == []


def test_notebook_respects_observation_retry_after(target, journal, monkeypatch):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "SUCCEEDED"))
    original_observe = runner.observe
    observation_times = []

    def observe(*args, **kwargs):
        observation_times.append(timer.now)
        if len(observation_times) == 1:
            raise TransientReadError(retry_after_seconds=3.0)
        return original_observe(*args, **kwargs)

    monkeypatch.setattr(runner, "observe", observe)
    calls = track_calls(monkeypatch, runner)
    result = run_notebook(
        runner, journal, target, RUN_ID, approved=True,
        clock=timer.clock, wall_clock=timer.clock, sleep=timer.sleep,
    )

    assert result.status == "SUCCEEDED"
    assert calls.count("submit") == 1
    assert timer.delays == [3.0]
    assert observation_times == [0.0, 3.0]


@pytest.mark.parametrize("field", ["run_id", "target", "job_id"])
def test_notebook_rejects_an_observation_with_incorrect_association(
    target, journal, field, monkeypatch,
):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "SUCCEEDED"))
    replacements = {
        "run_id": "unrelated-run",
        "target": replace(target, notebook_id="other-notebook"),
        "job_id": "unrelated-job",
    }
    original_observe = runner.observe

    def wrong_job(*args, **kwargs):
        return replace(original_observe(*args, **kwargs), **{field: replacements[field]})

    monkeypatch.setattr(runner, "observe", wrong_job)
    with pytest.raises(NotebookProtocolError):
        run_notebook(
            runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
        )


def test_notebook_does_not_repeat_explicitly_rejected_submission(target, journal, monkeypatch):
    runner = LocalNotebookRunner(allowed_target=target)
    calls = []

    def reject(*args, **kwargs):
        calls.append("submit")
        raise PermissionError("soumission refusée")

    monkeypatch.setattr(runner, "submit", reject)
    with pytest.raises(PermissionError):
        run_notebook(runner, journal, target, RUN_ID, approved=True)
    replay = run_notebook(runner, journal, target, RUN_ID, approved=True)

    assert calls == ["submit"]
    assert replay.status == "SUBMISSION_REJECTED"
    assert replay.job_id is None
    assert journal.history(target, RUN_ID)[-1].stage == "SUBMISSION_REJECTED"


def test_concurrent_notebook_runs_share_one_submission(target, journal, monkeypatch):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("SUCCEEDED",))
    entering_submit = Event()
    release_submit = Event()
    submitted = []
    original_submit = runner.submit

    def slow_submit(*args, **kwargs):
        submitted.append((args, kwargs))
        entering_submit.set()
        assert release_submit.wait(timeout=5)
        return original_submit(*args, **kwargs)

    monkeypatch.setattr(runner, "submit", slow_submit)

    def launch():
        return run_notebook(
            runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
        )

    with ThreadPoolExecutor(max_workers=1) as pool:
        pending = pool.submit(launch)
        try:
            assert entering_submit.wait(timeout=5)
            with pytest.raises(NotebookBusyError):
                launch()
        finally:
            release_submit.set()
        result = pending.result(timeout=5)

    assert result.status == "SUCCEEDED"
    assert len(submitted) == 1
    assert launch().job_id == result.job_id
    assert len(submitted) == 1


def test_late_submit_receipt_is_preserved_without_polling_past_deadline(target, journal, monkeypatch):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "SUCCEEDED"))
    original_submit = runner.submit

    def slow_submit(*args):
        job = original_submit(*args)
        timer.now = 2.0
        return job

    monkeypatch.setattr(runner, "submit", slow_submit)
    calls = track_calls(monkeypatch, runner)
    pending = run_notebook(
        runner, journal, target, RUN_ID, approved=True,
        policy=PollPolicy(timeout_seconds=1), clock=timer.clock, sleep=timer.sleep,
    )
    assert pending.status == "PENDING"
    assert pending.job_id is not None
    assert calls == ["submit"]

    resumed = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock, sleep=timer.sleep,
    )
    assert resumed.status == "SUCCEEDED"
    assert resumed.job_id == pending.job_id
    assert calls == ["submit", "observe"]


def test_short_sleep_cannot_advance_observation_before_retry_after(target, journal, monkeypatch):
    timer = FakeTime()
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "SUCCEEDED"))
    original_observe = runner.observe
    observation_times = []

    def observe(*args, **kwargs):
        observation_times.append(timer.now)
        if len(observation_times) == 1:
            raise TransientReadError(retry_after_seconds=3.0)
        return original_observe(*args, **kwargs)

    def interrupted_sleep(seconds):
        timer.sleep(min(seconds, 1))

    monkeypatch.setattr(runner, "observe", observe)
    result = run_notebook(
        runner, journal, target, RUN_ID, approved=True, clock=timer.clock,
        wall_clock=timer.clock, sleep=interrupted_sleep,
    )

    assert result.status == "PENDING"
    assert observation_times == [0.0]
    assert journal.history(target, RUN_ID)[-2].poll_not_before == 3.0
