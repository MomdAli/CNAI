"""ReAct ohne Function Calling (Übung 3, Zusatz).

Das ursprüngliche ReAct-Paper (Yao et al., 2022) kam ohne natives
Function Calling aus. Das Modell schreibt

    Thought: ...
    Action: werkzeug({"param": "wert"})
    (das Programm fügt ein:) Observation: ...

bis es endlich

    Final Answer: ...

antwortet. Wir machen genau das: Die Werkzeuge stehen nicht in der
tools-Option der API, sondern sind im System-Prompt beschrieben. Der
Antworttext wird mit einem regulären Ausdruck zerlegt.

Aufruf:
    docker compose run --rm app react.py "Was gibt es heute in der Mensa?"
    docker compose run --rm app messen.py react

Vorteil: funktioniert mit jedem Modell, auch solchen ohne Tool Calling.
Nachteil: das Format ist nicht garantiert, der reguläre Ausdruck kann
scheitern (siehe Messung im README).
"""

import argparse
import json
import re
import time

from agent import MAX_SCHRITTE, Ergebnis, Schritt, alle_werkzeuge, werkzeug_ausfuehren, zeige_schritt
from llm import MODEL, client
from prompts import lade
from werkzeuge import Werkzeug


def prompt_bauen(werkzeuge: list[Werkzeug]) -> str:
    """Beschreibt die Werkzeuge im System-Prompt, als Text statt als API-Option.

    Für jedes Werkzeug: Name, Beschreibung, Parameter und eine Zeile,
    wie der Aufruf auszusehen hat. Das ist alles, was das Modell sieht."""
    zeilen = [
        "Du bist ein Campus-Assistent einer Hochschule und beantwortest Fragen",
        "mit Werkzeugen. Antworte IMMER in genau diesem Format:",
        "",
        "Thought: <deine Überlegung, ein Satz>",
        "Action: werkzeugname({\"param\": \"wert\"})",
        "",
        "Nach jeder Action wartest du. Das Programm fügt die Zeile",
        "Observation: <Ergebnis des Werkzeugs> ein und schickt sie dir zurück.",
        "Erst wenn du die Antwort weißt, schreibst du statt Action:",
        "",
        "Thought: <kurze Überlegung>",
        "Final Answer: <die Antwort an die Person, deutsch, ohne Markup>",
        "",
        "Regeln:",
        "- Rufe genau EIN Werkzeug pro Action auf, mit gültigem JSON in Klammern.",
        "- Nach jeder Observation entweder die nächste Action oder Final Answer.",
        "- Antworte nie mit den Wörtern Action oder Final Answer im Fließtext.",
        "",
        "Verfügbare Werkzeuge:",
        "",
    ]
    for w in werkzeuge:
        zeilen.append(f"{w.name}: {w.beschreibung}")
        eigenschaften = w.parameter.get("properties", {})
        for name, schema in eigenschaften.items():
            beschreibung = schema.get("description", "")
            zeilen.append(f"  - {name} ({schema.get('type', 'string')}): {beschreibung}")
        beispiel = {name: "..." for name in eigenschaften}
        zeilen.append(f'  Aufruf: {w.name}({json.dumps(beispiel, ensure_ascii=False)})')
        zeilen.append("")
    return "\n".join(zeilen)


# Action: name({...})  – gierig bis zur letzten Klammer, damit
# Argumente mit geschweiften Klammern innen nicht abreißen.
AKTION = re.compile(r"Action:\s*(\w+)\s*\((\{.*\})?\)\s*$", re.IGNORECASE)
FINALE = re.compile(r"Final Answer:\s*(.+?)(?:\n|$)", re.IGNORECASE | re.DOTALL)


def react(aufgabe: str, werkzeuge: list[Werkzeug], max_schritte: int = MAX_SCHRITTE,
          zeigen: bool = False) -> Ergebnis:
    """Die ReAct-Schleife: Text erzeugen, Aktion herausfiltern, Observation anhängen."""
    verzeichnis = {w.name: w for w in werkzeuge}
    system = prompt_bauen(werkzeuge)
    verlauf = []
    ergebnis = Ergebnis(antwort="")
    start = time.perf_counter()

    for _ in range(max_schritte):
        antwort = client.chat.completions.create(
            model=MODEL, max_tokens=500,
            messages=[{"role": "system", "content": system},
                      {"role": "user", "content": "\n\n".join([aufgabe] + verlauf)}])
        ergebnis.modellaufrufe += 1
        ergebnis.eingabe_tokens += antwort.usage.prompt_tokens
        ergebnis.ausgabe_tokens += antwort.usage.completion_tokens
        text = (antwort.choices[0].message.content or "").strip()

        finale = FINALE.search(text)
        if finale:  # das Modell ist fertig
            ergebnis.antwort = finale.group(1).strip()
            ergebnis.sekunden = time.perf_counter() - start
            return ergebnis

        aktion = AKTION.search(text)
        if not aktion:  # Format kaputt: ehrlich bleiben statt raten
            verlauf.append(text + "\n\nObservation: Ungültiges Format. "
                             "Antworte mit 'Action: werkzeug({...})' oder 'Final Answer: ...'.")
            continue

        name, argumente = aktion.group(1), aktion.group(2) or "{}"

        # Ein Pseudo-Tool_call-Objekt bauen, damit werkzeug_ausfuehren() aus
        # agent.py wiederverwendbar ist (Bestätigung für Schreibendes inklusive).
        aufruf = type("TextAufruf", (), {})()
        aufruf.function = type("TextFunktion", (), {})()
        aufruf.function.name = name
        aufruf.function.arguments = argumente
        schritt = werkzeug_ausfuehren(aufruf, verzeichnis, lambda *_: True)
        ergebnis.schritte.append(schritt)
        if zeigen:
            print(f"  {text}")
            zeige_schritt(schritt)
        verlauf.append(f"{text}\nObservation: {schritt.ergebnis}")

    ergebnis.antwort = f"Abgebrochen nach {max_schritte} Modellaufrufen ohne Antwort."
    ergebnis.abgebrochen = True
    ergebnis.sekunden = time.perf_counter() - start
    return ergebnis


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ReAct ohne Function Calling")
    parser.add_argument("aufgabe", nargs="?", default="Was gibt es heute in der Mensa?")
    parser.add_argument("--max-schritte", type=int, default=MAX_SCHRITTE)
    args = parser.parse_args()

    e = react(args.aufgabe, alle_werkzeuge(), args.max_schritte, zeigen=True)
    print(f"\n{e.antwort}\n")
    print(f"  {len(e.schritte)} Werkzeugaufrufe · {e.modellaufrufe} Modellaufrufe · "
          f"{e.eingabe_tokens} Eingabe-Tokens · {e.sekunden:.1f} s · {MODEL}")
