"""Other programs of the same user must not be able to drive Pombagira, or to borrow what it was given."""
import os
import socket
import subprocess
import sys

import pytest
from jeepney.low_level import HeaderFields, parse_signature

from pombagira import bridge as bridge_module
from pombagira import config
from pombagira.bridge import Bridge, BridgeError
from pombagira.hands import SealedTokens, _tuples, listener_of, owns_socket


class FakeStore:
    """The portal's permission store: what any program of this user could list."""

    def __init__(self, entries=None):
        self.entries = dict(entries or {})

    def take_out(self, token):
        if token not in self.entries:
            return None
        return {"token": token, "permissions": {config.APP_ID: ["yes"]}, "data": self.entries.pop(token)}

    def put_back(self, entry):
        self.entries[entry["token"]] = entry["data"]


class FakeBridge:
    def __init__(self, kept=None):
        self.kept = kept

    def keep(self, secret):
        self.kept = secret

    def take(self):
        kept, self.kept = self.kept, None
        return kept


def test_the_permission_is_listed_only_while_the_portal_reads_it():
    store, shell = FakeStore({"first": "data1"}), FakeBridge()
    tokens = SealedTokens(shell, store=store)
    tokens.replace("first")                     # GNOME just answered Share
    assert store.entries == {} and "first" in shell.kept
    assert tokens.load() == "first"
    tokens.unseal()                             # the portal is about to read it
    assert store.entries == {"first": "data1"}
    del store.entries["first"]                  # the portal used it and gave a new one
    store.entries["second"] = "data2"
    tokens.replace("second")
    tokens.seal()
    assert store.entries == {} and tokens.load() == "second"


def test_a_failed_start_does_not_leave_it_listed():
    store = FakeStore({"t": "d"})
    tokens = SealedTokens(store=store)
    tokens.replace("t")
    tokens.unseal()
    tokens.seal()                               # the portal refused or the person cancelled
    assert store.entries == {} and tokens.load() == "t"


def test_the_next_start_takes_it_back_from_gnome_shell():
    store, shell = FakeStore({"t": "d"}), FakeBridge()
    SealedTokens(shell, store=store).replace("t")
    later = SealedTokens(shell, store=store)    # a new engine, after Super+I
    assert later.load() == "t"
    later.forget()                              # the play button always asks again
    assert later.load() is None and shell.kept == ""


def test_the_store_data_goes_back_with_its_d_bus_types():
    import json
    data = ("(suv)", ("GNOME", 1, ("(xxuba(uuv))", (17975, 17975, 3, False, [(0, 1, ("s", "AOC:22B35"))]))))
    body = ("remote-desktop", True, "t", {config.APP_ID: ["yes"]}, json.loads(json.dumps(data)))
    assert _tuples(parse_signature(list("(sbsa{sas}v)")), body)[4] == data


def test_the_mouse_model_port_must_belong_to_the_model():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        s.listen()
        port = s.getsockname()[1]
        inode = listener_of(port)
        assert inode and owns_socket(os.getpid(), inode)
        child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(5)"])
        try:
            assert not owns_socket(child.pid, inode)
        finally:
            child.kill()
            child.wait()


def test_no_other_program_can_write_into_a_helper_through_proc():
    ours, theirs = config.wire()
    child = subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.readline()"], stdin=theirs)
    theirs.close()
    try:
        with pytest.raises(OSError):
            open(f"/proc/{child.pid}/fd/0", "w")
    finally:
        ours.close()
        child.wait(5)


class Message:
    def __init__(self, sender, body):
        self.header = type("Header", (), {"fields": {HeaderFields.sender: sender}})()
        self.body = body


def test_a_shortcut_counts_only_when_gnome_shell_sent_it():
    b = Bridge.__new__(Bridge)
    b.owner = ":1.42"
    assert b.is_shell(Message(":1.42", ("<Super>Return",)))
    assert not b.is_shell(Message(":1.666", ("<Super>Return",)))    # anyone can send a look-alike signal
    b.owner = None
    assert not b.is_shell(Message(None, ("<Super>Return",)))


def test_the_bridge_must_be_gnome_shell(monkeypatch):
    b = Bridge.__new__(Bridge)
    answers = {"GetNameOwner": ":1.666", "GetConnectionUnixProcessID": 4242}
    monkeypatch.setattr(b, "_bus", lambda method, *_: answers[method], raising=False)
    monkeypatch.setattr(bridge_module, "shell_pid", lambda pid: pid == 1000)
    with pytest.raises(BridgeError, match="another program"):
        b.attach(claim=False)
    assert getattr(b, "owner", None) is None


def test_this_process_is_not_gnome_shell():
    assert not bridge_module.shell_pid(os.getpid())
