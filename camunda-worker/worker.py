"""Camunda-Worker für REST-Status, Wareneingang und Kundenbenachrichtigungen."""

import asyncio
import os
import sys
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

import grpc
import httpx
from camunda_orchestration_sdk import CamundaAsyncClient, ConnectedJobContext, WorkerConfig

REPO = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(REPO / "gRPC" / "generated"), str(REPO / "messaging")]

import wareneingang_pb2 as wareneingang
from broker import Broker
from events import ReturnStatus, ReturnStatusChanged
from wareneingang_pb2_grpc import WareneingangsServiceStub

REST_API_URL = os.getenv("REST_API_URL", "http://127.0.0.1:8000")
WARENEINGANG_GRPC_TARGET = os.getenv("WARENEINGANG_GRPC_TARGET", "127.0.0.1:50051")
WARENZUSTAENDE = {
    "neuwertig": wareneingang.NEUWERTIG,
    "beschaedigt": wareneingang.BESCHAEDIGT,
    "leicht gebraucht": wareneingang.LEICHT_GEBRAUCHT,
    "stark gebraucht": wareneingang.STARK_GEBRAUCHT,
}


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


async def update_retourenstatus(job: ConnectedJobContext) -> dict[str, object]:
    variables = job.variables.to_dict()
    return_id = UUID(variables["retourenUuid"])
    status = ReturnStatus(variables["statusZiel"])
    async with httpx.AsyncClient(timeout=5) as http:
        antwort = await http.patch(
            f"{REST_API_URL}/api/v1/returns/{return_id}/status",
            json={"status": status.value},
        )
        antwort.raise_for_status()
        retoure = antwort.json()
    return {"retourenStatus": retoure["status"], "statusGeaendertAm": retoure["updated_at"]}


def publish_status(event: ReturnStatusChanged) -> None:
    broker = Broker()
    try:
        broker.publish(event)
    finally:
        broker.close()


async def send_retourenstatus(job: ConnectedJobContext) -> dict[str, object]:
    variables = job.variables.to_dict()
    return_id = str(UUID(variables["retourenUuid"]))
    status = ReturnStatus(variables["retourenStatus"])
    # Das REST-Statusmodell sieht jeden Status pro Retoure höchstens einmal vor.
    # Bei erneutem Publizieren kann das Prozesslog anhand der ID deduplizieren.
    event = ReturnStatusChanged(
        return_id=return_id,
        status=status,
        source="camunda",
        event_id=str(uuid5(NAMESPACE_URL, f"shopeasy/retouren/{return_id}/{status.value}")),
        occurred_at=variables["statusGeaendertAm"],
    )
    await asyncio.to_thread(publish_status, event)
    return {}


async def erfasse_wareneingang(job: ConnectedJobContext) -> dict[str, object]:
    variables = job.variables.to_dict()
    request = wareneingang.ErfasseWareneingangRequest(
        retouren_id=str(UUID(variables["retourenUuid"])),
        zustand=WARENZUSTAENDE[variables["warenzustand"]],
        notiz=variables.get("wareneingangNotiz") or "",
    )
    async with grpc.aio.insecure_channel(WARENEINGANG_GRPC_TARGET) as channel:
        stub = WareneingangsServiceStub(channel)
        try:
            eintrag = await stub.ErfasseWareneingang(request, timeout=5)
        except grpc.aio.AioRpcError as error:
            if error.code() != grpc.StatusCode.ALREADY_EXISTS:
                raise
            # Camunda kann denselben Job nach einem bereits gespeicherten Aufruf erneut ausführen.
            eintrag = await stub.GetWareneingang(
                wareneingang.GetWareneingangRequest(retouren_id=request.retouren_id), timeout=5
            )
            if (eintrag.zustand, eintrag.notiz) != (request.zustand, request.notiz):
                raise ValueError(
                    f"Abweichende Wareneingangsdaten für {request.retouren_id}"
                ) from error
    return {"wareneingangId": eintrag.wareneingang_id}


def demo_mail(betreff: str, text: str) -> dict[str, str]:
    print(f"[Mail-Demo] {betreff}\n{text}")
    return {"betreff": betreff, "text": text}


async def fehlende_daten_anfordern(job: ConnectedJobContext) -> dict[str, object]:
    variables = job.variables.to_dict()
    retouren_id = variables["retourenId"]
    bestellnummer = variables.get("bestellnummer")
    if bestellnummer:
        hinweis = f"Wir konnten die Bestellnummer {bestellnummer} nicht zuordnen."
    else:
        hinweis = "Uns fehlt die Bestellnummer zu Ihrer Retoure."
    return {
        "kundenRueckfrage": demo_mail(
            f"Rückfrage zu Ihrer Retoure {retouren_id}",
            f"{hinweis} Bitte reichen Sie die korrekte Bestellnummer nach.",
        )
    }


async def ergebnis_mail_erstellen(job: ConnectedJobContext) -> dict[str, object]:
    variables = job.variables.to_dict()
    retouren_id = variables["retourenId"]
    ergebnis = {"annehmen": "angenommen", "ablehnen": "abgelehnt"}[variables["entscheidung"]]
    text = f"Ihre Retoure wurde {ergebnis}."
    begruendung = (variables.get("entscheidungsbegruendung") or "").strip()
    if not begruendung and ergebnis == "abgelehnt":
        begruendung = {
            "leicht gebraucht": "Der Artikel ist leicht gebraucht.",
            "stark gebraucht": "Der Artikel ist stark gebraucht.",
            "beschaedigt": "Der Artikel ist beschädigt.",
        }.get(variables.get("warenzustand"), "")
    if begruendung:
        text += f"\nBegründung: {begruendung}"
    return {"ergebnisMail": demo_mail(f"Ergebnis zu Ihrer Retoure {retouren_id}", text)}


async def regelergebnis_uebernehmen(_job: ConnectedJobContext) -> dict[str, object]:
    # Ältere Prozessversionen haben noch diesen Job nach der DMN-Entscheidung.
    return {}


# ---------------------------------------------------------------------------
# Mock-Worker: für Schritte ohne echten Service (Label, Mails, ...)
# Schreibt nur eine Logzeile und meldet "erledigt".
# ---------------------------------------------------------------------------
async def mock(job: ConnectedJobContext) -> dict[str, object]:
    print(f"[mock] {job.type_} für Retoure {job.variables.to_dict().get('retourenId')}")
    await asyncio.sleep(3)
    return {}


async def main() -> None:
    callbacks = {
        "retourendaten-validieren": retourendaten_validieren,
        "update-retur": update_retourenstatus,
        "send-new-retur-state": send_retourenstatus,
        "confirm-produkt-is-returnd": send_retourenstatus,
        "erfasse-wareneingang": erfasse_wareneingang,
        "fehlendetaten-anfordern": fehlende_daten_anfordern,
        "auto-send-result-mail": ergebnis_mail_erstellen,
        "auto-add-answer-of-rule": regelergebnis_uebernehmen,
    }
    mock_job_types = [
        "create-returlable",
        "retur-add-to-erp-with-id",
        "send-mail-wiht-returlable",
        "reinstate-payment-to-customer",
        "add-voutcher-to-customer",
    ]
    callbacks.update(dict.fromkeys(mock_job_types, mock))

    async with CamundaAsyncClient() as client:  # verbindet sich mit c8run (localhost:8080)
        for job_type, callback in callbacks.items():
            client.create_job_worker(
                config=WorkerConfig(job_type=job_type, job_timeout_milliseconds=30_000),
                callback=callback,
            )
        print("Worker laufen, warte auf Jobs (Strg+C beendet)")
        await client.run_workers()


if __name__ == "__main__":
    asyncio.run(main())
