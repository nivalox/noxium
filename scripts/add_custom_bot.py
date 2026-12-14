#!/usr/bin/env python3
r"""
scripts/add_custom_bot.py
------------------------
Create completely custom / joke bots locally and add them straight into your
Noxium extension - 100% offline (zero Chess.com API or CDN requests).

Features:
  - Asks for any local image file (PNG, JPG, WEBP, GIF) and embeds it directly
    as a data URI (auto-resized to 200x200 if Pillow is installed) so it shows
    up immediately on Chess.com without needing external hosting or CDN URLs.
  - Supports custom text tabs (like "Extras") or numeric years (like 2026).
  - Supports custom in-game chat lines (phraseList) typed interactively OR
    loaded from a JSON file, plus optional encrypted speech blobs.
  - Rebuilds the Firefox and Chrome packages with scripts/release_prep.py.

Examples:
  # Interactive mode (just run and follow the prompts; supports drag & drop):
  python scripts/add_custom_bot.py

  # One-liner CLI mode:
  python scripts/add_custom_bot.py ^
      --name "Dehydrated Martin" ^
      --image ".\dehydrated_martin.png" ^
      --rating 250 ^
      --rating-text "???" ^
      --group "Meme Bots" ^
      --year Extras ^
      --book martin_enev ^
      --description "Please give me water."

  # Generate a blank phraseList JSON template to write custom dialogue:
  python scripts/add_custom_bot.py --speech-template my_bot_lines.json

  # Remove a custom bot by username:
  python scripts/add_custom_bot.py --remove custom-dehydrated-martin-BOT
"""

import argparse
import base64
import datetime
import hashlib
import io
import json
import mimetypes
import re
import subprocess
import sys
import uuid
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
RELEASE_SCRIPT = Path(__file__).resolve().parent / "release_prep.py"

NS = uuid.UUID("c0ffee00-1234-5678-9abc-def012345678")

EMPTY_PHRASE_LIST = {
    "won": "", "lost": "", "draw": "", "winning": "", "losing": "",
    "givingCheck": "", "beingChecked": "", "capturingQueen": "", "queenCaptured": "",
    "promotingPawn": "", "playerPawnPromote": "", "firstCapture": "", "threatening": "",
    "computerHasMateInX": "", "playerHasMateInX": "", "random": "",
    "openingE4": "", "openingD4": "", "openingC4English": "", "openingNf3": "",
    "openingE4E5KingsPawn": "", "openingE4C5Sicilian": "", "openingE4C6Carokann": "",
    "openingE4E6French": "", "openingD4Nf6Indian": "", "openingD4D5QueensGambit": "",
    "openingOther": "", "userSpendsMoreThan15SecondsOnAMove": "",
    "userSpendsMoreThan1MinuteOnAMove": "", "userSpendsMoreThan3MinutesOnMove": "",
}

QUICK_PHRASE_PROMPTS = [
    ("won", "When the bot WINS"),
    ("lost", "When the bot LOSES"),
    ("draw", "On a DRAW"),
    ("givingCheck", "When the bot gives CHECK"),
    ("beingChecked", "When YOU check the bot"),
    ("capturingQueen", "When the bot takes YOUR queen"),
    ("queenCaptured", "When YOU take the bot's queen"),
    ("firstCapture", "On the FIRST capture"),
    ("random", "Random mid-game line"),
]

DEFAULT_AVATAR = "https://www.chess.com/bundles/web/images/noavatar_l.84a92436.gif"


def rating_to_skill(r: int) -> int:
    if r <= 275: return 1
    if r <= 350: return 2
    if r <= 500: return 3
    if r <= 650: return 4
    if r <= 850: return 6
    if r <= 1000: return 7
    if r <= 1200: return 9
    if r <= 1400: return 10
    if r <= 1600: return 12
    if r <= 1750: return 14
    if r <= 1900: return 15
    if r <= 2050: return 17
    if r <= 2250: return 19
    if r <= 2500: return 21
    if r <= 2750: return 23
    return 25


def rating_to_pers(r: int) -> str:
    if r <= 450: return "PERSONALITY_UNSPECIFIED_BEGINNER"
    if r <= 1100: return "PERSONALITY_UNSPECIFIED_AGGRESSIVE"
    if r <= 1650: return "PERSONALITY_UNSPECIFIED_DEFENSIVE"
    if r <= 2200: return "PERSONALITY_UNSPECIFIED_POSITIONAL"
    return "PERSONALITY_UNSPECIFIED_DEFAULT"


def guess_book(rating: int) -> str:
    if rating <= 450: return "beginner"
    if rating <= 1000: return "winger"
    if rating <= 1650: return "gambit"
    if rating <= 2200: return "aggressive"
    return "komodo"


def make_username(display_name: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", display_name.strip()).strip("-")
    if not slug:
        slug = "joke"
    return f"custom-{slug.lower()}-BOT"


def make_uid(uname: str) -> int:
    h = int(hashlib.md5(uname.lower().encode("utf-8")).hexdigest()[:8], 16)
    return 950000000 + (h % 49999999)


def parse_year_tab(raw):
    """Return int for numeric years (e.g. '2026' -> 2026), or stripped string for custom tabs (e.g. 'Extras')."""
    s = str(raw).strip()
    if re.fullmatch(r"\d{1,4}", s):
        return int(s)
    return s


def same_year_tab(a, b) -> bool:
    return str(a).strip().lower() == str(b).strip().lower()


def group_sort_key(g: dict):
    y = g.get("year")
    if isinstance(y, int):
        return (0, -y, "", g.get("name", ""))
    s = str(y).strip()
    if re.fullmatch(r"\d{1,4}", s):
        return (0, -int(s), "", g.get("name", ""))
    return (1, 0, s.lower(), g.get("name", ""))


def encode_local_image(image_arg: str, max_size: int = 200) -> str:
    """
    Convert a local image file to a base64 data URI so Chess.com renders it
    immediately with zero external hosting or CDN lookups.
    If Pillow is installed, center-crops & resizes static images to 200x200
    to keep archived_bots.json fast and small.
    """
    cleaned = image_arg.strip().strip('"').strip("'")
    if not cleaned:
        return DEFAULT_AVATAR

    # Allow direct URL or pre-built data URI if user pasted one
    if cleaned.startswith(("http://", "https://", "data:image/")):
        return cleaned

    img_path = Path(cleaned)
    if not img_path.is_file():
        print(f"[!] Image file not found: {img_path}")
        sys.exit(1)

    raw_bytes = img_path.read_bytes()
    ext = img_path.suffix.lower()
    mime, _ = mimetypes.guess_type(str(img_path))
    if not mime or not mime.startswith("image/"):
        mime = {
            ".png": "image/png",
            ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg",
            ".webp": "image/webp",
            ".gif": "image/gif",
        }.get(ext, "image/png")

    # Try resizing static images to 200x200 with Pillow (if installed) to keep JSON snappy
    if ext != ".gif":
        try:
            from PIL import Image, ImageOps
            with Image.open(io.BytesIO(raw_bytes)) as im:
                im = ImageOps.exif_transpose(im)
                im = ImageOps.fit(im, (max_size, max_size), method=Image.Resampling.LANCZOS)
                buf = io.BytesIO()
                if im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info):
                    im.convert("RGBA").save(buf, format="PNG", optimize=True)
                    mime = "image/png"
                else:
                    im.convert("RGB").save(buf, format="JPEG", quality=85, optimize=True)
                    mime = "image/jpeg"
                raw_bytes = buf.getvalue()
                print(f"[+] Resized avatar to {max_size}x{max_size} ({len(raw_bytes):,} bytes, {mime})")
        except ImportError:
            if len(raw_bytes) > 250_000:
                print(f"[!] Note: {img_path.name} is {len(raw_bytes):,} bytes (install Pillow with `pip install pillow` to auto-shrink avatars to 200x200).")
        except Exception as e:
            print(f"[!] Pillow resize skipped ({e}); embedding original image bytes.")

    b64 = base64.b64encode(raw_bytes).decode("ascii")
    print(f"[+] Embedded local image -> data URI ({len(raw_bytes):,} bytes)")
    return f"data:{mime};base64,{b64}"


SPEECH_MAP_TO_PHRASE_KEY = {
    "computer_win_by_checkmate": "won",
    "computer_wins": "won",
    "computer_win": "won",
    "player_win_by_checkmate": "lost",
    "player_wins": "lost",
    "player_win": "lost",
    "computer_loses": "lost",
    "computer_gameover_draw": "draw",
    "player_gameover_draw": "draw",
    "gameover_draw": "draw",
    "computer_strong_advantage": "winning",
    "computer_winning": "winning",
    "player_strong_advantage": "losing",
    "computer_losing": "losing",
    "computer_gives_check": "givingCheck",
    "player_gives_check": "beingChecked",
    "computer_captures_queen": "capturingQueen",
    "player_captures_queen": "queenCaptured",
    "computer_promotes": "promotingPawn",
    "player_promotes": "playerPawnPromote",
    "computer_first_capture": "firstCapture",
    "player_first_capture": "firstCapture",
    "computer_threat": "threatening",
    "computer_has_mate_in_x": "computerHasMateInX",
    "player_has_mate_in_x": "playerHasMateInX",
    "computer_idle_banter": "random",
    "computer_starts": "random",
    "player_starts": "random",
    "computer_opening_e4": "openingE4",
    "computer_opening_d4": "openingD4",
    "computer_opening_c4_english": "openingC4English",
    "computer_opening_nf3": "openingNf3",
    "computer_opening_e4_e5_kings_pawn": "openingE4E5KingsPawn",
    "computer_opening_e4_c5_sicilian": "openingE4C5Sicilian",
    "computer_opening_e4_c6_caro_kann": "openingE4C6Carokann",
    "computer_opening_e4_e6_french": "openingE4E6French",
    "computer_opening_d4_nf6_indian": "openingD4Nf6Indian",
    "computer_opening_d4_d5_queens_gambit": "openingD4D5QueensGambit",
    "computer_opening_other": "openingOther",
    "player_opening_e4": "openingE4",
    "player_opening_d4": "openingD4",
    "player_opening_c4_english": "openingC4English",
    "player_opening_nf3": "openingNf3",
    "player_opening_e4_e5_kings_pawn": "openingE4E5KingsPawn",
    "player_opening_e4_c5_sicilian": "openingE4C5Sicilian",
    "player_opening_e4_c6_caro_kann": "openingE4C6Carokann",
    "player_opening_e4_e6_french": "openingE4E6French",
    "player_opening_d4_nf6_indian": "openingD4Nf6Indian",
    "player_opening_d4_d5_queens_gambit": "openingD4D5QueensGambit",
    "player_opening_other": "openingOther",
    "player_idle_15s": "userSpendsMoreThan15SecondsOnAMove",
    "player_idle_1m": "userSpendsMoreThan1MinuteOnAMove",
    "player_idle_3m": "userSpendsMoreThan3MinutesOnMove",
}


SPEECH_XOR_KEY = b"cH3$sWh1$p3rER"

PHRASE_KEY_TO_SPEECH_MAP = {
    "won": ["botchat-computer_win_by_checkmate-1"],
    "lost": ["botchat-player_win_by_checkmate-1"],
    "draw": ["botchat-computer_gameover_draw-1", "botchat-player_gameover_draw-1"],
    "winning": ["botchat-computer_strong_advantage-1"],
    "losing": ["botchat-player_strong_advantage-1"],
    "givingCheck": ["botchat-computer_gives_check-1"],
    "beingChecked": ["botchat-player_gives_check-1"],
    "capturingQueen": ["botchat-computer_captures_queen-1"],
    "queenCaptured": ["botchat-player_captures_queen-1"],
    "promotingPawn": ["botchat-computer_promotes-1"],
    "playerPawnPromote": ["botchat-player_promotes-1"],
    "firstCapture": ["botchat-computer_first_capture-1", "botchat-player_first_capture-1"],
    "threatening": ["botchat-computer_threat-1"],
    "computerHasMateInX": ["botchat-computer_has_mate_in_x-1"],
    "playerHasMateInX": ["botchat-player_has_mate_in_x-1"],
    "random": ["botchat-computer_idle_banter-1", "botchat-computer_starts-1", "botchat-player_starts-1"],
    "openingE4": ["botchat-computer_opening_e4-1", "botchat-player_opening_e4-1"],
    "openingD4": ["botchat-computer_opening_d4-1", "botchat-player_opening_d4-1"],
    "openingC4English": ["botchat-computer_opening_c4_english-1", "botchat-player_opening_c4_english-1"],
    "openingNf3": ["botchat-computer_opening_nf3-1", "botchat-player_opening_nf3-1"],
    "openingE4E5KingsPawn": ["botchat-computer_opening_e4_e5_kings_pawn-1", "botchat-player_opening_e4_e5_kings_pawn-1"],
    "openingE4C5Sicilian": ["botchat-computer_opening_e4_c5_sicilian-1", "botchat-player_opening_e4_c5_sicilian-1"],
    "openingE4C6Carokann": ["botchat-computer_opening_e4_c6_caro_kann-1", "botchat-player_opening_e4_c6_caro_kann-1"],
    "openingE4E6French": ["botchat-computer_opening_e4_e6_french-1", "botchat-player_opening_e4_e6_french-1"],
    "openingD4Nf6Indian": ["botchat-computer_opening_d4_nf6_indian-1", "botchat-player_opening_d4_nf6_indian-1"],
    "openingD4D5QueensGambit": ["botchat-computer_opening_d4_d5_queens_gambit-1", "botchat-player_opening_d4_d5_queens_gambit-1"],
    "openingOther": ["botchat-computer_opening_other-1", "botchat-player_opening_other-1"],
    "userSpendsMoreThan15SecondsOnAMove": ["botchat-player_idle_15s-1"],
    "userSpendsMoreThan1MinuteOnAMove": ["botchat-player_idle_1m-1"],
    "userSpendsMoreThan3MinutesOnMove": ["botchat-player_idle_3m-1"],
}


def xor_bytes(data: bytes, key: bytes = SPEECH_XOR_KEY) -> bytes:
    klen = len(key)
    return bytes(b ^ key[i % klen] for i, b in enumerate(data))


def sanitize_speech_payload(payload_dict: dict, fallback_intro: str = "") -> dict:
    """
    1) Replace literal ASCII '*' with Unicode asterisk '∗' (U+2217) so Chess.com doesn't strip it.
    2) Guarantee both botchat-player_starts-1 and botchat-computer_starts-1 exist so the
       bot-picker preview bubble always pops up when you click the bot.
    """
    out = dict(payload_dict)
    smap = out.get("speech_map")
    if isinstance(smap, dict):
        cleaned = {
            k: (v.replace("*", "∗") if isinstance(v, str) else v)
            for k, v in smap.items()
        }
        fb = (fallback_intro or "").replace("*", "∗").strip()
        if "botchat-player_starts-1" not in cleaned:
            if "botchat-computer_starts-1" in cleaned:
                for k, v in list(cleaned.items()):
                    if k.startswith("botchat-computer_starts-"):
                        cleaned[k.replace("botchat-computer_starts-", "botchat-player_starts-", 1)] = v
            elif fb:
                cleaned["botchat-player_starts-1"] = fb
        if "botchat-computer_starts-1" not in cleaned:
            if "botchat-player_starts-1" in cleaned:
                for k, v in list(cleaned.items()):
                    if k.startswith("botchat-player_starts-"):
                        cleaned[k.replace("botchat-player_starts-", "botchat-computer_starts-", 1)] = v
            elif fb:
                cleaned["botchat-computer_starts-1"] = fb
        out["speech_map"] = cleaned
    return out


def encrypt_speech_payload(payload_dict: dict, fallback_intro: str = "") -> bytes:
    """
    Encrypt a v2 speech JSON object ({"bot_actions": {}, "speech_map": {...}})
    using Chess.com's repeating-key XOR cipher + Base64.
    Uses ensure_ascii=True so non-ASCII punctuation (curly quotes, Unicode asterisks)
    stays 7-bit ASCII and decodes identically in JS regardless of UTF-8 handling.
    """
    clean_payload = sanitize_speech_payload(payload_dict, fallback_intro=fallback_intro)
    json_bytes = json.dumps(clean_payload, separators=(",", ":"), ensure_ascii=True).encode("ascii")
    return base64.b64encode(xor_bytes(json_bytes, SPEECH_XOR_KEY))


def decrypt_speech_payload(raw_bytes: bytes) -> dict:
    """Decode a Base64 + XOR encrypted Chess.com speech file back into a dict."""
    decoded = base64.b64decode(raw_bytes.strip())
    plain = xor_bytes(decoded, SPEECH_XOR_KEY).decode("utf-8")
    return json.loads(plain)


def phrase_list_to_speech_payload(pl: dict) -> dict:
    """Wrap a v1 phraseList dict into a full v2 speech_map payload."""
    smap = {}
    for k, val in pl.items():
        if not val:
            continue
        txt = val[0] if isinstance(val, list) and val else str(val)
        for sm_key in PHRASE_KEY_TO_SPEECH_MAP.get(k, []):
            smap[sm_key] = txt
    return {"bot_actions": {}, "speech_map": smap}


def convert_speech_map_to_phrase_list(smap: dict) -> tuple:
    """
    Convert a decrypted Chess.com speech_map dict (keys like 'botchat-computer_gives_check-1')
    into a v1 inline phraseList dict. Prefers index -1 when multiple variants exist.
    Returns (phrase_list, filled_count).
    """
    pl = dict(EMPTY_PHRASE_LIST)
    for raw_key in sorted(smap.keys()):
        val = smap[raw_key]
        if not val:
            continue
        k = raw_key.strip()
        if k.startswith("botchat-"):
            k = k[len("botchat-"):]
        base = re.sub(r"-\d+$", "", k)
        target = SPEECH_MAP_TO_PHRASE_KEY.get(base)
        if target and not pl[target]:
            pl[target] = val[0] if isinstance(val, list) and val else str(val)
    filled = sum(1 for v in pl.values() if v)
    return pl, filled


def save_encrypted_v2_speech(payload_dict: dict, username: str, ext_dir: Path, fallback_intro: str = "") -> str:
    """Encrypt payload_dict and save to <ext_dir>/data/speech/<username>.txt."""
    speech_dir = ext_dir / "data" / "speech"
    speech_dir.mkdir(parents=True, exist_ok=True)
    enc = encrypt_speech_payload(payload_dict, fallback_intro=fallback_intro)
    dst = speech_dir / f"{username}.txt"
    dst.write_bytes(enc)
    rel_path = f"data/speech/{username}.txt"
    line_count = len(payload_dict.get("speech_map", {}))
    print(f"[+] Encrypted & bundled v2 speech ({line_count} lines, {len(enc):,} bytes) -> {rel_path}")
    return rel_path


def load_speech_file(speech_path_str: str, username: str, ext_dir: Path, fallback_intro: str = ""):
    """
    Loads a local speech file and ensures it is bundled as an encrypted v2 speech
    file at data/speech/<username>.txt (required by modern Chess.com /play/computer):
      - Decrypted Chess.com speech_map JSON ({"bot_actions": ..., "speech_map": {...}})
        -> preserves ALL randomized variants, XOR+Base64 encrypts into data/speech/<username>.txt.
      - Plaintext phraseList JSON -> converts to v2 speech_map & XOR+Base64 encrypts.
      - Already-encrypted v2 blob -> copied directly to data/speech/<username>.txt.
    Returns (has_speech, is_v2, phrase_list, local_rel_path).
    """
    sp_path = Path(speech_path_str.strip().strip('"').strip("'"))
    if not sp_path.is_file():
        print(f"[!] Speech file not found: {sp_path}")
        sys.exit(1)

    raw = sp_path.read_bytes()
    try:
        parsed = json.loads(raw.decode("utf-8"))
        if isinstance(parsed, dict):
            # Format 1: Decrypted Chess.com speech_map JSON
            if isinstance(parsed.get("speech_map"), dict):
                payload = {
                    "bot_actions": parsed.get("bot_actions") if isinstance(parsed.get("bot_actions"), dict) else {},
                    "speech_map": parsed["speech_map"],
                }
                pl, _ = convert_speech_map_to_phrase_list(payload["speech_map"])
                rel_path = save_encrypted_v2_speech(payload, username, ext_dir, fallback_intro=fallback_intro)
                return True, True, pl, rel_path

            if any(str(k).startswith("botchat-") for k in parsed.keys()):
                payload = {"bot_actions": {}, "speech_map": parsed}
                pl, _ = convert_speech_map_to_phrase_list(parsed)
                rel_path = save_encrypted_v2_speech(payload, username, ext_dir, fallback_intro=fallback_intro)
                return True, True, pl, rel_path

            # Format 2: Standard phraseList JSON -> wrap into v2 speech_map & encrypt
            if "phraseList" in parsed and isinstance(parsed["phraseList"], dict):
                parsed = parsed["phraseList"]
            overlap = set(parsed.keys()) & set(EMPTY_PHRASE_LIST.keys())
            if overlap:
                pl = dict(EMPTY_PHRASE_LIST)
                for k in overlap:
                    val = parsed[k]
                    pl[k] = val[0] if isinstance(val, list) and val else str(val or "")
                payload = phrase_list_to_speech_payload(pl)
                rel_path = save_encrypted_v2_speech(payload, username, ext_dir, fallback_intro=fallback_intro)
                return True, True, pl, rel_path
    except Exception:
        pass

    # Format 3: Already-encrypted v2 speech blob
    speech_dir = ext_dir / "data" / "speech"
    speech_dir.mkdir(parents=True, exist_ok=True)
    dst = speech_dir / f"{username}.txt"
    dst.write_bytes(raw)
    rel_path = f"data/speech/{username}.txt"
    print(f"[+] Bundled pre-encrypted v2 speech ({len(raw):,} bytes) -> {rel_path}")
    return True, True, dict(EMPTY_PHRASE_LIST), rel_path


def find_ext_dir(hint: str) -> Path:
    for p in (Path(hint), REPO_ROOT, Path(".")):
        if (p / "data" / "archived_bots.json").exists():
            return p
    raise FileNotFoundError(
        f"Could not find data/archived_bots.json inside '{hint}' or the repo root. "
        "Pass --ext-dir <path_to_repo_root>."
    )


def run_build():
    """Rebuild the Firefox and Chrome packages with scripts/release_prep.py."""
    if not RELEASE_SCRIPT.is_file():
        print(f"[!] Build script not found: {RELEASE_SCRIPT}")
        return
    result = subprocess.run([sys.executable, str(RELEASE_SCRIPT), "--skip-backfill"])
    if result.returncode != 0:
        print("[!] Build failed, see output above.")


def update_manifest(ext_dir: Path, bot_count: int):
    mpath = ext_dir / "src" / "firefox" / "manifest.json"
    if not mpath.exists():
        return
    mdata = json.loads(mpath.read_text(encoding="utf-8"))
    desc = mdata.get("description", "")
    new_desc = re.sub(r"\b\d+\s+retired seasonal", f"{bot_count} retired seasonal", desc)
    if new_desc != desc:
        mdata["description"] = new_desc
        mpath.write_text(json.dumps(mdata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def interactive_prompt(args):
    print("\n=== Create Custom Joke Bot (100% Local / Offline) ===")
    print("(Tip: drag & drop an image or speech file straight into this window)\n")

    args.name = input("Bot display name (e.g. Evil Martin): ").strip()
    if not args.name:
        print("Aborted: bot display name is required.")
        sys.exit(1)

    default_user = make_username(args.name)
    user_in = input(f"Internal username [default '{default_user}']: ").strip()
    args.username = user_in or default_user

    img_in = input("Image file path (PNG/JPG/WEBP/GIF - leave blank for default avatar): ").strip().strip('"').strip("'")
    if img_in:
        args.image = img_in

    rat_in = input("Rating [default 1500]: ").strip()
    if rat_in:
        args.rating = int(rat_in)

    rtxt_in = input("Custom rating label (optional, e.g. '???' or '9999' - leave blank for normal number): ").strip()
    if rtxt_in:
        args.rating_text = rtxt_in

    grp_in = input("Group name [default 'Custom Bots']: ").strip()
    args.group = grp_in or "Custom Bots"

    yr_in = input("Tab / Year (e.g. Extras, Custom, or 2026) [default 'Extras']: ").strip()
    args.year = parse_year_tab(yr_in) if yr_in else "Extras"

    cc_in = input("Country flag code (e.g. us, jp, no, xx for international) [default 'xx']: ").strip()
    if cc_in:
        args.country = cc_in

    bk_in = input("Opening book (e.g. martin_enev, winger, gambit, trapper, carlsen - blank to auto-pick): ").strip()
    if bk_in:
        args.book = bk_in

    desc_in = input("Picker bio / speech bubble text: ").strip()
    if desc_in:
        args.description = desc_in

    sp_in = input("Custom speech file path (.json or .txt - leave blank to type lines or skip): ").strip().strip('"').strip("'")
    if sp_in:
        args.speech = sp_in
    else:
        want_lines = input("Want to type quick in-game chat lines now? [y/N]: ").strip().lower()
        if want_lines in ("y", "yes"):
            print("  (Press Enter to skip any line)")
            custom_pl = {}
            for key, label in QUICK_PHRASE_PROMPTS:
                line = input(f"  {label}: ").strip()
                if line:
                    custom_pl[key] = line
            args._interactive_phrases = custom_pl

    return args


def main():
    ap = argparse.ArgumentParser(description="Create custom/joke bots locally for the Noxium extension (no CDN lookups).")
    ap.add_argument("--ext-dir", default=str(REPO_ROOT), help="Path to the repo root (default: this repo)")
    ap.add_argument("--no-build", action="store_true", help="Skip rebuilding the Firefox and Chrome packages in dist/")

    ap.add_argument("--name", help="Bot display name (e.g. 'Dehydrated Martin')")
    ap.add_argument("--username", help="Custom internal username (auto-generated if omitted)")
    ap.add_argument("--image", help="Path to local image file (PNG/JPG/WEBP/GIF) or image URL")
    ap.add_argument("--max-image-size", type=int, default=200, help="Resize static avatar to NxN if Pillow is installed (default 200)")
    ap.add_argument("--speech", help="Optional local speech file (plaintext phraseList .json or encrypted .txt)")
    ap.add_argument("--speech-alias", help="Reuse another bot's voice lines by username (e.g. MittensBot)")
    ap.add_argument("--rating", type=int, default=1500, help="Bot Elo rating (default 1500)")
    ap.add_argument("--rating-text", default="", help="Optional custom rating label (e.g. '???')")
    ap.add_argument("--group", default="Custom Bots", help="Group name in the archive (default 'Custom Bots')")
    ap.add_argument("--year", type=parse_year_tab, default="Extras", help="Tab or year (default 'Extras')")
    ap.add_argument("--book", help="Opening book key (e.g. winger, gambit, trapper, martin_enev)")
    ap.add_argument("--personality", help="Komodo personality override")
    ap.add_argument("--skill", type=int, help="Komodo skill level override (1-25)")
    ap.add_argument("--country", default="xx", help="2-letter country flag code (default 'xx')")
    ap.add_argument("--description", help="Bot bio shown in the speech bubble on /play/computer")

    ap.add_argument("--speech-template", help="Write a blank custom phraseList JSON template to this path and exit")
    ap.add_argument("--decode-speech", help="Decode an encrypted Chess.com speech file and print JSON")
    ap.add_argument("--remove", help="Remove a bot by username instead of adding")
    ap.add_argument("--list-groups", action="store_true", help="List existing archive groups and exit")
    ap.add_argument("--list-books", action="store_true", help="List available opening books and exit")
    args = ap.parse_args()
    args._interactive_phrases = {}

    if args.decode_speech:
        dec_path = Path(args.decode_speech.strip().strip('"').strip("'"))
        obj = decrypt_speech_payload(dec_path.read_bytes())
        print(json.dumps(obj, indent=2, ensure_ascii=False))
        return

    if args.speech_template:
        tpl_path = Path(args.speech_template)
        tpl_path.write_text(json.dumps(EMPTY_PHRASE_LIST, indent=2), encoding="utf-8")
        print(f"[+] Wrote blank speech template -> {tpl_path}")
        print("    Fill in any lines you want and pass it with: python scripts/add_custom_bot.py --speech", tpl_path)
        return

    ext_dir = find_ext_dir(args.ext_dir)
    dpath = ext_dir / "data" / "archived_bots.json"
    data = json.loads(dpath.read_text(encoding="utf-8"))
    available_books = set(data.get("meta", {}).get("booksAvailable", []))

    if args.list_groups:
        for g in data["botGroups"]:
            print(f"[{g['year']}] {g['name']} ({len(g['botPersonalities'])} bots)")
        return

    if args.list_books:
        print(", ".join(sorted(available_books)) if available_books else "(no booksAvailable list in meta)")
        return

    if args.remove:
        target = args.remove.strip().lower()
        removed = []
        new_groups = []
        for g in data["botGroups"]:
            kept = []
            for b in g["botPersonalities"]:
                if b["username"].lower() == target:
                    removed.append(f"[{g['year']}] {g['name']} | {b['name']} ({b['username']})")
                else:
                    kept.append(b)
            if kept:
                for idx, b in enumerate(kept, start=1):
                    b["sortOrder"] = idx
                g["botPersonalities"] = kept
                new_groups.append(g)
        if not removed:
            print(f"[!] Bot '{args.remove}' not found in archived_bots.json.")
            sys.exit(1)
        data["botGroups"] = new_groups
        data["meta"]["groupCount"] = len(data["botGroups"])
        data["meta"]["botCount"] = sum(len(g["botPersonalities"]) for g in data["botGroups"])
        data["meta"]["speechBotCount"] = sum(
            1 for g in data["botGroups"] for b in g["botPersonalities"] if b.get("_hasSpeech")
        )
        dpath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        update_manifest(ext_dir, data["meta"]["botCount"])
        if not args.no_build:
            run_build()
        print("[-] Removed:", removed)
        return

    # Interactive mode if --name wasn't passed on CLI
    if not args.name:
        args = interactive_prompt(args)

    display_name = args.name.strip()
    username = args.username or make_username(display_name)
    rating = args.rating
    year = args.year
    country = (args.country or "xx").lower()[:2]
    avatar_uri = encode_local_image(args.image or "", max_size=args.max_image_size)

    description = args.description if args.description is not None else f"Custom bot: {display_name}."

    # Speech handling (100% local)
    has_speech = False
    is_v2 = False
    phrase_list = dict(EMPTY_PHRASE_LIST)
    local_speech_rel = None

    if args.speech:
        has_speech, is_v2, phrase_list, local_speech_rel = load_speech_file(
            args.speech, username, ext_dir, fallback_intro=description
        )
    elif args._interactive_phrases:
        phrase_list.update(args._interactive_phrases)
        payload = phrase_list_to_speech_payload(phrase_list)
        local_speech_rel = save_encrypted_v2_speech(payload, username, ext_dir, fallback_intro=description)
        has_speech = True
        is_v2 = True
    elif args.speech_alias:
        has_speech = True
        is_v2 = True

    book = args.book or guess_book(rating)
    if available_books and book not in available_books:
        print(f"[!] Note: book '{book}' is not in meta.booksAvailable (keeping it anyway).")

    bot_obj = {
        "id": str(uuid.uuid5(NS, f"bot:{username.lower()}")),
        "sortOrder": 0,
        "username": username,
        "classification": args.group,
        "name": display_name,
        "userId": make_uid(username),
        "premium": False,
        "komodoSkillLevel": args.skill if args.skill is not None else rating_to_skill(rating),
        "adapt": False,
        "personality": args.personality or rating_to_pers(rating),
        "book": book,
        "countryCode": country,
        "rating": rating,
        "ratingText": args.rating_text,
        "description": description,
        "v2": is_v2,
        "themeUuid": "",
        "crownEarned": 0,
        "imageUrl": avatar_uri,
        "imageUrlOverride": "",
        "phraseList": phrase_list,
        "fenAsBlack": "",
        "fenAsWhite": "",
        "avatarWithoutBackground": avatar_uri if avatar_uri != DEFAULT_AVATAR else "",
        "hasCustomModal": False,
        "customModalRequiresAccountActivation": False,
        "_hasSpeech": has_speech,
        "_archiveYear": year,
        "_isCustom": True,
    }
    if local_speech_rel:
        bot_obj["_localSpeech"] = local_speech_rel
    elif args.speech_alias:
        bot_obj["_speechAlias"] = args.speech_alias.strip()

    # Replace existing copy of same username cleanly
    replaced = False
    cleaned_groups = []
    for g in data["botGroups"]:
        kept = []
        for b in g["botPersonalities"]:
            if b["username"].lower() == username.lower():
                replaced = True
            else:
                kept.append(b)
        if kept or (same_year_tab(g["year"], year) and g["name"] == args.group):
            g["botPersonalities"] = kept
            cleaned_groups.append(g)
    data["botGroups"] = cleaned_groups

    # Find or create target group
    target_group = None
    for g in data["botGroups"]:
        if same_year_tab(g["year"], year) and g["name"] == args.group:
            target_group = g
            break

    if target_group is None:
        slug_key = re.sub(r"[^a-z0-9]+", "-", args.group.lower()).strip("-")
        year_slug = re.sub(r"[^a-z0-9]+", "-", str(year).lower()).strip("-")
        target_group = {
            "uuid": str(uuid.uuid5(NS, f"group:{year}:{args.group}")),
            "name": args.group,
            "year": year,
            "clubUuid": "",
            "avatar": "",
            "configurationKey": f"archive-{year_slug}-{slug_key}",
            "botPersonalities": [],
        }
        data["botGroups"].append(target_group)

    target_group["botPersonalities"].append(bot_obj)

    data["botGroups"].sort(key=group_sort_key)
    for g in data["botGroups"]:
        g["botPersonalities"].sort(key=lambda b: (b.get("rating", 0), b.get("name", "")))
        for idx, b in enumerate(g["botPersonalities"], start=1):
            b["sortOrder"] = idx

    data["meta"]["generated"] = str(datetime.date.today())
    data["meta"]["groupCount"] = len(data["botGroups"])
    data["meta"]["botCount"] = sum(len(g["botPersonalities"]) for g in data["botGroups"])
    data["meta"]["speechBotCount"] = sum(
        1 for g in data["botGroups"] for b in g["botPersonalities"] if b.get("_hasSpeech")
    )

    dpath.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    update_manifest(ext_dir, data["meta"]["botCount"])

    if not args.no_build:
        run_build()

    verb = "Updated" if replaced else "Added"
    print(f"\n[+] {verb} [{year}] {args.group} | {display_name} ({username}, {rating} Elo, book={book}, custom_speech={has_speech})")
    print(f"[+] Archive totals: {data['meta']['botCount']} bots / {data['meta']['groupCount']} groups / {data['meta']['speechBotCount']} with speech")
    print("[*] Load dist/firefox-unpacked (about:debugging) or dist/chrome-unpacked (chrome://extensions), then hard-reload /play/computer (Ctrl+Shift+R).")


if __name__ == "__main__":
    main()
