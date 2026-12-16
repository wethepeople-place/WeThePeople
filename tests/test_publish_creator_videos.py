import jobs.publish_creator_videos as publisher


class FakeProcess:
    def __init__(self, *, alive, exitcode):
        self.alive = alive
        self.exitcode = exitcode
        self.started = False
        self.terminated = False
        self.killed = False
        self.joins = []

    def start(self):
        self.started = True

    def join(self, timeout):
        self.joins.append(timeout)

    def is_alive(self):
        return self.alive

    def terminate(self):
        self.terminated = True
        self.alive = False
        self.exitcode = -15

    def kill(self):
        self.killed = True
        self.alive = False
        self.exitcode = -9


class FakeContext:
    def __init__(self, process):
        self.process = process
        self.target = None
        self.args = None

    def Process(self, *, target, args):
        self.target = target
        self.args = args
        return self.process


def test_review_deadline_terminates_child_and_restores_private_queue(monkeypatch):
    process = FakeProcess(alive=True, exitcode=None)
    context = FakeContext(process)
    restored = []
    monkeypatch.setattr(publisher, "_spawn_context", lambda: context)
    monkeypatch.setattr(
        publisher,
        "restore_creator_video_review",
        lambda upload_id, reason: restored.append((upload_id, reason)),
    )

    completed = publisher._run_review_with_deadline(
        "upload-timeout",
        timeout_seconds=180,
    )

    assert completed is False
    assert process.started is True
    assert process.terminated is True
    assert process.killed is False
    assert process.joins == [180, 5]
    assert context.target is publisher.moderate_creator_video
    assert context.args == ("upload-timeout",)
    assert restored == [
        (
            "upload-timeout",
            "Automated safety review timed out; waiting for human review or retry.",
        )
    ]


def test_completed_review_does_not_restore_queue(monkeypatch):
    process = FakeProcess(alive=False, exitcode=0)
    context = FakeContext(process)
    restored = []
    monkeypatch.setattr(publisher, "_spawn_context", lambda: context)
    monkeypatch.setattr(
        publisher,
        "restore_creator_video_review",
        lambda upload_id, reason: restored.append((upload_id, reason)),
    )

    assert publisher._run_review_with_deadline(
        "upload-complete",
        timeout_seconds=180,
    ) is True
    assert process.started is True
    assert process.terminated is False
    assert process.joins == [180]
    assert restored == []
