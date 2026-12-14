#!/usr/bin/env python3
"""
Build Noxium Firefox (MV2) and Chrome (MV3) release bundles.

Layout:
  src/firefox   Firefox manifest + background script
  src/chrome    Chrome service worker
  src/shared    scripts, popup and styles used by both browsers
  data, icons   bundled into both browsers
  dist          build output (git ignored)

Run from anywhere: python scripts/release_prep.py
"""

import argparse
import base64
import json
import re
import math
import shutil
import struct
import subprocess
import sys
import urllib.parse
import zipfile
import zlib
from pathlib import Path

SPEECH_XOR_KEY = b"cH3$sWh1$p3rER"

VERBATIM_CAT_BOTS = {
    "ScaredyCatBot": {
        "source_note": "Jan 2023 community logs (partial)",
        "phraseList": {
            "random": "*cough, cough* Sorry, fur ball.",
        },
        "speech_map": {
            "botchat-player_starts-1": "If I purr and act cute, will you let me win?",
            "botchat-computer_starts-1": "If I purr and act cute, will you let me win?",
            "botchat-computer_idle_banter-1": "*cough, cough* Sorry, fur ball.",
        },
    },
    "AngryDinnerCatBot": {
        "source_note": "Jan 2023 community logs (partial)",
        "phraseList": {
            "lost": "*hissing* No! Let's play again!",
            "beingChecked": "*hisses* GET AWAY!",
            "random": "*hisses* Chess bad, relaxing good! Meow.",
        },
        "speech_map": {
            "botchat-player_starts-1": "*hisses* Chess bad, relaxing good! Meow.",
            "botchat-computer_starts-1": "*hisses* Chess bad, relaxing good! Meow.",
            "botchat-player_win_by_checkmate-1": "*hissing* No! Let's play again!",
            "botchat-player_gives_check-1": "*hisses* GET AWAY!",
            "botchat-computer_idle_banter-1": "*hisses* GET AWAY!",
        },
    },
    "MrGrumpersBot": {
        "source_note": "Jan 2023 community logs (partial)",
        "phraseList": {
            "promotingPawn": "If only I could promote the pawn to a cat this game would be more interesting.",
            "random": "I don't understand why chess has horses instead of cats.",
        },
        "speech_map": {
            "botchat-player_starts-1": "I'd rather be playing with the box where the chess pieces came in, but I guess we can play chess, too.",
            "botchat-computer_starts-1": "I'd rather be playing with the box where the chess pieces came in, but I guess we can play chess, too.",
            "botchat-computer_idle_banter-1": "I don't understand why chess has horses instead of cats.",
            "botchat-computer_promotes-1": "If only I could promote the pawn to a cat this game would be more interesting.",
            "botchat-player_promotes-1": "If only I could promote the pawn to a cat this game would be more interesting.",
        },
    },
    "CatspurrovBot": {
        "source_note": "Jan 2023 community logs (partial)",
        "phraseList": {
            "losing": "*Hissing Noises*",
            "random": "What do you call a rodent losing its balance? A mouse slip!",
        },
        "speech_map": {
            "botchat-player_starts-1": "I can make a sophisticated move!",
            "botchat-computer_starts-1": "I can make a sophisticated move!",
            "botchat-player_strong_advantage-1": "*Hissing Noises*",
            "botchat-computer_idle_banter-1": "What do you call a rodent losing its balance? A mouse slip!",
            "botchat-computer_idle_banter-2": "I can make a sophisticated move!",
        },
    },
    "M3GANbot": {
        "source_note": "Jan 2023 community logs (partial)",
        "phraseList": {
            "openingD4Nf6Indian": "I like the horse!",
            "random": "After I beat you, I am coming for the rest of the cats.",
        },
        "speech_map": {
            "botchat-player_starts-1": "After I beat you, I am coming for the rest of the cats.",
            "botchat-computer_starts-1": "After I beat you, I am coming for the rest of the cats.",
            "botchat-computer_opening_d4_nf6_indian-1": "I like the horse!",
            "botchat-player_opening_d4_nf6_indian-1": "I like the horse!",
        },
    },
}

LOCAL_SPEECH_FALLBACKS = {
    "zotez": "data/speech/Zotez.txt",
    "zombianobot": "data/speech/ZombianoBot.txt",
    "zombiachtchi": "data/speech/Zombiachtchi.txt",
    "zombaru": "data/speech/Zombaru.txt",
}

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
PRODUCT_NAME = "Noxium"
PACKAGE_SLUG = "noxium"

# (source path relative to src/, file name inside the built bundle)
FIREFOX_FILES = [
    ("firefox/manifest.json", "manifest.json"),
    ("firefox/background.js", "background.js"),
    ("shared/content.js", "content.js"),
    ("shared/styles.css", "styles.css"),
    ("shared/popup.html", "popup.html"),
    ("shared/popup.js", "popup.js"),
]

CHROME_FILES = [
    ("chrome/background.js", "background.js"),
    ("shared/page_hook.js", "page_hook.js"),
    ("shared/content.js", "content.js"),
    ("shared/styles.css", "styles.css"),
    ("shared/popup.html", "popup.html"),
    ("shared/popup.js", "popup.js"),
]

IGNORED_FILENAMES = {".DS_Store", "Thumbs.db", "desktop.ini"}
CHROME_ICON_SIZES = (16, 32, 48, 128)

BROWSER_SHIM = (
    "if (typeof globalThis.browser === 'undefined' && typeof globalThis.chrome !== 'undefined') {\n"
    "  globalThis.browser = globalThis.chrome;\n"
    "}\n"
)


def xor_bytes(data: bytes, key: bytes = SPEECH_XOR_KEY) -> bytes:
    klen = len(key)
    return bytes(b ^ key[i % klen] for i, b in enumerate(data))


def encrypt_speech_map(smap: dict) -> bytes:
    cleaned = {k: v.replace("*", "\u2217").strip() for k, v in sorted(smap.items()) if v and v.strip()}
    payload = {"bot_actions": {}, "speech_map": cleaned}
    json_bytes = json.dumps(payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return base64.b64encode(xor_bytes(json_bytes, SPEECH_XOR_KEY))


def backfill_cat_bots(archive_path: Path, force: bool = False) -> int:
    data = json.loads(archive_path.read_text(encoding="utf-8"))
    speech_dir = archive_path.parent / "speech"
    speech_dir.mkdir(parents=True, exist_ok=True)

    target_by_lower = {k.lower(): (k, v) for k, v in VERBATIM_CAT_BOTS.items()}
    updated = 0

    for g in data.get("botGroups", []):
        for b in g.get("botPersonalities", []):
            uname = b.get("username", "")
            hit = target_by_lower.get(uname.lower())
            if not hit:
                continue
            _, info = hit
            if b.get("_hasSpeech") and not b.get("_partialSpeech") and not force:
                print(f"  [SKIP] {uname} already has speech (use --force to overwrite).")
                continue

            enc = encrypt_speech_map(info["speech_map"])
            out_file = speech_dir / f"{uname}.txt"
            out_file.write_bytes(enc)

            if isinstance(b.get("phraseList"), dict):
                for pk, pv in info["phraseList"].items():
                    if pk in b["phraseList"]:
                        b["phraseList"][pk] = pv

            b["v2"] = True
            b["_hasSpeech"] = True
            b["_partialSpeech"] = True
            b["_speechNote"] = info["source_note"]
            b["_localSpeech"] = f"data/speech/{uname}.txt"
            updated += 1
            print(f"  [OK] {uname} -> {out_file.name}")

    if updated > 0:
        if "meta" not in data or not isinstance(data["meta"], dict):
            data["meta"] = {}
        data["meta"]["speechBotCount"] = sum(
            1 for g in data.get("botGroups", []) for b in g.get("botPersonalities", []) if b.get("_hasSpeech")
        )
        archive_path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        print(f"[+] Updated {archive_path} (speechBotCount={data['meta']['speechBotCount']})")

    return updated


def _png_chunk(tag: bytes, payload: bytes) -> bytes:
    crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
    return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)


def _write_fallback_icon_png(path: Path, size: int) -> None:
    rows = []
    radius = size * 0.22
    bg_top = (129, 182, 76)
    bg_bot = (92, 140, 48)
    fg = (255, 255, 255)

    for y in range(size):
        row = bytearray([0])
        ny = (y + 0.5) / size
        t = y / max(1, size - 1)
        br = int(bg_top[0] * (1 - t) + bg_bot[0] * t)
        bg = int(bg_top[1] * (1 - t) + bg_bot[1] * t)
        bb = int(bg_top[2] * (1 - t) + bg_bot[2] * t)

        for x in range(size):
            nx = (x + 0.5) / size
            cx = max(radius, min(size - radius, x + 0.5))
            cy = max(radius, min(size - radius, y + 0.5))
            dist = math.hypot((x + 0.5) - cx, (y + 0.5) - cy) - radius
            alpha = max(0.0, min(1.0, 0.5 - dist))
            if alpha <= 0.0:
                row.extend((0, 0, 0, 0))
                continue

            in_head = math.hypot(nx - 0.5, ny - 0.30) <= 0.145
            in_collar = 0.43 <= ny <= 0.50 and abs(nx - 0.5) <= 0.175
            in_stem = 0.49 <= ny <= 0.72 and abs(nx - 0.5) <= (0.095 + (ny - 0.49) * 0.42)
            in_base = 0.71 <= ny <= 0.81 and abs(nx - 0.5) <= 0.265

            if in_head or in_collar or in_stem or in_base:
                row.extend((fg[0], fg[1], fg[2], int(round(alpha * 255))))
            else:
                row.extend((br, bg, bb, int(round(alpha * 255))))
        rows.append(bytes(row))

    raw = b"".join(rows)
    ihdr = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    png = (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", ihdr)
        + _png_chunk(b"IDAT", zlib.compress(raw, level=9))
        + _png_chunk(b"IEND", b"")
    )
    path.write_bytes(png)


def ensure_chrome_png_icons(root_dir: Path) -> bool:
    icons_dir = root_dir / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)
    svg_path = icons_dir / "icon.svg"

    missing_sizes = [s for s in CHROME_ICON_SIZES if not (icons_dir / f"icon-{s}.png").is_file()]
    if not missing_sizes:
        print("  [OK] Chrome PNG icons present.")
        return False

    if svg_path.is_file():
        try:
            import cairosvg  # type: ignore

            for s in missing_sizes:
                cairosvg.svg2png(
                    url=str(svg_path),
                    write_to=str(icons_dir / f"icon-{s}.png"),
                    output_width=s,
                    output_height=s,
                )
            print("  [OK] Rendered icons via cairosvg.")
            return False
        except Exception:
            pass

        inkscape = shutil.which("inkscape")
        if inkscape:
            try:
                for s in missing_sizes:
                    subprocess.run(
                        [
                            inkscape,
                            str(svg_path),
                            "--export-type=png",
                            f"--export-filename={icons_dir / f'icon-{s}.png'}",
                            "-w",
                            str(s),
                            "-h",
                            str(s),
                        ],
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                    )
                print("  [OK] Rendered icons via inkscape.")
                return False
            except Exception:
                pass

    for s in missing_sizes:
        _write_fallback_icon_png(icons_dir / f"icon-{s}.png", s)
    print("  [OK] Generated fallback PNG icons for Chrome.")
    return True


def build_chrome_speech_rules(root_dir: Path, archive_data: dict) -> list:
    slug_to_rel = dict(LOCAL_SPEECH_FALLBACKS)
    for g in archive_data.get("botGroups", []):
        for b in g.get("botPersonalities", []):
            uname = (b.get("username") or "").strip()
            rel = (b.get("_localSpeech") or "").strip()
            if uname and rel:
                slug_to_rel[uname.lower()] = rel

    slug_to_alias = {}
    for g in archive_data.get("botGroups", []):
        for b in g.get("botPersonalities", []):
            uname = (b.get("username") or "").strip().lower()
            alias = (b.get("_speechAlias") or "").strip().lower()
            if uname and alias and uname != alias:
                slug_to_alias[uname] = alias
                if alias in slug_to_rel and uname not in slug_to_rel:
                    slug_to_rel[uname] = slug_to_rel[alias]

    rules = []
    rule_id = 1
    for slug_lower, alias in sorted(slug_to_alias.items()):
        if slug_lower in slug_to_rel:
            continue
        rules.append(
            {
                "id": rule_id,
                "priority": 1,
                "action": {
                    "type": "redirect",
                    "redirect": {
                        "regexSubstitution": f"https://speech-assets.chess.com/encrypted/{urllib.parse.quote(alias, safe='-_.')}/\\1"
                    },
                },
                "condition": {
                    "regexFilter": f"^https://speech-assets\\.chess\\.com/encrypted/{re.escape(urllib.parse.quote(slug_lower, safe='-_.'))}/(.*)$",
                    "isUrlFilterCaseSensitive": False,
                    "resourceTypes": ["xmlhttprequest", "other"],
                },
            }
        )
        rule_id += 1
    for slug_lower, rel_path in sorted(slug_to_rel.items()):
        clean_rel = rel_path.lstrip("/")
        if not (root_dir / clean_rel).is_file():
            continue
        encoded_ext_path = "/" + "/".join(urllib.parse.quote(p) for p in clean_rel.split("/"))
        encoded_slug = urllib.parse.quote(slug_lower, safe="-_.")
        rules.append(
            {
                "id": rule_id,
                "priority": 1,
                "action": {
                    "type": "redirect",
                    "redirect": {"extensionPath": encoded_ext_path},
                },
                "condition": {
                    "urlFilter": f"||speech-assets.chess.com/encrypted/{encoded_slug}/",
                    "isUrlFilterCaseSensitive": False,
                    "resourceTypes": ["xmlhttprequest", "other"],
                },
            }
        )
        rule_id += 1
    return rules


def build_chrome_manifest(ff_manifest: dict) -> dict:
    icon_map = {str(s): f"icons/icon-{s}.png" for s in CHROME_ICON_SIZES}
    return {
        "manifest_version": 3,
        "name": ff_manifest.get("name", PRODUCT_NAME),
        "version": ff_manifest.get("version", "2.6.0"),
        "description": ff_manifest.get("description", ""),
        "icons": icon_map,
        "permissions": ["storage", "declarativeNetRequest"],
        "host_permissions": [
            "*://www.chess.com/*",
            "*://api.chess.com/*",
            "*://speech-assets.chess.com/*",
        ],
        "background": {
            "service_worker": "background.js",
        },
        "declarative_net_request": {
            "rule_resources": [
                {
                    "id": "speech_redirects",
                    "enabled": True,
                    "path": "rules_speech.json",
                }
            ]
        },
        "content_scripts": [
            {
                "matches": ["*://www.chess.com/play/computer*"],
                "js": ["page_hook.js"],
                "run_at": "document_start",
                "world": "MAIN",
            },
            {
                "matches": ["*://www.chess.com/play/computer*"],
                "js": ["content.js"],
                "css": ["styles.css"],
                "run_at": "document_start",
                "world": "ISOLATED",
            },
        ],
        "action": {
            "default_icon": icon_map,
            "default_title": ff_manifest.get("browser_action", {}).get(
                "default_title", ff_manifest.get("name", PRODUCT_NAME)
            ),
            "default_popup": ff_manifest.get("browser_action", {}).get("default_popup", "popup.html"),
        },
        "web_accessible_resources": [
            {
                "resources": [
                    "data/archived_bots.json",
                    "data/speech/*",
                    "data/books/*",
                ],
                "matches": [
                    "*://www.chess.com/*",
                    "*://*.chess.com/*",
                ],
            }
        ],
    }


def _copy_dir_filtered(src_dir: Path, dst_dir: Path) -> int:
    count = 0
    for fp in sorted(src_dir.rglob("*")):
        if not fp.is_file():
            continue
        if fp.name in IGNORED_FILENAMES or fp.suffix.lower() in {".bak", ".tmp"}:
            continue
        out = dst_dir / fp.relative_to(src_dir)
        out.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(fp, out)
        count += 1
    return count


def _zip_directory(src_dir: Path, zip_path: Path) -> tuple:
    added = 0
    raw_bytes = 0
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as zf:
        for fp in sorted(src_dir.rglob("*")):
            if not fp.is_file():
                continue
            rel = fp.relative_to(src_dir).as_posix()
            zf.write(fp, arcname=rel)
            added += 1
            raw_bytes += fp.stat().st_size
    return added, raw_bytes


def _stage_files(file_map, dst_dir: Path, patch_popup: bool = False) -> list:
    missing = []
    for rel_src, out_name in file_map:
        fp = SRC_DIR / rel_src
        if not fp.is_file():
            missing.append(rel_src)
            continue
        dst = dst_dir / out_name
        if patch_popup and out_name == "popup.js":
            raw_popup = fp.read_text(encoding="utf-8")
            if "globalThis.browser" not in raw_popup:
                raw_popup = BROWSER_SHIM + "\n" + raw_popup
            dst.write_text(raw_popup, encoding="utf-8")
        else:
            shutil.copy2(fp, dst)
    return missing


def _stage_assets(root_dir: Path, dst_dir: Path) -> list:
    missing = []
    for dname in ("data", "icons"):
        dp = root_dir / dname
        if dp.is_dir():
            _copy_dir_filtered(dp, dst_dir / dname)
        else:
            missing.append(f"{dname}/")
    return missing


def build_firefox_package(root_dir: Path, ff_manifest: dict) -> tuple:
    version = str(ff_manifest.get("version", "0.0.0")).strip()
    dist_dir = root_dir / "dist"
    unpacked_dir = dist_dir / "firefox-unpacked"
    if unpacked_dir.exists():
        shutil.rmtree(unpacked_dir)
    unpacked_dir.mkdir(parents=True, exist_ok=True)

    missing = _stage_files(FIREFOX_FILES, unpacked_dir)
    missing += _stage_assets(root_dir, unpacked_dir)
    (unpacked_dir / "manifest.json").write_text(
        json.dumps(ff_manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    zip_path = dist_dir / f"{PACKAGE_SLUG}-firefox-v{version}.zip"
    added, _ = _zip_directory(unpacked_dir, zip_path)
    print(
        f"  [firefox] {zip_path.name} ({added} files, {zip_path.stat().st_size / (1024 * 1024):.2f} MB)"
    )
    print(f"  [unpacked] {unpacked_dir}")
    if missing:
        print(f"    missing: {', '.join(missing)}")
    return zip_path, unpacked_dir


def build_chrome_package(root_dir: Path, ff_manifest: dict, archive_data: dict) -> tuple:
    version = str(ff_manifest.get("version", "2.6.0")).strip()
    dist_dir = root_dir / "dist"
    unpacked_dir = dist_dir / "chrome-unpacked"
    if unpacked_dir.exists():
        shutil.rmtree(unpacked_dir)
    unpacked_dir.mkdir(parents=True, exist_ok=True)

    missing = _stage_files(CHROME_FILES, unpacked_dir, patch_popup=True)
    missing += _stage_assets(root_dir, unpacked_dir)

    chrome_manifest = build_chrome_manifest(ff_manifest)
    (unpacked_dir / "manifest.json").write_text(
        json.dumps(chrome_manifest, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    rules = build_chrome_speech_rules(root_dir, archive_data)
    (unpacked_dir / "rules_speech.json").write_text(
        json.dumps(rules, indent=2, ensure_ascii=False), encoding="utf-8"
    )

    zip_path = dist_dir / f"{PACKAGE_SLUG}-chrome-v{version}.zip"
    added, _ = _zip_directory(unpacked_dir, zip_path)
    print(
        f"  [chrome]  {zip_path.name} ({added} files, {len(rules)} rules, {zip_path.stat().st_size / (1024 * 1024):.2f} MB)"
    )
    print(f"  [unpacked] {unpacked_dir}")
    if missing:
        print(f"    missing: {', '.join(missing)}")
    return zip_path, unpacked_dir


def compute_stats(root_dir: Path, archive_data: dict) -> dict:
    groups = archive_data.get("botGroups", [])
    bots = [b for g in groups for b in g.get("botPersonalities", [])]
    partial = sum(1 for b in bots if b.get("_partialSpeech"))
    with_speech = sum(1 for b in bots if b.get("_hasSpeech"))
    books_dir = root_dir / "data" / "books"
    books = len(list(books_dir.glob("*.bin"))) if books_dir.is_dir() else 0
    return {
        "groups": len(groups),
        "bots": len(bots),
        "speech": with_speech,
        "speech_partial": partial,
        "speech_full": with_speech - partial,
        "silent": len(bots) - with_speech,
        "books": books,
    }


def main():
    ap = argparse.ArgumentParser(description="Prepare speech data and build Noxium Firefox + Chrome packages.")
    ap.add_argument(
        "--archive",
        default=str(REPO_ROOT / "data" / "archived_bots.json"),
        help="Path to data/archived_bots.json",
    )
    ap.add_argument("--skip-backfill", action="store_true", help="Skip speech backfill")
    ap.add_argument("--force", action="store_true", help="Overwrite existing speech files")
    args = ap.parse_args()

    archive_path = Path(args.archive).resolve()
    if not archive_path.is_file():
        print(f"Not found: {archive_path}")
        sys.exit(1)

    root_dir = REPO_ROOT
    manifest_path = SRC_DIR / "firefox" / "manifest.json"
    if not manifest_path.is_file():
        print(f"Not found: {manifest_path}")
        sys.exit(1)

    if not args.skip_backfill:
        print("Backfilling speech...")
        backfill_cat_bots(archive_path, force=args.force)

    print("Checking icons...")
    ensure_chrome_png_icons(root_dir)

    print("Packaging builds...")
    ff_manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    archive_data = json.loads(archive_path.read_text(encoding="utf-8"))

    stats = compute_stats(root_dir, archive_data)
    ff_manifest["description"] = (
        f"Unofficial archive of {stats['bots']} retired seasonal & event Chess.com bots (2021-2026) "
        f"with {stats['books']} opening books & year filter tabs. Not affiliated with Chess.com."
    )
    print(
        f"  [stats] {stats['groups']} groups, {stats['bots']} bots, {stats['speech']} with speech "
        f"({stats['speech_full']} full + {stats['speech_partial']} partial), "
        f"{stats['silent']} silent, {stats['books']} books"
    )
    print("  Keep README.md numbers in sync with the line above.")

    build_firefox_package(root_dir, ff_manifest)
    build_chrome_package(root_dir, ff_manifest, archive_data)


if __name__ == "__main__":
    main()
