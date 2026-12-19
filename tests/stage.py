"""Sets the stage for full tests in the hidden session: robot user, sample files, real programs."""
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "src"), str(ROOT / "tests")]

from PIL import Image, ImageDraw  # noqa: E402
from robot import Robot  # noqa: E402

from pombagira.conductor import Conductor  # noqa: E402

assert "pomba-test" in os.environ.get("WAYLAND_DISPLAY", ""), "only run this through tests/headless.sh"
HOME = Path(os.environ["HOME"])
SHOTS = Path(os.environ.get("SHOTS", "/tmp/pomba-shots"))


def files():
    folder = HOME / "Pictures"
    (folder / "Trip").mkdir(parents=True, exist_ok=True)
    picture = Image.new("RGB", (800, 600), "#7ec8f2")
    draw = ImageDraw.Draw(picture)
    draw.rectangle((0, 380, 800, 600), fill="#f2d9a0")
    draw.ellipse((600, 60, 720, 180), fill="#ffd93b")
    picture.save(folder / "beach.jpg")
    return folder


def start(voice=True, mouse=True, say=print):
    """Returns (robot, conductor) with the sharing dialog approved, as the user does once."""
    SHOTS.mkdir(parents=True, exist_ok=True)
    subprocess.Popen([sys.executable, str(ROOT / "tests/web.py")], stderr=subprocess.DEVNULL)
    robot = Robot()
    robot.key("esc")
    time.sleep(0.5)
    robot.point_at(1280, 500)
    show = Conductor(say=say, voice=voice, mouse=mouse)
    if show.mouse:
        assert show.mouse.ready.wait(60), "the mouse model did not start"
    failure = []

    def share():
        try:
            show.hands.open(ask=True)
        except Exception as e:
            failure.append(e)

    t = threading.Thread(target=share)
    t.start()
    time.sleep(2.5)
    robot.approve_sharing()
    t.join(20)
    if failure:
        raise failure[0]
    if show.ears:
        assert show.ears.ready.wait(60), "the speech model did not start"
    if show.mouse:
        assert show.hands.wait_mouse(), "the mouse model did not get ready"
    show.grab()
    return robot, show
