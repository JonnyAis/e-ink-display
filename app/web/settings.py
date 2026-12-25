"""Read, check and write config.toml for the settings page. No web code here, so it is easy to test.

The page edits only the keys listed in EDITABLE; anything else in your config.toml (privacy terms, advent doors you
wrote by hand, future settings) is kept as it is. Comments in the file are not kept: the old file is saved next to it
as config.toml.bak on every save.
"""
from __future__ import annotations

import copy
import difflib
import math
import re

from app import config

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    import tomli as tomllib

LEAGUES = ("NBA", "NFL", "NHL", "MLB", "MLS")      # what app/services/sports_data.py knows
GREETING_STYLES = ("spooky", "slow_build", "ballpark", "christmas", "reindeer", "snowflake", "stocking", "ornament")
PAGES = ("team", "scores")
MIN_PAGE_SECS = 8          # a full refresh takes 2-3 s of a page's time


def advent_module():
    """The advent page, if this version of the app has it (None otherwise)."""
    try:
        from app.pages import advent
        return advent
    except ImportError:
        return None


# ---------------------------------------------------------------- reading ----

def load_personal() -> dict:
    """Your config.toml exactly as written (no defaults merged in); {} if you have none yet."""
    path = config.personal_path()
    if not path or path.resolve() == config.EXAMPLE.resolve():
        return {}
    with open(path, "rb") as f:
        return tomllib.load(f)


def load_defaults() -> dict:
    with open(config.EXAMPLE, "rb") as f:
        return tomllib.load(f)


def form_from(cfg: dict) -> dict:
    """The page's view of the settings: every editable value, defaults filled in."""
    merged = config._merge(load_defaults(), cfg)
    g = lambda sec, key, default=None: (merged.get(sec) or {}).get(key, default)
    greetings = merged.get("greetings")
    if greetings is None and (g("greeting", "name") or "").strip():      # the older single-greeting setting
        greetings = [{"name": g("greeting", "name"), "style": "spooky", "every_secs": 60, "show_secs": 2}]
    form = {
        "bus": {"stops": list(g("bus", "stops", []) or []), "titles": list(g("bus", "titles", []) or [])},
        "team": {k: str(g("team", k, "") or "") for k in ("id", "abbr", "name", "conference")},
        "rotation": {
            "pages": [str(p).lower() for p in (g("rotation", "pages", ["team"]) or [])],
            "bus_secs": g("rotation", "bus_secs", 120), "live_bus_secs": g("rotation", "live_bus_secs", 45),
            "team_secs": g("rotation", "team_secs", 15), "scores_secs": g("rotation", "scores_secs", 15),
            "leagues": [str(x).upper() for x in (g("rotation", "leagues", []) or [])],
            "favorites": [str(x).upper() for x in (g("rotation", "favorites", []) or [])],
        },
        "greetings": [{"name": str(e.get("name", "")), "style": str(e.get("style", "spooky")),
                       "every_secs": e.get("every_secs", 60), "show_secs": e.get("show_secs", 2)}
                      for e in (greetings or []) if isinstance(e, dict)],
    }
    form["christmas"] = {"enabled": g("christmas", "enabled", False) is True}
    while len(form["bus"]["titles"]) < len(form["bus"]["stops"]):
        form["bus"]["titles"].append("")
    if advent_module():
        doors = (merged.get("advent") or {}).get("doors") or {}
        form["advent"] = {"enabled": g("advent", "enabled", True) is not False, "show_secs": g("advent", "show_secs", 15),
                          "doors": {str(k): dict(v) for k, v in doors.items() if isinstance(v, dict)}}
    return form


# --------------------------------------------------------------- checking ----

def _num(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return x if math.isfinite(x) else None


def check(form: dict) -> list[dict]:
    """Problems with the form. level "error" blocks saving; "warning" is shown but allowed."""
    out = []
    add = lambda level, section, msg: out.append({"level": level, "section": section, "message": msg})
    bus, rot = form.get("bus", {}), form.get("rotation", {})

    stops = [s for s in bus.get("stops", []) if str(s).strip()]
    if len(stops) != 2:
        add("error", "bus", "The bus screen needs two stop IDs, one for each column.")
    for i, s in enumerate(stops):
        if not re.fullmatch(r"[A-Za-z0-9]+_[A-Za-z0-9]+", str(s).strip()):
            add("error", "bus", f"Stop {i + 1} should look like 1_12345 (agency, underscore, stop number).")
    for i, t in enumerate(bus.get("titles", [])[:2]):
        if not str(t).strip():
            add("warning", "bus", f"Column {i + 1} has no title; the screen shows “Next Bus”.")

    pages = rot.get("pages", [])
    if any(p not in PAGES for p in pages):
        add("error", "rotation", "Unknown page in the rotation.")
    secs = {k: _num(rot.get(k)) for k in ("bus_secs", "live_bus_secs", "team_secs", "scores_secs")}
    for k, v in secs.items():
        if v is None or v <= 0:
            add("error", "rotation", f"{k.replace('_', ' ')} must be a number of seconds.")
    if None not in secs.values():
        for p in pages:
            if secs[f"{p}_secs"] < MIN_PAGE_SECS:
                add("error", "rotation", f"The {p} page needs at least {MIN_PAGE_SECS} seconds (a full refresh takes 2–3).")
            if min(secs["bus_secs"], secs["live_bus_secs"]) <= secs[f"{p}_secs"]:
                add("error", "rotation", "The bus screen must stay up longer than any other page; it is the home screen.")
        if secs["live_bus_secs"] > secs["bus_secs"]:
            add("warning", "rotation", "Bus time during a live game is longer than the normal bus time.")
    if "scores" in pages and not rot.get("leagues"):
        add("error", "sports", "Pick at least one league for the scores page.")
    if any(l not in LEAGUES for l in rot.get("leagues", [])):
        add("error", "sports", f"Leagues must be from: {', '.join(LEAGUES)}.")
    team = form.get("team", {})
    if "team" in pages and not (str(team.get("id", "")).strip() and str(team.get("abbr", "")).strip()):
        add("error", "sports", "The team page needs the team's ESPN id and abbreviation.")
    if team.get("conference") not in ("East", "West", "", None):
        add("error", "sports", "Conference must be East or West.")

    for i, gr in enumerate(form.get("greetings", [])):
        label = f"Greeting “{gr.get('name') or 'hello'}”"
        every, show = _num(gr.get("every_secs")), _num(gr.get("show_secs"))
        if gr.get("style") not in GREETING_STYLES:
            add("error", "greetings", f"{label}: unknown style.")
        if every is None or show is None or show <= 0:
            add("error", "greetings", f"{label}: how often and how long must be numbers of seconds.")
        elif show >= every:
            add("error", "greetings", f"{label}: it must stay up for less time than how often it comes back.")
        elif gr.get("style") in ("slow_build", "christmas", "reindeer", "snowflake", "stocking", "ornament") and show < 6:
            add("warning", "greetings", f"{label}: slow build needs about 10 seconds to finish the name.")

    adv, mod = form.get("advent"), advent_module()
    if adv is not None and mod:
        s = _num(adv.get("show_secs"))
        if s is None or s < MIN_PAGE_SECS:
            add("error", "advent", f"The advent calendar needs at least {MIN_PAGE_SECS} seconds.")
        elif adv.get("enabled") and secs.get("bus_secs") and s >= min(secs["bus_secs"], secs["live_bus_secs"] or 0):
            add("error", "advent", "The bus screen must stay up longer than the advent calendar.")
        for day, d in (adv.get("doors") or {}).items():
            if not (str(day).isdigit() and 1 <= int(day) <= 25):
                add("error", "advent", f"Door {day}: days run from 1 to 25.")
            elif d.get("picture") and d["picture"] not in mod.PICTURES:
                add("error", "advent", f"Door {day}: unknown picture “{d['picture']}”.")
            elif d.get("image") and not (config.ROOT / d["image"]).is_file():
                add("warning", "advent", f"Door {day}: the picture file is missing, so the built-in door shows.")
    return out


# ---------------------------------------------------------------- writing ----

def apply(base: dict, form: dict) -> dict:
    """Your config with the form's values put in; keys the page doesn't edit are left alone."""
    cfg = copy.deepcopy(base)
    sec = lambda name: cfg.setdefault(name, {})
    clean = lambda xs: [str(x).strip() for x in xs if str(x).strip()]
    nums = lambda v: int(v) if float(v).is_integer() else float(v)

    b, r, t = form["bus"], form["rotation"], form["team"]
    stops = [str(s).strip() for s in b.get("stops", [])][:2]
    sec("bus").update(stops=[s for s in stops if s], titles=[str(x).strip() for x in b.get("titles", [])][:len(stops)])
    sec("team").update({k: str(t.get(k, "")).strip() for k in ("id", "abbr", "name", "conference")})
    sec("rotation").update(pages=clean(r.get("pages", [])), leagues=clean(r.get("leagues", [])),
                           favorites=clean(r.get("favorites", [])),
                           **{k: nums(r[k]) for k in ("bus_secs", "live_bus_secs", "team_secs", "scores_secs")})
    cfg.pop("greeting", None)                       # the older single setting is replaced by [[greetings]]
    greetings = [{"name": str(g.get("name", "")).strip(), "style": g.get("style", "spooky"),
                  "every_secs": nums(g["every_secs"]), "show_secs": nums(g["show_secs"])}
                 for g in form.get("greetings", [])]
    if greetings:
        cfg["greetings"] = greetings
    else:
        cfg.pop("greetings", None)
    if form.get("christmas") is not None:
        sec("christmas")["enabled"] = bool(form["christmas"].get("enabled"))
    if form.get("advent") is not None and advent_module():
        a = form["advent"]
        doors = {str(k): {kk: str(vv) for kk, vv in v.items() if kk in ("caption", "picture", "image") and str(vv).strip()}
                 for k, v in (a.get("doors") or {}).items()}
        sec("advent").update(enabled=bool(a.get("enabled")), show_secs=nums(a.get("show_secs", 15)))
        if any(doors.values()):
            sec("advent")["doors"] = {k: v for k, v in sorted(doors.items(), key=lambda kv: int(kv[0])) if v}
        else:
            sec("advent").pop("doors", None)
    return cfg


def _key(k):
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else _str(k)


def _str(s):
    return '"' + str(s).replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\t", "\\t") + '"'


def _val(v):
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return _str(v)
    if isinstance(v, list):
        return "[" + ", ".join(_val(x) for x in v) + "]"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_val(x)}" for k, x in v.items()) + " }"
    raise TypeError(f"can't write {type(v).__name__} to config.toml")


def dumps(cfg: dict) -> str:
    """config.toml text for a settings dict (tables, arrays of tables, one level of sub-tables)."""
    lines = ["# Written by the settings page (app/web). The previous version is kept next to this file as .bak.", ""]
    is_tables = lambda v: isinstance(v, list) and v and all(isinstance(x, dict) for x in v)

    def table(path, d):
        plain = {k: v for k, v in d.items() if not isinstance(v, dict) and not is_tables(v)}
        subs = {k: v for k, v in d.items() if isinstance(v, dict)}
        if path and (plain or not subs):
            lines.append(f"[{path}]")
        lines.extend(f"{_key(k)} = {_val(v)}" for k, v in plain.items())
        if path and (plain or not subs):
            lines.append("")
        for k, v in subs.items():
            # small tables of tables (advent doors) read best as inline tables, one per line
            if v and all(isinstance(x, dict) for x in v.values()):
                lines.append(f"[{path + '.' if path else ''}{_key(k)}]")
                lines.extend(f"{_key(kk)} = {_val(vv)}" for kk, vv in v.items())
                lines.append("")
            else:
                table(f"{path + '.' if path else ''}{_key(k)}", v)
        for k, v in d.items():
            if is_tables(v):
                for item in v:
                    lines.append(f"[[{path + '.' if path else ''}{_key(k)}]]")
                    lines.extend(f"{_key(kk)} = {_val(vv)}" for kk, vv in item.items())
                    lines.append("")

    top = {k: v for k, v in cfg.items() if not isinstance(v, dict) and not is_tables(v)}
    lines.extend(f"{_key(k)} = {_val(v)}" for k, v in top.items())
    if top:
        lines.append("")
    table("", {k: v for k, v in cfg.items() if k not in top})
    text = "\n".join(lines).rstrip() + "\n"
    tomllib.loads(text)                     # never write a file the app can't read
    return text


def diff(old_text: str, new_text: str) -> list[str]:
    return [l for l in difflib.unified_diff(old_text.splitlines(), new_text.splitlines(), lineterm="", n=0)
            if not l.startswith(("---", "+++", "@@"))]
