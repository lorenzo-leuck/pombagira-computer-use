"""Command line: pomba "open text and the browser, text on the left, browser on the right" """

import argparse
import json
import os
import sys
import time
from pathlib import Path

from dexter_client.errors import PermissionMissing

from . import config
from .apps import Ambiguous, NotFound, normalize, resolve
from .bridge import BridgeError, BridgeMissing, NotAllowed, connect
from .commands import NotUnderstood
from .hands import HandsError
from .runner import describe, plan, run

ALIASES = Path(os.environ.get("XDG_CONFIG_HOME") or Path.home() / ".config") / "pombagira" / "aliases.json"


CONSENT = ("From a terminal, GNOME asks first: press Super+Enter when the pill asks, within 20 seconds. "
           "Pombagira's own play button and Super+I need no question.")


def load_aliases():
    try:
        return json.loads(ALIASES.read_text())
    except FileNotFoundError:
        return {}


def save_alias(word, app_id):
    aliases = load_aliases() | {normalize(word): app_id}
    config.write_private(ALIASES, json.dumps(aliases, indent=2, ensure_ascii=False) + "\n")


def choose(error):
    """Asks once which app was meant, and remembers it."""
    if not sys.stdin.isatty():
        print(f'"{error.query}" could be: ' + ", ".join(a["name"] for a in error.apps))
        return False
    print(f'Which one is "{error.query}"?')
    for i, app in enumerate(error.apps, 1):
        print(f"  {i}. {app['name']}")
    answer = input("Number (Enter to cancel): ").strip()
    if not (answer.isdigit() and 1 <= int(answer) <= len(error.apps)):
        return False
    save_alias(error.query, error.apps[int(answer) - 1]["id"])
    return True


def handle(bridge, text, dry_run=False, assume_yes=False):
    begin = time.perf_counter()
    context = bridge.context()
    try:
        steps = plan(text, context, load_aliases())
    except NotUnderstood as e:
        print(f'I did not understand "{e}". Nothing was done.')
        return False
    except NotFound as e:
        print(f'I found no app for "{e}". Nothing was done.')
        return False
    except Ambiguous as e:
        return choose(e) and handle(bridge, text, dry_run, assume_yes)
    thinking = (time.perf_counter() - begin) * 1000
    if dry_run:
        for step in steps:
            print(f"  {describe(step)}")
        print(f"understood in {thinking:.0f} ms, nothing was done")
        return True
    closing = [s.app["name"] for s in steps if s.act == "close"]
    if closing and not assume_yes:
        if not sys.stdin.isatty() or input(f"Close {', '.join(closing)}? [y/N] ").strip().lower() not in ("y", "yes", "s", "sim"):
            print("Nothing was done.")
            return False
    results, seconds = run(bridge, steps, context)
    for step, ok, note in results:
        print(f"  {'ok ' if ok else 'FAILED'} {describe(step)}: {note}")
    print(f"understood in {thinking:.0f} ms, finished in {seconds * 1000:.0f} ms")
    return all(ok for _, ok, _ in results)


def perform(words, talk):
    """`talk` listens until Ctrl+C. `do` carries out one typed request with the same machinery."""
    from .conductor import Conductor
    settings = config.load()
    connect(claim=False).close()    # finds an old extension before anything starts
    print("Starting… (the first time, GNOME asks to share the screen: turn on \"Allow Remote Interaction\", "
          "pick the monitor, press Share)")
    print("GNOME asks before a terminal command may control the desktop: press Super+Enter.")
    show = Conductor(settings, load_aliases(), voice=talk)
    try:
        show.hands.open(ask=True)
        if show.mouse:
            if not show.hands.wait_mouse():
                print("The mouse model did not start, so mouse movements will not work.")
        if not talk:
            return 0 if show.carry_out(" ".join(words))[0] else 1
        if not show.ears.ready.wait(120):
            print("Error: the speech model did not start", file=sys.stderr)
            return 1
        show.grab()
        if not show.agent.brain.available:
            print("No API key found: only opening, placing and closing apps will work.")
        key = settings["talk_key"].replace("<", "").replace(">", "+")
        print(f"Ready. Press {key} and talk. {key} again stops listening, Esc stops everything, Ctrl+C quits.")
        show.show("done", f"Ready. Press {key} and talk")
        while True:
            time.sleep(3600)
    except (PermissionMissing, HandsError) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    finally:
        show.close()


def main():
    if sys.argv[1:2] in (["talk"], ["do"]):
        try:
            return perform(sys.argv[2:], sys.argv[1] == "talk")
        except NotAllowed as e:
            print(f"Error: {e}. {CONSENT}", file=sys.stderr)
            return 2
        except BridgeMissing as e:
            print(f"Error: {e}. Run scripts/install-extension.sh, then log out and back in.", file=sys.stderr)
            return 2
        except BridgeError as e:
            if "UnknownMethod" in str(e) or "No such method" in str(e):
                e = "the old version of the GNOME extension is loaded. Log out and back in to load the new one"
            print(f"Error: {e}.", file=sys.stderr)
            return 2
        except KeyboardInterrupt:
            print()
            return 0
    parser = argparse.ArgumentParser(prog="pomba", description="Control your desktop in plain English or Portuguese.",
                                     epilog="pomba talk: control it by voice.   pomba do 'REQUEST': one typed request, with AI.")
    parser.add_argument("command", nargs="*", help='for example: open text on the left, browser on the right')
    parser.add_argument("--dry-run", action="store_true", help="show what would happen")
    parser.add_argument("--yes", action="store_true", help="do not ask before closing windows")
    parser.add_argument("--context", action="store_true", help="print what the desktop reports, as JSON")
    parser.add_argument("--teach", nargs=2, metavar=("WORD", "APP"), help='for example: --teach editor zed')
    args = parser.parse_args()
    bridge = None
    try:
        print("GNOME asks before a terminal command may control the desktop: press Super+Enter.", file=sys.stderr)
        bridge = connect()
        if args.context:
            print(json.dumps(bridge.context(), indent=2, ensure_ascii=False))
            return 0
        if args.teach:
            app = resolve(args.teach[1], bridge.context())
            save_alias(args.teach[0], app["id"])
            print(f'"{args.teach[0]}" now means {app["name"]}.')
            return 0
        if args.command:
            return 0 if handle(bridge, " ".join(args.command), args.dry_run, args.yes) else 1
        print("Type a command, or press Ctrl+D to leave.")
        while True:
            try:
                text = input("> ").strip()
            except EOFError:
                print()
                return 0
            if text:
                try:
                    handle(bridge, text, args.dry_run, args.yes)
                except BridgeError as e:
                    print(f"Error: {e}")
    except BridgeMissing as e:
        print(f"Error: {e}. Run scripts/install-extension.sh, then log out and back in.", file=sys.stderr)
        return 2
    except NotAllowed as e:
        print(f"Error: {e}. {CONSENT}", file=sys.stderr)
        return 2
    except (BridgeError, NotFound, Ambiguous) as e:
        print(f"Error: {e}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print()
        return 130
    finally:
        if bridge:
            bridge.close()


if __name__ == "__main__":
    sys.exit(main())
