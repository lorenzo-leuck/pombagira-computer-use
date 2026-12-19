"""Copying text from a web page and pasting it in the text editor.

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/copy_paste.py [--pt]
"""
import subprocess
import sys
import time

from app_tools import check, done, wait
from stage import ROOT, SHOTS, files, start

HEADLINE = "Trans activists protest at the Harry Potter premiere in London"
FIRST = ("Dozens of activists gathered outside the Royal Festival Hall on Tuesday evening, holding signs and chanting "
         "as guests arrived for the premiere of the new television series.")
SECOND = "Organisers said the protest was peaceful. Police reported no arrests, and the event started twenty minutes late."
files()
subprocess.Popen([sys.executable, str(ROOT / "tests/web.py")], stderr=subprocess.DEVNULL)
robot, show = start(voice=False)
show.agent.ask = lambda question: True


def clipboard():
    out = subprocess.run(["wl-paste", "--no-newline"], capture_output=True, text=True, timeout=3).stdout
    return " ".join(out.split())


def editor():
    window = next((w for w in show.bridge.context()["windows"] if w["app"] == "org.gnome.TextEditor.desktop"), None)
    return " ".join((show.eyes.read(window) or "").split()) if window else ""


PT = {"open the text editor": "abre o editor de texto",
      "open the browser and go to news.example.com/article": "abre o navegador e entra em news.example.com/article",
      "copy the headline": "copia a manchete", "copy the first paragraph": "copia o primeiro parágrafo",
      "paste it in the text editor": "cola no editor de texto",
      "now copy the second paragraph from the browser and paste it in the text editor too":
          "agora copia o segundo parágrafo do navegador e cola no editor de texto também",
      "go back to the browser and copy the title of the first related article":
          "volta pro navegador e copia o título da primeira matéria relacionada"}


def say(text):
    text = PT[text] if "--pt" in sys.argv else text
    ok, words = show.carry_out(text)
    time.sleep(0.5)
    return words


try:
    say("open the text editor")
    say("open the browser and go to news.example.com/article")
    time.sleep(2)
    say("copy the headline")
    check(f"the headline is copied: {clipboard()!r}", clipboard() == HEADLINE)
    say("copy the first paragraph")
    check(f"a paragraph is copied: {clipboard()[:60]!r}…", clipboard() == FIRST)
    say("paste it in the text editor")
    check(f"and pasted in the text editor: {editor()[:60]!r}…", FIRST in editor())
    robot.photo(str(SHOTS / "copy-1.png"))
    say("now copy the second paragraph from the browser and paste it in the text editor too")
    check(f"copy and paste in one request: {editor()[-60:]!r}", SECOND in editor() and FIRST in editor())
    say("go back to the browser and copy the title of the first related article")
    check(f"the text of a link is copied: {clipboard()!r}", clipboard() == "Fans queue overnight for tickets")
    robot.photo(str(SHOTS / "copy-2.png"))
finally:
    show.close()
done()
