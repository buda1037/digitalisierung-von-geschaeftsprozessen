"""Job Worker: verbindet Camunda mit unseren Sprint-2-Services.

Start: c8run läuft, REST-API läuft auf Port 8000, dann
    python worker.py
"""

import asyncio
import os

import httpx
from camunda_orchestration_sdk import CamundaAsyncClient, ConnectedJobContext, WorkerConfig

REST_API_URL = os.getenv("REST_API_URL", "http://127.0.0.1:8000")


# ---------------------------------------------------------------------------
# Job type: retourendaten-validieren
# Gibt es die Bestellung zur Retoure? -> setzt datenVollstaendig für das Gateway
# ---------------------------------------------------------------------------
async def retourendaten_validieren(job: ConnectedJobContext) -> dict[str, object]:
    # 1. Variablen aus der Prozessinstanz lesen
    variables = job.variables.to_dict()
    bestellnummer = variables.get("bestellnummer")
    print(f"[validieren] Retoure {variables.get('retourenId')}, Bestellung {bestellnummer}")

    if not bestellnummer:
        # Fachlicher Fall: Daten fehlen -> Gateway nimmt den Nein-Pfad
        return {"datenVollstaendig": False}

    # 2. Unseren Service aufrufen (REST-API aus Sprint 2)
    #    Ist die API nicht erreichbar, wirft httpx eine Exception.
    #    Camunda zählt dann die Retries herunter und erzeugt am Ende einen Incident
    #    -> das ist der Testfall "Service nicht erreichbar".
    async with httpx.AsyncClient(timeout=5) as http:
        antwort = await http.get(f"{REST_API_URL}/api/v1/orders/{bestellnummer}")

    # 3. Ergebnis zurückgeben -> wird zu Prozessvariablen
    if antwort.status_code == 404:
        return {"datenVollstaendig": False}  # Bestellung unbekannt
    antwort.raise_for_status()  # andere Fehler (500 ...) = technischer Fehler
    return {"datenVollstaendig": True, "bestellung": antwort.json()}


# ---------------------------------------------------------------------------
# Mock-Worker: für Schritte ohne echten Service (Label, Mails, ...)
# Schreibt nur eine Logzeile und meldet "erledigt".
# ---------------------------------------------------------------------------
async def mock(job: ConnectedJobContext) -> dict[str, object]:
    print(f"[mock] {job.type_} für Retoure {job.variables.to_dict().get('retourenId')}")
    await asyncio.sleep(3)
    return {}


async def main() -> None:
    async with CamundaAsyncClient() as client:  # verbindet sich mit c8run (localhost:8080)
        client.create_job_worker(
            config=WorkerConfig(job_type="retourendaten-validieren", job_timeout_milliseconds=30_000),
            callback=retourendaten_validieren,
        )
        # Hier eure Job types eintragen, die (noch) keinen echten Service haben:
        for job_type in [
            "update-retur",
            "create-returlable",
            "retur-add-to-erp-with-id",
            "send-mail-wiht-returlable",
            "auto-send-result-mail",
            "send-new-retur-state",
            "confirm-produkt-is-returnd",
            "auto-add-answer-of-rule",
            "reinstate-payment-to-customer",
            "add-voutcher-to-customer",
            "fehlendetaten-anfordern",
        ]:            client.create_job_worker(
                config=WorkerConfig(job_type=job_type, job_timeout_milliseconds=30_000),
                callback=mock,
            )
        print("Worker laufen, warte auf Jobs (Strg+C beendet)")
        await client.run_workers()


if __name__ == "__main__":
    asyncio.run(main())
