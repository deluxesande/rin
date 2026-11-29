import os
import signal
from unittest.mock import MagicMock, patch

from workers import __main__ as worker
from workers import config

with patch.object(config, "cpu_limit", return_value=2):
    for env, roles in [({}, ["mixed", "mixed"]),
        ({"WORKER_PROCESSES": "1"}, ["mixed"]),
        ({"WORKER_MODE": "split"}, ["audio", "non-audio"])]:
        with patch.dict(os.environ, env, clear=True):
            assert config.worker_roles() == roles
    for env in [{"WORKER_PROCESSES": "0"}, {"WORKER_PROCESSES": "3"},
        {"WORKER_PROCESSES": "no"}, {"WORKER_MODE": "invalid"},
        {"WORKER_MODE": "split", "WORKER_PROCESSES": "1"}]:
        with patch.dict(os.environ, env, clear=True):
            try:
                config.worker_roles()
                raise AssertionError("Invalid worker config accepted")
            except ValueError:
                pass
with patch.object(config, "cpu_limit", return_value=1), patch.dict(os.environ, {}, clear=True):
    assert config.worker_roles() == ["mixed"]


def read_limit(path, *args, **kwargs):
    if str(path) == "/proc/self/cgroup":
        return "0::/team/container\n"
    return {"/sys/fs/cgroup/team/container/cpu.max": "max 100000",
        "/sys/fs/cgroup/team/cpu.max": "200000 100000",
        "/sys/fs/cgroup/cpu.max": "max 100000"}[str(path)]


with patch.object(os, "sched_getaffinity", return_value=set(range(8))), \
    patch.object(config.Path, "read_text", read_limit), patch.object(config.Path, "is_file", return_value=True):
    assert config.cpu_limit() == 2  # Ancestor quota wins over an unconstrained child.

for role in ["audio", "non-audio", "mixed"]:
    with patch.object(worker, "check_model") as model, patch.object(worker, "check_gemini") as gemini, \
        patch.object(worker, "check_storage"), patch.object(worker, "open_db"), \
        patch.object(worker, "close_db") as close, patch.object(worker, "maintain"), \
        patch.object(worker.audio, "process_next", return_value=False) as audio, \
        patch.object(worker.paper, "process_next", return_value=False) as paper, \
        patch.object(worker.text, "process_next", return_value=False) as text, \
        patch.object(worker, "HANDLERS", [audio, paper, text]), \
        patch.object(worker.time, "sleep", side_effect=KeyboardInterrupt):
        try:
            worker.run_worker(role)
        except KeyboardInterrupt:
            pass
        assert model.called == (role != "non-audio")
        assert gemini.called == (role != "audio")
        assert audio.called == (role != "non-audio")
        assert paper.called == text.called == (role != "audio")
        close.assert_called_once()

# An early child exit must stop its siblings and restore the parent's signal handler.
first, second = MagicMock(), MagicMock()
first.is_alive.return_value = False
second.is_alive.return_value = True
context = MagicMock()
context.Process.side_effect = [first, second]
previous = signal.getsignal(signal.SIGTERM)
with patch.object(worker, "worker_roles", return_value=["mixed", "mixed"]), \
    patch.object(worker.multiprocessing, "get_context", return_value=context):
    try:
        worker.main()
        raise AssertionError("Dead worker accepted")
    except RuntimeError:
        pass
second.terminate.assert_called_once()
second.kill.assert_called_once()  # Force-stop a child that ignores termination.
first.join.assert_called_once()
assert signal.getsignal(signal.SIGTERM) == previous

print("ok")
