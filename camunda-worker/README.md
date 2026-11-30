# ShopEasy-Retouren mit Camunda testen

Bruno legt die Retoure in der REST-API an und veröffentlicht mit der zurückgegebenen UUID die Startnachricht in Camunda. In der Tasklist werden der Wareneingang, der Zustand und bei Bedarf eine manuelle Entscheidung bearbeitet. Operate zeigt den Verlauf sowie technische Incidents.

## Automatisierter Integrationstest

Starte Camunda 8 Run mit der lokalen REST-API auf Port 8080. Richte dann vom Repository-Stamm aus die Python-Umgebung ein, starte RabbitMQ und führe die Tests aus. Eine vorhandene Worker-Umgebung kannst du direkt für die Installation der Testabhängigkeiten verwenden.

```sh
uv venv --python 3.15.2 camunda-worker/.venv
uv pip install --python camunda-worker/.venv/bin/python -r camunda-worker/requirements-test.txt
docker compose -f messaging/docker-compose.yml up -d
camunda-worker/.venv/bin/python -m pytest camunda-worker/tests/integration -q
```

Die Suite startet eine eigene REST-API mit temporärer SQLite-Datenbank, den gRPC-Wareneingang und einen eigenen Camunda-Worker. Sie deployt Testkopien von BPMN, DMN und Formularen und verwendet eigene Namen für Job-Typen, Nachrichten und RabbitMQ-Ressourcen. Sie schließt die User Tasks über die Camunda-API ab, einschließlich der Bestätigung der manuellen Bestandsbuchung. Die Oberfläche des ERP-Simulators gehört zur manuellen Vorführung.

Die sieben Fälle prüfen Nachreichung und Geldrückerstattung, Webshop und Gutschein, die drei automatischen Ablehnungsausgänge, die manuelle Entscheidung sowie einen REST-Ausfall mit Retry bis zum Prozessende. Für den Ausfalltest stoppt die Suite ihre eigene REST-API. Nach dem Lauf beendet sie die gestarteten Testdienste und räumt die Testressourcen auf. Mit `-s` zeigt pytest die Prozessinstanz-Schlüssel für Operate an.

## Lokale Dienste starten

Camunda 8 Run muss auf Port 8080 erreichbar sein. Für die Python-Dienste genügt eine gemeinsame Umgebung mit Python 3.15.2. Die folgenden Befehle beginnen im Repository-Stamm. Unter Windows ist der Python-Pfad `camunda-worker\.venv\Scripts\python.exe`.

```sh
uv venv --python 3.15.2 camunda-worker/.venv
uv pip install --python camunda-worker/.venv/bin/python \
  -r camunda-worker/requirements.txt -r rest-api/requirements.txt
docker compose -f messaging/docker-compose.yml up -d
```

Jeweils in einem eigenen Terminal im Repository-Stamm starten:

```sh
camunda-worker/.venv/bin/python -m uvicorn app.main:app --app-dir rest-api --port 8000
camunda-worker/.venv/bin/python gRPC/server.py
camunda-worker/.venv/bin/python -u messaging/prozesslog.py
camunda-worker/.venv/bin/python -u camunda-worker/worker.py
```

Der Prozesslog-Abonnent sollte vor dem ersten Test laufen. Er zeigt die von RabbitMQ empfangenen Ereignisse und speichert sie in `messaging/data/prozesslog.sqlite3`. Für simulierte Kundenbenachrichtigungen zusätzlich `camunda-worker/.venv/bin/python -u messaging/kundenbenachrichtigung.py` starten.

| Dienst | Standardadresse | Einstellung für abweichende Adressen |
|---|---|---|
| Camunda REST | `http://localhost:8080/v2` | Camunda-SDK-Konfiguration und `camundaUrl` in Bruno |
| Operate / Tasklist | `http://localhost:8080/operate` / `http://localhost:8080/tasklist` | Lokale Camunda-Konfiguration |
| REST-API | `http://127.0.0.1:8000` | `REST_API_URL` und `restApiUrl` in Bruno |
| Wareneingang (gRPC) | `127.0.0.1:50051` | `WARENEINGANG_GRPC_TARGET` |
| RabbitMQ | `localhost:5672`, UI auf Port 15672 | `RABBITMQ_URL` |

## BPMN, DMN und Formulare deployen

Die beiden Formulare werden gemeinsam mit dem BPMN deployt. Der Befehl verwendet die lokale Camunda-API ohne Authentifizierung. Bei aktivierter Authentifizierung die lokale Konfiguration auch in Bruno und beim Worker hinterlegen.

```sh
curl --fail-with-body http://localhost:8080/v2/deployments \
  -F 'resources=@docs/BPMN_Soll_Prozess.bpmn' \
  -F 'resources=@docs/DMN_returnetscheidung.dmn' \
  -F 'resources=@docs/forms/retouren-warenzustand.form' \
  -F 'resources=@docs/forms/retouren-manuelle-entscheidung.form'
```

Nach einem erneuten Deployment eine neue Retoure starten. Bereits laufende Instanzen bleiben auf ihrer alten Prozessversion.

## Testablauf in Bruno und Camunda

Öffne in Bruno den Ordner `camunda-worker/bruno` als Collection und wähle **Lokal**. Die Requests einzeln ausführen, weil der Ablauf zwischendurch auf Aufgaben in der Tasklist wartet.

1. Mit **00 Camunda prüfen** die Verbindung prüfen. **01 Retoure anlegen** erstellt eine neue Testretoure und speichert ihre UUID und die Demo-ID für den ERP-Simulator als Bruno-Runtime-Variablen. **02 Workflow starten** übergibt diese Daten an Camunda.
2. In Operate warten, bis die Instanz bei **Wareneingangsmeldung erwarten** steht. Unter **Variables** stehen jetzt `erpRetourenanlage`, `retourenLabel` und `labelMail` mit Betreff, Text und simuliertem Anhang. Dann **03 Wareneingang melden** senden. Die Nachricht wird anhand der REST-UUID korreliert.
3. In der Tasklist **Wareneingang im WMS registrieren** übernehmen und abschließen. **04 Retourenstatus abfragen** zeigt nach dem Worker-Lauf `RECEIVED`. Im Prozesslog erscheint das zugehörige Ereignis.
4. In der Tasklist **Warenzustand standardisiert eintragen** ausfüllen. Der Worker speichert den Zustand im gRPC-Service und schreibt `wareneingangId` in die Prozessvariablen. Danach entscheidet die DMN.
5. Den gewählten Pfad abschließen. Anschließend in Bruno **04 Retourenstatus abfragen** erneut senden und den Endstatus mit dem Ereignis im Prozesslog vergleichen. Betreff und Text der Ergebnis-Mail stehen im Worker-Terminal unter `[Mail-Demo]` und in Operate unter **Variables** → `ergebnisMail`. Um beendete Instanzen zu finden, in Operate **Finished Instances** aktivieren.

| Testfall | Eingabe und erwarteter Verlauf |
|---|---|
| Annahme mit Geldrückerstattung | In Bruno `erstattungsart` auf `geld` lassen und **Neuwertig** auswählen. Im ERP-Simulator mit der Prozessvariable `retourenId` buchen und danach **Bestandsbuchung im ERP eintragen** in der Tasklist abschließen. In Operate steht anschließend `erstattung.art = geld` mit einer Referenz, die mit `DEMO-ZAHLUNG-` beginnt. Bruno zeigt `APPROVED`. |
| Ablehnung | **Beschädigt** auswählen. Der Prozess nimmt den Entsorgungspfad und meldet `REJECTED`. |
| Manuelle Prüfung | Einen Warenzustand wählen und **Manuelle Prüfung erforderlich** aktivieren. Die DMN leitet zur Sachbearbeitung. In **Grenzfall manuell prüfen und begründet entscheiden** Entscheidung und Begründung erfassen, dann **Ergebnis in System eintragen** abschließen. Die gewählte Entscheidung bestimmt den Endstatus. Bei einer manuellen Ablehnung neuwertiger Ware führt der Prozess in den Rückversand. |
| Fehlende Bestelldaten | In Bruno vor **01** die Umgebungsvariable `bestellnummer` auf `GIBTS-NICHT` setzen. In Operate bei **Daten erhalten** warten. Unter **Variables** → `kundenRueckfrage` stehen Betreff und Text der Rückfrage mit Retouren-ID. Dann **05 Fehlende Daten nachreichen** senden. Danach läuft die Validierung mit `AMZ-2026-10001` erneut. |
| Technischer Fehler | Erst **01** ausführen, danach die REST-API stoppen und **02** senden. Die Validierung verbraucht ihre Retries und Operate zeigt einen Incident. REST-API wieder starten und in Operate **Retry** auswählen, um die Instanz fortzusetzen. |
| Annahme mit Gutschein | Vor **02** in Bruno `erstattungsart` auf `gutschein` stellen und denselben Annahmepfad bis einschließlich Bestandsbuchung durchlaufen. In Operate steht anschließend `erstattung.art = gutschein` mit einer Referenz, die mit `DEMO-GUTSCHEIN-` beginnt. Bruno zeigt `APPROVED`. |

Für jeden Testlauf eine neue Retoure mit **01** anlegen. Standardwerte nach einem Test mit geänderter Umgebung wieder auf `AMZ-2026-10001` und `geld` setzen. Zum Durchführen der Bestandsbuchung steht der [ERP-Simulator](https://anhe0003.github.io/this-and-that/ERP_Bestandsbuchung.html) bereit.

## Angebundene Job-Typen

| Job-Typ | Aktion |
|---|---|
| `retourendaten-validieren` | Prüft die Bestellung über REST. Eine unbekannte Bestellung führt zur Rückfrage, ein Verbindungsfehler zu Job-Retries. |
| `update-retur` | Speichert `RECEIVED` nach der WMS-Aufgabe und `APPROVED` oder `REJECTED` vor der Ergebnis-Mail in der REST-API. |
| `confirm-produkt-is-returnd`, `send-new-retur-state` | Veröffentlichen die erfolgreich gespeicherten Statuswechsel über RabbitMQ. Die Ereignis-ID bleibt über Wiederholungen desselben Statuswechsels stabil. |
| `erfasse-wareneingang` | Sendet Retouren-UUID, Warenzustand und Notiz an gRPC. Bei einer erneuten Ausführung mit identischen Daten verwendet der Worker den vorhandenen Eintrag. |
| `fehlendetaten-anfordern` | Erstellt die Demo-Rückfrage zur fehlenden oder unbekannten Bestellnummer und legt sie als Prozessvariable `kundenRueckfrage` ab. |
| `auto-send-result-mail` | Erstellt aus der Entscheidung eine Demo-Mail mit Annahme oder Ablehnung. Eine manuelle Begründung aus der Tasklist fließt in den Text ein. Bei automatischer Ablehnung erklärt die Mail den erfassten Warenzustand. |
| `retur-add-to-erp-with-id` | Dokumentiert die simulierte Retourenanlage mit Bestellnummer und Retouren-ID in `erpRetourenanlage`. Die spätere Bestandsbuchung wird als User Task im ERP-Simulator erledigt. |
| `create-returlable` | Erstellt ein Textlabel mit Dateinamen, Retouren-ID, Bestellnummer und Ziel in `retourenLabel`. |
| `send-mail-wiht-returlable` | Protokolliert den simulierten Labelversand und speichert die Nachricht samt Label unter `labelMail`. |
| `reinstate-payment-to-customer`, `add-voutcher-to-customer` | Dokumentieren die simulierte Geldrückerstattung oder den simulierten CRM-Gutschein unter `erstattung`. Die Referenz bleibt über Wiederholungen stabil. |

Die DMN schreibt das automatische Regelergebnis direkt in `entscheidung`. Der Prozess verzweigt damit unmittelbar am Gateway **Annahme?**. Mail, Label, ERP-Erfassung und Erstattung stehen als Simulationen im Worker-Terminal und in den Prozessvariablen. Der Status `APPROVED` bestätigt die fachliche Annahme der Retoure.
