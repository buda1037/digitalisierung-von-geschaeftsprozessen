# Article Condition Service (gRPC)

Bewertet den im Warehouse-Management-System erfassten Zustand eines retournierten
Artikels und liefert eine automatisierte Annahme-Empfehlung: **ANNEHMEN**, **ABLEHNEN**
oder **MANUELL_PRUEFEN**. Grenzfälle (mittlerer Score) werden laut Soll-Prozess
(`docs/BPMN_Soll_Prozess.bpmn`) später manuell geprüft statt automatisch entschieden.

Eine vorgegebene `article_condition_service.proto` lag nicht vor, daher wurde der
Service-Vertrag eigenständig anhand der Aufgabenstellung entworfen (siehe
[`proto/article_condition_service.proto`](proto/article_condition_service.proto)).

## Aufbau

| Datei | Zweck |
|---|---|
| [`proto/article_condition_service.proto`](proto/article_condition_service.proto) | Service-Vertrag: Messages, Enums, RPCs |
| [`article_condition_server.py`](article_condition_server.py) | Server-Implementierung inkl. Bewertungslogik |
| [`article_condition_client_demo.py`](article_condition_client_demo.py) | Client mit 5 Beispiel-Szenarien + 2 Fehlerfällen |
| [`tests/test_article_condition_service.py`](tests/test_article_condition_service.py) | 9 automatisierte Tests gegen einen echten gRPC-Server |
| `generated/` | Aus der `.proto` generierter Python-Code (nicht manuell editieren) |

## Entscheidungslogik

Jedes Zustandskriterium (Verpackung, Vollständigkeit, Nutzungsgrad, Funktionsstatus,
sichtbare Mängel) zieht Punkte von einem Startscore 100 ab. Ein geöffneter
Hygieneartikel führt unabhängig vom Score sofort zu `ABLEHNEN`.

- Score ≥ 80 → `ANNEHMEN`
- Score ≤ 35 → `ABLEHNEN`
- dazwischen → `MANUELL_PRUEFEN` (Grenzfall)

## Ausführen

```bash
cd gRPC
# Terminal 1
uv run python article_condition_server.py
# Terminal 2
uv run python article_condition_client_demo.py
```

## Tests

```bash
cd gRPC
uv run pytest -v
```

## Anforderungen → Umsetzung

| Anforderung | Umsetzung |
|---|---|
| Bewertet Zustand, liefert Empfehlung | `BewerteZustand` RPC, regelbasierter Score 0–100 |
| annehmen / ablehnen / manuell prüfen | `Empfehlung`-Enum, Schwellwerte 80/35 |
| Grenzfälle später manuell geprüft | `MANUELL_PRUEFEN` bei Score 36–79 |
| gRPC Service + Client | `article_condition_server.py` + `article_condition_client_demo.py` |
| Unterschiedliche Prozessszenarien | 5 Demo-Szenarien + `BewerteZustandStapel` (Batch-Stream) |
| Fehler berücksichtigt | `INVALID_ARGUMENT`, `ALREADY_EXISTS`, `NOT_FOUND` über gRPC-Statuscodes |
