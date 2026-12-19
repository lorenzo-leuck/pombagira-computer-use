"""Drawing in a real program, KolourPaint. Needs its snap: sudo snap install kolourpaint

  DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/real_paint.py
"""
import os
import time

from app_tools import wait
from stage import HOME, ROOT, SHOTS, files, start

apps = os.path.join(os.environ["XDG_DATA_HOME"], "applications")
os.makedirs(apps, exist_ok=True)
with open(os.path.join(apps, "org.kde.kolourpaint.desktop"), "w") as f:
    f.write(f"[Desktop Entry]\nType=Application\nName=KolourPaint\nGenericName=Paint Program\nCategories=Qt;KDE;Graphics;2DGraphics;\n"
            f"Exec={ROOT}/tests/kolourpaint.sh\nStartupWMClass=org.kde.kolourpaint\n")
files()
robot, show = start(voice=False)
show.aliases["paint"] = "org.kde.kolourpaint.desktop"
try:
    wait(lambda: any("Kolour" in a["name"] for a in show.bridge.context()["apps"]), 12)
    for i, text in enumerate(os.environ.get("SAY", "open paint|draw a circle|draw another one just like it on its right side|"
                                            "now a red line under the circles|undo that|click on the eraser").split("|")):
        show.carry_out(text)
        time.sleep(1.5)
        robot.photo(str(SHOTS / f"kp-{i}.png"))
finally:
    show.close()
os._exit(0)
