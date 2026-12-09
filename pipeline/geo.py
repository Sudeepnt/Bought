"""Which country an IP address is in, answered on our own machine: no visitor address is ever sent to another service.

The ranges are the free "DB-IP Lite" country list (a geolocation database, CC BY 4.0, see LICENSES.md), as packaged by
sapics/ip-location-db. `python -m pipeline.geo update` downloads it and packs it into one small file,
`pipeline/data/geo/country.bin`; it changes monthly.
The server also downloads it by itself at start-up when it is missing or older than a month (`refresh_in_background`).
Without the file every lookup answers "" and the sign-up form falls back to the browser's time zone (`zone_country`).

The country is only a guess for a form field (people can change it), so an address that is private, local or unknown
simply gives "". Only the country is ever kept, never the address.
"""
from __future__ import annotations

import bisect
import gzip
import ipaddress
import json
import logging
import time
import struct
import sys
import threading
import urllib.request
from array import array
from pathlib import Path

from . import desk as dk

BASE = "https://cdn.jsdelivr.net/npm/@ip-location-db/dbip-country/"
FILES = ("dbip-country-ipv4.csv", "dbip-country-ipv6.csv")
MAGIC = b"BGEO1"
# the countries the sign-up form offers (ISO 3166-1 alpha-2): the same list as `Country` in public/js/main.js
COUNTRIES = frozenset("AD AE AF AG AI AL AM AO AQ AR AS AT AU AW AX AZ BA BB BD BE BF BG BH BI BJ BL BM BN BO BQ BR BS BT BV BW BY BZ CA CC CD CF CG CH CI CK CL CM CN CO CR CU CV CW CX CY CZ DE DJ DK DM DO DZ EC EE EG EH ER ES ET FI FJ FK FM FO FR GA GB GD GE GF GG GH GI GL GM GN GP GQ GR GS GT GU GW GY HK HM HN HR HT HU ID IE IL IM IN IO IQ IR IS IT JE JM JO JP KE KG KH KI KM KN KP KR KW KY KZ LA LB LC LI LK LR LS LT LU LV LY MA MC MD ME MF MG MH MK ML MM MN MO MP MQ MR MS MT MU MV MW MX MY MZ NA NC NE NF NG NI NL NO NP NR NU NZ OM PA PE PF PG PH PK PL PM PN PR PS PT PW PY QA RE RO RS RU RW SA SB SC SD SE SG SH SI SJ SK SL SM SN SO SR SS ST SV SX SY SZ TC TD TF TG TH TJ TK TL TM TN TO TR TT TV TW TZ UA UG UM US UY UZ VA VC VE VG VI VN VU WF WS XK YE YT ZA ZM ZW".split())
MAX_AGE_DAYS = 31
log = logging.getLogger("bought.geo")


def path() -> Path:
    return dk.data_dir() / "geo" / "country.bin"


# ---------- building the packed file ----------

def _pack(lines, v6: bool):
    """Sorted ranges as parallel arrays (start, end, country number); neighbours with the same country are joined.
    IPv6 uses only the first 64 bits, which is all a country needs."""
    rows = []
    for line in lines:
        parts = line.strip().split(",")
        if len(parts) != 3 or len(parts[2]) != 2:
            continue
        a, b = int(ipaddress.ip_address(parts[0])), int(ipaddress.ip_address(parts[1]))
        if v6:
            a, b = a >> 64, b >> 64
        rows.append((a, b, parts[2].upper()))
    rows.sort()
    code = "Q" if v6 else "I"
    starts, ends, ccs = array(code), array(code), []
    for a, b, cc in rows:
        if ccs and ccs[-1] == cc and a <= ends[-1] + 1:
            ends[-1] = max(ends[-1], b)
        elif ccs and a <= ends[-1]:
            continue                                            # overlap with another country: keep the first
        else:
            starts.append(a)
            ends.append(b)
            ccs.append(cc)
    return starts, ends, ccs


def build(v4_lines, v6_lines, dest: Path) -> int:
    names: list[str] = []
    out = [MAGIC]
    for lines, v6 in ((v4_lines, False), (v6_lines, True)):
        starts, ends, ccs = _pack(lines, v6)
        ids = array("H")
        for cc in ccs:
            if cc not in names:
                names.append(cc)
            ids.append(names.index(cc))
        out.append(struct.pack("<I", len(starts)))
        out += [starts.tobytes(), ends.tobytes(), ids.tobytes()]
    blob = "".join(names).encode()
    out.insert(1, struct.pack("<H", len(names)) + blob)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".tmp")
    tmp.write_bytes(gzip.compress(b"".join(out), compresslevel=9, mtime=0))
    tmp.replace(dest)
    return dest.stat().st_size


def update(dest: Path | None = None) -> int:
    texts = []
    for name in FILES:
        with urllib.request.urlopen(urllib.request.Request(BASE + name, headers={"User-Agent": "bought-geo-update"}), timeout=120) as r:
            texts.append(r.read().decode().splitlines())
    return build(texts[0], texts[1], dest or path())


# ---------- looking up ----------

class Table:
    def __init__(self, raw: bytes):
        raw = gzip.decompress(raw)
        if raw[:5] != MAGIC:
            raise ValueError("not a country table")
        pos = 5
        (n,) = struct.unpack_from("<H", raw, pos)
        pos += 2
        names = [raw[pos + 2 * i: pos + 2 * i + 2].decode() for i in range(n)]
        pos += 2 * n
        self.names = names
        self.parts = []
        for code, size in (("I", 4), ("Q", 8)):
            (count,) = struct.unpack_from("<I", raw, pos)
            pos += 4
            arrays = []
            for kind, width in ((code, size), (code, size), ("H", 2)):
                a = array(kind)
                a.frombytes(raw[pos: pos + count * width])
                pos += count * width
                arrays.append(a)
            self.parts.append(arrays)

    def find(self, ip: str) -> str:
        try:
            addr = ipaddress.ip_address(ip.strip())
        except ValueError:
            return ""
        if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
            addr = addr.ipv4_mapped
        if not addr.is_global:                                 # private, local, reserved: nothing to look up
            return ""
        v6 = addr.version == 6
        number = int(addr) >> 64 if v6 else int(addr)
        starts, ends, ids = self.parts[1 if v6 else 0]
        i = bisect.bisect_right(starts, number) - 1
        return self.names[ids[i]] if i >= 0 and number <= ends[i] else ""


_lock = threading.Lock()
_cache: dict = {}


def _table():
    p = path()
    try:
        stamp = p.stat().st_mtime_ns
    except OSError:
        return None
    with _lock:
        if _cache.get("key") != (p, stamp):
            try:
                _cache.update(key=(p, stamp), table=Table(p.read_bytes()))
            except (OSError, ValueError, struct.error, EOFError):
                _cache.update(key=(p, stamp), table=None)
        return _cache["table"]


def country(ip: str) -> str:
    """Two-letter country code (upper case) for an IP address, or "" when unknown."""
    table = _table()
    return table.find(ip or "") if table else ""


# ---------- time zone: the fallback when the address says nothing (local testing, an unlisted range) ----------

_zones: dict | None = None


def zone_country(tz: str) -> str:
    """Country of a browser time zone name like "Asia/Calcutta" (pipeline/geo_zones.json, made by `python -m pipeline.geo zones`
    from the system's zone.tab and tzdata.zi), or "". A zone that spans countries gives the one it is named for."""
    global _zones
    if _zones is None:
        try:
            _zones = json.loads((Path(__file__).parent / "geo_zones.json").read_text())
        except (OSError, ValueError):
            _zones = {}
    return _zones.get(str(tz or "").strip(), "")


def zones_of(country: str) -> list:
    """Every time zone name listed for a country code (from the same zone.tab list; old names included)."""
    zone_country("")
    code = str(country or "").upper()
    return [name for name, cc in (_zones or {}).items() if cc == code]


def make_zones(root: Path = Path("/usr/share/zoneinfo")) -> int:
    zones = {}
    for line in (root / "zone.tab").read_text().splitlines():
        if line and not line.startswith("#"):
            cc, _, name = line.split("\t")[:3]
            zones[name.strip()] = cc
    for line in (root / "tzdata.zi").read_text().splitlines():
        if line.startswith("L "):
            _, target, link = line.split()
            if target in zones and link not in zones:
                zones[link] = zones[target]
    (Path(__file__).parent / "geo_zones.json").write_text(json.dumps(dict(sorted(zones.items())), separators=(",", ":")))
    return len(zones)


# ---------- keeping the list fresh ----------

def stale() -> bool:
    try:
        return time.time() - path().stat().st_mtime > MAX_AGE_DAYS * 86400
    except OSError:
        return True


def refresh_in_background() -> threading.Thread | None:
    """Download the list when it is missing or old. Runs in a thread and never raises: lookups keep using the old file (or
    answer "") until the new one is in place, and a failed download is tried again at the next start."""
    if not stale():
        return None

    def work():
        try:
            log.info("country list: downloading (%s)", path())
            log.info("country list: %.1f MB written", update() / 1e6)
        except Exception:
            log.exception("country list could not be downloaded; sign-up falls back to the browser's time zone")

    t = threading.Thread(target=work, name="geo-refresh", daemon=True)
    t.start()
    return t


if __name__ == "__main__":
    if sys.argv[1:2] == ["update"]:
        print(f"wrote {path()} ({update() / 1e6:.1f} MB)")
    elif sys.argv[1:2] == ["zones"]:
        print(f"wrote {make_zones()} zone names")
    elif sys.argv[1:2] == ["lookup"] and len(sys.argv) > 2:
        print(country(sys.argv[2]) or "unknown")
    else:
        print("usage: python -m pipeline.geo update | zones | lookup <ip>")
