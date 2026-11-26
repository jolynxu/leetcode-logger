import threading
import time

from lctool.alarms import Alarms


class Recorder:
    def __init__(self):
        self.calls, self.event = [], threading.Event()

    def __call__(self, title, body):
        self.calls.append((title, body))
        self.event.set()


def test_fires_once_at_time():
    rec = Recorder()
    a = Alarms(notify=rec)
    assert a.set("two-sum", time.time() + 0.05, "Attempt: time's up", "Stuck?")
    assert rec.event.wait(2)
    assert rec.calls == [("Attempt: time's up", "Stuck?")]
    assert a.pending() == []


def test_replace_and_cancel():
    rec = Recorder()
    a = Alarms(notify=rec)
    a.set("k", time.time() + 0.05, "old", "")
    a.set("k", time.time() + 0.1, "new", "")   # replaces the old one
    assert rec.event.wait(2)
    time.sleep(0.1)
    assert rec.calls == [("new", "")]

    rec2 = Recorder()
    b = Alarms(notify=rec2)
    b.set("k", time.time() + 0.05, "x", "")
    b.cancel("k")
    assert not rec2.event.wait(0.2)


def test_out_of_range_rejected():
    a = Alarms(notify=Recorder())
    assert not a.set("k", time.time() - 5, "past", "")
    assert not a.set("k", time.time() + 7 * 3600, "too far", "")
    assert a.pending() == []


def test_notifier_errors_are_swallowed():
    def boom(title, body):
        raise RuntimeError("no osascript")
    a = Alarms(notify=boom)
    a.set("k", time.time() + 0.01, "t", "b")
    time.sleep(0.1)
    assert a.pending() == []
