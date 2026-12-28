<div align="center">

<img src="assets/logo.png" alt="Pombagira logo" width="150">

# Pombagira Computer Use

**Control your Linux desktop with your voice. The open-source alternative to OpenAI's Skydive.**

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![GNOME 49 | 50 | 51](https://img.shields.io/badge/GNOME-49%20%7C%2050%20%7C%2051-4a86cf.svg)

[Start](#start) · [What it does](#what-it-does) · [Architecture](#architecture) · [Why these models](#why-these-models) · [Limitations](#limitations) · [Contributing](CONTRIBUTING.md)

</div>

For decades, using a computer has meant learning where to click. That is changing: now you can say what you want, and
the computer does the clicking.

OpenAI's [Skydive](https://openai.com/index/meet-skydive/) brought this idea to Mac and Windows, inside ChatGPT.
**Pombagira brings it to Linux as open source:**

- **It acts while you speak.** Apps start opening before you finish the sentence.
- **Your voice stays on your computer.** The speech and mouse models run locally.
- **You choose the planner**, the model that turns requests into steps. Use a cloud model or your own server. With the default
  model, a five-sentence demo costs about $0.002.
- **It is tested in English and Brazilian Portuguese (pt-BR).** Mix them if you like: it answers in the language you used.
  In principle it also works in other languages, since the speech model recognizes 32 of them.
- **It is open source**, under the MIT licence.

> [!WARNING]
> **This is an early version.** It is already useful, but it makes mistakes, and you may need to repeat a request. Read
> the [limitations](#limitations) before you start. Fixing them is the first step of the
> [roadmap](CONTRIBUTING.md#roadmap), and contributions are welcome.

## Start

### Requirements

| | Needed | Recommended |
|---|---|---|
| **System** | GNOME 49, 50 or 51 on Wayland, on a 64-bit Intel or AMD processor | Ubuntu 26.10 with GNOME 51, where it is developed |
| **Graphics card** | none: speech then runs on the processor | NVIDIA, with 8 GB of video memory or more. Pombagira uses about 6 GB |
| **Memory (RAM)** | Pombagira uses about 4 GB | 16 GB |
| **Disk** | about 21 GB | 25 GB free |
| **Other** | a microphone, an internet connection, and an OpenAI API key or [another planner](#settings) | |

The graphics card works in short bursts, while it recognizes your speech and while the mouse model looks for something
on the screen. In a test with five voice requests, its average use was about 14%. Pressing stop frees all the
video memory Pombagira used, so the card is free for games and other apps.

An NVIDIA card is recommended, but not required:

| | With an NVIDIA card | Without one |
|---|---|---|
| **Speech** | on the card | on the processor, a little slower |
| **Clicks** | by name, by the text on the screen, or anything the mouse model can see | by name or by the text on the screen |

### Install

**From a clone.** Everything stays in the project folder:

    scripts/install-app.sh

**As a package**, for every user of the computer. Download it from the
[latest release](https://github.com/lorenzo-leuck/pombagira-computer-use/releases/latest) and install it:

    wget https://github.com/lorenzo-leuck/pombagira-computer-use/releases/latest/download/pombagira_0.1.0_amd64.deb
    sudo apt install ./pombagira_0.1.0_amd64.deb

To build the package yourself from a clone, run `scripts/build-deb.sh` and install `dist/pombagira_0.1.0_amd64.deb`.

The package itself is small. On first use, the app downloads the rest into `~/.local/share/pombagira` for each user: with
an NVIDIA card, about 8 GB of packages and 7 GB of models, which take about 21 GB of disk space.

Then open Pombagira from its icon:

1. Click **Install**. If GNOME then asks to install **Window Control**, press **Install** there too. The window shows the
   progress of each download.
2. Enter your OpenAI API key.

You do not have to log out. GNOME loads a new extension like Pombagira's only at login, so until then Window Control, from
extensions.gnome.org, moves the windows. At your next login Pombagira's own extension takes over, with the shortcuts and
the floating bar, and removes Window Control. If you refuse it, log out and back in once instead.

To use it:

1. Press **play**.
2. In GNOME's window, turn on **Allow Remote Interaction**, click the monitor to control, and press **Share**. GNOME
   always opens this window with the switch off, and apps cannot change that.
3. Start talking. The mouse model takes about half a minute more to load.

Press the same button to stop. This turns off the microphone and screen sharing, and frees the graphics card. Each run is logged in
`~/.config/pombagira/runs.log`.

### Try this

1. Open text and the browser.
2. Put the text on the left, and the browser on the right.
3. Search for tomorrow's weather, actually, the weekend's.
4. Write a short summary in the text file.
5. Drag the beach photo into the Trip folder. *(The window can create the sample photo.)*

## What it does

| | Say, for example |
|---|---|
| **Apps and windows** | "open the browser on the left", "minimize everything" |
| **Several screens** | "open the browser on screen 2", "show the screen numbers" |
| **Web** | "search for quantum physics", "open the Wikipedia link", "go back" |
| **Copy and paste** | "copy the first paragraph", then "paste it in the text editor" |
| **Drawing** | "draw a house", in KolourPaint or another paint app |
| **Files** | "create a folder Taxes in Documents", "move the report to Work" |
| **Saving** | "save it as notes in Documents" |
| **Settings** | "turn on dark mode", "volume 30", "bigger text", "turn on the screen reader" |
| **Memory** | "remember that I sign my emails with Best, Ana", "what do you remember?", "forget all" |
| **Routines** | "save this as a routine called mornings", "run mornings" |
| **Layouts** | arrange the windows by hand, then "save this layout as work" |
| **Waiting** | "when the download finishes, open the calculator", "if the dollar falls below 5.20, press Buy" |

<details>
<summary><b>More details</b></summary>

- **Confirmations.** Pombagira asks before it sends, deletes, pays or closes something. Answer **yes** or **no** out loud.
  If a request does not make sense, it asks *Did you mean…?*
- **Copy and paste.** It reads the page with local OCR, selects the text with the mouse, presses Ctrl+C and checks the
  clipboard. It pastes only when you ask. For text longer than the screen, zoom out (Ctrl+minus) or copy it in parts.
- **Files** are changed only inside your home folder, and nothing is ever overwritten. Settings, file
  and save requests use the system directly, without a picture of the screen.
- **Screens** are counted from the left, the way you see them. It opens and places apps on every screen, but it sees and
  clicks only on the one you shared.
- **Memory** keeps only your own words, never text from the screen: at most 12 notes, plus 5 for each of 10 apps. Notes
  never change which actions need your confirmation.
- **Routines** keep your words, not clicks, so they still work when the screen looks different. One part can change each
  time: "create a routine research: open the browser and search for whatever I say", then "run research with braille
  displays". A routine that only opens and places apps uses no model and costs nothing.
- **Change your mind.** Speak again while it works: "no, search for blue hats instead" replaces the request, and "and open
  the calculator too" adds to it. Say "stop" to cancel everything.
- **Learning.** After a request worked twice with the same steps, it runs directly, with no planner: faster and at no cost.
  It learns only simple steps typed in your own words, never steps that depend on what is on the screen, change files or
  need your confirmation. If something is different, the planner takes over.
- **Waiting.** It can watch a window for up to an hour. The watching runs on your computer: only when something that
  may matter changes does the planner's provider get a very small question, about $0.0001 each. The next step is
  prepared, so it acts one or two seconds after it happens. If somebody changes that button meanwhile, it thinks again
  before pressing it. You can use other windows meanwhile. Steps that send, delete or pay still ask you.
- **Dialogs.** When a dialog is open, what you say next applies to it: say the name of the button, or the value for
  the empty field. It never presses Save or Send unless you say so.

</details>

| Key | What it does |
|---|---|
| **Super+I** | start listening with no window; again to stop |
| **Super+K** | pause or resume listening |
| **Super+Enter** | the same as saying yes |
| **Esc** | stop everything at once |
| **the mouse or any key** | stop Pombagira while it is controlling the mouse or keyboard |

From a terminal: `scripts/pomba talk` (voice, no window), `scripts/pomba do "write a haiku in the text editor"` (typed,
with the planner), `scripts/pomba "text on the left, browser on the right"` (typed, no AI) and
`scripts/pomba --teach editor zed` (teach it a word). GNOME asks first: press Super+Enter when the bar appears.

## Architecture

Pombagira uses three models: one for speech, one for planning and one for the mouse. Everything else is ordinary code.

```mermaid
flowchart LR
    you(["You speak"]) --> ears

    subgraph pc["Your computer"]
        ears["<b>Ears</b><br/>Nemotron 3.5 ASR, 0.6B"]
        fast{"Simple<br/>command?"}
        gate["<b>Gate</b><br/>asks before risky steps"]
        ext["GNOME extension<br/>windows, shortcuts, bar"]
        a11y["Accessibility<br/>and OCR"]
        mouse["<b>Mouse</b><br/>Dexter-1, 0.8B"]
        desk[("Your desktop")]
        ears --> fast
        fast -- "yes: about 2 ms, no AI" --> ext
        gate --> ext & a11y
        a11y -. "when neither finds it" .-> mouse
        ext & a11y & mouse --> desk
    end

    subgraph cloud["Cloud, or your own server"]
        brain["<b>Planner</b><br/>GPT-6 Luna"]
    end

    fast -- "no" --> brain
    brain -- "one command per line" --> gate
    desk -. "results; a picture only on request" .-> brain
```

| Part | What runs it | Where |
|---|---|---|
| **Ears**: speech to text, while you talk | NVIDIA Nemotron 3.5 ASR, 0.6B | your computer |
| **Fast path**: open, place, minimize, go back, layouts | plain code, no model | your computer |
| **Planner**: turns a request into steps | GPT-6 Luna by default | cloud, or any OpenAI-compatible server |
| **Eyes**: button names and text on the screen | accessibility (AT-SPI) and Tesseract OCR | your computer |
| **Mouse**: finds and clicks items that have no label | [Dexter-1](https://github.com/Steelman-Labs/dexter), 0.8B | your computer, NVIDIA only |
| **Desktop**: windows, shortcuts, the floating bar | a GNOME Shell extension, over D-Bus | your computer |
| **Window**: play button, setup, costs, routines | GTK 4 and libadwaita | your computer |

**Design principles**

- **Act early.** Safe steps, like opening an app, start before the sentence ends. Planning starts in the pause that ends the
  sentence, and nothing planned runs until the sentence is over. The planner writes one command per line, and each line runs
  while the next is being written.
- **Use the mouse model last.** To click, Pombagira first finds the button through accessibility, then looks for its
  label on the screen, and only then uses the mouse model. Chrome, Vivaldi and other Chromium browsers also tell it the links
  and buttons of the page on the screen.
- **Text before pictures.** The planner works from window titles, button names and results. It gets a picture only when it
  asks to look, which keeps requests fast and cheap.
- **Safety in code, not only in the prompt.** Every action passes one gate. Just before the mouse presses, Pombagira reads
  what is under it: "Delete" asks first, even if the planner called it "the red button" or the web page gave it another name.
- **Verify results.** Files are checked on disk, copied text in the clipboard, and drawings by the ink that appeared.
  After a failed step, the planner must check the screen again before it can report success.
- **Knowledge as data.** Languages, settings and tips about apps are JSON files in `data/`: adding one needs no code.

The parts run as separate processes and talk over private sockets. The code is in `src/pombagira/`: `conductor.py` coordinates
the parts, `agent.py` carries out one request, `brain.py` talks to the planner, `gate.py` decides which actions need confirmation.

## Why these models

**The goal is to run everything locally.** The speech and mouse models already do, but the planner still runs in the cloud.
In December 2026 we ran the same live tests with the cloud planner and three local ones, on an RTX 3090:

| Planner | Checks passed | What happened |
|---|---|---|
| **GPT-6 Luna** (cloud) | **32 of 33** | about 3 seconds per request |
| Qwen3.5-9B | 18 of 33 | followed malicious instructions on a web page |
| GUI-Owl-1.5-8B | 16 of 33 | trained to click on coordinates, not to plan |
| Fara1.5-9B | 4 of 33 | could not leave its own command format |

*Local models at 4-bit (Q4_K_M), with llama.cpp.*

- **Local planners need too much memory.** Each one needs 6 to 7 GB of video memory, in addition to about 6 GB for speech
  and mouse, and none was reliable enough. Larger models may plan better, but they need more memory than most graphics
  cards have.
- **GPT-6 Luna is inexpensive.** It costs $0.10 per million input tokens, so frequent use and testing stay affordable.
- **You can replace it.** Any OpenAI-compatible server works, including one on your computer (see
  [Settings](#settings)). A local planner that fits in memory is [phase 2 of the roadmap](CONTRIBUTING.md#phase-2-100-local).

The other two models:

- **Nemotron for speech:** it streams, so text arrives while you talk, it recognizes 32 languages, and your voice
  never leaves the computer.
- **Dexter for the mouse:** at 0.8B it is small enough to stay loaded next to speech, and it is
  made for one task: finding the place on the screen that a short instruction describes.

## Limitations

- **It makes mistakes.** It can mishear speech, especially a "yes" or "no" said on its own. The planner can choose the
  wrong step.
- **Real web pages are harder than our test pages.** On a Google page that opens with an AI overview, "click the first link"
  can open the wrong thing or nothing. Naming the link works better: "open the Wikipedia link".
- **Browsers differ.** Most testing was with Chrome and Vivaldi. **Firefox gave trouble** in our first tests from a new
  account, and does not tell Pombagira the links of a page, so use a Chromium-based browser for now. "The browser" is your system's default one.
- **GNOME's sharing window appears each time you press play**, whether or not you tick *Remember This Selection*. Only
  Super+I reuses the remembered choice, until you log out.
- **GNOME on Wayland only.** KDE Plasma, Hyprland (Omarchy) and others do not work yet. Neither does the mouse model without
  an NVIDIA card.
- **It needs the internet** for anything beyond simple commands, unless you run your own planner.
- **Waiting works best in web pages.** There it reads all the text, also what is out of sight. In apps that do not say what is
  written in them it compares pictures, which is slower and sees only what is on the screen. It cannot play games.
- **It works on one shared screen at a time**, though it opens and places apps on all of them.

Found another one? [Open an issue](https://github.com/lorenzo-leuck/pombagira-computer-use/issues) with the sentence you
said and what happened.

## Privacy and cost

**Sound never leaves your computer.** The planner's provider (OpenAI by default) gets:

- your request as text;
- window titles, and the button names of the focused window. In a Chromium browser, also the names of the links, buttons and
  fields of the page on the screen;
- for a request that waits for something, all the text of the watched window or page, also what is out of sight;
- names of files that match a search, and the folder names at the top of your home folder;
- your notes and the names of your routines;
- a picture of the shared monitor, when it needs to look. Hide private windows on that monitor.

Simple open, place and close commands send nothing. While it listens, speech nearby that is not a simple command can also
be sent as text, already at a short pause. "Pause after silence" in the window decides how long it keeps listening.

Each request shows its tokens and dollars, and the **Costs** tab adds them up. Only numbers are kept, in
`~/.config/pombagira/spending.db`. Prices come from `src/pombagira/catalog.py`.

## Security

Pombagira can type, click and see the screen, so other programs must not be able to use it. Every program you
run can reach the same session bus, so Pombagira has these protections:

- **One program in control.** The GNOME extension serves only the program that claimed it, and only grants a
  claim right after *you* press play in Pombagira's window or press Super+I (GNOME Shell sees the real click or
  key). Anything else, like a terminal command, must be allowed with Super+Enter. Flatpak and Snap apps are always refused.
- **Shortcuts only from GNOME Shell.** Esc, Super+K and Super+Enter (the "yes" to a risky step) count only
  when GNOME Shell itself sends them; look-alike signals from other programs are ignored.
- **No keylogging.** The extension refuses to take plain keys; only shortcuts with Super, Ctrl or Alt, and Esc.
- **Protected screen permission.** GNOME keeps "Remember This Selection" in a store every program can list
  and reuse. Pombagira takes its entry out between uses and the extension holds it in memory until you log out.
- **Until the next login after installing**, the extension's rules above do not apply yet: if you allow it in GNOME's window,
  [Window Control](https://extensions.gnome.org/extension/10886/window-control/) does its work, and that one serves any
  program. Others you run can then list windows with their titles, move and close them. Typing, clicking and seeing the
  screen stay behind GNOME's sharing window, which asks at each play. A question is answered by voice or with the buttons
  of a notification, which count only when GNOME Shell itself reports the click. A few seconds after the next login,
  Pombagira's extension is in charge and Window Control is gone, even if you do not open the app.
- **No pipes.** Its parts talk over sockets, which other programs cannot open through `/proc` to slip in fake words.

These protections have limits. A program running under your account can change files in your home folder, including
Pombagira's code if it is installed there. Pombagira recognizes risky buttons by their words in English, Portuguese and
Spanish, so it may not ask before clicking a button that shows only an icon. To report a problem, see [SECURITY.md](SECURITY.md).

## Settings

The window saves to `~/.config/pombagira/config.json`, and keys to `keys.env` beside it (readable only by you).
For another planner choose "Another server" in the window, or write it by hand:

    {"brain": {"api": "chat", "base_url": "http://localhost:11434/v1", "model": "qwen3-vl", "key_env": null, "tier": null, "effort": null}}

The file also takes `talk_key`, `language` ("auto", "pt-BR"...), `pause_ms`, `idle_seconds`, `mouse_model`, `learn` and
`think_ahead`: see `src/pombagira/config.py`. Your notes are in `memory.json`, your routines in `routines.json` and the requests it learned in
`learned.json`, in the same folder. Set `"learn": false` to turn learning off, or delete the file to start again.

## Contributing

Contributions are welcome, from bug reports to new features. The work follows three priorities, in this order:

1. **A better experience on Ubuntu with GNOME.** Fix problems and make the whole system faster and more reliable, both in
   how the code coordinates the models and in how Pombagira works with GNOME.
2. **Other Linux desktops.** Once it is reliable on GNOME, and as people ask for it, extend support to other distributions
   and desktops, such as Fedora, Omarchy and KDE Plasma.
3. **100% local.** Make Pombagira need fewer resources, with smaller or combined AI models, until it runs entirely on the
   user's computer and no data leaves it.

Improvements for languages other than English and Portuguese are also welcome at any stage.

See [CONTRIBUTING.md](CONTRIBUTING.md) for the full roadmap, how to run the tests and how to submit a change.

## Licence

Pombagira is released under the [MIT License](LICENSE). [Dexter](https://github.com/Steelman-Labs/dexter) (Apache-2.0) and
NVIDIA's Nemotron speech model keep their own licences: they are downloaded at setup, not shipped here.
