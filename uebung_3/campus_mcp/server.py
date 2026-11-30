"""Campus-Werkzeuge als MCP-Server.

Dieser Server läuft als eigener Container und bietet seine Werkzeuge über
das Model Context Protocol (MCP) an. Jeder MCP-Client kann sie nutzen:
unser Agent, aber genauso Claude Desktop, Cursor oder der MCP Inspector.

Transport: Streamable HTTP unter http://<host>:8000/mcp

Die Daten sind ausgedacht und liegen in belegung.json und speiseplan.json.
Buchungen landen nur im Arbeitsspeicher und sind nach einem Neustart weg.
"""

import json
import os
import re
from datetime import date, timedelta
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from starlette.requests import Request
from starlette.responses import PlainTextResponse

HIER = Path(__file__).parent
BELEGUNG = json.loads((HIER / "belegung.json").read_text(encoding="utf-8"))
SPEISEPLAN = json.loads((HIER / "speiseplan.json").read_text(encoding="utf-8"))

# Zeitfenster, in denen Seminarräume belegt oder gebucht werden können
SLOTS = ["08:00", "09:45", "11:30", "14:00", "15:45", "17:30"]
WOCHENTAGE = ["montag", "dienstag", "mittwoch", "donnerstag", "freitag", "samstag", "sonntag"]

# Buchungen von Studierenden: {(raum, datum, slot): name}
buchungen: dict[tuple[str, str, str], str] = {}

mcp = FastMCP("campus", host="0.0.0.0", port=8000)


def _normieren(datum: str) -> str:
    """Poka-Yoke für Datumsangaben: heute, morgen, übermorgen und Wochentage
    werden in ein echtes Datum übersetzt, eine angehängte Uhrzeit abgeschnitten.
    HEUTE aus der .env hält die Uhr an, damit Messungen reproduzierbar sind.
    Konnte das Datum nicht verstanden werden, kommt es unverändert zurück;
    der Aufrufer meldet dann einen Fehler."""
    text = (datum or "").strip().lower()
    heute_tag = date.fromisoformat(os.environ["HEUTE"]) if os.environ.get("HEUTE") else date.today()
    if text in ("heute", ""):
        return heute_tag.isoformat()
    if text == "morgen":
        return (heute_tag + timedelta(days=1)).isoformat()
    if text == "uebermorgen" or text == "übermorgen":
        return (heute_tag + timedelta(days=2)).isoformat()
    if text in WOCHENTAGE:  # nächster Wochentag, mindestens heute
        ziel = heute_tag + timedelta(days=(WOCHENTAGE.index(text) - heute_tag.weekday()) % 7)
        return ziel.isoformat()
    text = re.sub(r"\s+\d{1,2}[:.]?\d{2}\s*(uhr)?\s*$", "", text)  # angehängte Uhrzeit ignorieren
    return text.replace(".", "-") if re.fullmatch(r"\d{4}\.\d{2}\.\d{2}", text) else text


def _wochentag(datum: str) -> str:
    return WOCHENTAGE[date.fromisoformat(datum).weekday()]


def _belegt(raum: str, datum: str) -> dict[str, str]:
    """Alle belegten Slots eines Raums an einem Datum, mit Grund."""
    plan = BELEGUNG["raeume"].get(raum, {})
    belegt = dict(plan.get(_wochentag(datum), {}))
    for (r, d, slot), name in buchungen.items():
        if r == raum and d == datum:
            belegt[slot] = f"gebucht von {name}"
    return belegt


@mcp.tool()
def raeume_auflisten() -> str:
    """Listet alle Seminarräume, die Studierende zum Lernen buchen können,
    mit Gebäude und Zahl der Plätze."""
    zeilen = [f"{r}: {info['plaetze']} Plätze, {info['ausstattung']}"
              for r, info in BELEGUNG["raeume"].items()]
    return "\n".join(zeilen)


@mcp.tool()
def raum_frei(raum: str, datum: str) -> str:
    """Zeigt, in welchen Zeitfenstern ein Seminarraum an einem Tag frei ist.

    raum: Raumnummer wie O-108 (Gebäude, Bindestrich, Nummer)
    datum: Datum im Format JJJJ-MM-TT, zum Beispiel 2026-11-05
    """
    datum = _normieren(datum)
    raum = raum.strip().upper()
    if raum not in BELEGUNG["raeume"]:
        return f"Fehler: Raum {raum} gibt es nicht oder er ist nicht buchbar. Nutze raeume_auflisten."
    try:
        tag = _wochentag(datum)
    except ValueError:
        return f"Fehler: '{datum}' ist kein Datum im Format JJJJ-MM-TT. Auch heute, morgen oder ein Wochentag wie freitag ist erlaubt."
    if tag in ("samstag", "sonntag"):
        return f"{raum} ist am {tag} geschlossen."
    belegt = _belegt(raum, datum)
    frei = [s for s in SLOTS if s not in belegt]
    return (f"{raum} am {datum} ({tag}): frei um {', '.join(frei) or 'keinem Slot'}. "
            f"Belegt: {', '.join(f'{s} ({g})' for s, g in sorted(belegt.items())) or 'nichts'}.")


@mcp.tool()
def raum_buchen(raum: str, datum: str, uhrzeit: str, name: str) -> str:
    """Bucht einen freien Seminarraum für eine Person, in einem der Zeitfenster.
    Buchung bedeutet, dass der Raum für die Lerngruppe reserviert ist.

    raum: Raumnummer wie O-108 (Gebäude, Bindestrich, Nummer)
    datum: Datum im Format JJJJ-MM-TT, zum Beispiel 2026-11-05. Auch heute,
          morgen oder ein Wochentag wie freitag ist erlaubt.
    uhrzeit: Zeitfenster, exakt einer aus 08:00, 09:45, 11:30, 14:00, 15:45, 17:30
    name: Name der Person oder Lerngruppe, für die gebucht wird
    """
    datum = _normieren(datum)
    raum = raum.strip().upper()
    if raum not in BELEGUNG["raeume"]:
        return f"Fehler: Raum {raum} gibt es nicht oder er ist nicht buchbar. Nutze raeume_auflisten."
    try:
        tag = _wochentag(datum)
    except ValueError:
        return f"Fehler: '{datum}' ist kein Datum im Format JJJJ-MM-TT. Auch heute, morgen oder ein Wochentag wie freitag ist erlaubt."
    if tag in ("samstag", "sonntag"):
        return f"Fehler: {raum} ist am {tag} geschlossen, da kann nichts gebucht werden."
    uhrzeit = uhrzeit.strip()
    if uhrzeit not in SLOTS:
        return f"Fehler: '{uhrzeit}' ist kein Zeitfenster. Gültig: {', '.join(SLOTS)}."
    belegt = _belegt(raum, datum)
    if uhrzeit in belegt:
        frei = [s for s in SLOTS if s not in belegt]
        return (f"Fehler: {raum} ist am {datum} um {uhrzeit} belegt ({belegt[uhrzeit]}), "
                f"Buchung nicht möglich. Frei: {', '.join(frei) or 'kein Slot'}. Nutze raum_frei.")
    buchungen[(raum, datum, uhrzeit)] = name
    return f"Gebucht: {raum} am {datum} ({tag}) um {uhrzeit} für {name}."


@mcp.tool()
def mensa_speiseplan(datum: str) -> str:
    """Speiseplan der Mensa (Gebäude M) für einen Tag, mit Preisen für Studierende.

    datum: Datum im Format JJJJ-MM-TT, zum Beispiel 2026-11-05. Auch heute,
          morgen oder ein Wochentag wie freitag ist erlaubt.
    """
    datum = _normieren(datum)
    try:
        tag = _wochentag(datum)
    except ValueError:
        return f"Fehler: '{datum}' ist kein Datum im Format JJJJ-MM-TT. Auch heute, morgen oder ein Wochentag wie freitag ist erlaubt."
    gerichte = SPEISEPLAN.get(tag)
    if not gerichte:
        return f"Am {tag} ({datum}) hat die Mensa geschlossen."
    return f"Mensa am {tag}, {datum}:\n" + "\n".join(f"- {g}" for g in gerichte)


@mcp.custom_route("/zuruecksetzen", methods=["POST"])
async def zuruecksetzen(request: Request) -> PlainTextResponse:
    """Kein Werkzeug, nur für messen.py: alle Buchungen löschen,
    damit jede Messung mit derselben Raumbelegung startet."""
    buchungen.clear()
    return PlainTextResponse("ok")


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
