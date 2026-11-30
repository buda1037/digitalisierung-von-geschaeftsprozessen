"""Isolierte Testdienste und Zugriff auf den lokalen Camunda-Cluster."""

import json
import os
import socket
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, closing
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4
from xml.etree import ElementTree

import grpc
import httpx
import pytest

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT / name) for name in ("gRPC", "gRPC/generated", "messaging")]

from broker import Broker
from events import ANY_STATUS, ReturnStatusChanged
from server import WareneingangsServicer
from wareneingang_pb2 import GetWareneingangRequest
from wareneingang_pb2_grpc import (
    WareneingangsServiceStub,
    add_WareneingangsServiceServicer_to_server,
)

BPMN = "{http://www.omg.org/spec/BPMN/20100524/MODEL}"
ZEEBE = "{http://camunda.org/schema/zeebe/1.0}"


def request(client, method, path, **kwargs):
    response = client.request(method, path, **kwargs)
    assert response.is_success, f"{method} {path}: {response.status_code} {response.text}"
    return response.json() if response.content else None


def wait_for(description, check, *, timeout=30):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        result = check()
        if result:
            return result
        time.sleep(0.2)
    pytest.fail(f"Zeitlimit erreicht: {description}")


def stop_process(process):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)


class RestApi:
    def __init__(self, database):
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            self.port = listener.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"
        self.client = httpx.Client(base_url=self.url, timeout=5)
        self.database = database
        self.process = None

    def start(self):
        self.process = subprocess.Popen(
            [
                sys.executable, "-m", "uvicorn", "app.main:app",
                "--app-dir", str(ROOT / "rest-api"),
                "--port", str(self.port), "--log-level", "warning",
            ],
            cwd=ROOT,
            env={**os.environ, "REST_API_DB_PATH": str(self.database)},
        )

        def ready():
            assert self.process.poll() is None, "Die REST-Test-API wurde vorzeitig beendet."
            try:
                return request(self.client, "GET", "/health")["status"] == "ok"
            except httpx.ConnectError:
                return False

        wait_for("Start der REST-Test-API", ready, timeout=10)

    def stop(self):
        if self.process is not None:
            stop_process(self.process)
            self.process = None


def xml_document(path):
    # Attribute wie xsi:type="bpmn:tFormalExpression" behalten ihre Original-Präfixe.
    for _, namespace in ElementTree.iterparse(path, events=("start-ns",)):
        ElementTree.register_namespace(*namespace)
    return ElementTree.parse(path)


def deployment_files(prefix):
    bpmn = xml_document(ROOT / "docs" / "BPMN_Soll_Prozess.bpmn")
    executable = bpmn.find(f"{BPMN}process[@isExecutable='true']")
    process_id = executable.attrib["id"]
    executable.set("id", prefix + process_id)
    executable.set("name", f"ShopEasy Integrationstest {prefix.removesuffix('-')}")
    for participant in bpmn.iter(f"{BPMN}participant"):
        if participant.get("processRef") == process_id:
            participant.set("processRef", prefix + process_id)
    for message in bpmn.iter(f"{BPMN}message"):
        message.set("name", prefix + message.attrib["name"])
    for definition in bpmn.iter(f"{ZEEBE}taskDefinition"):
        definition.set("type", prefix + definition.attrib["type"])
    for definition in bpmn.iter(f"{ZEEBE}formDefinition"):
        definition.set("formId", prefix + definition.attrib["formId"])
    for decision in bpmn.iter(f"{ZEEBE}calledDecision"):
        decision.set("decisionId", prefix + decision.attrib["decisionId"])

    files = [("resources", ("retouren-test.bpmn", ElementTree.tostring(bpmn.getroot())))]

    dmn = xml_document(ROOT / "docs" / "DMN_returnetscheidung.dmn")
    definitions = dmn.getroot()
    definitions.set("id", prefix + definitions.attrib["id"])
    dmn_namespace = definitions.tag.removesuffix("definitions")
    decision_tag = f"{dmn_namespace}decision"
    for decision in definitions.iter(decision_tag):
        original_id = decision.attrib["id"]
        decision.set("id", prefix + original_id)
        for element in definitions.iter():
            if element.get("dmnElementRef") == original_id:
                element.set("dmnElementRef", prefix + original_id)
    files.append(("resources", ("retourenentscheidung-test.dmn", ElementTree.tostring(definitions))))

    for form_id in ("retouren-warenzustand", "retouren-manuelle-entscheidung"):
        form = json.loads((ROOT / "docs" / "forms" / f"{form_id}.form").read_text(encoding="utf-8"))
        form["id"] = prefix + form["id"]
        files.append(("resources", (f"{form_id}.form", json.dumps(form).encode("utf-8"))))
    return files


class Workflow:
    def __init__(self, camunda, rest, grpc_stub, broker, queue, prefix, worker):
        self.camunda = camunda
        self.rest = rest
        self.grpc_stub = grpc_stub
        self.broker = broker
        self.queue = queue
        self.prefix = prefix
        self.worker = worker
        self.instance_keys = set()

    def api(self, method, path, **kwargs):
        return request(self.camunda, method, path, **kwargs)

    def search(self, resource, **filters):
        assert self.worker.poll() is None, "Der Camunda-Testworker wurde vorzeitig beendet."
        return self.api("POST", f"/{resource}/search", json={"filter": filters})["items"]

    def create_return(self, order_id="AMZ-2026-10001"):
        payload = json.loads((ROOT / "rest-api" / "mock-data" / "amazon-return.json").read_text(encoding="utf-8"))
        payload.update(order_id=order_id, registered_at=datetime.now(UTC).isoformat())
        return request(self.rest.client, "POST", "/api/v1/returns", json=payload)

    def publish(self, name, return_id, variables=None):
        self.api("POST", "/messages/publication", json={
            "name": self.prefix + name,
            "correlationKey": return_id,
            "timeToLive": 30000,
            "variables": variables or {},
        })

    def start(self, retoure, refund="geld", channel="RetoureMarktplatz"):
        return_id = retoure["id"]
        retouren_id = f"RET-{datetime.now(UTC).year}-{UUID(return_id).int % 100000:05d}"
        self.publish(channel, return_id, {
            "retourenId": retouren_id,
            "retourenUuid": return_id,
            "bestellnummer": retoure["order_id"],
            "erstattungsart": refund,
        })
        rows = wait_for(f"Prozessinstanz für {return_id}", lambda: self.search(
            "variables", name="retourenUuid", value=json.dumps(return_id)
        ))
        keys = {row["processInstanceKey"] for row in rows}
        self.instance_keys.update(keys)
        assert len(keys) == 1
        key = keys.pop()
        print(f"Prozessinstanz in Operate: {key}")
        return key

    def complete_task(self, key, element, **variables):
        rows = wait_for(f"User Task {element} in Instanz {key}", lambda: self.search(
            "user-tasks", processInstanceKey=key, elementId=element, state="CREATED"
        ))
        self.api("POST", f"/user-tasks/{rows[0]['userTaskKey']}/completion", json={"variables": variables})

    def element_completed(self, key, element):
        wait_for(f"Abschluss von {element} in Instanz {key}", lambda: self.search(
            "element-instances", processInstanceKey=key, elementId=element, state="COMPLETED"
        ))

    def variable(self, key, name):
        rows = wait_for(f"Variable {name} in Instanz {key}", lambda: self.search(
            "variables", processInstanceKey=key, name=name
        ))
        return json.loads(rows[0]["value"])

    def return_status(self, return_id):
        return request(self.rest.client, "GET", f"/api/v1/returns/{return_id}")["status"]

    def warehouse_receipt(self, return_id):
        return self.grpc_stub.GetWareneingang(GetWareneingangRequest(retouren_id=return_id), timeout=5)

    def status_events(self, return_id):
        events = []

        def receive():
            while True:
                delivery, _, body = self.broker.channel.basic_get(self.queue, auto_ack=True)
                if not delivery:
                    return len(events) >= 2
                event = ReturnStatusChanged.from_json(body)
                if event.return_id == return_id:
                    events.append(event)

        wait_for(f"RabbitMQ-Ereignisse für {return_id}", receive)
        return events

    def wait_for_status(self, return_id, status):
        wait_for(f"REST-Status {status} für {return_id}", lambda: self.return_status(return_id) == status)

    def wait_for_finish(self, key):
        wait_for(f"Prozessende für Instanz {key}", lambda: (
            self.api("GET", f"/process-instances/{key}")["state"] == "COMPLETED"
        ))

    def wait_for_incident(self, key):
        incidents = wait_for(f"Incident in Instanz {key}", lambda: self.search(
            "incidents", processInstanceKey=key, state="ACTIVE"
        ))
        return incidents[0]

    def cancel_unfinished_instances(self):
        for key in self.instance_keys:
            instance = self.api("GET", f"/process-instances/{key}")
            if instance["state"] == "ACTIVE":
                self.api("POST", f"/process-instances/{key}/cancellation", json={})


@pytest.fixture(scope="session")
def workflow(tmp_path_factory):
    namespace = f"sprint4-e2e-{uuid4().hex[:12]}"
    prefix = f"{namespace}-"
    camunda_url = os.getenv("CAMUNDA_REST_ADDRESS", "http://127.0.0.1:8080/v2").rstrip("/")
    if not camunda_url.endswith("/v2"):
        camunda_url += "/v2"
    broker_url = os.getenv("RABBITMQ_URL", "amqp://guest:guest@127.0.0.1:5672/%2F")

    with ExitStack() as stack:
        camunda = stack.enter_context(httpx.Client(base_url=camunda_url, timeout=10))
        request(camunda, "GET", "/topology")

        rest = RestApi(tmp_path_factory.mktemp("workflow") / "returns.sqlite3")
        stack.callback(rest.client.close)
        stack.callback(rest.stop)
        rest.start()

        grpc_server = grpc.server(stack.enter_context(ThreadPoolExecutor(max_workers=4)))
        add_WareneingangsServiceServicer_to_server(WareneingangsServicer(), grpc_server)
        grpc_target = f"127.0.0.1:{grpc_server.add_insecure_port('127.0.0.1:0')}"
        grpc_server.start()
        stack.callback(lambda: grpc_server.stop(0).wait(timeout=5))
        channel = stack.enter_context(grpc.insecure_channel(grpc_target))

        broker = stack.enter_context(closing(Broker(url=broker_url, namespace=namespace)))
        stack.callback(broker.channel.exchange_delete, exchange=broker.exchange)
        stack.callback(broker.channel.exchange_delete, exchange=broker.dead_letter)
        stack.callback(broker.channel.queue_delete, queue=broker.dead_letter)
        queue = broker.channel.queue_declare("", exclusive=True).method.queue
        stack.callback(broker.channel.queue_delete, queue=queue)
        broker.channel.queue_bind(queue, broker.exchange, ANY_STATUS)

        deployment = request(camunda, "POST", "/deployments", files=deployment_files(prefix))
        for resource_type, key_field in (
            ("form", "formKey"),
            ("decisionRequirements", "decisionRequirementsKey"),
            ("processDefinition", "processDefinitionKey"),
        ):
            for entry in deployment["deployments"]:
                resource = entry.get(resource_type)
                if resource:
                    stack.callback(
                        request, camunda, "POST", f"/resources/{resource[key_field]}/deletion",
                        json={"deleteHistory": False},
                    )
        worker = subprocess.Popen(
            [sys.executable, "-u", str(ROOT / "camunda-worker" / "worker.py")],
            cwd=ROOT,
            env={
                **os.environ, "CAMUNDA_REST_ADDRESS": camunda_url,
                "CAMUNDA_SDK_LOG_LEVEL": "warn", "CAMUNDA_JOB_TYPE_PREFIX": prefix,
                "REST_API_URL": rest.url, "WARENEINGANG_GRPC_TARGET": grpc_target,
                "RABBITMQ_URL": broker_url, "RABBITMQ_NAMESPACE": namespace,
            },
        )
        stack.callback(stop_process, worker)
        env = Workflow(camunda, rest, WareneingangsServiceStub(channel), broker, queue, prefix, worker)
        stack.callback(env.cancel_unfinished_instances)
        yield env
