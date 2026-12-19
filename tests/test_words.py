"""Words in each language, read from data/languages."""
import json

from pombagira import words
from pombagira.agent import PASTING
from pombagira.apps import normalize
from pombagira.gate import Gate


def test_every_language_has_every_key():
    files = sorted(words.FOLDER.glob("*.json"))
    keys = [set(json.loads(f.read_text())) for f in files]
    assert len(files) >= 3 and all(k == keys[0] for k in keys), [f.name for f in files]
    readme = (words.FOLDER / "README.md").read_text()
    assert all(f"`{k}`" in readme for k in keys[0])


def test_risky_buttons_ask_first_in_each_language():
    gate = Gate()
    for label in ("Send", "Enviar", "Excluir conta", "Eliminar cuenta", "Finalizar compra", "Log out", "Cerrar sesión"):
        assert gate.review("click", label, None), label
    for label in ("Bold", "Negrito", "Abrir", "Guardar como borrador"[:6]):
        assert gate.review("click", label, None) is None, label


def test_stars_match_any_ending():
    assert words.has("remember", "lembre que eu gosto de café")
    assert words.has("remember", "recuérdame que prefiero el modo oscuro")
    assert words.has("forget", "apague o que você lembrava")
    assert not words.has("forget", "apague o parágrafo")


def test_copy_alone_does_not_ask_to_paste():
    for request in ("copia a nota", "copy the title", "copia el título", "copia o endereço"):
        assert not PASTING.search(normalize(request)), request
    for request in ("pega el título en el editor", "copia e cola no editor", "copy it into the document"):
        assert PASTING.search(normalize(request)), request


def test_which_language_a_request_is_in():
    assert words.language("abre a calculadora") == "Portuguese (Brazil)"       # "a" is not only English
    assert words.language("open the calculator") == "English"
    assert words.language("abre la calculadora y busca gatos") == "Spanish"
    assert words.language("42") is None
