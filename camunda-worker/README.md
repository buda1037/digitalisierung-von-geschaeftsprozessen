# Camunda Worker – Retourenprozess ShopEasy

<!-- Hinweis: Dieses Dokument wurde mithilfe von KI anhand des vorhandenen Codes und der Tests erstellt. -->

Komponente für Sprint 4 des DvG-Projekts. Der Worker verbindet die Workflow-Engine
**Camunda 8** mit unseren Services aus Sprint 2. Camunda führt den Soll-Prozess
(`BPMN_Soll_Prozess.bpmn`) aus und legt an jedem Service Task einen *Job* bereit.
Der Worker holt sich diese Jobs ab, erledigt sie (echter Service-Aufruf oder Simulation)
und meldet das Ergebnis an Camunda zurück. Erst dann läuft die Prozessinstanz weiter.

```text
Postman / Mock-REST-API ──(Nachricht startet Retoure)──▶  Camunda 8 (c8run)
                                                          │  Zeebe-Engine, DMN
                                                          │  Tasklist (Menschen)
                                                          │  Operate (Monitoring)
                                                          ▼
                                                   camunda_worker  ──▶  REST-API (Sprint 2)
                                                   (holt Jobs ab)       gRPC / RabbitMQ (geplant)
```

Wichtig: **Camunda ruft den Worker nie auf.** Der Worker meldet sich bei Camunda an
(„gib mir alle Jobs vom Typ X“) und fragt regelmäßig nach neuen Jobs (Polling).

---

## 1. Komponenten, Adressen und Ports

| Komponente | Adresse | Wofür |
|---|---|---|
| Camunda REST-API | `http://localhost:8080/v2` | Nachrichten an Camunda schicken (Postman), Worker-Verbindung |
| Camunda **Operate** | `http://localhost:8080/operate` | Laufende und beendete Instanzen ansehen, Variablen, Incidents, Instanzen abbrechen/verschieben |
| Camunda **Tasklist** | `http://localhost:8080/tasklist` | Menschliche Aufgaben (User Tasks) übernehmen und abschließen |
| Camunda Modeler (Desktop) | – | BPMN/DMN bearbeiten und deployen (Raketen-Symbol) |
| REST-API (Sprint 2) | `http://127.0.0.1:8000` | Mock-Marktplatz: Bestellungen, Retouren, Status |
| gRPC Wareneingang (Sprint 2) | `localhost:50051` | Wareneingang + Zustand erfassen *(noch nicht angebunden)* |
| gRPC ArticleCondition (Sprint 2) | `localhost:50052` | Zustandsbewertung *(nicht im Prozess genutzt)* |
| RabbitMQ (Sprint 2) | `localhost:5672`, UI `http://localhost:15672` | Status-Events *(noch nicht angebunden)* |
| ERP-Simulator | `https://anhe0003.github.io/this-and-that/ERP_Bestandsbuchung.html` | Manuelle Bestandsbuchung (Sprint 5: UiPath-Bot) |

Login für Operate und Tasklist in c8run: `demo` / `demo`.

---

## 2. Was der Worker aktuell macht

Jeder Service Task und Send Task im BPMN hat einen **Job type** (Properties → Task definition).
Der Worker registriert für jeden Job type eine Funktion. Name im BPMN und im Code müssen
**exakt** übereinstimmen, sonst wird der Job nie abgeholt.

### Echter Service-Aufruf

| Job type | BPMN-Task | Was passiert |
|---|---|---|
| `retourendaten-validieren` | Retourendaten normalisieren und validieren | Ruft `GET /api/v1/orders/{bestellnummer}` der REST-API auf. Bestellung gefunden → `datenVollstaendig = true` (+ Variable `bestellung`). 404 oder keine Bestellnummer → `datenVollstaendig = false`. API nicht erreichbar → Exception → Camunda versucht es erneut (3 Retries), danach **Incident** in Operate. |

### Simulation (Mock)

Diese Schritte haben noch keinen echten Service. Der Worker schreibt nur eine Logzeile
(`[mock] <job type> für Retoure <id>`) und meldet den Job als erledigt.

| Job type | BPMN-Task |
|---|---|
| `fehlendetaten-anfordern` | Fehlende Daten anfordern |
| `retur-add-to-erp-with-id` | Retoure in ERP mit ID einfügen |
| `create-returlable` | Retourenlabel anhand Daten erzeugen |
| `send-mail-wiht-returlable` | Automatische Versendung per Mail |
| `update-retur` | Retourenstatus updaten *(geplant: REST `PATCH /api/v1/returns/{id}/status`)* |
| `send-new-retur-state` | Retourenstatus senden *(geplant: RabbitMQ)* |
| `confirm-produkt-is-returnd` | Wareneingang bestätigen |
| `auto-add-answer-of-rule` | Automatisch Regelergebnis eintragen |
| `reinstate-payment-to-customer` | Rückerstattung über Zahlungsdienstleister auslösen |
| `add-voutcher-to-customer` | Gutschein-Eintrag im CRM |
| `auto-send-result-mail` | Automatische Ergebnis-Mail schicken |

Die Mock-Funktion kann eine kurze Pause (`await asyncio.sleep(3)`) enthalten. Sie dient
nur der Vorführung, damit man in Operate sieht, wie die Instanz Schritt für Schritt wandert.

### Was der Worker NICHT macht

- **User Tasks** (Personensymbol) erledigt ein Mensch in der Tasklist, nicht der Worker.
- **Manual Tasks** (Handsymbol: Rückversand, Entsorgung, Spende) durchläuft Camunda sofort.
- **Business Rule Task** „Annahme Entscheidung/Ablehnung“ wertet Camunda selbst über die
  DMN-Tabelle `retourenentscheidung` aus.
- **Nachrichten-Events** (Briefumschlag) warten auf eine Nachricht von außen (Postman).

---

## 3. Einrichtung

### Voraussetzungen

- Camunda 8 Run (**c8run**) läuft lokal (Port 8080).
- BPMN (`BPMN_Soll_Prozess.bpmn`) **und** DMN (`retourenentscheidung`) sind deployt:
  Datei im Camunda Modeler öffnen → Raketen-Symbol unten links → *Deploy*.
  Jedes Deployment erzeugt eine neue Prozessversion. Laufende Instanzen bleiben auf ihrer
  alten Version – nach Modelländerungen immer eine **neue** Instanz zum Testen starten.
- Die REST-API läuft (siehe `rest-api/README.md`):

```powershell
cd rest-api
$env:REST_API_DB_PATH = 'data/demo.sqlite3'
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

Kontrolle im Browser: `http://127.0.0.1:8000/api/v1/orders/AMZ-2026-10001` zeigt JSON.

### Worker installieren und starten (Windows / PowerShell)

```powershell
cd camunda_worker
py -m venv .venv
.\.venv\Scripts\python.exe -m pip install camunda-orchestration-sdk httpx
.\.venv\Scripts\python.exe worker.py
```

Beim Start erscheint für jeden Job type eine Zeile
`Worker 'camunda-python-sdk-worker' started for type '...'`.
Fehlt ein Job type in dieser Liste, holt der Worker diese Jobs nicht ab.

Ohne weitere Konfiguration verbindet sich das SDK mit `http://localhost:8080/v2` (c8run).
Die Adresse der REST-API lässt sich über die Umgebungsvariable `REST_API_URL` ändern
(Standard `http://127.0.0.1:8000`). Beenden mit `Strg+C`.

---

## 4. Postman einrichten

Eine Retoure wird gestartet, indem man Camunda eine **Nachricht** schickt. Der Play-Knopf im
Modeler funktioniert dafür nicht, weil der Prozess nur Message-Start-Events hat.
Später übernimmt die Mock-REST-API diese Rolle, für Tests spielt Postman den Absender.

**Request anlegen**

- Methode: `POST`
- URL: `http://localhost:8080/v2/messages/publication`
- Reiter *Body* → *raw* → *JSON*
- Falls `401 Unauthorized`: Reiter *Authorization* → *Basic Auth* → `demo` / `demo`

Antwort `200` mit `messageKey` heißt nur „Nachricht angenommen“. Ob daraus eine Instanz
wurde, sieht man erst in Operate.

Empfehlung: Für jede Nachrichtenart einen eigenen gespeicherten Request anlegen
(„Retoure starten“, „Daten nachreichen“).

### Nachricht 1: Retoure starten

```json
{
  "name": "RetoureMarktplatz",
  "correlationKey": "",
  "variables": {
    "retourenId": "RET-2026-10001",
    "bestellnummer": "AMZ-2026-10001",
    "warenzustand": "neuwertig",
    "erstattungsart": "geld"
  }
}
```

- `name`: Nachrichtenname am Start-Event (`RetoureMarktplatz` oder `RetoureWebshop`).
- `correlationKey`: beim Start **leer** – es gibt noch keine Instanz, der man etwas zuordnen müsste.
- `retourenId`: für jeden Test eine **neue** ID im Format `RET-JJJJ-NNNNN` (das Format verlangt auch das ERP).

### Nachricht 2: Fehlende Daten nachreichen

Nur nötig, wenn die Instanz bei „Daten erhalten“ wartet.

```json
{
  "name": "DatenNachgereicht",
  "correlationKey": "RET-2026-10001",
  "variables": {
    "bestellnummer": "AMZ-2026-10001"
  }
}
```

- `correlationKey` = `retourenId` der wartenden Instanz. Darüber ordnet Camunda die Nachricht zu.
- `name` muss exakt dem Nachrichtennamen am Event im BPMN entsprechen (im Modeler prüfen).
- Erst senden, wenn die Instanz in Operate wirklich wartet – zu früh gesendete Nachrichten ohne TTL gehen verloren.

### Prozessvariablen

| Variable | Woher | Wofür |
|---|---|---|
| `retourenId` | Startnachricht | Correlation Key für alle wartenden Nachrichten-Events |
| `bestellnummer` | Startnachricht | Prüfung gegen die REST-API (`AMZ-2026-10001`, `ZAL-2026-20002` existieren) |
| `datenVollstaendig` | Worker `retourendaten-validieren` | Gateway „Daten vollständig?“ |
| `warenzustand` | Startnachricht (später Formular) | DMN und Gateway Rückversand/Entsorgung/Spende. Werte: `neuwertig`, `leicht gebraucht`, `stark gebraucht`, `beschaedigt` (ohne Umlaut!) |
| `entscheidung` | DMN `retourenentscheidung` | `annehmen` / `ablehnen` / `manuell` |
| `erstattungsart` | Startnachricht | Gateway „Erstattungsart“: `gutschein` → Gutschein, sonst Geld |

---

## 5. Testfälle

Ablauf je Test: Postman-Nachricht senden → in Operate verfolgen → User Tasks in der
Tasklist abschließen (*Assign to me* → *Complete task*). Bei „Bestandsbuchung im ERP
eintragen“ vorher im ERP-Simulator mit derselben `retourenId` buchen.

| Nr. | Testfall | Änderung gegenüber Nachricht 1 | Erwarteter Weg |
|---|---|---|---|
| 1 | Normalfall | – | Annahme → Bestandsbuchung → Geld zurück → Ergebnis-Mail |
| 2 | Gutschein | `erstattungsart: "gutschein"` | wie 1, aber Gutschein-Eintrag im CRM |
| 3 | Daten fehlen | `bestellnummer: "GIBTS-NICHT"` | Fehlende Daten anfordern → wartet bei „Daten erhalten“ → Nachricht 2 senden → zurück zur Validierung → weiter wie 1 |
| 4 | Ablehnung, Entsorgung | `warenzustand: "beschaedigt"` | Ablehnung → Entsorgung → Ergebnis-Mail |
| 5 | Ablehnung, Spende | `warenzustand: "stark gebraucht"` | Ablehnung → Spende → Ergebnis-Mail |
| 6 | Ablehnung, Rückversand | `warenzustand: "leicht gebraucht"` | Ablehnung → Rückversand (Default-Weg) → Ergebnis-Mail |
| 7 | Grenzfall | `warenzustand: "unklar"` | DMN liefert `manuell` → User Task „Grenzfall manuell prüfen“ |
| 8 | Service nicht erreichbar | REST-API vorher beenden | Retries laufen herunter → Incident in Operate |
| 9 | Webshop-Kanal | `name: "RetoureWebshop"` | wie 1, Start über „Webshop Formular“ |

---

## 6. Camunda-Oberflächen kurz erklärt

**Operate** (`/operate`) – Überwachung
- *Processes* → Instanz anklicken: Diagramm mit gelaufenem Weg, *Instance History* (jeder Schritt), *Variables*.
- Standardmäßig nur laufende Instanzen sichtbar. Für abgeschlossene im Filter *Finished Instances* aktivieren.
- *Cancel*: Instanz abbrechen. *Modify*: Instanz an eine andere Stelle im Prozess verschieben (zum Testen).
- *Incidents*: Fehler, z. B. wenn ein Service nach allen Retries nicht erreichbar war.

**Tasklist** (`/tasklist`) – Aufgaben für Menschen
- Zeigt alle offenen User Tasks. *Assign to me* → *Complete task*.
- Leere Tasklist, obwohl die Instanz wartet? Dann wartet sie nicht auf einen Menschen, sondern auf einen Worker oder eine Nachricht (in Operate prüfen).

**Wo wartet eine Instanz?**

| Status in Operate | Bedeutung | Lösung |
|---|---|---|
| Service Task, „Waiting for job: …“ | Kein Worker für diesen Job type | Job type im Worker ergänzen, Schreibweise prüfen, Worker neu starten |
| User Task | Wartet auf einen Menschen | Tasklist |
| Nachrichten-Event | Wartet auf eine Nachricht | Postman mit passendem `name` und `correlationKey` |

---

## 7. Fehlersuche

| Problem | Ursache | Lösung |
|---|---|---|
| `200` in Postman, aber keine Instanz | Nachrichtenname passt nicht zum Start-Event | `name` exakt mit BPMN vergleichen |
| `409 … none start event` | Play-Knopf im Modeler benutzt | Prozess per Postman-Nachricht starten |
| Worker holt Job nicht ab | Job type im Code ≠ BPMN | Job type aus Operate kopieren und in `worker.py` einfügen |
| Änderung am Modell wirkt nicht | Nicht gespeichert/deployt oder alte Instanz | Speichern, deployen, neue Instanz starten |
| Instanz endet zu früh („Completed“) | Fehlender Sequenzfluss im BPMN | Durchgezogenen Pfeil zum nächsten Element prüfen |
| ERP: „Format ungültig“ | Retoure-ID im falschen Format | `RET-JJJJ-NNNNN`, z. B. `RET-2026-10001` |

---

## 8. Offene Punkte

- Echte Worker für `update-retur` (REST PATCH) und `send-new-retur-state` (RabbitMQ).
  Für den PATCH braucht der Prozess zusätzlich die UUID der Retoure aus der REST-API.
- Neuer Service Task für den gRPC-Wareneingang (`ErfasseWareneingang`) zwischen
  „Warenzustand standardisiert eintragen“ und der DMN.
- Komponente, die neue Retouren aus der REST-API abholt und die Startnachricht an Camunda
  sendet (ersetzt Postman).
- Formulare für die User Tasks (z. B. `warenzustand`, `entscheidung`).
- Fehlerbehandlung im BPMN: Error-Boundary-Events für fachliche Fehler, Timer an
  „Daten erhalten“ (Kunde antwortet nicht).
