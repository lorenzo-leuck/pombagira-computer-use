"""Saving the windows as they are now, and bringing them back with no model."""
import pytest

from pombagira import layout, routines
from pombagira.runner import plan
from test_commands import APPS, CONTEXT

# GNOME lists the right screen first: the routine must still call the left one screen 1.
LEFT, RIGHT = {"x": 0, "y": 0, "w": 1920, "h": 1080}, {"x": 1920, "y": 0, "w": 2560, "h": 1440}


def window(app, monitor, x, y, w, h, minimized=False):
    return {"id": hash((app, x, y)), "app": app + ".desktop", "title": "", "monitor": monitor, "minimized": minimized,
            "rect": {"x": x, "y": y, "w": w, "h": h}}


def desk(*windows):
    return {**CONTEXT, "monitors": [RIGHT, LEFT], "windows": list(windows)}


@pytest.fixture(autouse=True)
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(routines, "FILE", tmp_path / "routines.json")


@pytest.mark.parametrize("text, name", [
    ("salva esse layout como trabalho", "trabalho"), ("Salva o layout atual como layout 1", "layout 1"),
    ("guarda o arranjo das janelas com o nome de estudo", "estudo"), ("save this layout as work", "work"),
    ("save the current window layout as coding", "coding"),
    ("salva o arquivo como trabalho", None), ("save this as a routine called mornings", None),
])
def test_the_sentence_that_saves_a_layout(text, name):
    assert layout.asked(text) == name


def test_where_a_window_is_on_its_screen():
    assert layout.side({"x": 0, "y": 32, "w": 1920, "h": 1048}, LEFT) == "full"
    assert layout.side({"x": 0, "y": 32, "w": 960, "h": 1048}, LEFT) == "left"
    assert layout.side({"x": 1920 + 1280, "y": 32, "w": 1280, "h": 1408}, RIGHT) == "right"
    assert layout.side({"x": 300, "y": 200, "w": 800, "h": 600}, LEFT) is None


def test_the_windows_become_sentences_that_bring_them_back():
    context = desk(
        window("vivaldi_vivaldi-stable", 0, 1920, 32, 2560, 1408),          # right screen, full
        window("code-insiders", 1, 0, 32, 960, 1048),                       # left screen, left half
        window("org.gnome.Terminal", 1, 960, 32, 960, 1048),                # left screen, right half
        window("vivaldi_vivaldi-stable", 1, 300, 200, 800, 600),            # a second browser window, free
        window("org.gnome.Calculator", 1, 0, 0, 300, 400, minimized=True),  # minimized: not part of the layout
    )
    pt, left_out = layout.sentences(context, pt=True)
    assert left_out == []
    assert pt == ["abre o Visual Studio Code - Insiders na tela 1 na esquerda",
                  "abre o Vivaldi na tela 1",
                  "abre o Terminal na tela 1 na direita",
                  "abre uma nova janela do Vivaldi na tela 2 em tela cheia"]
    en, _ = layout.sentences(context, pt=False)
    assert en[-1] == "open a new Vivaldi window on screen 2 full screen"
    steps = [s for sentence in pt for s in plan(sentence, context)]
    assert [(s.app["id"].split(".desktop")[0], s.screen, s.slot, s.new_window) for s in steps] == [
        ("code-insiders", 1, "left", False), ("vivaldi_vivaldi-stable", 1, None, False),
        ("org.gnome.Terminal", 1, "right", False), ("vivaldi_vivaldi-stable", 2, "full", True)]


def test_an_app_whose_name_would_open_something_else_is_left_out():
    apps = APPS + [{"id": "photos.desktop", "name": "Fotos e Vídeos", "original": "Fotos e Vídeos", "generic": "",
                    "keywords": [], "categories": [], "dock": -1, "usage": -1, "running": True}]
    context = {**desk(window("photos", 1, 0, 32, 1920, 1048), window("vlc", 1, 0, 32, 1920, 1048)), "apps": apps}
    sentences, left_out = layout.sentences(context, pt=True)
    assert left_out == ["Fotos e Vídeos"]          # " e " would split it in two
    assert sentences == ["abre o VLC media player na tela 1 em tela cheia"]


def test_saved_and_run_again_by_name():
    context = desk(window("code-insiders", 1, 0, 32, 1920, 1048), window("vivaldi_vivaldi-stable", 0, 1920, 32, 2560, 1408))
    said = layout.save("trabalho", context, pt=True)
    assert said == 'Layout "trabalho" salvo, com 2 janelas. Para voltar a ele, diga: roda o layout trabalho.'
    for request in ("roda o layout trabalho", "roda a rotina trabalho", "run the layout trabalho"):
        assert routines.steps_of(request) == ["abre o Visual Studio Code - Insiders na tela 1 em tela cheia",
                                              "abre o Vivaldi na tela 2 em tela cheia"], request
    layout.save("Trabalho", desk(window("vlc", 1, 0, 32, 1920, 1048)), pt=True)     # the same name replaces it
    assert routines.load() == {"Trabalho": ["abre o VLC media player na tela 1 em tela cheia"]}
    assert layout.save("vazio", desk(), pt=True) == "Não há janelas abertas para salvar."


def test_the_app_can_delete_a_routine():
    routines.keep("estudo", ["abre o navegador"])
    assert routines.remove("Estudo") == "estudo"
    assert routines.remove("estudo") is None
    assert routines.load() == {}
