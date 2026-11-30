"""Rebuild one current finalist or an archived original from the extracted players package."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import zipfile
import io


def rebuild(root, name, output, jobs):
    selection = json.loads((root/"selection.json").read_text())
    if name not in selection["sha256"]:
        raise ValueError(f"unknown entrant {name}")
    source = root/"sources/current"
    if any(name == pair[0] for pair in selection["original_tuned_pairs"].values()):
        version = name.rsplit("_",1)[1]
        with zipfile.ZipFile(root/"sources/original-sources.zip") as bundle:
            with zipfile.ZipFile(io.BytesIO(bundle.read(version+".zip"))) as snapshot:
                source = output/"historical"/version
                if any(Path(n).is_absolute() or ".." in Path(n).parts for n in snapshot.namelist()):
                    raise ValueError("invalid historical source path")
                snapshot.extractall(source)
        build = output/("build-"+version)
    else:
        build = output/"build-current"
    subprocess.run(["cmake","-S",source/"players","-B",build,"-G","Ninja","-DCMAKE_BUILD_TYPE=Release"],check=True)
    match = re.fullmatch(r"(initiative|bearing|finish|handover)((?:-\d+){3,4})",name)
    library = "handover_seat" if match and match[1]=="handover" else "archipelago_seat"
    subprocess.run(["cmake","--build",build,"--target",library if match else name,"--parallel",str(jobs)],check=True)
    if not match:
        return build/"long_night"/name
    genes = [int(g) for g in match[2][1:].split("-")]
    flags = []
    src = source/"players/long_night"
    profiles = [src/"archipelago_profile.cpp"]
    if library=="handover_seat":
        flags.extend(["-DKUANSONG_HANDOVER_207",f"-DISLAND_WALL_INFORMATION={genes.pop(0)}"])
        profiles.append(src/"handover_profile.cpp")
    flags.extend(f"-DISLAND_{k}={g}" for k,g in zip(("INITIATIVE","BEARING","FINISH"),genes,strict=True))
    result = output/name
    subprocess.run(["c++",*flags,*profiles,build/f"lib{library}.a","-o",result],check=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name",help="exact executable name from selection.json")
    parser.add_argument("--output",type=Path,default=Path("rebuild"))
    parser.add_argument("--jobs",type=int,default=2)
    args = parser.parse_args()
    print(rebuild(Path(__file__).resolve().parent.parent,args.name,args.output.resolve(),args.jobs))
