# Pombagira Computer Use

Talk to your Linux desktop and it acts while you are still speaking. Speech and mouse run on your
own computer. A small, cheap model plans the rest. The five-sentence demo costs about $0.002.

Works on GNOME 49, 50 and 51 with Wayland. It runs on Python 3.13: setup downloads it into the project when the system
has another version. With an NVIDIA card (about 6 GB free) speech runs on it
and the mouse model can click anything it sees. Without one, speech runs on the processor, a little slower, and clicks
go by the names on the screen: the mouse model would take seconds for each look there.

## Start

    scripts/install-app.sh

That puts Pombagira in the apps list and the dock. Click the icon. The window offers whatever is still missing
(programs, speech and mouse models, your OpenAI key, one log out), lets you choose the models, and has the play button.

Or as a package, for every user of the computer: `scripts/build-deb.sh` builds one, then
`sudo apt install ./dist/pombagira_0.1.0_amd64.deb`. Apt installs the app in `/opt/pombagira` with the system packages it
needs; each user's window then installs the rest, the same way, into `~/.local/share/pombagira` (several GB with the
models). In a clone everything stays in the project folder instead.

Press play. GNOME asks which screen to control, every time: turn on **Allow Remote Interaction**, click your monitor and
press **Share**. GNOME always shows that switch off, and an app cannot open the dialog with it on; without it Pombagira
could see the screen but not use it. Then it listens. The mouse model finishes loading about half a minute later. The same button stops
everything: microphone, screen sharing and graphics card. Each run is logged in `~/.config/pombagira/runs.log`.

When it asks before sending, deleting, paying or closing, answer out loud: **yes** or **no**, **sim** or **não**.

Copy and paste like a person: "copy the first paragraph", then "paste it in the text editor", or both in one
sentence. It reads the page with local OCR, selects the text with the mouse, presses Ctrl+C and checks the clipboard.
It pastes only when you ask. Text longer than the screen: zoom out (Ctrl+minus) or copy it in parts.

Settings, files and saving go straight to the system and are checked there, with no picture:
"turn on dark mode", "volume 30", "bigger text", "turn on the screen reader"; "create a folder Taxes in Documents",
"rename the beach photo to praia", "move the report to Work", "put the old PDF in the trash" (it asks first); "save it as
notes in Documents" types the name in the app's own save window, goes to the folder and checks the file is there.
Files are changed only inside your home folder, and nothing is ever overwritten. The settings it knows are in
`data/settings.json`: add one with its gsettings key.

Teach it what you want kept: "remember that I sign my emails with Abraço, Ana", or for one app, "remember that in
Files I want the newest first". Ask "what do you remember?", say "forget all". It keeps only your own words, never
text from the screen, at most 12 notes plus 5 for each of 10 apps, in `~/.config/pombagira/memory.json`.
Notes for an app reach the planner only while that app is in use, and never change what needs your yes.
Facts about common apps (shortcuts, where things are) live in `data/tips.json`, open for anyone to add to.

Routines repeat what you do often. "Save this as a routine called mornings" keeps the request you just made; "create
a routine research: open the browser and search for whatever I say" keeps a part that changes. Then "run mornings",
"run research with braille displays". A routine keeps your words, not clicks, so it still works when the screen
looks different. They are in `~/.config/pombagira/routines.json`, and the **Routines** tab shows them, runs them and
deletes them.

With more than one screen, say which: "open the browser on screen 2", "VS Code on the left of screen 1", "abre o
navegador na tela da direita". Screens are counted from the left, the way you see them: say "show the screen numbers"
("mostra os números das telas"), or press **Show numbers** in the app, to see a big number on each one. A routine makes a layout:
arrange your windows by hand and say "save this layout as work" ("salva esse layout como trabalho"). It keeps each
window's app, screen and side as plain sentences you can read in the Routines tab; later, "run the layout work". A routine of only opening and placing apps runs at once, with no model and no cost.
It opens and places apps on every screen, but it sees and clicks only on the screen you shared.

When what it heard makes no sense ("he raised this drawing"), it asks first, in the same orange bar: *Did you mean:
erase this drawing?* Yes does it, no does nothing. Clear requests, even with small mistakes, run without a question.

When an app opens a window that waits for an answer, what you say next goes to that window. "Save, Discard or
Cancel?": say the button. A form or "Save As": just say the value, like "my drawing", and it is typed into the empty
field. It never presses Save or Send for you: say it when you are ready.

| Key | What it does |
|---|---|
| Super+I | start listening with no window; again to stop. GNOME asks for the screen once per login, if "Remember This Selection" stays checked. The GNOME extension holds this key itself (see Security) |
| Super+K | pause or resume listening |
| Super+Enter | the same as saying yes |
| Esc | stop everything at once |
| touching the mouse or any key, on any monitor | it stops at once and sends nothing more |

Other ways in: `scripts/pomba talk` (voice without the window), `scripts/pomba do "write a haiku in the text editor"` (typed, with AI) and
`scripts/pomba "text on the left, browser on the right"` (typed, no AI). From a terminal GNOME asks first: press
Super+Enter when the bar asks.
Teach it a word: `scripts/pomba --teach editor zed`.

## Security: only you start it

Pombagira can type, click and see the screen, so other programs must not be able to use it. Any program
you run (an app, a script a package installed) can reach the same session bus, so Pombagira checks what
they cannot fake from there:

- **One program in control.** The GNOME extension serves only the program that claimed it, and only grants a
  claim right after *you* press play in Pombagira's window or press Super+I (GNOME Shell sees the real click or
  key). Anything else, like a terminal command, must be allowed with Super+Enter. Flatpak and Snap apps are always refused.
- **Shortcuts only from GNOME Shell.** Esc, Super+K and Super+Enter (the "yes" to a risky step) count only
  when GNOME Shell itself sends them; look-alike signals from other programs are ignored.
- **No keylogging.** The extension refuses to take plain keys; only shortcuts with Super, Ctrl or Alt, and Esc.
- **Screen permission not left lying around.** GNOME keeps "Remember This Selection" in a store every program can list
  and reuse. Pombagira takes its entry out between uses and the extension holds it in memory until you log out.
- **No pipes.** Its parts talk over sockets, which other programs cannot open through `/proc` to slip in fake words.

What it cannot stop: a program running as you can change files in your home folder, Pombagira's own code
included while it lives there. The threat model, what was fixed and what is left are in `security.md` of the
project documentation.

## The demo

Press play and say these. The window lists them too, and can create the sample photo:

1. Open text and the browser.
2. Put the text on the left, and the browser on the right.
3. Search for tomorrow's weather, actually, the weekend's.
4. Write a short summary in the text file.
5. Drag the beach photo into the Trip folder.

## How it works

    voice -> speech model (GPU) -> simple command? -> GNOME extension (about 2 ms to understand)
                                -> anything else   -> planner -> keyboard, clicks, Dexter's mouse (GPU)

* The planner writes one command per line, and each line runs while the next is being written.
* It sees window titles and button names. A picture is sent only when it asks to look.
* Safe steps (open, place) start before you finish the sentence. Risky ones always wait for your yes.
* To click, it tries the button itself, then the place where its label is written (read locally), then the mouse model.
* It can draw: `draw circle`, `line`, `rectangle` or a free path, with the real mouse.
  It finds the canvas itself, uses a pencil or brush, and measures whether ink really appeared along the path.
* In code, not just in the prompt: no long text before looking at the screen, no claim of success after a failed
  step, a drag or a drawing without looking again, and a "no" ends the request.
* Just before the mouse presses, it reads what is under it. "Delete" asks first, even when the planner called it
  "the red button". The words it watches for are in `data/languages/` (English, Portuguese and Spanish so far): a new
language is a new file, no code. Pictures without words can still slip through.
* It is made to stay on: it recovers from a locked screen, a crashed model, a lost connection and a step that hangs.

## What leaves your computer

Sound never does. The planner's provider (OpenAI by default) gets: your request as text, window titles, button names in
the focused window, names of files that match a search, the folder names at the top of your home folder, your notes
and the names of your routines, and a picture of the shared monitor when it needs to look.
Hide private windows on that monitor. Simple open, place and close commands send nothing.
While it listens, speech nearby that is not a simple command can also be sent as text. "Pause after silence" in the
window decides how long it keeps listening.

## What it costs

Each request shows its tokens and dollars, and the **Costs** tab adds them up: this session, today, this month, total.
Only numbers are kept, in `~/.config/pombagira/spending.db`. Prices come from `src/pombagira/catalog.py`.

## Settings

The window saves to `~/.config/pombagira/config.json`, and keys to `keys.env` beside it (readable only by you).
Choose "Another server" for any OpenAI-compatible one, or write it by hand:

    {"brain": {"api": "chat", "base_url": "http://localhost:11434/v1", "model": "qwen3-vl", "key_env": null, "tier": null, "effort": null}}

The file also takes `talk_key`, `language` ("auto", "pt-BR"...), `pause_ms`, `idle_seconds`, `mouse_model`. See `src/pombagira/config.py`.

## Tests

    .venvs/app/bin/python -m pytest
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/app.py          # the window, icon to close
    POMBA_MODELS=$(mktemp -d) tests/headless.sh .venvs/app/bin/python tests/newcomer.py   # downloads
    tests/headless.sh .venvs/app/bin/python tests/outdated.py
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/share.py
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/hours.py        # locks, crashes, drawing
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/real_paint.py   # draws in KolourPaint (needs its snap)
    DEMO_APPS=1 MINUTES=20 tests/headless.sh .venvs/app/bin/python tests/soak.py
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/demo.py --voice [--pt]
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/controls.py
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/desktop.py
    POMBA_EVIL=1 DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/injection.py
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/copy_paste.py [--pt]
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/shortcut.py
    POMBA_TEST_SESSION=0 tests/headless.sh .venvs/app/bin/python tests/security.py   # the real rules: strangers refused
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/general.py      # tasks outside the demo
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/memory.py       # notes kept, used, read back, forgotten
    DEMO_APPS=1 tests/headless.sh .venvs/app/bin/python tests/routines.py     # routines saved, run and deleted
    tests/compare_planners.sh results.txt luna '{}' NAME '{"api": "chat", ...}'   # another planner, same tests

`tests/general.py` holds tasks nobody tuned Pombagira for: files, settings, saving, the terminal.
Keep its sentences out of the planner's prompt and examples, or it stops measuring anything.

They run in a hidden GNOME session with its own home folder, sound and a pretend internet. There the extension
lets any program in (`POMBA_TEST_SESSION=1`, honoured only by a `--headless` GNOME Shell), so tests can watch the
desktop; `tests/security.py` turns that off.
The mouse is [Dexter](https://github.com/Steelman-Labs/dexter) (Apache-2.0), speech is NVIDIA Nemotron ASR.

## Contributing and licence

Ideas, bug reports and pull requests are welcome: start with [CONTRIBUTING.md](CONTRIBUTING.md). Pombagira is released
under the [MIT License](LICENSE). Dexter keeps its own licence and is downloaded by `scripts/setup.sh`, not shipped here.
