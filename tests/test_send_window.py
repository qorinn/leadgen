"""A vasarnap-pentek kuldesi ablak regresszios tesztjei."""
from __future__ import annotations

import datetime
import sys
from pathlib import Path

_KULDO = Path(__file__).resolve().parent.parent / "cold-email-starter"
if str(_KULDO) not in sys.path:
    sys.path.insert(0, str(_KULDO))

import limits


def _nyitva(nap: datetime.date, ora: int = 9) -> tuple[bool, str]:
    return limits.in_send_window(datetime.datetime.combine(
        nap, datetime.time(hour=ora)
    ))


def test_vasarnap_nyitva(monkeypatch):
    monkeypatch.setattr(limits.config, "SEND_ON_SUNDAY", True)
    assert _nyitva(datetime.date(2026, 9, 20)) == (True, "ok")


def test_szombat_zarva(monkeypatch):
    monkeypatch.setattr(limits.config, "SEND_ON_SATURDAY", False)
    assert _nyitva(datetime.date(2026, 9, 19)) == (False, "szombat")


def test_hetfo_nyitva():
    assert _nyitva(datetime.date(2026, 9, 21)) == (True, "ok")


def test_vasarnap_is_csak_az_oras_ablakban_nyitva(monkeypatch):
    monkeypatch.setattr(limits.config, "SEND_ON_SUNDAY", True)
    nyitva, ok = _nyitva(datetime.date(2026, 9, 20), ora=7)
    assert nyitva is False
    assert "8-17" in ok
