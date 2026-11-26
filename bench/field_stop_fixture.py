"""Build a separate duel referee for the observed move-then-stop continuation."""
import os
from pathlib import Path
import shlex
import shutil
import subprocess


def build():
    official = Path("build/linux").resolve()
    target = Path("build/field-stop-referee").resolve()
    originals = official / "plugins/long_night"
    plugins = target / "plugins/long_night"
    plugins.mkdir(parents=True, exist_ok=True)
    for name in ("kuansong_cli", "match_game_runner", "libbot_core.so", "markdown2image", "pool_reader"):
        if not (target/name).exists():
            shutil.copy2(official/name, target/name)
    for item in originals.iterdir():
        if item.name != "libgame.so" and not (plugins/item.name).exists():
            if item.is_dir():
                shutil.copytree(item, plugins/item.name)
            else:
                shutil.copy2(item, plugins/item.name)
    source = Path("lgtbot/games/long_night/mygame.cc").resolve()
    text = source.read_text()
    anchor = "        active_stop = true;\n        if (!hide) player.NewContentRecord"
    state = "    int step;           //"
    if text.count(anchor) != 1 or text.count(state) != 1:
        raise RuntimeError("local referee source changed")
    text = text.replace(state,"    int walked_explicit_stops = 0;\n" + state)
    text = text.replace(anchor,
        "        if (Global().PlayerNum() == 2 && step > 1 && ++walked_explicit_stops == 2) {\n"
        "            Main().all_active_stop = false;\n"
        "        }\n" + anchor)
    fixture = target / "field_stop_mygame.cc"
    fixture.write_text(text)
    commands = subprocess.check_output(["ninja", "-t", "commands", "plugins/long_night/libgame.so"],
                                       cwd=official, text=True).splitlines()
    compile_line, = (line for line in commands if line.endswith(" -c " + str(source)))
    link_line, = (line for line in commands if " -o plugins/long_night/libgame.so " in line)
    flags = shlex.split(compile_line)
    obj = flags[flags.index("-o") + 1]
    field_obj = target / "field_stop.o"
    subprocess.run([*flags[:flags.index("-MD")], "-o", field_obj, "-c", fixture], check=True, cwd=official)
    linker = shlex.split(link_line.removeprefix(": && ").removesuffix(" && :"))
    linker = [v for v in linker if not v.startswith("-Wl,--dependency-file=")]
    linker[linker.index(obj)] = str(field_obj)
    dest = linker.index("-o")+1
    staging = plugins / "libgame.tmp.so"
    linker[dest] = str(staging)
    subprocess.run(linker, cwd=official, check=True)
    os.replace(staging, plugins/"libgame.so")


if __name__ == "__main__":
    build()
