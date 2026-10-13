"""The sequential job queue, with stand-in commands (no models)."""
import asyncio
import sys

from howl.jobqueue import CANCELLED, DONE, FAILED, QUEUED, RUNNING, JobQueue, media_files


def py(code: str):
    """A command factory that runs `code` as a python one-liner."""
    return lambda job: [sys.executable, "-u", "-c", code.replace("SRC", job.src.name)]


def run(coro):
    return asyncio.run(coro)


async def wait_done(q: JobQueue, timeout=15):
    await asyncio.wait_for(q._task, timeout)


def test_jobs_run_one_at_a_time_in_order_and_capture_output_and_result():
    async def go():
        seen = []
        q = JobQueue(py("import time; print('start SRC'); time.sleep(0.2); print('wrote /out/SRC.json (+md)')"),
                     on_change=lambda j: seen.append((j.src.name, j.status)))
        a, b = q.add("a.wav", None, "small", None), q.add("b.wav", None, "small", None)
        assert [j.status for j in q.jobs] == [QUEUED, QUEUED]
        q.start()
        q.start()                                              # starting twice must not run things twice
        await wait_done(q)
        assert [j.status for j in q.jobs] == [DONE, DONE]
        assert a.log == ["start a.wav", "wrote /out/a.wav.json (+md)"] and str(a.result) == "/out/a.wav.json"
        assert seen == [("a.wav", QUEUED), ("b.wav", QUEUED), ("a.wav", RUNNING), ("a.wav", DONE),
                        ("b.wav", RUNNING), ("b.wav", DONE)]                       # b started only after a finished
        assert a.finished <= b.started and a.elapsed > 0.15
    run(go())


def test_failure_is_recorded_and_the_queue_carries_on():
    async def go():
        q = JobQueue(py("import sys; print('boom'); sys.exit(0 if 'ok' in 'SRC' else 3)"))
        bad, good = q.add("bad.wav", None, "small", None), q.add("ok.wav", None, "small", None)
        q.start()
        await wait_done(q)
        assert (bad.status, bad.code, good.status) == (FAILED, 3, DONE) and bad.result is None
    run(go())


def test_cancel_current_marks_it_cancelled_and_moves_on():
    async def go():
        q = JobQueue(py("import time; print('working'); time.sleep(60) if 'slow' in 'SRC' else None"))
        slow, quick = q.add("slow.wav", None, "small", None), q.add("quick.wav", None, "small", None)
        q.start()
        for _ in range(100):
            if slow.log:
                break
            await asyncio.sleep(0.05)
        assert slow.status == RUNNING and q.cancel_current() is True
        await wait_done(q)
        assert (slow.status, quick.status) == (CANCELLED, DONE)
        assert q.cancel_current() is False                     # nothing running now
    run(go())


def test_add_while_running_is_picked_up_and_remove_rules():
    async def go():
        q = JobQueue(py("import time; time.sleep(0.3 if 'a.' in 'SRC' else 0)"))
        a = q.add("a.wav", None, "small", None)
        q.start()
        await asyncio.sleep(0.1)
        late = q.add("late.wav", None, "small", None)
        assert q.remove(a.id) is False                         # running: can't be removed
        dropped = q.add("dropped.wav", None, "small", None)
        assert q.remove(dropped.id) is True and q.get(dropped.id) is None
        await wait_done(q)
        assert (a.status, late.status) == (DONE, DONE) and q.remove(a.id) is True       # finished ones can go
        assert q.remove(12345) is False
    run(go())


def test_unstartable_command_fails_the_job_not_the_queue():
    async def go():
        q = JobQueue(lambda job: ["/definitely/not/a/program"])
        j, k = q.add("a.wav", None, "small", None), q.add("b.wav", None, "small", None)
        q.start()
        await wait_done(q)
        assert j.status == k.status == FAILED and "could not start" in j.log[0]
    run(go())


def test_stop_terminates_the_child_and_leaves_queued_jobs_alone():
    async def go():
        q = JobQueue(py("import time; print('x'); time.sleep(60)"))
        first, second = q.add("a.wav", None, "small", None), q.add("b.wav", None, "small", None)
        q.start()
        for _ in range(100):
            if first.log:
                break
            await asyncio.sleep(0.05)
        proc = q._proc
        q.stop()
        await asyncio.sleep(0.5)
        assert proc.returncode is not None and second.status == QUEUED and not q.running
    run(go())


def test_media_files_picks_audio_and_video_only(tmp_path):
    for n in ("b.MP4", "a.wav", "notes.txt", "c.json", "d.m4a"):
        (tmp_path / n).write_text("x")
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "e.mp4").write_text("x")
    assert [p.name for p in media_files(tmp_path)] == ["a.wav", "b.MP4", "d.m4a"]


def test_after_hook_runs_only_for_finished_jobs_and_before_the_next_one_starts():
    async def go():
        order = []

        async def after(job):
            order.append(("after", job.src.name, job.status))
            await asyncio.sleep(0.2)                         # slow follow-up: the next job must wait for it
            order.append(("after-done", job.src.name))

        q = JobQueue(py("import sys; sys.exit(0 if 'ok' in 'SRC' else 1)"),
                     on_change=lambda j: order.append(("start", j.src.name)) if j.status == RUNNING else None, after=after)
        q.add("ok1.wav", None, "small", None)
        q.add("bad.wav", None, "small", None)
        q.add("ok2.wav", None, "small", None)
        q.start()
        await wait_done(q)
        assert order == [("start", "ok1.wav"), ("after", "ok1.wav", DONE), ("after-done", "ok1.wav"),
                         ("start", "bad.wav"),                           # failed: no follow-up
                         ("start", "ok2.wav"), ("after", "ok2.wav", DONE), ("after-done", "ok2.wav")]
    run(go())


def test_a_failing_after_hook_is_logged_and_the_queue_carries_on():
    async def go():
        async def after(job):
            raise RuntimeError("boom")

        q = JobQueue(py("print('ok')"), after=after)
        a, b = q.add("a.wav", None, "small", None), q.add("b.wav", None, "small", None)
        q.start()
        await wait_done(q)
        assert (a.status, b.status) == (DONE, DONE) and "follow-up failed: RuntimeError: boom" in a.log[-1]
    run(go())


def test_jobs_carry_their_profile_and_title():
    q = JobQueue(py("pass"))
    plain, exported = q.add("a.wav", None, "small", None), q.add("b.wav", None, "small", None, "meetings", "Team sync")
    assert (plain.profile, plain.title, plain.export) == (None, None, "")
    assert (exported.profile, exported.title, exported.export) == ("meetings", "Team sync", "")
