"""Build the supplied game against the existing Linux training host."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import argparse
import hashlib
import json
import zipfile
import shlex
import shutil
import subprocess

root=Path(__file__).resolve().parents[1]
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("archive",type=Path,help="the referee source ZIP containing long_night/mygame.cc")
parser.add_argument("--output",type=Path,default=root/"build/nov28-zip-referee")
args=parser.parse_args()
here=args.output.resolve()
framework=root/"lgtbot"
official=root/"build/linux"
original=here/"source/long_night"
game=here/"training-src/long_night"
runner=here/"runner"
plugin=runner/"plugins/long_night"
obj=here/"objects"
plugin.mkdir(parents=True,exist_ok=True)
obj.mkdir(exist_ok=True)
with zipfile.ZipFile(args.archive) as source_zip:
    archived_files = []
    for info in source_zip.infolist():
        if info.is_dir():continue
        member=Path(info.filename)
        if member.parts[:1]!=("long_night",) or ".." in member.parts:
            raise ValueError(f"unexpected archive entry {member}")
        target=original.parent/member
        target.parent.mkdir(parents=True, exist_ok=True)
        data=source_zip.read(info)
        if not target.exists() or target.read_bytes()!=data:
            target.write_bytes(data)
        archived_files.append(target)
for f in archived_files:
    if f.is_dir():continue
    to=game/f.relative_to(original)
    to.parent.mkdir(parents=True,exist_ok=True)
    if f.suffix in (".cc",".h"):
        code=f.read_text(encoding="utf8")
        if f.name=="mygame.cc":
            code=code.replace("using namespace std;","#include \"utility/bench_seed.h\"\nusing namespace std;\nusing lgtbot::At;\nusing lgtbot::Markdown;\nusing lgtbot::PlayerID;\nusing MsgSenderBase = lgtbot::ChildMsgSenderBase;")
            assert code.count("srand((unsigned int)time(NULL))")==1
            code=code.replace("srand((unsigned int)time(NULL))","srand(lgtbot::BenchSeed())")
        if f.relative_to(original).as_posix()=="map/board.h":
            assert code.count("g(std::random_device{}())")==1
            code=code.replace("g(std::random_device{}())","g(lgtbot::BenchSeed())")
        if not to.exists() or to.read_text()!=code:to.write_text(code)
    elif not to.exists() or to.read_bytes()!=f.read_bytes():
        shutil.copy2(f,to)
for name in ("kuansong_cli","match_game_runner","libbot_core.so","pool_reader"):
    shutil.copy2(official/name,runner/name)
shutil.copy2(official/"markdown2image",runner/"markdown2image.qt")
shutil.copy2(root/"tools/referee_renderer.py",runner/"markdown2image")
(runner/"markdown2image").chmod(0o755)
shutil.copytree(game/"resource",plugin/"resource",dirs_exist_ok=True)
shutil.copy2(game/"icon.png",plugin/"icon.png")
commands=subprocess.check_output(["ninja","-t","commands","plugins/long_night/libgame.so"],cwd=official,text=True).splitlines()
oldgame=framework/"games/long_night"
def compile_unit(line):
    args=shlex.split(line)
    old_obj=args[args.index("-o")+1]
    src=Path(args[-1])
    if src.is_relative_to(oldgame):src=game/src.relative_to(oldgame)
    flags=[a.replace(str(oldgame),str(game)) for a in args[:args.index("-MD")]]
    dest=obj/(src.name+".o")
    log=obj/(src.name+".log")
    with log.open("w") as out:
        res=subprocess.run([*flags,"-fmax-errors=20","-o",dest,"-c",src],cwd=official,stdout=out,stderr=subprocess.STDOUT)
    if res.returncode:raise RuntimeError(f"Compile failed: {log}")
    return old_obj,str(dest)
units=[c for c in commands if " -c " in c and " -MD " in c]
with ThreadPoolExecutor(4) as pool:
    objs=dict(pool.map(compile_unit,units))
rule=obj/"long_night_rule.o"
subprocess.run(["objcopy","--input","binary","--output","elf64-x86-64","--binary-architecture","i386:x86-64","--rename-section",".data=.rodata,CONTENTS,ALLOC,LOAD,READONLY,DATA","--pad-to",hex((game/"rule.md").stat().st_size+16),"rule.md",rule],cwd=game,check=True)
objs["games/long_night_rule.o"]=str(rule)
link=shlex.split(next(c for c in commands if " -o plugins/long_night/libgame.so " in c).removeprefix(": && ").removesuffix(" && :"))
link=[objs.get(a,a) for a in link if not a.startswith("-Wl,--dependency-file=")]
link[link.index("-o")+1]=str(plugin/"libgame.so")
subprocess.run(link,cwd=official,check=True)
receipt=dict(source_archive_sha256=hashlib.sha256(args.archive.read_bytes()).hexdigest(),
             source_file_count=len(archived_files),
             plugin_sha256=hashlib.sha256((plugin/"libgame.so").read_bytes()).hexdigest(),
             host_commit=subprocess.check_output(["git","rev-parse","HEAD"],cwd=framework,text=True).strip(),
             compiler=subprocess.check_output(["c++","--version"],text=True).splitlines()[0])
(here/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
print(plugin/"libgame.so",flush=True)
