# Contributing to Pombagira

Thank you for helping. Pombagira is a voice assistant that controls a GNOME desktop: it opens and arranges apps, types,
clicks and reads the screen. Because it can act on someone's computer, safety and clear behaviour matter more here
than new features.

## What fits

- Things a person says that Pombagira gets wrong: a misheard word, a command it refuses, an app it cannot find.
- Accessibility: people who use it because a mouse or keyboard is hard for them come first.
- New languages, settings it knows (`data/settings.json`) and tips about apps (`data/tips.json`).
- Speed, cost and reliability: fewer model calls, steps that recover instead of failing.

Not a fit: anything that lets other programs or web pages drive it, or that weakens the rules in the README's
Security section. If you are not sure, open an issue first and describe the idea; it saves work on both sides.

## Getting started

You need Linux with GNOME Shell on Wayland (the versions listed in the extension's `metadata.json`) and Python 3
with its venv module (`python3-venv` on Ubuntu). The project runs on Python 3.13: `scripts/setup.sh` downloads it into
`.venvs/python` when the system has another version.
An NVIDIA card is optional: without one, speech runs on the processor and the mouse model is left out.

    scripts/setup.sh               # the Python environments in .venvs/ and Dexter in vendor/; no sudo
    scripts/install-extension.sh   # the GNOME extension and the app icon; log out and back in once after it
    scripts/pomba                  # the app

The models (speech and mouse) are downloaded from the app, or with `scripts/download-models.sh`. Everything stays in
the project folder, so a clone you delete leaves nothing behind except `~/.config/pombagira` and the extension.

## Tests

    .venvs/app/bin/python -m pytest

These run in seconds with no desktop, no models and no network, and the CI runs them on every pull request. Please
add a test with each change: most of them are a sentence in, the steps out (see `tests/test_commands.py`).

Changes to how it sees, clicks or uses the desktop need the slower tests that run a hidden GNOME session with your
real models (the list is in the README, under Tests). Run the ones close to what you changed, and say which in the
pull request. They never touch your own desktop.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Keep one topic per pull request. Small ones are reviewed faster.
3. Follow the code around you: short functions, plain names, a docstring or comment that says *why*. User-facing
   text exists in English and Portuguese (`tr(en, pt)` in the window, `data/languages/` for words it understands).
4. The GNOME extension's version lives in three places: `metadata.json`, `VERSION` in `extension.js` and
   `VERSION` in `src/pombagira/bridge.py`. Raise all three when the extension changes how it talks to the app;
   `python3 scripts/check-versions.py` checks them, and so does the CI.
5. Open the pull request and describe what changed, why, and how you tested it.

The first pull request of a new contributor waits for a maintainer to approve its CI run; that is GitHub's default for
public repositories.

A maintainer may ask Claude to review your pull request (the `claude-review` label). Its review is a set of comments,
following `REVIEW.md`: it never approves or merges. The maintainer decides, and big changes of direction (another language, framework or
architecture, a new dependency) need an issue they agreed to before the code.

## Security

Do not open a public issue for a security problem. Report it privately with GitHub's **Report a vulnerability**
button on the Security tab; [SECURITY.md](SECURITY.md) says what counts. Pull requests that touch the GNOME extension, `hands.py`, `gate.py`, the scripts or
anything that downloads files are reviewed with extra care, and may take longer.

## Licence

By contributing, you agree that your work is released under the [MIT License](LICENSE).
