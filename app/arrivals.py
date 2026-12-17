"""Pure helpers for the bus screen's arrival data (no display or network imports, so they are testable).

Why this exists: when every poll failed, the screen kept the last good cards on screen for hours, so a 3 AM
snapshot (one late-night bus per stop) was still showing at breakfast, and the STALE badge was painted over by
the clock within a second. These helpers let main.py tell fresh data from old data and say so on screen.
"""
import re
from datetime import datetime, timedelta

# Data older than this is called out on screen ("Last update 3:05 AM") instead of passing as live.
STALE_AFTER_SECS = 180
# A bus whose arrival time passed more than this long ago is dropped from a stale column.
PAST_GRACE_SECS = 30


class OBAError(RuntimeError):
    """OneBusAway answered, but not with arrivals (bad key, rate limit, outage page...)."""


def parse_oba(payload, max_items=5):
    """Turn an arrivals-and-departures-for-stop response into the screen's item dicts.

    OneBusAway can answer HTTP 200 with an error in the body ({"code": 401, "text": "permission denied"}),
    so check the body's own code and say clearly what went wrong rather than failing on a missing key.
    """
    if not isinstance(payload, dict):
        raise OBAError("OneBusAway returned something that isn't JSON data")
    code = payload.get("code", 200)
    if code != 200:
        raise OBAError(f"OneBusAway error {code}: {payload.get('text') or 'no message'}")
    try:
        arr = payload["data"]["entry"]["arrivalsAndDepartures"] or []
    except (KeyError, TypeError):
        raise OBAError("OneBusAway response had no arrivals list")

    out = []
    for a in arr[: max_items * 2]:  # overscan a little to skip empties
        when = (a.get("predictedArrivalTime") or a.get("predictedDepartureTime") or
                a.get("scheduledArrivalTime") or a.get("scheduledDepartureTime"))
        if not when:
            continue
        out.append({
            "route": a.get("routeShortName") or "?",
            "routeId": a.get("routeId"),
            "directionId": a.get("directionId"),
            "tripId": a.get("tripId"),
            "vehicleId": a.get("vehicleId"),
            "stopSequence": a.get("stopSequence"),
            "headsign": (a.get("tripHeadsign") or "").strip(),
            "arrive_dt": datetime.fromtimestamp(when / 1000),
            "stops": a.get("numberOfStopsAway"),
            "distanceFromStop": a.get("distanceFromStop"),  # some feeds expose this
            "pred": bool(a.get("predictedArrivalTime") or a.get("predictedDepartureTime")),
        })
        if len(out) >= max_items:
            break
    return out


def is_stale(last_ok, now, after_secs=STALE_AFTER_SECS):
    """True when there has been no good poll for a while (or ever)."""
    return last_ok is None or (now - last_ok).total_seconds() > after_secs


def drop_past(items, now, grace_secs=PAST_GRACE_SECS):
    """Remove buses whose arrival time is already behind us. Used on old data, so it can't show 3 AM buses at 8."""
    cutoff = now - timedelta(seconds=grace_secs)
    return [it for it in items if it.get("arrive_dt") and it["arrive_dt"] >= cutoff]


def clock_text(dt):
    return dt.strftime("%I:%M %p").lstrip("0")


def column_note(last_ok, now, n_items):
    """The one-line note a column shows instead of looking normal, or None when all is well.

    stale + no buses left  -> "No live data since 3:05 AM"
    stale + buses left     -> "Last update 3:05 AM"
    fresh + no buses       -> "No buses in the next 90 min"
    """
    if is_stale(last_ok, now):
        if last_ok is None:
            return "Waiting for bus data"
        if n_items == 0:
            return f"No live data since {clock_text(last_ok)}"
        return f"Last update {clock_text(last_ok)}"
    if n_items == 0:
        return "No buses in the next 90 min"
    return None


def stale_badge(last_ok, now):
    """Short text for the header badge while data is stale, e.g. "STALE 4h 47m"; None when fresh."""
    if not is_stale(last_ok, now):
        return None
    if last_ok is None:
        return "NO DATA"
    mins = int((now - last_ok).total_seconds() // 60)
    if mins >= 60:
        return f"STALE {mins // 60}h {mins % 60}m"
    return f"STALE {mins}m"


def redact(text, key):
    """Hide the API key in error text before it is logged (requests puts the full URL, key included, in errors)."""
    text = str(text)
    if key:
        text = text.replace(key, "<OBA_KEY>")
    return re.sub(r"(key=)[^&\s'\")]+", r"\1<OBA_KEY>", text)
