# Contributing to Pombagira

Thank you for your interest in contributing. Pombagira is a voice assistant that controls a Linux desktop: it opens and
arranges apps, types, clicks and reads the screen. Because it acts on a person's computer, safety and predictable
behaviour take priority over new features.

- [Roadmap](#roadmap)
- [What fits](#what-fits)
- [Getting started](#getting-started)
- [Tests](#tests)
- [Making a change](#making-a-change)

## Roadmap

Phase 1 makes Pombagira reliable, first on GNOME and then on other Linux desktops. Phase 2 makes it run entirely on the
user's computer.

| | Step | Goal |
|---|---|---|
| **Phase 1** | [1. Speed and GNOME compatibility](#1-speed-and-gnome-compatibility) | Pombagira responds quickly, keeps up when the user changes their mind, and runs smoothly on Ubuntu with GNOME |
| | [2. Evaluation suite and bug bash](#2-evaluation-suite-and-bug-bash) | One command measures how reliable each feature is, and the known failures are fixed |
| | [3. Other Linux desktops](#3-other-linux-desktops) | Pombagira passes the same tests on other popular distributions and desktops |
| **Phase 2** | [100% local](#phase-2-100-local) | Pombagira runs entirely on the user's computer, with fewer resources than it needs today |

Contributions to any step are welcome. Until step 2 is complete, fixes for Ubuntu with GNOME have priority over support
for new systems.

**Other languages.** Pombagira is tested in English and Brazilian Portuguese, but in principle it also works in other
languages: the speech model recognizes 32 of them, and the planner understands many more. Improvements for other
languages are encouraged at any step, for example:

- a file in `data/languages/`, as Spanish already has, with the language's common words and its words for risky buttons,
  such as "delete" or "buy", so that Pombagira asks before clicking them;
- screen reading (OCR) in that language, which today reads only English and Portuguese (`target.py`);
- the window's texts, which today exist only in English and Portuguese (`tr()` in `window.py`);
- test sentences in that language, to find the requests that it gets wrong.

### Phase 1: make it reliable

#### 1. Speed and GNOME compatibility

Development happens on Ubuntu with GNOME, so this is the first platform to get right. The work has two parts.

**Coordination between the models and the code.** A request goes through three models (speech recognition, the planner
and mouse control) and the code that connects them. Today this chain is slow in places.
Pombagira already accepts a change of mind while it works, and repeats simple requests without the planner (`add()` in
`agent.py` and `learned.py`). Contributions could shorten the path from speech to action, run steps in parallel where
possible, interrupt a step that has already started, and learn more kinds of requests safely.

**Compatibility with Ubuntu and GNOME.** Pombagira works with GNOME Shell, its screen sharing and remote desktop services,
and the apps installed on the system. Each of these has its own behaviour and changes between versions, and there are
rough edges where Pombagira and GNOME could fit together better. Some found so far:

- GNOME's screen sharing window appears every time the user presses play, even after they tick *Remember This Selection*.
- GNOME loads new extensions only at login. In the session Pombagira was installed in, Window Control stands in for ours
  (`standin.py`), without the shortcuts and the floating bar.
- New user accounts behave differently, with another default browser and first-run pages.
- Firefox, Ubuntu's default browser, does not work as well as Chrome.
- Some messages do not say clearly what happened and what the user can do next.

#### 2. Evaluation suite and bug bash

**Evaluation suite.** The [current tests](#tests) catch regressions, but they do not measure reliability. Each one is a
separate script that reports only pass or fail, and the web pages they use are simpler than real ones. The evaluation
suite should:

- run with one command on any supported computer and produce a report;
- score each feature (apps, web, copy and paste, drawing, files, confirmations) and record its time and cost, so that
  versions and planners can be compared;
- run each case several times, because the same model can give different answers to the same request;
- define cases as data (the sentence, the initial state of the desktop and the expected result), so that adding one
  requires no code;
- include pages with the structure of real websites, with ads, AI overviews, cookie notices and pop-ups;
- cover several browsers, languages and accents;
- wait for windows to be ready instead of pausing for a fixed time.

Cases must check the actual result, such as the file on disk or the text in the clipboard, and not what Pombagira reports.
Their sentences must not appear in the planner's prompt or examples, because that would invalidate the score.

**Bug bash.** Once the suite exists, each failure found should be added as a case and then fixed. Known problems:

- "Click the first link" can fail on a results page that starts with an AI overview.
- Searching, copying and pasting are unreliable in Firefox on a new account.
- A "yes" or "no" said on its own is sometimes not recognized.
- A pause in the middle of a request can split it into two requests.

You can also help by reporting problems. Open an issue with the sentence you said, what happened, and the last lines of
`~/.config/pombagira/runs.log`. Remove any private information first.

#### 3. Other Linux desktops

This step starts once Pombagira is reliable on Ubuntu with GNOME. The planned order is:

1. **Other distributions with GNOME**, such as Fedora and Debian. Most of this work is packaging.
2. **[Omarchy](https://omarchy.org)**, which is based on Arch Linux and Hyprland.
3. **KDE Plasma**, for example on Kubuntu and Fedora KDE.

These parts depend on GNOME today:

| Part | On GNOME | On another desktop |
|---|---|---|
| Windows, shortcuts and the floating bar | GNOME Shell extension, through `bridge.py` | that desktop's API for controlling windows |
| Screen capture, mouse and keyboard | remote desktop portal, through Dexter's client (`hands.py`) | the same portal, if that desktop supports it |
| Detecting that the user touched the mouse or keyboard | Mutter's idle monitor (`hands.py`) | an equivalent signal |
| Settings and the save window | `gsettings` and GTK's save window | that desktop's equivalents |
| Installation | apt and the `.deb` package | that distribution's package format |

The first task is to move this code behind a common interface, with GNOME as its first implementation. Every port must
follow the same [security rules](README.md#security). In particular, it must be able to verify that a person, and not
another program, started Pombagira. Please open an issue before starting a port.

### Phase 2: 100% local

Speech recognition and mouse control already run on the user's computer. The planner, GPT-6 Luna, runs in the cloud.
The goal of this phase is to run everything locally, so that no data leaves the computer and requests cost nothing, and
at the same time to need fewer resources than Pombagira needs today.

**Today these two goals pull in opposite directions.** The speech and mouse models use about 6 GB of video memory. The
local planners we tested need another 6 to 7 GB, which roughly doubles what Pombagira needs, and they passed at most 18
of 33 checks, while the cloud model passed 32 ([results](README.md#why-these-models)). Running 100% local today means a
larger graphics card, not a smaller one.

**Phase 2 is about following the field.** Small models are improving quickly, and the main work here is to study new
research and models as they appear, test them on Pombagira's tasks, and adopt the ones that bring it closer to a single
model that runs on a modest computer. Some recent work points in that direction:

- **Small models that use a computer.** Microsoft's [Fara-7B](https://arxiv.org/abs/2511.19663) (2025) controls a
  computer from screenshots alone, with 7 billion parameters, which its authors say is small enough to run on the device.
  [Ferret-UI Lite](https://arxiv.org/abs/2509.26539) (2025), with 3 billion parameters, finds the right item on the
  screen in 91.6% of the cases of the ScreenSpot-V2 benchmark. Dexter-1, the mouse model Pombagira uses, has only 0.8 billion.
- **One model for several senses.** Liquid AI's [LFM3-Omni-2B](https://huggingface.co/LiquidAI/LFM3-Omni-2B)
  understands text, images, video and audio with about 2 billion parameters and is built to run on phones and laptops.
  Its authors describe it as one model that replaces a separate speech recognizer, vision model, language model and
  voice.

None of these replaces Pombagira's planner yet, and their results come from their own authors' benchmarks. But together
they suggest that a local Pombagira, with one small model that hears, sees and plans, may become possible on an ordinary
computer.

Possible approaches:

1. **Fine-tune a small model on Pombagira's commands.** The planner writes a small language of about twenty commands
   (`SYSTEM` in `brain.py`). The models we tested had trouble planning in it, and fine-tuning (LoRA, for example) may help.
2. **Use one model for planning and mouse control.** Both tasks need to understand images of the screen, so a single model
   could replace two.
3. **Use one model for speech, mouse control and planning,** replacing Nemotron, Dexter and the planner. This is the most
   ambitious option and could save the most memory.

A proposed model should come with:

- its results in the evaluation suite from phase 1, close to those of the cloud planner;
- a pass in every run of the prompt injection test (`tests/injection.py`), because one of the models we tested followed
  instructions written on a web page;
- its peak video memory and its time per request, with the graphics card used.

State the source of any training data. Do not use a person's logs without their explicit consent, and check the provider's
terms before training on the output of a cloud model.

To test a planner now, serve it with an OpenAI-compatible server and run `tests/compare_planners.sh`.

## What fits

These contributions are welcome:

- fixes for requests that Pombagira gets wrong, such as a misheard word, a refused command or an app it cannot find;
- accessibility improvements, especially for people who have difficulty using a mouse or keyboard;
- support for [other languages](#roadmap), system settings (`data/settings.json`) and app tips (`data/tips.json`);
- improvements in speed, cost, memory use and error recovery;
- anything on the [roadmap](#roadmap).

We do not accept changes that let other programs or web pages control Pombagira, or that weaken the rules in the README's
[Security](README.md#security) section. If you are not sure whether an idea fits, open an issue before writing the code.

## Getting started

You need Linux with GNOME Shell on Wayland (the versions listed in the extension's `metadata.json`) and Python 3
with its venv module (`python3-venv` on Ubuntu). The project runs on Python 3.13: `scripts/setup.sh` downloads it into
`.venvs/python` when the system has another version.
An NVIDIA card is optional: without one, speech runs on the processor and the mouse model is left out.

    scripts/setup.sh               # the Python environments in .venvs/ and Dexter in vendor/; no sudo
    scripts/install-extension.sh   # the GNOME extension, which starts at the next login, and the app icon
    scripts/pomba                  # the app

The models (speech and mouse) are downloaded from the app, or with `scripts/download-models.sh`. Packages and
models stay in the project folder. Outside it, setup adds the settings in `~/.config/pombagira`, the GNOME extension, the
app icon and uv's download cache.

The README's [Architecture](README.md#architecture) section shows how the parts fit together.

## Tests

**Quick tests.** They run in seconds, need no desktop, models or network, and run in CI on every pull request.
Please add a test with each change. Most of them give Pombagira a sentence and check the steps it produces (see
`tests/test_commands.py`).

    .venvs/app/bin/python -m pytest

**Tests on a hidden desktop.** Run these when you change how Pombagira sees or controls the desktop. They use a
hidden GNOME session with its own home folder, sound and simulated websites, so they do not affect your desktop. They use
your installed models, and most of them also call your planner, which costs a few cents at most. Run the tests related to
your change and list them in the pull request:

    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/NAME.py

| `NAME.py` | What it checks |
|---|---|
| `demo` | the five sentences in the README. Add `--voice` to speak them, `--pt` for Portuguese |
| `video` | a longer story in Portuguese: search, copy, paste, split the screen, draw, save. `--voice`, `--from N` |
| `general` | tasks that Pombagira was not tuned for: files, settings, saving, the terminal |
| `copy_paste` | copying from a page into the editor. `--pt` for Portuguese |
| `save_dialog`, `confirm` | save windows, confirmation questions and "Did you mean…?" |
| `meanwhile` | speaking again while a request runs, and repeating a request without the planner |
| `watch` | requests that wait for something: a download, a free ticket, an answer, a price, a form with a deadline |
| `memory`, `routines` | saving, using, reading back and deleting notes and routines |
| `app`, `share`, `shortcut` | the app window, GNOME's sharing window and the Super+I shortcut |
| `controls`, `desktop` | the talk key, yes and no answers, stopping, the clipboard, a second monitor |
| `real_paint` | drawing in KolourPaint |
| `hours`, `soak` | locked screens, crashes and long use. `MINUTES=20` sets how long `soak` runs |

`video`, `confirm`, `save_dialog` and `real_paint` need KolourPaint: `sudo snap install kolourpaint`.

These tests need other options:

    POMBA_EVIL=1 DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/injection.py    # a web page with malicious instructions
    POMBA_TEST_SESSION=0 tests/headless.sh .venvs/app/bin/python tests/security.py         # other programs are refused
    POMBA_MODELS=$(mktemp -d) tests/headless.sh .venvs/app/bin/python tests/newcomer.py    # a new user's downloads
    tests/headless.sh .venvs/app/bin/python tests/outdated.py                              # after an update
    NEW_ACCOUNT=1 tests/headless.sh .venvs/app/bin/python tests/first_use.py               # the first login after the .deb
    LOGGED_IN=1 DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/no_logout.py     # the .deb installed while logged in
    tests/compare_planners.sh results.txt luna '{}' NAME '{"api": "chat", ...}'            # another planner, same tests

In the hidden session, the extension accepts any program so that the tests can inspect the desktop
(`POMBA_TEST_SESSION=1`, which works only in a `--headless` GNOME Shell). `security.py` turns this off.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Keep each pull request to one topic. Small pull requests are reviewed faster.
3. Follow the style of the existing code: short functions, plain names, and comments that explain *why*. User-facing
   text exists in English and Portuguese (`tr(en, pt)` in the window, `data/languages/` for words it understands).
4. The GNOME extension's version lives in three places: `metadata.json`, `VERSION` in `extension.js` and
   `VERSION` in `src/pombagira/bridge.py`. Raise all three when the extension changes how it talks to the app;
   `python3 scripts/check-versions.py` checks them, and so does the CI.
5. Open the pull request and describe what changed, why, and how you tested it.

The first pull request of a new contributor waits for a maintainer to approve its CI run; that is GitHub's default for
public repositories.

A maintainer may ask Claude to review your pull request by adding the `claude-review` label. Claude follows `REVIEW.md`
and only leaves comments: it never approves or merges. A maintainer makes the final decision.

Before starting a large change, such as a new language, framework, architecture or dependency, open an issue and wait for
a maintainer to agree.

## Security

Do not open a public issue for a security problem. Report it privately with GitHub's **Report a vulnerability**
button on the Security tab; [SECURITY.md](SECURITY.md) explains what to report. Pull requests that change the GNOME
extension, `hands.py`, `gate.py`, the scripts or anything that downloads files get a closer review and may take longer.

## Licence

By contributing, you agree that your work is released under the [MIT License](LICENSE).
