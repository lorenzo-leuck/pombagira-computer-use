from pombagira.target import locate

WORDS = [(w, i * 50, 0, 40, 20) for i, w in enumerate(
    "Home World Trans activists protest at the Harry Potter premiere in London By Maria Lopes "
    "Dozens of activists gathered outside the Royal Festival Hall on Tuesday evening.".split())]


def test_from_first_to_last_words():
    assert locate(WORDS, "Trans activists protest", "premiere in London") == (2, 11)


def test_small_reading_mistakes_are_forgiven():
    assert locate(WORDS, "Trans actvists protest", "in Lond0n") == (2, 11)


def test_a_short_text_given_whole():
    assert locate(WORDS, "Maria Lopes") == (13, 14)


def test_what_is_not_there_is_said():
    assert "not on the screen" in locate(WORDS, "Weather in Recife")
    assert "not on the screen" in locate(WORDS, "Trans activists", "eight episodes")
    assert "more than one place" in locate(WORDS, "activists")


def test_only_some_requests_paste():
    from pombagira.agent import PASTING
    for request in ("copy the headline", "copia a manchete", "copy the first paragraph", "copia o primeiro parágrafo"):
        assert not PASTING.search(request), request
    for request in ("paste it in the text editor", "cola no editor de texto", "copy the title to the text editor",
                    "copia o parágrafo pro editor", "put it in Sublime", "copia e cola no documento"):
        assert PASTING.search(request), request


def test_words_glued_by_ocr_still_start_where_the_sentence_starts():
    # "A física" read as one word right after the heading: the copy must not begin at the heading
    words = [(w, 0, 0, 0, 0) for w in "Física Quântica Afísica quântica nasceu em 1900, quando Max Planck propôs".split()]
    assert locate(words, "A física quântica nasceu em 1900", "Max Planck propôs") == (2, 10)
