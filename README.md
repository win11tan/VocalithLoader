# VocalithLoader

Desktop GUI for zero-shot voice synthesis with GPT-SoVITS.

I put a window around GPT-SoVITS: pick a model and a reference clip on the left, write
the lines on the right, history and logs underneath. The inference itself still runs
inside GPT-SoVITS — this is only the layer that makes it comfortable to use.

Windows only. Python + pywebview, the interface is plain local HTML, and nothing in it
talks to the network. Copy the folder to another machine and it still works.

> **What this repository does not contain:** no model weights, no voice data, no
> training set. It is only the interface. You need a GPT-SoVITS
> installation plus weights — three characters are published separately, see
> [Voice models](#voice-models).

**English** · [简体中文](README.zh-CN.md)

![VocalithLoader — pick a model and reference clip on the left, write lines on the right](docs/screenshots/interface.jpg)

![One real synthesis run — the progress bar reaches the end and the waveform appears underneath](docs/screenshots/demo.webp)

The animation above is fifteen seconds cut from one full run: the bar walks to the end, the
waveform and spectrum appear underneath, and the log records the result. The playback speed is
the real one, nothing is sped up.

---

## Download

**[Get the Windows build](https://github.com/win11tan/VocalithLoader/releases/latest)** —
a 31 MB zip. Unzip it anywhere and double-click `VocalithLoader.exe`. No Python, no
dependencies, nothing written to the registry; delete the folder to uninstall.

Windows SmartScreen will probably warn you on first launch: the executable is unsigned,
and a code-signing certificate costs money. Click **More info → Run anyway**. If you'd
rather not trust a prebuilt binary, run it from source instead — next section.

Either way you still need GPT-SoVITS and weights. The weights are not in this
repository — see [Voice models](#voice-models) below, and
[What you need first](#what-you-need-first) for the installation side.

## Voice models

A window alone makes no sound. I trained three GPT-SoVITS v2Pro characters and put the
weights on ModelScope (魔搭) separately: 290 MB each, they carry their own terms, and a
clone should not have to pull that down.

| Character | GPT weights | SoVITS weights | Size | Page |
| --- | --- | --- | --- | --- |
| Helena · 海伦娜 | `helena-e12.ckpt` | `helena_e8_s464.pth` | 290 MB | [ModelScope](https://www.modelscope.cn/models/HelenaCL50/helena-gpt-sovits) |
| Enterprise · 企业 | `enterprise2-e8.ckpt` | `enterprise2_e8_s472.pth` | 290 MB | [ModelScope](https://www.modelscope.cn/models/HelenaCL50/enterprise-gpt-sovits) |
| Yukikaze · 雪风 | `yukikaze-e12.ckpt` | `yukikaze_e4_s196.pth` | 290 MB | [ModelScope](https://www.modelscope.cn/models/HelenaCL50/yukikaze-gpt-sovits) |

Copy the GPT file into `GPT_weights_v2Pro/` and the SoVITS file into
`SoVITS_weights_v2Pro/` of a GPT-SoVITS v2Pro installation, then select both from the
dropdowns. They are ordinary v2Pro checkpoints — loading them needs nothing beyond
what a v2Pro install already has.

> **These are unofficial, non-commercial fan models.** They were trained on voice
> clips taken from the game *Azur Lane*. Character voices and game audio belong to
> their respective owners, and nothing here is licensed or endorsed by them. The
> model repositories hold trained weights only — no original audio. Personal use
> only: don't sell them, don't bundle them into paid products, don't publish them to
> app stores. If you hold the rights to a character and want its model removed, open
> an issue and it will be deleted.

The code lives in this repository; the weights live there. Those pages are external
downloads, not mirrors of this repo, and they are not released in lockstep with it —
a newer VocalithLoader will load an older checkpoint, but a given model page may lag
behind the app.

## Install

Requires Python 3.9+ and the WebView2 runtime (bundled with Windows 10 and 11; grab it
from Microsoft if missing — without it the app refuses to start and the error comes
from pythonnet).

```bash
git clone https://github.com/win11tan/VocalithLoader.git
cd VocalithLoader
pip install -r requirements.txt
python app.py
```

Or double-click `启动.bat`. It checks dependencies, installs anything missing, then
launches `app.py`.

`psutil` and `numpy` are optional. Without them the app still runs; port ownership
detection falls back to system commands and the spectrum bar stays empty.

## What you need first

A GPT-SoVITS portable package — the folder must contain `runtime\python.exe` and
`api_v2.py`. The app searches for it on first launch. If it can't find it, use the
**Browse** button on the "GPT-SoVITS directory" row and pick it manually.

GPU: any NVIDIA card with 3 GB+ VRAM. With a GPU, 377 characters take about 25 seconds.
CPU works as a fallback — the same 377 characters take around 100 seconds, longer on a
four-core laptop. The UI shows whether GPU or CPU is in use; switching requires
restarting the service.

## First run

1. Confirm the GPT-SoVITS directory is correct
2. Click **Start service** and wait for the model to load — the progress bar shows which
   item is loading, usually around twenty seconds
3. Pick the GPT and SoVITS weights from the two dropdowns, click **Apply model**
4. The reference clip is matched automatically to a training sample belonging to that
   model. Hit **Preview** to listen; swap it if it sounds wrong
5. Type the text and click **Synthesize**
6. Results appear in the history — double-click to play, right-click to reveal in folder

## Linking to a chat client

The second page does this: it attaches a character in another program to the voice you
tuned here, so that program speaks with your model.

LingChat is supported today. It writes the voice type plus four fields into the
character's own `settings.yml`:

```
tts_type              gsv
gsv_gpt_model_name    path to the .ckpt
gsv_sovits_model_name path to the .pth
gsv_voice_filename    the reference clip
gsv_voice_text        the reference text
```

I write all four together or none at all, then read the file back and compare. A
half-written config raises no error anywhere — it just speaks in the wrong voice, which
is the hardest kind of failure to trace back.

Pick a character, press **Link**, then press **Test sound**.
Link only writes the config; Test sound is what proves the service can speak with it.
After that, switching to the character inside LingChat swaps the weights by itself.

Two things worth knowing:

- **Port 9880 cannot move.** LingChat sends its synthesis requests straight to
  `127.0.0.1:9880`, so this app has to be the one listening there. When something else
  holds the port, the app tells you what it is and offers to close it — a different
  port would synthesize fine but break the link.
- **Changing the config does not need a LingChat restart.** It re-reads the character
  config while running.

**Unlink** restores the backup taken before the first link. Backups are kept per
character, a few of the most recent ones.

## Timbre and delivery are two different things

The SoVITS weights decide the **timbre** — who is speaking. The reference clip decides
the **delivery** — pacing, pauses, emotional contour.

So model A's weights with model B's reference audio gives you A's voice with B's
cadence. Switching models automatically swaps the reference clip to that model's own
training sample, specifically to avoid this clash.

The reference text must match the reference audio word for word. Swap the audio without
updating the text and the timbre quality drops noticeably.

To change delivery, change the reference clip. Training sample filenames carry the
scene, shown in brackets in the dropdown — the same line delivered in different scenes
comes out differently.

Reference clips have a hard length limit. Anything too short is rejected by the service
with a 400. The app measures the duration before submitting and tells you which sample
to switch to.

## About the progress bar

I count progress from the output of the service this app started itself, so it is only
accurate for an instance the app owns.

If the port is already occupied by a GPT-SoVITS service started elsewhere, clicking
**Start service** asks whether to take over and restart, or to share the existing one.
Sharing still synthesizes, but progress degrades to a character-count estimate. Take
over if you want real numbers.

## What's in the folder

```
app.py                 entry point — window and frontend/backend messaging
engine.py              service process, synthesis, progress, monitoring
core.py                config, logging, disk paths
ui/                    the interface; edit styles here
bg_builtin/            built-in background images
app.ico                program icon
config.example.json    sample of every config field
config.json            live config, machine-specific, not tracked
logs/                  logs — check here first when something breaks
output/                generated audio
启动.bat               double-click this
VocalithLoader.spec    PyInstaller build config
```

## Troubleshooting

**Start service does nothing**
Check `logs\api_err.log` first — usually the GPT-SoVITS directory is wrong. If the port
is held by another program, the app names that program and its PID instead of failing
silently.

**Synthesis is slow**
Check the bottom-right corner — GPU or CPU? If it says CPU while you have a GPU, switch
it under "Inference device" and restart the service. Three to four times slower on CPU
is normal, not a hang.

**The voice doesn't sound right**
Check three things: are the weights the right character's, do the reference audio and
reference text match, and is the reference clip clean and about five seconds long.
Get any one of them wrong and the timbre drifts.

**I want to stop a synthesis halfway**
Click **Stop**. The sentence already sent still finishes inside GPT-SoVITS — that is
its own loop, and interrupting it would mean killing the service and reloading the
weights, which takes longer than waiting. But this side stops waiting and discards the
result, so the window is usable again immediately. Batch replace stops between lines
and keeps whatever was already written.

**The port is still held after closing**
The app shuts down whatever it started on exit, and the log only says "service stopped"
once the port is really free. If it reports the port as still in use it also gives you
the pid — end that process in Task Manager.

**Linked it, but LingChat still speaks with the old voice**
Switch to another character in LingChat and back; it re-reads the config on a character
switch. If that does not do it, press **Test sound** on the Link page — that one writes,
loads and synthesises in a single go, so a failure shows up there instead of halfway
through a conversation.

## Known limits

Two things I know about and have not solved, so you can plan around them.

**LingChat can write the same file while I write it.** It re-reads `settings.yml` while
running. If you change the TTS settings inside LingChat at the same moment you press
**Link**, one write wins and the other is lost. Each write is atomic, so the file is
never left half-broken — but the last writer wins. Do not edit the same character from
both sides at once.

**LingChat is only looked for on C: through G:.** Running process first, then those five
drives. If yours lives elsewhere, pick the folder with **Browse**; that is one click,
which is why I did not write a full-disk search that would look like a hang.

## Moving to another machine

Copy the whole folder. If the paths are wrong, re-select the GPT-SoVITS directory or
click **Auto-detect**. The config travels with `config.json`.

## Building an executable

```bash
pip install pyinstaller
pyinstaller VocalithLoader.spec
```

Output lands in `dist\`. The spec already bundles `ui` and `bg_builtin`, and points the
icon at `app.ico` in the project root — replace that file to change the icon.

## Architecture

I keep three layers apart: `app.py` only touches the window and messaging, `engine.py`
only touches business logic and subprocesses, `core.py` only touches config and disk.

The frontend never calls a Python business function directly — events go into a queue it
polls every 120 ms. I did it that way because WebView2's controller is a COM object that
can only be touched on the UI thread: calling it from an engine thread throws an
`InvalidCastException` which gets swallowed, and the symptom is that logs and monitors
simply stop refreshing. Polling removes the cross-thread problem at the root, and costs
up to 120 ms of latency.

Most features only need `engine.py` and `ui/app.js`. `app.py` rarely changes.

## Assets and license

The **code** is released under the MIT license — see [LICENSE](LICENSE).

The icon and built-in backgrounds are official character art from the mobile game
*Azur Lane* (characters Helena and Helena META). Copyright belongs to the original
rights holders and is **not** covered by the MIT license. See [NOTICE](NOTICE) for
details. This repository contains no game voice lines, no model weights, and no
training data.

Those assets ship with the repo only so a fresh clone can show a real interface. If you
plan to use this commercially or redistribute it, replace them first: swap `app.ico`,
and delete the images in `bg_builtin/` — the UI falls back to a solid background.

This project has no affiliation with the developers or publishers of *Azur Lane*. It is
unofficial, non-commercial, and free of charge.

## About this project

I'm a high school student in China. I board at school and only get home about once a
month, so replies to issues and pull requests can take a while.

I leaned on AI assistants heavily while building this. The requirements, the debugging
and the design decisions are mine, but a good part of the code was drafted with their
help. I'm writing that down so you know what to expect: it runs in the setups I have
tested, and past those I can't promise anything.

Bug reports and corrections are welcome. If something breaks on your machine, an issue
with your Windows version, GPU, and GPT-SoVITS version will help a lot.
