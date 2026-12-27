import csv
import os
import time
from datetime import datetime, timezone
import requests

# Lietadla a vrtulniky letky MV SR a Vzdusnych sil SR (MO SR)
REGISTRATIONS = [
    "OM-BYA",  # Airbus ACJ319
    "OM-BYK",  # Airbus ACJ319
    "OM-BYB",  # Fokker 100
    "OM-BYD",  # Bell 429
    "OM-BYW",  # AgustaWestland AW189
    "9513",    # Bombardier Global 5000
    "9633",    # Bombardier Global 5000
]

CSV_FILE = "flights.csv"
FIELDNAMES = [
    "timestamp_utc",
    "reg",
    "callsign",
    "type",
    "lat",
    "lon",
    "alt_baro",
    "gs_knots",
    "track_deg",
    "hex",
]


def fetch_aircraft(reg: str) -> dict | None:
    url = f"https://api.adsb.lol/v2/reg/{reg}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        data = r.json()
        ac_list = data.get("ac", [])
        return ac_list[0] if ac_list else None
    except requests.RequestException as e:
        print(f"[WARN] {reg}: {e}")
        return None


def main():
    now_utc = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    rows = []

    for reg in REGISTRATIONS:
        ac = fetch_aircraft(reg)
        if ac:
            rows.append({
                "timestamp_utc": now_utc,
                "reg": reg,
                "callsign": (ac.get("flight") or "").strip(),
                "type": ac.get("t", ""),
                "lat": ac.get("lat", ""),
                "lon": ac.get("lon", ""),
                "alt_baro": ac.get("alt_baro", ""),
                "gs_knots": ac.get("gs", ""),
                "track_deg": ac.get("track", ""),
                "hex": ac.get("hex", ""),
            })
            print(f"[LIVE] {reg} ({(ac.get('flight') or '').strip()}) @ {ac.get('lat')}, {ac.get('lon')}")
        else:
            print(f"[OFF]  {reg}")
        time.sleep(1)  # setrime API

    if not rows:
        print("Nic nie je vo vzduchu, ziadny zapis.")
        return

    file_exists = os.path.isfile(CSV_FILE)
    with open(CSV_FILE, mode="a", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES)
        if not file_exists:
            writer.writeheader()
        writer.writerows(rows)

    print(f"Zapisanych {len(rows)} riadkov do {CSV_FILE}.")


if __name__ == "__main__":
    main()
