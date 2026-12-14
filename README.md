# Noxium

An unofficial Firefox & Chrome extension that restores **258 retired seasonal & event bots** across **54 groups** (2021–2026) directly into `chess.com/play/computer`, complete with year filter tabs and live dialogue for **227 bots**.

> [!NOTE]
> **Desktop first:** Firefox, Chrome, Edge, and Brave on desktop are the supported targets.
> **Mobile (experimental):** Firefox for Android can run the Firefox build and the UI now adapts to small touch screens, but it has not been tested on a device and Chess.com's mobile layout may not match the selectors this extension uses. Chrome on Android and iOS browsers do not support these extensions.

> **Disclaimer:** This is an independent, non-commercial fan project. It is **not affiliated with, endorsed by, or sponsored by Chess.com**. It only modifies the computer-bot selection page and does not provide engine assistance, move suggestions, or anything affecting live games against human players.

## Features
- **258 Archived Bots / 54 Groups** spanning 2021–2026 (including Holiday, Halloween, Mom Bots, Moo Deng, Chess Divers, Kingdom Chess, A.I. Bots, and more).
- **227 Bots with Live Speech** (222 complete, 5 partial) served from official dialogue assets.
- **97 Opening Books** bundled for bot personalities.
- **Year Filter Tabs** injected cleanly into `/play/computer`.
- **Smooth Motion:** year tabs cross-fade the group list, groups stagger in, and bots fade in when a group opens (respects your reduced-motion setting).
- **Touch Friendly UI:** horizontally scrolling year tabs, larger tap targets, and a responsive popup.
- **Custom Bots:** make your own custom bots with `scripts/add_custom_bot.py` (see below).
- **Popup Controls** to toggle archive injection, show/hide pre-v2 (2021–2023) profile-only bots, and inspect RPC calls.


## Installation (Firefox)

1. Download the latest Firefox `.zip` from the [Releases](https://github.com/customlol/noxium/releases) page (don't use the green **Code → Download ZIP** button).
2. Extract the archive into your extension folder.
3. Open `about:debugging#/runtime/this-firefox` in Firefox.
4. Click **Load Temporary Add-on...** and select `manifest.json` (or click **Reload** if updating).
5. Visit `https://www.chess.com/play/computer` and hard-reload (`Ctrl+Shift+R`).

## Installation (Chrome/Edge/Brave)

1. Download the latest Chrome `.zip` from the [Releases](https://github.com/customlol/noxium/releases) page (don't use the green **Code → Download ZIP** button).
2. Extract the archive into its own folder (make sure `manifest.json` sits directly inside the folder you pick, not nested one level deeper).
3. Open `chrome://extensions` in Chrome (or `edge://extensions` / `brave://extensions` on Chromium-based browsers).
4. Turn on **Developer mode** in the top-right corner.
5. Click **Load unpacked** and select the extracted extension folder (or click the **Reload** icon on the card if updating).
6. Visit `https://www.chess.com/play/computer` and hard-reload (`Ctrl+Shift+R`).

## Video Tutorial for both Chrome and Firefox if you are confused.
[![Watch the installation tutorial](https://img.youtube.com/vi/rmAW2gFFCG8/hqdefault.jpg)](https://www.youtube.com/watch?v=rmAW2gFFCG8)

## Video Tutorial for making custom bots if you are confused.
[![Watch the custom bot tutorial](https://img.youtube.com/vi/Z88WVRQGUoQ/hqdefault.jpg)](https://www.youtube.com/watch?v=Z88WVRQGUoQ)

The video shows the original script. In this repo it lives at `scripts/add_custom_bot.py`, so run it from the repo root.

## Making Custom Bots

```bash
# Interactive mode (prompts for name, image, rating, group, speech lines)
python scripts/add_custom_bot.py

# One-liner
python scripts/add_custom_bot.py --name "Dehydrated Martin" --image ./martin.png --rating 250 --group "Meme Bots" --year Extras --description "Please give me water."

# Reuse another bot's voice lines
python scripts/add_custom_bot.py --name "Evil Mittens" --image ./mittens.png --rating 300 --speech-alias MittensBot

# Remove a custom bot
python scripts/add_custom_bot.py --remove custom-dehydrated-martin-BOT
```

Images are embedded as 200x200 data URIs (install Pillow with `pip install pillow` to auto-resize). The script updates `data/archived_bots.json` and rebuilds the packages in `dist/`; pass `--no-build` to skip the rebuild. Run `--help` for every option.

## Missing Dialogue / Lost Media Callout

**222 of 258** archived bots include their complete original Chess.com v2 speech files, and **5** additional bots (**Scaredy Cat**, **Angry Cat**, **Mr. Grumpers**, **Catspurrov**, and **M3GAN**) include partial verbatim dialogue restored from 2023 community logs.

The remaining **31 pre-v2 bots** (2021–2023) used Chess.com's legacy inline `phraseList` system loaded dynamically into `sessionStorage` (`bot-personalities-data-...`) rather than standalone `speech-assets.chess.com` files, and their raw payloads were never captured by public web archives. They are still 100% playable with their ratings, styles, and avatars, just silent in chat.

**Help complete the archive!** If you saved a browser `sessionStorage` dump (`bot-personalities-data-...`) or HAR capture from Chess.com between **October 2021 and mid-2023**, please open an issue or PR! We are specifically looking for full `phraseList` dialogue for:

- **Cat Bots (Jan 2023 - partial speech only):** Scaredy Cat (`ScaredyCatBot`), Angry Cat (`AngryDinnerCatBot`), Mr. Grumpers (`MrGrumpersBot`), Catspurrov (`CatspurrovBot`), M3GAN (`M3GANbot`)
- **A.I. Bots (2023):** PAL 9000 (`Pal9000Bot`), Skyweb (`SkyWebBot`), Agent Chess (`AgentChessbot1`)
- **Artist Bots (2023):** Donatello (`donatello-bardi`), Raphael (`raphael-urbino`), Artemisia (`artemisia-gentileschi`), Michelangelo (`michelangelo-simoni`), Leonardo (`leonardo-da-vinci`)
- **Super Plumber Bots (2023):** Boshi (`BoshiBot`), Fabigi (`FabigiBot`), Lario (`LarioBot`), Princess Nectarine (`PrincessNectarineBot`), Howser (`HowserBot`)
- **Women's History Month (Mar 2023):** Jane Goodall (`JaneGoodallBot`), Hedy Lamarr (`HedyLamarrBot`), Ada Lovelace (`AdaLovelaceBot`), Mary Jackson (`MaryJacksonBot`), Malala Yousafzai (`MalalaYousafzaiBot`)
- **Billionaire Bots (2022):** Barron Wuffet (`BarronWuffetBot`), Biff Jezos (`BiffJezosBot`), Zark Muckerberg (`ZarkMuckerbergBot`), Melon Husk (`MelonHuskBot`), Gill Bates (`GillBatesBot`)
- **Mom Bots (2022):** Mom With Cookies (`MomWithCookies`), Mom With Hugs (`MomWithHugs`), Mom With Advice (`MomWithAdvice`), Mom With Chancla (`MomWithChancla`)
- **Halloween 2021:** Jack-o-lantern (`JackoLanternBot`)
- **Holiday 2021–2022:** Powder the Snowman (`powder-bot`), Eve the Elf (`Eve-Bot`), Dash the Reindeer (`Dash-Bot`)



## Project Structure

```
noxium/
├── src/
│   ├── firefox/        Firefox (MV2) manifest and background script
│   ├── chrome/         Chrome (MV3) service worker
│   └── shared/         content script, page hook, popup, styles (both browsers)
├── data/
│   ├── archived_bots.json
│   ├── books/          opening books (.bin) and books_map.json
│   └── speech/         encrypted dialogue files
├── icons/              SVG source and Chrome PNG sizes
├── scripts/
│   ├── release_prep.py     build and packaging script
│   └── add_custom_bot.py   create custom bots (adds to data/archived_bots.json)
├── dist/               build output (git ignored)
├── README.md
└── LICENSE
```

## Building from Source

The repo root is no longer loadable directly. Build first, then load the unpacked output:

```bash
python scripts/release_prep.py --skip-backfill
```

This writes to `dist/`:

- `firefox-unpacked/` and `noxium-firefox-v<version>.zip`
- `chrome-unpacked/` and `noxium-chrome-v<version>.zip`

Load `dist/firefox-unpacked/manifest.json` via `about:debugging#/runtime/this-firefox`, or load `dist/chrome-unpacked/` via `chrome://extensions` with Developer mode on. Drop `--skip-backfill` to regenerate the partial cat bot speech files first.

## FAQ

<details>
<summary><b>Will using this get me banned on Chess.com?</b></summary>

Almost certainly not. This extension only runs on `/play/computer` to restore retired bots and does not touch live games against human players, ratings, or paid features. If you'd rather be extra cautious, you can always play archived bots while logged out or toggle the extension off when playing humans.
</details>

<details>
<summary><b>Does this work on mobile (iOS / Android)?</b></summary>

No-this extension is built for desktop browsers only, and mobile support is not planned.
</details>

<details>
<summary><b>Does this work on Edge, Brave, or Opera?</b></summary>

Yes! Use the **Chrome** `.zip` from the [Releases](https://github.com/customlol/noxium/releases) page and load it unpacked at `edge://extensions`, `brave://extensions`, or `opera://extensions`.
</details>

<details>
<summary><b>Why does the Firefox extension disappear when I close Firefox?</b></summary>

Add-ons loaded through `about:debugging` are temporary by design in standard Firefox, so they unload when the browser closes. You just need to re-select `manifest.json` there when you reopen Firefox.
</details>

<details>
<summary><b>Why are some 2021–2023 bots silent in chat?</b></summary>

Older pre-v2 bots loaded their dialogue dynamically instead of using standalone speech files, so some of those original lines weren't captured by public web archives. Those bots are still 100% playable with their ratings, styles, and avatars-just without chat lines until community dumps are found.
</details>

<details>
<summary><b>Chrome says "Manifest file is missing or unreadable" - how do I fix it?</b></summary>

Make sure you downloaded the **Chrome** `.zip` from the [Releases](https://github.com/customlol/noxium/releases) page (not the green **Code → Download ZIP** button), extracted it first, and selected the folder that directly contains `manifest.json`.
</details>

<details>
<summary><b>I only see the extension popup, and not on chess.com. </b></summary>
You accidentally opened the "popup.html" file. Follow the step by step instructions or use the video tutorial if you need more help.
</details>

