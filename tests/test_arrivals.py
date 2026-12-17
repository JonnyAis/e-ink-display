"""The bus screen must never pass hours-old arrivals off as live (the 3 AM buses still up at breakfast)."""
from datetime import datetime, timedelta

import pytest

from app import arrivals

NOW = datetime(2026, 12, 16, 7, 52)


def _ad(minutes_from_now, route="48", predicted=True, stops=4):
    ms = int((NOW + timedelta(minutes=minutes_from_now)).timestamp() * 1000)
    a = {"routeShortName": route, "routeId": "1_100", "directionId": "0", "tripId": f"t{minutes_from_now}",
         "vehicleId": f"v{minutes_from_now}", "tripHeadsign": " Mount Baker ", "numberOfStopsAway": stops,
         "scheduledArrivalTime": ms}
    if predicted:
        a["predictedArrivalTime"] = ms
    return a


def _payload(ads, code=200):
    return {"code": code, "text": "OK", "data": {"entry": {"arrivalsAndDepartures": ads}}}


def test_parse_keeps_several_buses_in_order():
    items = arrivals.parse_oba(_payload([_ad(3), _ad(14), _ad(27), _ad(41)]), max_items=5)
    assert [it["arrive_dt"] for it in items] == [NOW + timedelta(minutes=m) for m in (3, 14, 27, 41)]
    assert items[0]["headsign"] == "Mount Baker"
    assert items[0]["pred"] is True


def test_parse_caps_at_max_items_and_falls_back_to_schedule():
    items = arrivals.parse_oba(_payload([_ad(m, predicted=False) for m in range(0, 60, 5)]), max_items=5)
    assert len(items) == 5
    assert not any(it["pred"] for it in items)


def test_parse_skips_rows_with_no_time():
    row = _ad(5)
    row.pop("predictedArrivalTime"); row.pop("scheduledArrivalTime")
    assert arrivals.parse_oba(_payload([row, _ad(9)]))[0]["tripId"] == "t9"


@pytest.mark.parametrize("payload", [
    {"code": 401, "text": "permission denied", "data": None},
    {"code": 429, "text": "rate limit exceeded"},
    {"code": 200, "data": None},
    {"code": 200, "data": {"entry": {}}},
    "<html>maintenance</html>",
])
def test_parse_reports_api_errors_clearly(payload):
    with pytest.raises(arrivals.OBAError):
        arrivals.parse_oba(payload)


def test_parse_empty_list_is_not_an_error():
    assert arrivals.parse_oba(_payload([])) == []


def test_stale_after_three_minutes_or_never():
    assert not arrivals.is_stale(NOW - timedelta(seconds=60), NOW)
    assert arrivals.is_stale(NOW - timedelta(minutes=5), NOW)
    assert arrivals.is_stale(None, NOW)


def test_drop_past_removes_buses_that_already_came():
    items = [{"arrive_dt": NOW - timedelta(hours=4, minutes=38)},   # the 3:14 AM bus
             {"arrive_dt": NOW - timedelta(seconds=10)},             # just arriving: keep
             {"arrive_dt": NOW + timedelta(minutes=6)}]
    assert arrivals.drop_past(items, NOW) == items[1:]


def test_column_note_for_each_state():
    fresh = NOW - timedelta(seconds=30)
    old = datetime(2026, 12, 16, 3, 5)
    assert arrivals.column_note(fresh, NOW, 4) is None
    assert arrivals.column_note(fresh, NOW, 0) == "No buses in the next 90 min"
    assert arrivals.column_note(old, NOW, 2) == "Last update 3:05 AM"
    assert arrivals.column_note(old, NOW, 0) == "No live data since 3:05 AM"
    assert arrivals.column_note(None, NOW, 0) == "Waiting for bus data"


def test_stale_badge_text():
    assert arrivals.stale_badge(NOW - timedelta(seconds=30), NOW) is None
    assert arrivals.stale_badge(NOW - timedelta(minutes=12), NOW) == "STALE 12m"
    assert arrivals.stale_badge(datetime(2026, 12, 16, 3, 5), NOW) == "STALE 4h 47m"
    assert arrivals.stale_badge(None, NOW) == "NO DATA"


def test_redact_hides_the_api_key_in_error_text():
    err = ("HTTPSConnectionPool(host='api.example.org', port=443): Max retries exceeded with url: "
           "/api/where/arrivals.json?key=abc-123&minutesBefore=0 (Caused by NewConnectionError(...))")
    out = arrivals.redact(err, "abc-123")
    assert "abc-123" not in out and "key=<OBA_KEY>&minutesBefore=0" in out
    # even if the configured key differs from the one in the URL
    assert "zzz" not in arrivals.redact("url?key=zzz'", "")
