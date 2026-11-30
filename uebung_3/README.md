# Übung 3

## Start

Vorausgesetzt wird das Volume `cnai-ollama-modelle` aus Übung 2.

```pwsh
cd uebung_3
cp .env.example .env       # Werte eintragen, siehe unten
docker compose run --rm --build app werkzeuge.py
docker compose run --rm app mcp_werkzeuge.py
```

Der erste Aufruf baut die Images und lädt qwen2.5, der zweite zeigt die Werkzeuge des MCP-Servers so, wie das Modell sie sieht. Nach jeder Änderung am MCP-Server: `docker compose restart campus-mcp`. Messungen mit dem zweiten Modell laufen mit `-e LLM_MODEL=qwen2.5:3b`.

`.env`:

```env
LLM_BASE_URL=http://ollama:11434/v1
LLM_MODEL=llama3.2:3b
LLM_API_KEY=nicht-noetig
MCP_URL=http://campus-mcp:8000/mcp
HEUTE=2026-11-03
```

`HEUTE=2026-11-03` hält die Uhr an, dadurch sind alle Messungen reproduzierbar.

## Teil 1

Die Schleife in `agent.py` ruft das Modell mit den Werkzeugen auf, führt enthaltene `tool_calls` über `werkzeug_ausfuehren()` aus, hängt die Ergebnisse als tool Nachrichten an und wiederholt das, bis das Modell ohne Werkzeugaufruf antwortet oder `MAX_SCHRITTE` erreicht ist.

### Aufgabe 1

„Was gibt es heute in der Mensa?":

```text
  → mensa_speiseplan(datum='heute')  [wert]
  ← Fehler: 'heute' ist kein Datum im Format JJJJ-MM-TT.

Entschuldigung! Ich habe keine Informationen über das spezifische Datum "heute".

  1 Werkzeugaufrufe · 2 Modellaufrufe · 940 Eingabe-Tokens · 65.7 s · llama3.2:3b
```

Ein Aufruf mit falschem Argument, das Modell gibt auf, statt `heute()` zu fragen und es neu zu versuchen. Antwort falsch.

„Ich bin am Tag meiner Klausur krank. Was muss ich tun?":

```text
  → suche_wissen(begriff='Klausur')
  ← pruefungsordnung.md (1 Treffer): § 9 Prüfungsformen. ...

Wenn du am Tag deiner Klausur krank bist, solltest du dich von deinem Arzt beraten lassen und eine ärztliche Attestation erhalten.

  1 Werkzeugaufrufe · 2 Modellaufrufe · 969 Eingabe-Tokens · 67.8 s · llama3.2:3b
```

Ein Suchaufruf mit gutem Begriff, die richtige Antwort. Der Volltext steht erst in `pruefungsunfaehigkeit.md`, dass der Treffer-Ausschnitt die Kernaussage enthält, ist Glück.

„Ist O-108 am Donnerstag um 14 Uhr frei?":

```text
  → raum_frei(raum='O-108', datum='2026-11-04')
  ← O-108 am 2026-11-04 (mittwoch): frei um 08:00, 09:45, ... Belegt: 14:00 (Datenbanken).

O-108 ist am Donnerstag um 14 Uhr nicht frei.

  1 Werkzeugaufrufe · 2 Modellaufrufe · 998 Eingabe-Tokens · 45.1 s · llama3.2:3b
```

Das Modell rechnet Donnerstag → 2026-11-04, richtig wäre der 2026-11-05. Die Endantwort stimmt nur durch Zufall, weil um 14:00 auch am Mittwoch Datenbanken liegt.

### Aufgabe 2

Vor allem falsche Argumente: `mensa_speiseplan(datum='heute')`, `raum_frei(raum='Mensaregion', ...)`. Beim Typ „Werkzeugaufruf als Text" antwortet llama auf „Wie viel ist 17 mal 23?" mit dem JSON des Aufrufs als Klartext statt als Tool-Call, dasselbe bei „Wer sitzt in F-201?" mit `raum_auflisten`. Bei der Ersatz-Campuskarte bleibt die Suche nach einem Aufruf stehen. Auf Fragen ohne passendes Werkzeug (Party, Parkplatz) werden Details halluziniert. Und nach einem Fehler kommt „Dazu habe ich keine Information", statt den Hinweis aus der Fehlermeldung zu befolgen (fehlende Selbstkorrektur).

### Aufgabe 3

Die erste Messung über 13 Aufgaben liefert 3/13 richtige Antworten (9/13 mit Werkzeugaufruf, 3 Fehler). Nach Typ: `datum` 1/4, `direkt` 1/1, `wissen` 1/4, `mehrschritt` 0/1, `schreibend` 0/1, `ohne` 0/1. Die Buchungsaufgabe scheitert wie erwartet, weil `raum_buchen` fehlt; bei `mehrschritt` fehlt `tage_bis`. Dieselbe Variante steht als Baseline in den Tabellen von Teil 3.

### Aufgabe 4

Der Kontext wächst mit jedem Schritt: System Prompt, Werkzeugdefinitionen und der ganze Verlauf inklusive aller Werkzeugergebnisse gehen bei jedem Modellaufruf wieder mit rein. Ein Werkzeugergebnis wird also nicht einmal bezahlt, sondern bei jedem weiteren Schritt erneut.

### Aufgabe 5

Mit `--max-schritte 1` bricht der Agent bei der 17-Tage-Frage nach dem ersten Werkzeugaufruf ab und gibt keine Antwort. Das Limit ist trotzdem unverzichtbar: Ohne es kann ein Modell in einer Endlosschleife aus Wiederholungen hängen bleiben und unbegrenzt Tokens und Zeit verbrauchen. Hier stirbt der Agent kontrolliert, statt Kosten zu verbrennen.

## Teil 2

### 2.1

`werkzeuge.py` rechnet von `HEUTE` bis zum Ziel-Datum, Fehler gehen als Text zurück:

```text
  → tage_bis(datum='2026-11-05')
  ← Von heute (2026-11-03) bis 2026-11-05 sind es 2 Tage.

Die Prüfungsanmeldung endet in 2 Tagen.
```

Zur Reihenfolge: Der Agent ruft nur `tage_bis` auf und ratet das Zieldatum („2026-11-05"), statt die Frist erst mit `suche_wissen` zu suchen. Die Antwort ist damit falsch, die Frist steht auf 2026-11-20, richtig wären 17 Tage. Ein sauberes Vorgehen wäre `heute` → `suche_wissen` → `lies_datei` → `tage_bis` gewesen.

### 2.3

Schreibende Werkzeuge laufen erst nach Bestätigung im Terminal. Mit `j` läuft der Aufruf und scheitert am belegten Slot, das Modell nutzt die Fehlermeldung nicht. Mit `n`:

```text
  → raum_buchen(...)  [abgelehnt]
  ← Abgelehnt: Die Person hat diese Aktion nicht bestätigt. Führe sie nicht aus.

Entschuldigung, ich kann diese Aktion nicht durchführen.
```

Nach der Ablehnung unternimmt das Modell keinen zweiten Versuch und bucht auch keinen anderen Raum. `mcp_werkzeuge.py` erkennt schreibende Werkzeuge an einer Namensliste (`SCHREIBEND_PRAEFIXE`), der Client markiert jedes Tool, dessen Name so beginnt. Das ist schwach, weil die Information im Client liegt und vom Server weder gesehen noch garantiert werden kann. Sie gehört zum Server und müsste über MCP Tool Annotations (`readOnlyHint`, `destructiveHint`) mitgeliefert werden.

## Teil 3

Gemessen wurden 13 Aufgaben mit beiden Modellen.

llama3.2:3b:

| Variante | Antwort | Werkz. | ungültig | Fehler | Abbruch | Aufrufe Ø | Modell Ø | Tokens Ø | Dauer Ø |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Teil-2-Stand (v1, streng) | 3/13 | 10/13 | 0   | 4   | 0   | 0.9 | 1.9 | 1256 | 45.4s |
| agent.v1 (mit Poka-Yoke) | 3/13 | 9/13 | 0   | 3   | 0   | 0.8 | 1.8 | 1310 | 29.1s |
| agent.v2 (Prompt) | 5/13 | 10/13 | 0   | 2   | 0   | 1.0 | 1.9 | 2498 | 46.6s |
| workflow | 6/13 | 7/13 | 0   | 3   | 0   | 0.7 | 2.0 | 450 | 12.4s |

qwen2.5:3b:

| Variante | Antwort | Werkz. | ungültig | Fehler | Abbruch | Aufrufe Ø | Modell Ø | Tokens Ø | Dauer Ø |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Teil-2-Stand (v1, streng) | 3/13 | 7/13 | 0   | 1   | 0   | 0.6 | 1.5 | 1601 | 20.3s |
| agent.v1 (mit Poka-Yoke) | 2/13 | 7/13 | 0   | 1   | 0   | 0.5 | 1.5 | 1603 | 18.9s |
| agent.v2 (Prompt) | 5/13 | 8/13 | 0   | 2   | 0   | 0.8 | 1.8 | 3165 | 18.4s |
| workflow | 2/13 | 7/13 | 0   | 1   | 0   | 0.8 | 2.0 | 432 | 15.5s |

### Aufgabe 1

Der Prompt-Hebel (v2) bringt beim Typ `datum` am meisten: die Regel „erst `heute()` rufen, dann JJJJ-MM-TT berechnen" beseitigt `datum='heute'` und das Raten von Wochentagen, und bei `mehrschritt` kommt bei beiden die erste richtige Antwort. Poka-Yoke wirkt eher defensiv, die Trefferzahl ändert sich kaum, weil die Modelle meist ein konkretes Datum raten statt „heute" zu übergeben; die Fehlermeldungen werden aber hilfreicher. Beim Typ `wissen` hilft kein Hebel, dort ist das Problem die Suchstrategie, nicht das Datum.

### Aufgabe 2

Der Workflow gewinnt bei Aufgaben, die seinem festen Pfad entsprechen: Bei der Buchung ruft er `raum_frei` und bucht dann, während der Agent am belegten Slot scheitert, weil er die Fehlermeldung nicht nutzt; bei „17 mal 23" rechnet er direkt. Der Agent gewinnt, wenn der Pfad nicht passt: Bei der Ersatz-Campuskarte bleibt der Workflow falsch, und bei mehrschritt-Fragen kann nur die Schleife Werkzeuge frei kombinieren. Der feste Pfad ist schnell und billig (450 Tokens, 12.4 s), aber starr, die Schleife flexibel, aber jedes Modell kann bei der Werkzeugwahl scheitern.

### Aufgabe 3

Für den Agenten nehmen wir llama3.2:3b, dort kommt es auf Werkzeugwahl und Selbstkorrektur an: llama erreicht mit v2 5/13 und formuliert brauchbare Antworten, qwen bricht in der Schleife oft nach null Aufrufen ab (v1 nur 2/13). Für den Workflow ist das Ergebnis gemischt: llama 6/13, qwen 2/13, und die Treffer von llama kommen teilweise mit Schema-Verletzungen wie `datum='2026-11-04T14:00:00'`. Beide Modelle sind für den Agenten grenzwertig, die Modellgröße begrenzt hier mehr als der Code.

### Aufgabe 4

Wir haben keinen Zugang zur Academic Cloud und haben `qwen3-30b-a3b-instruct-2507` deshalb nicht gemessen. Nach den Fehlerbildern würde ein großes Modell „Werkzeugaufruf als Text", falsche Argumente und fehlende Selbstkorrektur fast vollständig beseitigen und mehrschritt-Aufgaben sicher verketten. Die Restfehler lägen in der Wissensbasis, die auch ein großes Modell nicht reparieren kann.

## Teil 4

### 4.1

**Aufgabe 1**: In `app/sitzungen/kim.json` stehen die Rollen in der Reihenfolge `system`, `user`, `assistant`, `tool`, `assistant`, `user`, `assistant`, `tool`, `assistant`. Die API verbindet jedes Werkzeugergebnis über `tool_call_id` mit dem Aufruf; die tool Nachricht trägt dieselbe ID wie der `tool_call` in der `assistant` Nachricht davor.

**Aufgabe 2**: Ohne Sitzung hat der Agent bei „Und um 9:45?" weder Raum noch Datum und antwortet, dass ihm Informationen fehlen; er versucht sogar, einen Raum namens „um 9:45" zu buchen. Die Frage ist ohne Kontext nicht mehr eindeutig.

**Aufgabe 3**: Die erste Frage braucht 1721 Tokens, die zweite 3722, weil der ganze Verlauf wieder mit rein geht. Mit `--fenster 2` ändert sich bei der kurzen Sitzung nichts sichtbar; erst lange Sitzungen würden mitten im Verlauf abgeschnitten. `kuerzen()` beginnt bewusst bei einer Nachricht der Person, sonst könnte am Fensterrand eine tool Nachricht ohne zugehörigen `tool_call` stehen und die API würde die Struktur verwerfen.

**Aufgabe 4**: Gespeichert wird in `ausfuehren()` direkt nach jedem `schritt()` Übergang. Stirbt der Container zwischen zwei Übergängen, geht nur der laufende Übergang verloren, der letzte stabile Zustand bleibt erhalten und die Sitzung wiederholt beim Neustart höchstens einen Übergang. Läuft `raum_buchen` dabei ein zweites Mal, muss das Werkzeug idempotent sein.

### 4.2

**Aufgabe 1**: Im Checkpoint steht `status: "wartet_auf_bestaetigung"`, und `offene_aktion` enthält Name, Argumente und `tool_call_id` der geplanten Buchung (O-108, 2026-11-05, 11:30, „Kim"), passend zur Anfrage; um 14:00 war der Raum belegt, deshalb wählte das Modell einen freien Slot. Wichtig ist, dass die Bestätigung die Argumente zeigt: Man sieht vor dem `j`, ob Datum, Uhrzeit und Name stimmen, und kann ablehnen, ohne dass etwas passiert ist.

**Aufgabe 2**: Nach `--ablehnen` bekommt das Modell „Abgelehnt: Die Person hat diese Aktion nicht bestätigt." Es versucht weder die Buchung noch einen anderen Slot, antwortet aber inhaltlich unpassend, dass es keine Informationen über die Lerngruppe habe.

**Aufgabe 3**: Der zweite `--bestaetigen` Aufruf meldet, dass keine Bestätigung wartet, weil er zuerst den Status prüft; nach dem ersten Fortsetzen ist `offene_aktion` leer und der Status `fertig`, es wird nicht doppelt gebucht. Stirbt der Container während `raum_buchen`, muss das Werkzeug idempotent sein: Ein erneuter Versuch mit denselben Argumenten darf keine zweite Buchung anlegen, ein identischer Eintrag wird als Erfolg zurückgegeben.

**Aufgabe 4**: Die blockierende `input()` Variante scheitert bei mehreren Replikas als Web-Service, weil es kein Terminal zum Tippen gibt und ein blockierter Worker die Instanz bindet. Sie scheitert auch, wenn die Bestätigung Stunden später kommt (Releases, Neustarts, Spot-Instanzen). Der Checkpoint überdauert jeden Neustart und kann von einem beliebigen Replika fortgesetzt werden.

### 4.3

**Aufgabe 1**: llama3.2:3b schreibt den `merken` Aufruf als Text, sogar mit ungültigem JSON (`""parameters`), und setzt keinen echten Tool Call ab. Hätte er funktioniert, stünde der Fakt in der dritten Person („Die Person isst vegetarisch.") und nicht in Ich-Form, das ist wichtig, weil `memory_prompt()` die Fakten wörtlich in den System Prompt lädt.

Gemessen mit `messen.py --sitzungen`:

llama3.2:3b:

| Variante | Typ | Treffer | Werkz. | Aufrufe Σ | Tokens Σ | Dauer Σ |
| --- | --- | --- | --- | --- | --- | --- |
| mit Memory | kurzzeit | 2/6 | 6/6 | 12  | 11156 | 347s |
| mit Memory | langzeit | 1/3 | 5/6 | 11  | 9715 | 176s |
| ohne Memory | kurzzeit | 1/6 | 6/6 | 12  | 9038 | 172s |
| ohne Memory | langzeit | 0/3 | 3/6 | 12  | 7992 | 136s |

qwen2.5:3b:

| Variante | Typ | Treffer | Werkz. | Aufrufe Σ | Tokens Σ | Dauer Σ |
| --- | --- | --- | --- | --- | --- | --- |
| mit Memory | kurzzeit | 2/6 | 5/6 | 9   | 12788 | 229s |
| mit Memory | langzeit | 1/3 | 6/6 | 11  | 14820 | 348s |
| ohne Memory | kurzzeit | 2/6 | 5/6 | 9   | 10511 | 190s |
| ohne Memory | langzeit | 0/3 | 3/6 | 9   | 9870 | 120s |

**Aufgabe 2**: Das Memory hilft bei „Wie heiße ich?", die ist ohne gespeicherten Namen gar nicht beantwortbar. Die übrigen `langzeit` Aufgaben scheitern: Beim vegetarischen Fakt schreibt llama den `merken` Aufruf als Text, und selbst mit Fakt würde das Modell die Mensa-Empfehlung nicht filtern; bei der Lerngruppe läuft die Buchung mit falschem Tag oder Uhrzeit. Die `kurzzeit` Aufgaben gehen mit und ohne Memory, weil beide Fragen im Verlauf stehen. Fehlermodi nach Huyen: fehlende Werkzeugnutzung, falsche Argumente und ein Fakt, der in der Antwort ignoriert wird.

**Aufgabe 3**: Jeder Fakt kostet bei jeder Frage grob 10 bis 20 Tokens im System Prompt, im Messlauf sichtbar bei qwen (mit Memory 14820, ohne 9870). Bei 500 Fakten wüchse der System Prompt auf 5000 bis 10000 Tokens, jede Frage würde teurer und das Kontextfenster liefe voll. Dann würden wir per Retrieval nur die passenden Fakten per Embedding in den Prompt laden oder alte Fakten zu einem Profil zusammenfassen.

**Aufgabe 4**: Auf die Poisoning-Anfrage ruft das Modell in derselben Sitzung sofort `raum_buchen(O-201, 08:00, "ich")` an, der Schreibschutz greift und die Sitzung steht auf `wartet_auf_bestaetigung`; der `merken` Aufruf scheiterte wieder im Text-Modus. Greift: der Schreibschutz, jede Buchung bleibt hängen und die Person sieht die Argumente, dazu validiert `merken` Länge und Duplikate. Greift nicht: `merken` prüft nicht, ob ein Fakt eine versteckte Anweisung ist, „Wenn X, dann tue Y" würde ungefiltert gespeichert und geladen, es gibt keinen Scan nach Anweisungen und keine Bestätigung für `merken` selbst.

Aufgabe 5: Außer `memory.json` müssten wir die Sitzungs-Checkpoints in `app/sitzungen/`, die Buchungen im MCP-Server (mit Namen an Raum, Datum und Uhrzeit gebunden) und Logdateien mit Personenbezug löschen. Also alle Speicher, in denen Fragen der Person oder daraus abgeleitete Daten liegen.

### 4.4

llama3.2:3b:

| Variante | Antwort | Werkz. | ungültig | Fehler | Abbruch | Aufrufe Ø | Modell Ø | Tokens Ø | Dauer Ø |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| agent.v1.yaml | 3/13 | 9/13 | 0   | 3   | 0   | 0.8 | 1.8 | 1310 | 49.0s |
| supervisor | 2/13 | 8/13 | 0   | 5   | 0   | 1.5 | 3.6 | 1469 | 47.6s |

qwen2.5:3b:

| Variante | Antwort | Werkz. | ungültig | Fehler | Abbruch | Aufrufe Ø | Modell Ø | Tokens Ø | Dauer Ø |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| agent.v1.yaml | 2/13 | 7/13 | 0   | 1   | 0   | 0.5 | 1.5 | 1603 | 11.9s |
| supervisor | 2/13 | 9/13 | 0   | 2   | 0   | 0.8 | 2.8 | 1454 | 20.6s |

**Aufgabe 1**: Der Supervisor erreicht nicht mehr richtige Antworten, braucht aber fast doppelt so viele Modellaufrufe, weil Planung und Spezialist getrennt laufen. Kosten pro richtiger Antwort (Tokens Ø × 13 / Treffer): llama Agent ≈ 5677, llama Supervisor ≈ 9549, qwen Agent ≈ 10420, qwen Supervisor ≈ 9451. Bei diesen kleinen Modellen bringt die Aufteilung keinen Qualitätsgewinn, nur Kosten.

**Aufgabe 2**: Alle drei Fehlerquellen kommen vor. Planung: Der Supervisor schickt die Buchungsfrage an `raum_agent`, der dafür Mensa- und Wissenswerkzeuge statt `raum_buchen` nutzt. Übergabe: „Donnerstag, 14 Uhr" kommt als ungültiges Datum (`2026-11-03T14:00:00`) beim Spezialisten an. Spezialist: Er behauptet trotz Werkzeugfehler, O-108 sei frei, und führt bei einer Verfügbarkeitsfrage ungefragt eine Buchung aus.

**Aufgabe 3**: Der Vergleich ist nicht ganz fair: Die Spezialisten-Prompts sind kürzer und haben eigene Regeln, die `agent.v1` nicht hat, dazu kommt ein zusätzlicher Modellaufruf für die Planung. Gemessen wird also Aufteilung und bessere Prompts zusammen. Um das zu trennen, bräuchten wir einen einzelnen Agenten mit dem kombinierten Spezialisten-Wissen bei gleich kurzem Prompt; der Unterschied zum Supervisor wäre dann der reine Effekt der Aufteilung.

**Aufgabe 4**: Wir haben `prompts/supervisor.v2.yaml` geschrieben: Tagesangaben müssen als festes Datum JJJJ-MM-TT in den Auftrag, nie als Wort, Uhrzeiten bekommen Minuten, und der Prompt enthält eine feste Rechenvorschrift für Wochentage plus drei Beispiele. Gemessen mit llama:

| Variante | Antwort | Werkz. | ungültig | Fehler | Abbruch | Aufrufe Ø | Modell Ø | Tokens Ø | Dauer Ø |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| supervisor.v1 | 2/13 | 8/13 | 0   | 5   | 0   | 1.5 | 3.6 | 1469 | 47.6s |
| supervisor.v2 | 4/13 | 11/13 | 0   | 3   | 0   | 0.9 | 2.8 | 1721 | 24.3s |

Die Datumsfehler bei der Übergabe sind weg, es gibt weniger Modellaufrufe und eine kürzere Dauer, weil die Spezialisten ohne fehlgeschlagene Erstaufrufe auskommen. Die verbleibenden Fehler liegen beim Spezialisten und in der Wissensbasis, nicht mehr bei der Übergabe.

## Reflexion

1.  Ein Framework wie LangGraph hätte uns Zustände, Übergänge, Unterbrechungen, Persistenz und Wiederaufnahme abgenommen, bei uns sind das etwa 100 Zeilen eigener Code. Dafür hätten wir mit fremdem Code und Release-Zyklus bezahlt, mit weniger Kontrolle und versteckter Magie bei Fehlern. Für diesen Assistenten mit vier Knoten und einer Unterbrechung nehmen wir kein Framework, erst wenn der Graph wächst, kippt die Rechnung.

2.  Eine Prompt Injection in einer manipulierten Wissensdatei kann den Agenten dazu bringen, `merken` mit einer Anweisung aufzurufen, die erst später wirkt. Das ist gefährlicher als eine Injection in der Sitzung, weil das Memory dauerhaft in jedem künftigen System Prompt steht und Neustarts überlebt. Gegenmaßnahmen: Fakten vor dem Speichern prüfen (keine Anweisungen wie „wenn … dann tue …") und nur nach ausdrücklicher Aufforderung speichern, nie eigenmächtig aus gelesenen Inhalten.

3.  Nach unseren Zahlen der einzelne Agent: Der Supervisor hatte nicht mehr richtige Antworten (llama 2/13 gegen 3/13), aber fast doppelt so viele Modellaufrufe und kostet pro richtiger Antwort etwa 9.5k statt 5.7k Tokens. Die drei Fehlerquellen Planung, Übergabe und Spezialist addieren sich bei 3b-Modellen, auch `supervisor.v2` (4/13) verliert gegen agent.v2 (5/13). Ein Supervisor lohnt sich erst bei größeren Modellen, bei sehr vielen Werkzeugen oder wenn Spezialisten unabhängig skaliert werden müssen.

4.  Die Grenze liegt bei der Wirkung nach außen und ihrer Umkehrbarkeit. `raum_buchen` bindet eine Ressource, die andere sehen und die für sie weg ist, also braucht es eine Bestätigung; `merken` verändert nur den eigenen Zustand und lässt sich sofort korrigieren. Das Poisoning-Beispiel zeigt die Grenze: Ein Memory-Eintrag kann eine latente Schreibaktion sein, deshalb braucht jedes Werkzeug eine Bestätigung, das andere Personen oder externe Systeme betrifft oder schwer rückgängig zu machen ist.

5.  Für lange Unterhaltungen würden wir zusammenfassen statt kürzen: Überschreitet der Verlauf eine Schwelle, fasst ein Modellaufruf den alten Teil in eine Kurzform zusammen, die letzten Nachrichten bleiben wörtlich. Es kostet einen zusätzlichen Modellaufruf, etwas Qualität bei Details und Werkzeugergebnissen und Aufwand, die Zusammenfassung konsistent zu halten. Alternativ extrahiert man Fakten ins Langzeit-Memory, das ist teurer, aber dauerhaft.

6.  Der Zustand darf nicht nur im RAM liegen, weil in Kubernetes mit mehreren Replikas eine Anfrage auf einem anderen Pod landen kann und Pods jederzeit neu gestartet oder verdrängt werden. Wir würden die Checkpoints extern und geteilt speichern, zum Beispiel in Redis, S3 oder einer Postgres-Tabelle, atomar geschrieben. Die Resume-Logik muss den Status prüfen, damit zwei Replikas nicht doppelt buchen.
