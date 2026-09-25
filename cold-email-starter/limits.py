#!/usr/bin/env python3
"""Kuldesi korlatok: idoablak, napi keret es automatikus ramp.

MIERT VAN RA SZUKSEG (draga tapasztalat):
  - Uj domainrol/postafiokbol azonnal sok levelet kuldeni a leggyorsabb ut a
    spam-mappaba. A fogadoszerverek a HIRTELEN volumen-ugrast bunetik.
  - A ramp csak akkor emel, ha az elozo napok kezbesitesi jelei tisztak
    (alacsony bounce, nulla SMTP-elutasitas). Rossz jelnel visszavesz.
  - Az idoablak (munkaido) es a valtozo szunet emberi mintat utanoz.
"""
from __future__ import annotations

import datetime
import json
import random

import config
import store


def in_send_window(now: datetime.datetime | None = None) -> tuple[bool, str]:
    now = now or datetime.datetime.now()
    if now.weekday() == 5 and not config.SEND_ON_SATURDAY:
        return False, "szombat"
    if now.weekday() == 6 and not config.SEND_ON_SUNDAY:
        return False, "vasarnap"
    if not (config.SEND_WINDOW_START <= now.hour < config.SEND_WINDOW_END):
        return False, f"kuldesi ablakon kivul ({config.SEND_WINDOW_START}-{config.SEND_WINDOW_END})"
    return True, "ok"


def _load_state() -> dict:
    if config.RAMP_JSON.exists():
        try:
            return json.loads(config.RAMP_JSON.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {
        "cap": config.DAILY_CAP_START,
        "ceiling": config.DAILY_CAP_CEILING,
        "clean_days": 0,
        "last_eval": "",
        "history": [],
    }


def _save_state(state: dict) -> None:
    config.RAMP_JSON.write_text(json.dumps(state, indent=2, ensure_ascii=False), encoding="utf-8")


def daily_cap() -> int:
    """Az aznapi teljes keret (osszes postafiokra egyutt)."""
    state = _load_state()
    accounts = max(1, len(config.smtp_accounts()))
    return int(state.get("cap", config.DAILY_CAP_START)) * accounts


def remaining_today() -> int:
    return max(0, daily_cap() - store.sent_today_count())


def send_delay() -> float:
    return random.uniform(config.MIN_DELAY_SECS, config.MAX_DELAY_SECS)


def ramp_bepotlas(riport_fv, verbose: bool = True) -> dict:
    """A KIHAGYOTT napok ertekelese, az utolso ertekeles ota TEGNAPIG.

    !! MIERT KELL -- ELES ESET (2026-09-10): a felhasznalo harom egymast
    koveto napon kuldott (09-07, 08, 09), a ramp megis 15-on allt es a
    `clean_days` 0 volt. Az ok: az `evaluate_ramp` CSAK akkor fut, ha valaki
    lefuttatja a `deliverability.py`-t, es az utolso futas 09-05 volt. A
    harom tiszta nap egyszeruen ELVESZETT -- a ramp nem tud visszamenoleg
    ertekelni.

    Ez nema hiba: a rendszer mukodik, a levelek kimennek, csak a keret nem
    no. Semmi nem jelzi, azon kivul, hogy a szam nem valtozik.

    !! CSAK LEZART NAPOT ERTEKELUNK (tegnapig). A mai nap meg valtozhat: a
    kuldesi ablak 17:00-ig tart, es a bounce-ok is kesobb erkeznek. Egy
    felig kesz nap "tiszta"-kent beszamitva hamis biztonsagot adna.

    A `riport_fv(nap)` a `deliverability.daily_report` -- parameterkent
    kapjuk, hogy a `limits` ne fuggjon a `deliverability`-tol (az importalja
    a `limits`-et, tehat forditva korkoros lenne).
    """
    state = _load_state()
    utolso = state.get("last_eval")
    tegnap = datetime.date.fromisoformat(store.today()) - datetime.timedelta(days=1)

    if not utolso:
        # Meg soha nem ertekeltunk: csak a tegnapi nappal kezdunk, nem
        # gorgetjuk vegig a teljes tortenetet.
        kezd = tegnap
    else:
        kezd = datetime.date.fromisoformat(utolso) + datetime.timedelta(days=1)

    nap = kezd
    ertekelt = 0
    while nap <= tegnap:
        rep = riport_fv(nap.isoformat())
        # Az `evaluate_ramp` a `last_eval`-t nezi, ezert napot adunk at neki.
        evaluate_ramp(sent=rep["sent"], bounces=rep["bounces_reputation"],
                      rejects=rep["rejects"], nap=nap.isoformat())
        if rep["sent"]:
            ertekelt += 1
            if verbose:
                print(f"  {nap}: {rep['sent']} level, "
                      f"bounce={rep['bounces_reputation']}, reject={rep['rejects']}")
        nap += datetime.timedelta(days=1)

    state = _load_state()
    if verbose:
        if ertekelt:
            print(f"\n  {ertekelt} kuldesi nap beszamitva. "
                  f"Keret/fiok: {state.get('cap')} (tiszta napok: {state.get('clean_days')})")
        else:
            print("  Nincs bepotolando kuldesi nap.")
    return state


def evaluate_ramp(sent: int, bounces: int, rejects: int,
                  nap: str | None = None) -> dict:
    """Napi egyszer futtasd (a kuldesi ablak zarasa utan).

    Emel, ha RAMP_STEP_DAYS egymast koveto tiszta nap volt.
    Azonnal visszavesz, ha a bounce vagy a reject atlepi a kuszobot.
    """
    state = _load_state()
    today = nap or store.today()
    if state.get("last_eval") == today:
        return state  # ezt a napot mar ertekeltuk

    bounce_rate = (bounces / sent) if sent else 0.0
    # A KET NEVEZO SZANDEKOSAN KULONBOZIK:
    #
    #   bounce -- a KIKULDOTT levelek hanyada pattant vissza  -> `sent`
    #   reject -- a MEGKISERELT kuldesek hanyadat utasitottak el -> `sent + rejects`
    #
    # Az elutasitott level ki sem ment, tehat nincs benne a `sent`-ben. Ha
    # itt is `sent`-tel osztanank, 20 kiserletbol 20 elutasitas eseten a
    # nevezo NULLA lenne -- vagyis pont a legsulyosabb esetben adna 0%-ot es
    # hallgatna a riasztas. (Ugyanez a keplet all a deliverability.py
    # `reject_rate` mezojeben; a ketto egy szam, ne csusszon szet.)
    attempted = sent + rejects
    reject_rate = (rejects / attempted) if attempted else 0.0
    cap = int(state.get("cap", config.DAILY_CAP_START))
    action = "hold"

    if bounce_rate >= config.BOUNCE_RATE_ALERT or reject_rate >= config.REJECT_RATE_ALERT:
        cap = max(config.DAILY_CAP_START, cap - config.RAMP_STEP)
        state["clean_days"] = 0
        action = "DOWN"
    elif sent > 0:
        state["clean_days"] = int(state.get("clean_days", 0)) + 1
        if state["clean_days"] >= config.RAMP_STEP_DAYS and cap < state.get("ceiling", config.DAILY_CAP_CEILING):
            cap = min(int(state.get("ceiling", config.DAILY_CAP_CEILING)), cap + config.RAMP_STEP)
            state["clean_days"] = 0
            action = "UP"

    state["cap"] = cap
    state["last_eval"] = today
    state.setdefault("history", []).append({
        "date": today, "sent": sent, "bounces": bounces, "rejects": rejects,
        "bounce_rate": round(bounce_rate, 4), "reject_rate": round(reject_rate, 4),
        "cap_to": cap, "action": action,
    })
    state["history"] = state["history"][-90:]
    _save_state(state)
    return state
