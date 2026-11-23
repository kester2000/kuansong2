import tomllib
from pathlib import Path
from urllib.parse import urlsplit


def field_options(path):
    with path.open("rb") as stream:
        config = tomllib.load(stream)["field"]
    if "groups" in config:
        groups = config["groups"]
        if "group" in config or not isinstance(groups,list) or not all(str(g).isdigit() for g in groups):
            raise ValueError("use either group or a groups list")
        config["groups"] = [str(g) for g in groups]
    for key in (("account","referee") if "groups" in config else ("account","group","referee")):
        config[key] = str(config[key])
        if not config[key].isdigit():
            raise ValueError(f"invalid {key}")
    if urlsplit(config["url"]).scheme not in ("ws","wss"):
        raise ValueError("invalid SnowLuma endpoint")
    if not Path(config["player"]).is_file():
        raise ValueError("configured player is missing")
    for key in ("auto_join","at_referee"):
        if type(config.get(key,False)) is not bool:
            raise ValueError(f"{key} must be true or false")
    controls = config.get("controls",{})
    for key in ("enabled","confirm","allow_group_members","quote","at_sender"):
        if key in controls and type(controls[key]) is not bool:
            raise ValueError(f"controls.{key} must be true or false")
    for key in ("admin_ids","allow_from"):
        ids = controls.get(key,[])
        if not isinstance(ids,list) or not all(str(item).isascii() and str(item).isdigit() for item in ids):
            raise ValueError(f"invalid controls.{key}")
    prefixes = controls.get("prefixes",["#宽松"])
    if not isinstance(prefixes,list) or not prefixes or not all(
            isinstance(p,str) and p and not any(ch.isspace() for ch in p) for p in prefixes):
        raise ValueError("invalid controls.prefixes")
    if controls.get("referee_prefix","/") not in ("/","#","!"):
        raise ValueError("invalid controls.referee_prefix")
    if controls.get("reply_to","group") not in ("group","private","both"):
        raise ValueError("invalid controls.reply_to")
    limit = controls.get("rate_per_minute",6)
    if type(limit) is not int or limit < 1:
        raise ValueError("invalid controls.rate_per_minute")
    return config
