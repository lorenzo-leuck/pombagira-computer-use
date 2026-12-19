import threading

import pytest

from pombagira.conductor import Conductor, verdict


@pytest.mark.parametrize("text, answer", [
    ("Yes.", True), ("Sim.", True), ("sim, pode fechar", True), ("Yes, please", True), ("Confirmo", True),
    ("No.", False), ("Não", False), ("não, abre o navegador", False), ("Don't", False),
    ("yes but not now", None), ("sim mas espera", None), ("open the browser", None), ("", None),
    ("yes and then he told me that everything was fine", None), ("eu disse sim", None), ("OK", None)])
def test_only_a_plain_yes_is_a_yes(text, answer):
    assert verdict(text) is answer


def asking(partial=""):
    c = Conductor.__new__(Conductor)
    c.state, c.aliases, c.early, c.early_jobs = threading.RLock(), {}, None, []
    c.asking, c.answer, c.unrelated, c.say = threading.Event(), False, bool(partial), lambda text: None
    c.requests = __import__("queue").Queue()
    return c


def test_yes_allows_and_is_not_a_request():
    c = asking()
    c.sentence("Sim.")
    assert c.answer and c.asking.is_set() and c.requests.empty()


def test_a_sentence_begun_before_the_question_is_no_answer():
    c = asking(partial="yes")
    c.sentence("Yes.")
    assert not c.asking.is_set()
    c.sentence("Yes.")
    assert c.asking.is_set() and c.answer


def test_no_with_another_wish():
    c = asking()
    c.sentence("não, em vez disso abre o navegador")
    assert c.asking.is_set() and not c.answer and c.requests.qsize() == 1
