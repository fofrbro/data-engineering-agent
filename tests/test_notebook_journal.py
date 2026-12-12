import socket
import sqlite3
import subprocess
import sys
from contextlib import closing
from dataclasses import replace
from pathlib import Path

import pytest

from src.fabric.notebook_journal import NotebookJournalError, open_notebook_journal
from src.fabric.notebook_orchestration import PollPolicy, run_notebook
from src.fabric.notebook_simulation import LocalNotebookRunner, NotebookTarget
from src.fabric.simulation import FabricScope, RunEvent


RUN_ID = "run-1"


@pytest.fixture(autouse=True)
def forbid_network(monkeypatch):
    def unexpected_network(*args, **kwargs):
        pytest.fail("Le journal et le simulateur doivent fonctionner hors réseau.")

    monkeypatch.setattr(socket.socket, "connect", unexpected_network)
    monkeypatch.setattr(socket.socket, "connect_ex", unexpected_network)
    monkeypatch.setattr(socket, "getaddrinfo", unexpected_network)


@pytest.fixture
def target():
    scope = FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes")
    return NotebookTarget(scope, "notebook-test")


def test_reopened_journal_resumes_observing_the_linked_job(tmp_path, target, monkeypatch):
    directory = tmp_path / "journal"
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "RUNNING", "SUCCEEDED"))
    policy = PollPolicy(max_observations=1)

    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        before = run_notebook(runner, journal, target, RUN_ID, approved=True, policy=policy)
        assert before.status == "PENDING"
        assert before.job_id
        prior_history = journal.history(target, RUN_ID)

    def unexpected(*args, **kwargs):
        pytest.fail("Le job déjà lié doit être observé directement.")

    monkeypatch.setattr(runner, "submit", unexpected)
    monkeypatch.setattr(runner, "find", unexpected)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        assert journal.history(target, RUN_ID) == prior_history
        after = run_notebook(runner, journal, target, RUN_ID, approved=True, policy=policy)
        final_history = journal.history(target, RUN_ID)

    assert after.status == "SUCCEEDED"
    assert after.job_id == before.job_id
    assert final_history[:len(prior_history)] == prior_history
    assert final_history[-1] == RunEvent(RUN_ID, "SUCCEEDED", before.job_id)


@pytest.mark.parametrize("found", [True, False])
def test_reopened_journal_reconciles_started_submission_without_another_submit(
    tmp_path, target, found, monkeypatch,
):
    directory = tmp_path / "journal"
    runner = LocalNotebookRunner(allowed_target=target, statuses=("PENDING", "SUCCEEDED"))
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))
        submitted = runner.submit(target, RUN_ID) if found else None

    original_find = runner.find
    lookups = []

    def find(requested, run_id):
        lookups.append((requested, run_id))
        return original_find(requested, run_id)

    def unexpected(*args, **kwargs):
        pytest.fail("Une soumission sans accusé doit être réconciliée sans nouveau lancement.")

    monkeypatch.setattr(runner, "submit", unexpected)
    monkeypatch.setattr(runner, "find", find)

    with open_notebook_journal(directory, allowed_target=target) as journal:
        result = run_notebook(runner, journal, target, RUN_ID, approved=True)
        assert journal.history(target, RUN_ID)[0] == RunEvent(RUN_ID, "SUBMISSION_STARTED")

    assert lookups == [(target, RUN_ID)]
    if submitted is None:
        assert result.status == "SUBMISSION_UNKNOWN"
        assert result.job_id is None
    else:
        assert result.status == "SUCCEEDED"
        assert result.job_id == submitted.job_id


def test_notebook_journal_blocks_a_second_open_until_first_context_closes(tmp_path, target):
    directory = tmp_path / "journal"
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))
        with pytest.raises(NotebookJournalError):
            with open_notebook_journal(directory, allowed_target=target):
                pytest.fail("Deux utilisateurs du même journal ne doivent pas entrer simultanément.")

    with open_notebook_journal(directory, allowed_target=target) as journal:
        assert journal.history(target, RUN_ID) == (RunEvent(RUN_ID, "SUBMISSION_STARTED"),)


def test_notebook_journal_rejects_another_notebook_on_reopen_and_on_access(tmp_path, target):
    directory = tmp_path / "journal"
    neighbor = replace(target, notebook_id="other-notebook")

    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))
        with pytest.raises(PermissionError):
            journal.history(neighbor, RUN_ID)
        with pytest.raises(PermissionError):
            journal.record(neighbor, RunEvent(RUN_ID, "FAILED"))

    with pytest.raises(PermissionError):
        with open_notebook_journal(directory, allowed_target=neighbor):
            pytest.fail("Un notebook voisin ne doit pas obtenir le journal.")

    with open_notebook_journal(directory, allowed_target=target) as journal:
        assert journal.history(target, RUN_ID) == (RunEvent(RUN_ID, "SUBMISSION_STARTED"),)


def test_notebook_journal_requires_explicit_creation(tmp_path, target):
    directory = tmp_path / "missing"

    with pytest.raises(NotebookJournalError):
        with open_notebook_journal(directory, allowed_target=target):
            pytest.fail("Un journal absent ne doit pas être créé lors d'une reprise.")

    assert not directory.exists()


def test_notebook_journal_refuses_newer_schema_without_resetting_it(tmp_path, target):
    directory = tmp_path / "journal"
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))
    database = directory / "notebook.sqlite3"
    with closing(sqlite3.connect(database)) as connection:
        connection.execute("PRAGMA user_version = 999")

    with pytest.raises(NotebookJournalError):
        with open_notebook_journal(directory, allowed_target=target, create=True):
            pytest.fail("Une version inconnue ne doit pas être réinitialisée.")

    with closing(sqlite3.connect(database)) as connection:
        assert connection.execute("PRAGMA user_version").fetchone() == (999,)
        assert connection.execute("SELECT COUNT(*) FROM events").fetchone() == (1,)


def test_notebook_journal_rejects_symlink_to_valid_directory(tmp_path, target):
    directory = tmp_path / "journal"
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))
    link = tmp_path / "link"
    link.symlink_to(directory, target_is_directory=True)

    with pytest.raises((NotebookJournalError, PermissionError)):
        with open_notebook_journal(link, allowed_target=target):
            pytest.fail("Le chemin du journal ne peut pas être un lien symbolique.")


@pytest.mark.parametrize("filename", ["notebook.sqlite3", "notebook.lock"])
def test_notebook_journal_rejects_symlink_for_state_file(tmp_path, target, filename):
    directory = tmp_path / "journal"
    with open_notebook_journal(directory, allowed_target=target, create=True) as journal:
        journal.record(target, RunEvent(RUN_ID, "SUBMISSION_STARTED"))

    original = directory / filename
    moved = original.rename(tmp_path / filename)
    original.symlink_to(moved)

    with pytest.raises((NotebookJournalError, PermissionError)):
        with open_notebook_journal(directory, allowed_target=target):
            pytest.fail("Les fichiers d'état ne doivent pas être suivis hors du journal.")


def test_submission_decision_survives_abrupt_process_exit(tmp_path, target, monkeypatch):
    directory = tmp_path / "journal"
    code = """
import os
import sys
from pathlib import Path

from src.fabric.notebook_journal import open_notebook_journal
from src.fabric.notebook_orchestration import run_notebook
from src.fabric.notebook_simulation import LocalNotebookRunner, NotebookTarget
from src.fabric.simulation import FabricScope

target = NotebookTarget(
    FabricScope("tenant-test", "workspace-test", "lakehouse-test", "ventes"),
    "notebook-test",
)

class InterruptedRunner(LocalNotebookRunner):
    def submit(self, target, run_id):
        os._exit(23)

with open_notebook_journal(Path(sys.argv[1]), allowed_target=target, create=True) as journal:
    run_notebook(InterruptedRunner(allowed_target=target), journal, target, "run-1", approved=True)
"""
    child = subprocess.run(
        [sys.executable, "-c", code, str(directory)],
        cwd=Path(__file__).resolve().parents[1], check=False, timeout=10,
    )
    assert child.returncode == 23

    runner = LocalNotebookRunner(allowed_target=target)

    def unexpected(*args, **kwargs):
        pytest.fail("La réouverture ne doit pas resoumettre après l’arrêt du processus.")

    monkeypatch.setattr(runner, "submit", unexpected)
    with open_notebook_journal(directory, allowed_target=target) as journal:
        assert journal.history(target, RUN_ID) == (RunEvent(RUN_ID, "SUBMISSION_STARTED"),)
        result = run_notebook(runner, journal, target, RUN_ID, approved=True)

    assert result.status == "SUBMISSION_UNKNOWN"
    assert result.job_id is None
