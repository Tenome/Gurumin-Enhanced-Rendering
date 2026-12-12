r"""Build a language pack (languages\<Language>\text and \voices) from another language's Gurumin install.

    make_language_pack.py --game <English game folder> --from <other game folder> --language Japanese
                          [--script-fixes <English Script Fix map.txt or map.itm> --itm-tool <itm_tool.py>]
                          [--table <translations.tsv>]

Every file of the other install that differs from the English game goes into the pack: wav\*.itm into voices,
everything else (scripts, fonts, title cards, the opening video, menu pictures) into text. Pictures that are not
the size of the English one are left out, because the English game.exe draws them with its own layout (the
English title screen, boss and area banners). Programs, DLLs and settings files (gurumin.def, sound.itm) are
left out too.

With --script-fixes, the fixes made to the English map script are merged into the other language's map script
(port_script_fixes.py), so the pack keeps the fixes and the PSP outfits. --itm-tool is gurumin-decomp's
tools/itm_tool.py, used to decode and encode the scripts. For Japanese the table script_fix_japanese.tsv next to
this tool is used unless --table names another.
"""
import argparse
import hashlib
import importlib.util
import os
import shutil
import struct
import sys

import port_script_fixes

NOT_LANGUAGE_FILES = {"gurumin.def", "sound.itm"}
NOT_LANGUAGE_EXTENSIONS = {".exe", ".dll", ".gdf", ".jpg", ".ini", ".log", ".txt"}


def game_files(root):
    files = {}
    for folder, _, names in os.walk(root):
        for name in names:
            path = os.path.join(folder, name)
            files[os.path.relpath(path, root).lower()] = path
    return files


def same_content(a, b):
    if os.path.getsize(a) != os.path.getsize(b):
        return False
    return hashlib.md5(open(a, "rb").read()).digest() == hashlib.md5(open(b, "rb").read()).digest()


def picture_size(path):
    """(width, height) of a picture the English program lays out by its own coordinates, or None for other files.
    .mmv: u16 width and height after "MV". .iti: u32 width and height after the id. .itm: a BMP (trailer type 0)."""
    data = open(path, "rb").read()
    extension = os.path.splitext(path)[1].lower()
    if extension == ".mmv":
        return struct.unpack_from("<HH", data, 2)
    if extension == ".iti":
        return struct.unpack_from("<II", data, 4)
    if extension == ".itm" and len(data) >= 12 and struct.unpack_from("<i", data, len(data) - 12)[0] == 0:
        return len(data)   # scrambled BMP: the same size in bytes means the same width and height
    return None


def language_files(english_game, other_game):
    """(relative path, path in the other game, "text" or "voices") for every file that differs. Pictures of
    another size than the English one are left out: the English game.exe draws them with the English layout."""
    english = game_files(english_game)
    for relative, path in sorted(game_files(other_game).items()):
        name = os.path.basename(relative)
        if name in NOT_LANGUAGE_FILES or os.path.splitext(name)[1] in NOT_LANGUAGE_EXTENSIONS:
            continue
        if relative not in english or same_content(path, english[relative]):
            continue
        if picture_size(path) != picture_size(english[relative]):
            print("left out (picture of another size): " + relative)
            continue
        part = "voices" if relative.startswith("wav" + os.sep) else "text"
        yield relative, path, part


def load_itm_tool(path):
    spec = importlib.util.spec_from_file_location("itm_tool", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def decoded_lines(itm_tool, path):
    data = open(path, "rb").read()
    if path.lower().endswith(".txt"):
        plain = data
    else:
        plain, ok, _ = itm_tool.decode(data, "map.itm")
        if not ok:
            sys.exit("%s: checksum mismatch, not a map.itm" % path)
    return plain.decode("cp932").split("\r\n")


def fixed_map(args, other_map):
    itm_tool = load_itm_tool(args.itm_tool)
    english = decoded_lines(itm_tool, os.path.join(args.game, "bin", "map.itm"))
    fixed = decoded_lines(itm_tool, args.script_fixes)
    other = decoded_lines(itm_tool, other_map)
    out, report = port_script_fixes.port(english, fixed, other)
    table_path = args.table or (os.path.join(os.path.dirname(os.path.abspath(__file__)), "script_fix_japanese.tsv")
                                if args.language.lower() == "japanese" else None)
    if table_path:
        table, kept_scripts = port_script_fixes.read_table(table_path)
        out, unused = port_script_fixes.apply_table(port_script_fixes.keep_scripts(out, other, kept_scripts), table)
        for key in unused:
            print("table row not used: " + key)
    print("map.itm: %d script fix changes merged" % len(report))
    return itm_tool.encode("\r\n".join(out).encode("cp932"), "map.itm")


GUIDE = """Gurumin Enhanced Rendering - language packs

Each folder here is a language you can pick in the launcher (More settings, Language) and with F9 in the game:

  languages\\<Language>\\text\\    replaces the game's text: scripts (.itm), fonts, title cards (.mmv), menus
  languages\\<Language>\\voices\\  replaces the voice files (wav\\*.itm)

Text and voices are picked separately, so Japanese voices work with English text. Voices change at once; the
text language changes the next time the game starts. A file a pack does not have comes from the game, so a pack
can be partial. Packs win over files in mod\\ of the same name.

Scripts must be encoded .itm files (gurumin-decomp tools/itm_tool.py encode <file.txt> <out> --name map.itm):
the game does not read .txt files, and a script that fails the game's check is skipped. Letters the game font
lacks go through text\\characters.tsv (see the mod's README).

tools/make_language_pack.py builds a pack from another language's install of the game, e.g. Japanese.
"""


def write_guide(languages_folder):
    path = os.path.join(languages_folder, "README.txt")
    if not os.path.exists(path):
        open(path, "w", newline="\r\n").write(GUIDE)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--game", required=True, help="the English game folder (the pack goes in its languages\\)")
    parser.add_argument("--from", dest="other", required=True, help="the other language's game folder")
    parser.add_argument("--language", required=True, help="the pack's name, e.g. Japanese")
    parser.add_argument("--script-fixes", help="the English Script Fix map.txt or map.itm")
    parser.add_argument("--itm-tool", help="gurumin-decomp tools/itm_tool.py (needed with --script-fixes)")
    parser.add_argument("--table", help="translations for the lines the fixes add (port_script_fixes.py)")
    args = parser.parse_args()
    if args.script_fixes and not args.itm_tool:
        parser.error("--script-fixes needs --itm-tool")

    pack = os.path.join(args.game, "languages", args.language)
    counts = {"text": 0, "voices": 0}
    for relative, path, part in language_files(args.game, args.other):
        target = os.path.join(pack, part, relative)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if args.script_fixes and relative == os.path.join("bin", "map.itm"):
            open(target, "wb").write(fixed_map(args, path))
        else:
            shutil.copyfile(path, target)
        counts[part] += 1
    write_guide(os.path.dirname(pack))
    print("%s: %d text files, %d voice files" % (pack, counts["text"], counts["voices"]))


if __name__ == "__main__":
    main()
