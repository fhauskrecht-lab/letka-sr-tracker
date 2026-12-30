import json
import os
import time
from datetime import datetime, timezone
import requests

# Lietadla a vrtulniky letky MV SR a Vzdusnych sil SR (MO SR)
REGISTRATIONS = {
    "OM-BYA": "Airbus ACJ319",
    "OM-BYK": "Airbus ACJ319",
    "OM-BYB": "Fokker 100",
    "OM-BYD": "Bell 429",
    "OM-BYW": "AgustaWestland AW189",
    "9513": "Bombardier Global 5000",
    "9633": "Bombardier Global 5000",
}

LIVE_FILE = "live.json"
FLIGHTS_FILE = "flights.json"
STATE_FILE = "state.json"

# Ak je medzi dvoma bodmi medzera vacsia ako 90 minut, zacina sa novy let
FLIGHT_GAP_SECONDS = 90 * 60


def fetch_aircraft(reg: str) -> dict | None:
    url = f"https://api.adsb.lol/v2/reg/{reg}"
    try:
        r = requests.get(url, timeout=15)
        r.raise_for_status()
        ac_list = r.json().get("ac", [])
        return ac_list[0] if ac_list else None
    except requests.RequestException as e:
        print(f"[WARN] {reg}: {e}")
        return None


def load_json(path: str, default):
    if os.path.isfile(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError):
            pass
    return default


def save_json(path: str, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)


def send_fcm_alert(reg: str, model: str, callsign: str, lat: float, lon: float, alt):
    sa_json = os.environ.get("FIREBASE_SERVICE_ACCOUNT", "").strip()
    if not sa_json:
        print(f"[INFO] FIREBASE_SERVICE_ACCOUNT nie je nastaveny, push pre {reg} preskoceny.")
        return

    try:
        import firebase_admin
        from firebase_admin import credentials, messaging

        if not firebase_admin._apps:
            cred = credentials.Certificate(json.loads(sa_json))
            firebase_admin.initialize_app(cred)

        body = f"{model} ({callsign or 'bez callsignu'}) sa objavil na radare."
        if alt not in (None, ""):
            body += f" Výška: {alt} ft."

        # Vseobecna tema pre vsetkych pouzivatelov
        msg_all = messaging.Message(
            notification=messaging.Notification(
                title=f"ODLET: {reg}",
                body=body,
            ),
            data={
                "reg": reg,
                "callsign": callsign or "",
                "lat": str(lat),
                "lon": str(lon),
            },
            topic="letka_sr",
        )
        messaging.send(msg_all)

        # Tema pre konkretne lietadlo (napr. odlet_OM-BYK)
        msg_reg = messaging.Message(
            notification=messaging.Notification(
                title=f"ODLET: {reg}",
                body=body,
            ),
            data={"reg": reg, "callsign": callsign or ""},
            topic=f"odlet_{reg}",
        )
        messaging.send(msg_reg)
        print(f"[PUSH] Odoslana notifikacia pre {reg}")
    except Exception as e:
        print(f"[WARN] Chyba pri odosielani FCM pre {reg}: {e}")


def append_point_to_flights(flights: list, reg: str, model: str, callsign: str, point: dict, now_ts: int):
    # Najdeme posledny let daneho stroja
    last_flight = next((f for f in flights if f["reg"] == reg), None)

    if last_flight and (now_ts - last_flight.get("end_ts", 0)) <= FLIGHT_GAP_SECONDS:
        last_flight["end_ts"] = now_ts
        last_flight["end_utc"] = point["t"]
        if callsign and not last_flight.get("callsign"):
            last_flight["callsign"] = callsign
        last_flight["points"].append(point)
    else:
        new_flight = {
            "id": f"{reg}_{now_ts}",
            "reg": reg,
            "model": model,
            "callsign": callsign,
            "start_ts": now_ts,
            "end_ts": now_ts,
            "start_utc": point["t"],
            "end_utc": point["t"],
            "points": [point],
        }
        flights.insert(0, new_flight)  # najnovsie lety vzdy hore


def main():
    now_dt = datetime.now(timezone.utc)
    now_ts = int(now_dt.timestamp())
    now_utc = now_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

    prev_active = set(load_json(STATE_FILE, []))
    flights = load_json(FLIGHTS_FILE, [])
    live_list = []
    current_active = set()

    for reg, model in REGISTRATIONS.items():
        ac = fetch_aircraft(reg)
        if ac and ac.get("lat") is not None and ac.get("lon") is not None:
            callsign = (ac.get("flight") or "").strip()
            lat = round(float(ac["lat"]), 5)
            lon = round(float(ac["lon"]), 5)
            alt = ac.get("alt_baro", "")
            gs = ac.get("gs", "")
            track = ac.get("track", "")

            point = {
                "t": now_utc,
                "lat": lat,
                "lon": lon,
                "alt": alt,
                "gs": gs,
                "track": track,
            }

            current_active.add(reg)
            live_list.append({
                "reg": reg,
                "model": model,
                "callsign": callsign,
                "hex": ac.get("hex", ""),
                **point,
            })

            append_point_to_flights(flights, reg, model, callsign, point, now_ts)
            print(f"[LIVE] {reg} ({callsign}) @ {lat}, {lon} alt={alt}")

            # Notifikacia len pri novom objaveni na radare
            if reg not in prev_active:
                send_fcm_alert(reg, model, callsign, lat, lon, alt)
        else:
            print(f"[OFF]  {reg}")
        time.sleep(1)

    save_json(LIVE_FILE, {"updated_utc": now_utc, "aircraft": live_list})
    save_json(FLIGHTS_FILE, flights)
    save_json(STATE_FILE, sorted(current_active))
    print(f"Hotovo. Aktivne: {len(current_active)}, celkom letov v historii: {len(flights)}")


if __name__ == "__main__":
    main()
