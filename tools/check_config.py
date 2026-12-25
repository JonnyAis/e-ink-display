"""Check a config.toml the way the settings page and the Pi do, without a display: python tools/check_config.py FILE

Used by the config repo's own check (tools/config-repo/), so a hand edit or a commit from anywhere gets a red X
before the Pi sees it. Door pictures are looked up in assets/advent/ (the check copies the repo's pictures there).
Exit code 1 if anything would stop the display; warnings are printed but pass.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def main(argv=None) -> int:
    args = argv if argv is not None else sys.argv[1:]
    if len(args) != 1:
        print(__doc__.strip().splitlines()[0])
        return 2
    path = Path(args[0]).resolve()
    os.environ["EINK_CONFIG"] = str(path)
    from app import config, rotation
    from app.web import settings
    config.reload()
    try:
        cfg = settings.tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        print(f"error: can't read {path.name}: {e}")
        return 1
    issues = settings.check(settings.form_from(cfg))
    try:
        pages = [p.name for p in rotation.from_config().pages]
    except Exception as e:      # the same load the Pi does before it restarts the display
        issues.append({"level": "error", "section": "", "message": f"the display would not start: {e}"})
        pages = []
    for i in issues:
        print(f"{i['level']}: {i['message']}" + (f" ({i['section']})" if i["section"] else ""))
    errors = sum(i["level"] == "error" for i in issues)
    if not errors:
        print(f"ok: {len(config.get('bus.stops') or [])} bus stops, rotating {', '.join(pages) or 'nothing'}")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
