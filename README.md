# Rhythm Plus

**Rhythm Plus turns the Novation Circuit Rhythm into a deeper sampler and an idea machine, and keeps the feel of the original.**

Rhythm Plus is a custom firmware for musicians who make beats with samples, want more sound design from their own sounds, and like happy accidents. It starts from the official firmware 2.0.1 and keeps how the Circuit Rhythm works. The new features sit on top.

Rhythm Plus is not affiliated with Novation or Focusrite. Novation and Focusrite do not endorse it.

**[Open the Rhythm Plus app](https://mefisme.github.io/rhythm-plus/)** to install it, and see [Install](#install) for the steps.

## What it gives you

- **Shape your samples.** Turn a sample into a granular texture, or stretch a loop so it stays in time at any tempo, with its pitch unchanged.
- **Get unstuck.** Mutate shuffles your patterns, or the steps inside a pattern, and gives you new ideas to keep or throw away.
- **Move your effects.** Sequence Grid FX like a track, so effects come and go in time with the beat. Keep any track out of the effects.
- **Control every track.** See and change all of a track's sound settings in one view, step by step.
- **Loop and layer.** Record loops from the inputs on looper tracks and overdub on them. Undo and redo pattern changes.
- **Stay in key.** Pick a scale for the project in the Note View. Step Mutate keeps its notes in the scale.
- **Play arpeggios.** Hold a chord in the Note View and the arpeggiator plays its notes in time with the beat. It records on the steps.
- **Play dotted.** Beat Repeat and Gater have dotted lengths next to straight and triplet.

## Status

Rhythm Plus is a work in progress.

- **Stable build (A376):** tested on the device. Use this one to make music. See [what is new](CHANGELOG.md).
- **In-development build:** the newest features, when the app offers one. It can have bugs.
- **The [manual](https://mefisme.github.io/rhythm-plus/manual/)** ([PDF](https://mefisme.github.io/rhythm-plus/manual/rhythm_plus_manual.pdf)) is a work in progress too. Some pages and drawings do not show the newest build yet.

## Risks

- You install modified firmware at your own risk.
- Make a full copy of the SD card (projects, packs and samples) on a computer before you install.
- Rhythm Plus keeps some project settings in its own files on the SD card: next to the projects, and in the `RP_AUTO` and `RP_INTERNAL` folders. When you back up, include these files. A backup made with Components may not include them.
- Projects saved with Rhythm Plus are not tested on the official firmware.
- An in-development build can have errors that damage stored projects or samples. Do not use it on important projects.
- Install Rhythm Plus only on a Circuit Rhythm.

**Tip:** you can copy your SD card onto a second card and use the second card for Rhythm Plus. Your projects from the official firmware then stay as they are.

## Install

You need:

- A Circuit Rhythm and its USB cable.
- A computer with Chrome or Edge. Other browsers may not connect to the device.
- The official firmware file, Circuit Rhythm 2.0.1 (5706). Download it from Novation: [circuitrhythm-firmware-5706.syx](https://components.novationmusic.com/api/v2/firmwares/169/file).

Then:

1. **Open the app:** [mefisme.github.io/rhythm-plus](https://mefisme.github.io/rhythm-plus/).
2. **Back up the SD card.** Put the card in the computer. On the **Backup** page, press **Choose SD card** and choose the top folder of the card. Then press **Back up the card**. Put the card back in the Circuit Rhythm.
3. **Choose the build.** On the **Firmware** page, choose the stable build and tick **I have backed up the SD card**.
4. **Add the official firmware.** Drop the `.syx` file from Novation on the page. Wait for **ready and verified**.
5. **Connect.** Connect the Circuit Rhythm over USB and turn it on. Close Novation Components. Press **Connect**, and allow MIDI access if the browser asks.
6. **Install.** Press **Install**. When the app asks, press **Play** on the Circuit Rhythm. Do not disconnect it until it starts again.

Next, read the [manual](https://mefisme.github.io/rhythm-plus/manual/).

**Update:** do the same steps with the new build.

The app makes the firmware in your browser, from the official file that you give it. It does not upload your files, and it contains no Novation firmware.

### Back to the official firmware

In the app, choose **Official** and install it with the same steps. You can also use Novation Components.

### If the device does not start

1. Unplug it from power.
2. Hold the power button for 15-30 seconds.
3. Hold **Sample Rec + Samples + Note** while you turn it on.
4. Install the stable or the official build with the app.

Rhythm Plus does not change this start-up mode.

## Credits

Rhythm Plus is built on the work of **Ghillermo**, the author of **Circuit Remix** and **CIRCUIT-HACKS**. His patcher, build tools and firmware work make this project possible. Please look at his projects and support his work:

- Circuit Remix (Circuit Rhythm): https://github.com/Ghillermo/CIRCUIT-REMIX
- CIRCUIT-HACKS (Circuit Tracks): https://github.com/Ghillermo/CIRCUIT-HACKS-RC
- Donate: https://PayPal.me/ghillermo

Rhythm Plus is a separate project. It is not Circuit Remix, and it does not include the Circuit Remix features.

## For developers

### Build

This repository does not contain Novation's firmware or any file made from it. You supply the official firmware, and the build checks it.

You need Python 3.10 or newer and git.

1. Get the repository with its submodule (Circuit Remix's build tools, in `remix/`):

   ```bash
   git clone --recurse-submodules https://github.com/mefisme/rhythm-plus.git
   cd rhythm-plus
   python -m venv .venv
   .venv/Scripts/python -m pip install -r requirements.txt      # on macOS / Linux: .venv/bin/python
   ```

2. Download the official firmware Circuit Rhythm 2.0.1 (build 5706) from Novation: [circuitrhythm-firmware-5706.syx](https://components.novationmusic.com/api/v2/firmwares/169/file). Store it for the builds (the script checks its SHA-256):

   ```bash
   .venv/Scripts/python tools/setup_stock.py PATH/TO/circuitrhythm-firmware-5706.syx
   ```

3. Build a version:

   ```bash
   .venv/Scripts/python builds/build_a376.py
   ```

   The result is in `firmware/a376/`: `rhythmplus-A376.syx` (to send), `.bin` and `manifest.json`. The build is reproducible: the manifest records the SHA-256 of the result.

   Some modules are C. They need zig 0.13: set `RH_ZIG` to the path of `zig.exe` (default `buildtmp/zig-toolchain/ziglang/zig.exe`). The DSP code needs `DSPTOOL` (see [Tests](#tests)).

4. Make the app with your builds:

   ```bash
   .venv/Scripts/python tools/make_app.py
   node tests/app_patch_test.mjs
   ```

   The first command writes the same page to `tools/rhythm_plus_app.html`, for your computer, and to `docs/index.html`, for the website. The second one checks that the page makes each build exactly. GitHub Pages publishes `docs/` from `main`, so a push of `docs/index.html` updates the website.

#### Tests

The tests run the firmware in an emulator. They need:

- `DSPTOOL`: the path of the DSP56300 tool. CIRCUIT-HACKS' `tools/setup_dev.py` builds it (`ext/bin/dsptool`).
- A RAM dump of a Circuit Rhythm at `remix/stock/rhythm-ram-frd1-synced.bin`.

```bash
DSPTOOL=PATH/TO/dsptool PYTHON=.venv/Scripts/python bash tests/run_all.sh a376
```

#### Update Circuit Remix's tools

`remix/` is a git submodule, fixed at the Circuit Remix version the builds are tested with. To use a newer one:

```bash
git -C remix fetch && git -C remix checkout origin/main
```

Then rebuild and compare the SHA-256 with the manifests before you commit the new submodule version.

### Repository

| Folder | What it holds |
|---|---|
| `builds/` | The scripts for the builds, and the builds they start from. |
| `modules/` | The features: each module adds its code to the firmware. |
| `tests/` | The emulator tests. |
| `tools/` | Setup, and the tools that make the manual and the Rhythm Plus app. |
| `manual/` | The user documentation. |
| `docs/` | The website: the Rhythm Plus app. |
| `firmware/` | The `manifest.json` of the builds that the builds and tests use. The `.syx` / `.bin` files stay on your computer. |
| `remix/` | Circuit Remix (submodule): its build tools are used by the builds. |

## License

MIT, see [`LICENSE`](LICENSE). The MIT license does not apply to the Novation firmware. Circuit Remix (`remix/`) has its own MIT license.

Circuit Rhythm, Components and Novation are trademarks of Focusrite Audio Engineering Ltd.
