"""Where the user is, found automatically, so THOMAS works for whoever uses him.

Order: a city the user told THOMAS ("I live in Chicago") always wins. Otherwise THOMAS asks Windows for the
PC's location (if location access is on in Windows settings) and turns it into a city name with OpenStreetMap,
or, if that's off, uses the internet connection's approximate city. The result is cached in state.json and
refreshed in the background at startup (and every few hours), so a laptop that travels stays right.
Time needs nothing: THOMAS always uses the PC's own clock and time zone.
Turn off with LOCATION_AUTO = False in config.py."""
import datetime as dt
import json
import subprocess
import threading
import time

import requests

import config
import log

UA = {"User-Agent": "THOMAS-desktop-assistant/1.0"}      # generic: nothing about the user
REFRESH_HOURS = 6
_busy = threading.Lock()


def _windows_coords(timeout=12):
    """(lat, lon, accuracy_m) from Windows location services, or None if they're off/unavailable."""
    ps = ("Add-Type -AssemblyName System.Device; "
          "$w = New-Object System.Device.Location.GeoCoordinateWatcher('High'); $null = $w.TryStart($false, "
          "[TimeSpan]::FromSeconds(8)); $t = 0; "
          "while (($w.Status -ne 'Ready' -or $w.Position.Location.IsUnknown) -and $t -lt 40) { Start-Sleep -Milliseconds 250; $t++ }; "
          "$l = $w.Position.Location; if (-not $l.IsUnknown) { '{0},{1},{2}' -f $l.Latitude, $l.Longitude, "
          "$l.HorizontalAccuracy }; $w.Stop()")
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True,
                           timeout=timeout, creationflags=0x08000000)
        parts = (r.stdout or "").strip().split(",")
        if len(parts) == 3:
            lat, lon, acc = (float(p) for p in parts)
            if abs(lat) > 0.01 or abs(lon) > 0.01:
                return lat, lon, acc
    except Exception:
        pass
    return None


def _reverse(lat, lon):
    """Coordinates -> 'Austin, Texas, United States' (OpenStreetMap Nominatim)."""
    r = requests.get("https://nominatim.openstreetmap.org/reverse",
                     params={"lat": f"{lat:.3f}", "lon": f"{lon:.3f}", "format": "jsonv2", "zoom": 10,
                             "accept-language": "en"}, headers=UA, timeout=8)
    a = r.json().get("address", {})
    city = a.get("city") or a.get("town") or a.get("village") or a.get("suburb") or a.get("county")
    region = a.get("state") or a.get("region")
    return ", ".join(x for x in (city, region, a.get("country")) if x) or None


def _by_ip():
    """Approximate city from the internet connection (no setup needed; less precise)."""
    for url, f in (("https://ipapi.co/json/", lambda d: (d.get("city"), d.get("region"), d.get("country_name"),
                                                        d.get("latitude"), d.get("longitude"))),
                   ("https://ipwho.is/", lambda d: (d.get("city"), d.get("region"), d.get("country"),
                                                    d.get("latitude"), d.get("longitude")))):
        try:
            d = requests.get(url, headers=UA, timeout=8).json()
            city, region, country, lat, lon = f(d)
            if city:
                return ", ".join(x for x in (city, region, country) if x), lat, lon
        except Exception:
            continue
    return None


def detect():
    """Find the location now. Returns the saved record, or None if nothing worked (e.g. offline)."""
    import more_abilities
    if not getattr(config, "LOCATION_AUTO", True):
        return None
    with _busy:
        rec = None
        c = _windows_coords()
        if c:
            try:
                place = _reverse(c[0], c[1])
                if place:
                    rec = {"place": place, "lat": round(c[0], 3), "lon": round(c[1], 3), "source": "windows location"}
            except Exception:
                pass
        if not rec:
            ip = _by_ip()
            if ip:
                rec = {"place": ip[0], "lat": ip[1], "lon": ip[2], "source": "internet connection (approximate)"}
        if rec:
            rec["checked"] = dt.datetime.now().isoformat(timespec="seconds")
            more_abilities._state(detected_location=rec)
            log.event("location_detected", place=rec["place"], source=rec["source"])
        return rec


def detected():
    try:
        import more_abilities
        return more_abilities._state().get("detected_location")
    except Exception:
        return None


def refresh_in_background():
    """At startup and every few hours: re-detect if the saved one is old (never blocks THOMAS)."""
    def run():
        while True:
            rec = detected()
            stale = True
            if rec and rec.get("checked"):
                try:
                    stale = (dt.datetime.now() - dt.datetime.fromisoformat(rec["checked"])).total_seconds() > \
                        REFRESH_HOURS * 3600
                except Exception:
                    pass
            if stale:
                try:
                    detect()
                except Exception:
                    log.error("location")
            time.sleep(1800)
    threading.Thread(target=run, daemon=True, name="location").start()


def time_zone():
    """The PC's time zone name, e.g. 'Eastern Standard Time'."""
    try:
        return dt.datetime.now().astimezone().tzname()
    except Exception:
        return ""
