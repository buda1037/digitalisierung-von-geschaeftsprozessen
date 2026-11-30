"""End-to-End-Prüfung der Retourenpfade ohne Bruno und Tasklist-UI."""

import pytest
from wareneingang_pb2 import Zustand

VALID_ORDER = "AMZ-2026-10001"
UNKNOWN_ORDER = "GIBTS-NICHT"


def check_erp_and_label(workflow, key):
    return_id = workflow.variable(key, "retourenId")
    erp = workflow.variable(key, "erpRetourenanlage")
    assert erp == {"retourenId": return_id, "bestellnummer": VALID_ORDER, "status": "simuliert"}

    label = workflow.variable(key, "retourenLabel")
    assert label["dateiname"] == f"Retourenlabel-{return_id}.txt"
    assert return_id in label["text"]
    assert VALID_ORDER in label["text"]

    mail = workflow.variable(key, "labelMail")
    assert return_id in mail["betreff"]
    assert label["dateiname"] in mail["text"]
    assert mail["anhang"] == label


def check_warehouse(workflow, key, return_uuid, condition, *, manual=False):
    check_erp_and_label(workflow, key)
    workflow.publish("Wareneingang", return_uuid)
    workflow.complete_task(key, "Activity_0lf8il6")
    workflow.wait_for_status(return_uuid, "RECEIVED")
    workflow.complete_task(
        key, "Activity_14ensk2", warenzustand=condition, manuellePruefungNoetig=manual,
        wareneingangNotiz="Automatisierter Test",
    )
    receipt_id = workflow.variable(key, "wareneingangId")
    receipt = workflow.warehouse_receipt(return_uuid)
    assert receipt.wareneingang_id == receipt_id
    assert receipt.retouren_id == return_uuid
    assert Zustand.Name(receipt.zustand) == condition.upper().replace(" ", "_")
    assert receipt.notiz == "Automatisierter Test"


def check_finished(workflow, key, return_uuid, expected_status):
    workflow.wait_for_finish(key)
    assert workflow.return_status(return_uuid) == expected_status
    events = workflow.status_events(return_uuid)
    assert [(event.status.value, event.source) for event in events] == [
        ("RECEIVED", "camunda"), (expected_status, "camunda")
    ]
    assert len({event.event_id for event in events}) == 2
    mail = workflow.variable(key, "ergebnisMail")
    assert workflow.variable(key, "retourenId") in mail["betreff"]
    return mail["text"]


def check_accepted(workflow, key, return_uuid, refund):
    workflow.complete_task(key, "Activity_1vk4lje")
    mail_text = check_finished(workflow, key, return_uuid, "APPROVED")
    prefix, label = {
        "geld": ("DEMO-ZAHLUNG", "Geldrückerstattung"),
        "gutschein": ("DEMO-GUTSCHEIN", "Gutschein"),
    }[refund]
    assert workflow.variable(key, "erstattung") == {
        "art": refund,
        "referenz": f"{prefix}-{return_uuid}",
        "retourenId": workflow.variable(key, "retourenId"),
        "status": "simuliert",
    }
    assert "angenommen" in mail_text
    assert label in mail_text and "simuliert" in mail_text


def check_rejected(workflow, key, return_uuid, disposal_task, reason):
    mail_text = check_finished(workflow, key, return_uuid, "REJECTED")
    workflow.element_completed(key, disposal_task)
    assert "abgelehnt" in mail_text
    assert f"Begründung: {reason}" in mail_text
    assert workflow.search("variables", processInstanceKey=key, name="erstattung") == []


def test_marktplatz_nachreichung_mit_geldrueckerstattung(workflow):
    retoure = workflow.create_return(UNKNOWN_ORDER)
    key = workflow.start(retoure)
    workflow.element_completed(key, "Event_1u3hucz")
    rueckfrage = workflow.variable(key, "kundenRueckfrage")
    assert workflow.variable(key, "retourenId") in rueckfrage["betreff"]
    assert UNKNOWN_ORDER in rueckfrage["text"]
    workflow.publish("DatenNachgereicht", retoure["id"], {"bestellnummer": VALID_ORDER})

    check_warehouse(workflow, key, retoure["id"], "neuwertig")
    check_accepted(workflow, key, retoure["id"], "geld")


def test_webshop_mit_gutschein(workflow):
    retoure = workflow.create_return()
    key = workflow.start(retoure, refund="gutschein", channel="RetoureWebshop")
    workflow.element_completed(key, "Event_1ls8n6q")

    check_warehouse(workflow, key, retoure["id"], "neuwertig")
    check_accepted(workflow, key, retoure["id"], "gutschein")


@pytest.mark.parametrize(
    ("condition", "disposal_task", "reason"),
    [
        pytest.param("beschaedigt", "Activity_06vw9ws", "Der Artikel ist beschädigt.", id="entsorgung"),
        pytest.param("stark gebraucht", "Activity_10x1dkt", "Der Artikel ist stark gebraucht.", id="spende"),
        pytest.param("leicht gebraucht", "Activity_0ytvnbj", "Der Artikel ist leicht gebraucht.", id="rueckversand"),
    ],
)
def test_automatische_ablehnung(workflow, condition, disposal_task, reason):
    retoure = workflow.create_return()
    key = workflow.start(retoure)

    check_warehouse(workflow, key, retoure["id"], condition)
    check_rejected(workflow, key, retoure["id"], disposal_task, reason)


def test_manuelle_ablehnung_mit_begruendung(workflow):
    retoure = workflow.create_return()
    key = workflow.start(retoure)
    check_warehouse(workflow, key, retoure["id"], "neuwertig", manual=True)

    reason = "Ablehnung nach Prüfung durch die Sachbearbeitung."
    workflow.complete_task(
        key, "Activity_1hwdhah", entscheidung="ablehnen", entscheidungsbegruendung=reason
    )
    workflow.complete_task(key, "Activity_0q1suhs")
    check_rejected(workflow, key, retoure["id"], "Activity_0ytvnbj", reason)


def test_rest_ausfall_und_retry(workflow):
    retoure = workflow.create_return()
    workflow.rest.stop()
    try:
        key = workflow.start(retoure)
        incident = workflow.wait_for_incident(key)
        assert incident["errorType"] == "JOB_NO_RETRIES"
        assert incident["elementId"] == "Activity_1x742wl"
    finally:
        workflow.rest.start()

    workflow.api("PATCH", f"/jobs/{incident['jobKey']}", json={"changeset": {"retries": 3}})
    workflow.api("POST", f"/incidents/{incident['incidentKey']}/resolution")
    check_warehouse(workflow, key, retoure["id"], "neuwertig")
    check_accepted(workflow, key, retoure["id"], "geld")
