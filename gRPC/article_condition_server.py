"""gRPC-Service, der den erfassten Zustand einer Retoure bewertet und automatisiert
ANNEHMEN / ABLEHNEN / MANUELL_PRUEFEN empfiehlt (Aufgabenstellung Artikel-Zustandsbewertung).

Entscheidungslogik: jedes Zustandskriterium zieht Punkte von einem Startscore (100) ab;
ein geoeffneter Hygieneartikel fuehrt unabhaengig vom Score sofort zu ABLEHNEN. Ergebnisse
im mittleren Score-Bereich gelten als Grenzfall und werden laut Soll-Prozess (siehe
docs/BPMN_Soll_Prozess.bpmn) spaeter manuell geprueft statt automatisch entschieden.
"""

import datetime
import sys
import threading
import uuid
from concurrent import futures
from pathlib import Path

import grpc

sys.path.insert(0, str(Path(__file__).parent / "generated"))

import article_condition_service_pb2 as acs
import article_condition_service_pb2_grpc as acs_grpc

# score >= ANNAHME_SCHWELLE -> ANNEHMEN; score <= ABLEHNUNGS_SCHWELLE -> ABLEHNEN;
# dazwischen -> MANUELL_PRUEFEN (Grenzfall)
ANNAHME_SCHWELLE = 80
ABLEHNUNGS_SCHWELLE = 35


def _bewerte(zustand: acs.ArtikelZustand) -> tuple[int, str]:
    if zustand.hygieneartikel_geoeffnet:
        return 0, "Hygieneartikel wurde geoeffnet - Annahme ausgeschlossen"

    score = 100
    gruende = []

    if zustand.verpackung == acs.FEHLT:
        score -= 30
        gruende.append("Verpackung fehlt")
    elif zustand.verpackung == acs.BESCHAEDIGT:
        score -= 15
        gruende.append("Verpackung beschaedigt")

    if zustand.vollstaendigkeit == acs.UNVOLLSTAENDIG:
        score -= 35
        gruende.append("Lieferung unvollstaendig")
    elif zustand.vollstaendigkeit == acs.TEILWEISE:
        score -= 15
        gruende.append("Lieferung teilweise unvollstaendig")

    if zustand.nutzungsgrad == acs.STARKE_SPUREN:
        score -= 25
        gruende.append("starke Nutzungsspuren")
    elif zustand.nutzungsgrad == acs.LEICHTE_SPUREN:
        score -= 10
        gruende.append("leichte Nutzungsspuren")

    if zustand.funktionsstatus == acs.DEFEKT:
        score -= 40
        gruende.append("Artikel ist defekt")
    elif zustand.funktionsstatus == acs.NICHT_GETESTET:
        score -= 10
        gruende.append("Funktionsfaehigkeit nicht getestet")

    if zustand.sichtbare_maengel:
        score -= 20
        gruende.append("sichtbare Maengel")

    score = max(0, min(100, score))
    begruendung = "; ".join(gruende) if gruende else "keine Auffaelligkeiten"
    return score, begruendung


def _empfehlung_fuer(score: int) -> acs.Empfehlung:
    if score >= ANNAHME_SCHWELLE:
        return acs.ANNEHMEN
    if score <= ABLEHNUNGS_SCHWELLE:
        return acs.ABLEHNEN
    return acs.MANUELL_PRUEFEN


class ArticleConditionServicer(acs_grpc.ArticleConditionServiceServicer):
    def __init__(self):
        self._lock = threading.Lock()
        self._by_retouren_id = {}

    def _validiere_und_bewerte(self, request, context):
        if not request.retouren_id:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "retouren_id darf nicht leer sein")
        if not request.artikel_id:
            context.abort(grpc.StatusCode.INVALID_ARGUMENT, "artikel_id darf nicht leer sein")

        with self._lock:
            if request.retouren_id in self._by_retouren_id:
                context.abort(
                    grpc.StatusCode.ALREADY_EXISTS,
                    f"Bewertung fuer retouren_id '{request.retouren_id}' liegt bereits vor",
                )

            score, begruendung = _bewerte(request.zustand)
            ergebnis = acs.BewertungsErgebnis(
                bewertungs_id=str(uuid.uuid4()),
                retouren_id=request.retouren_id,
                artikel_id=request.artikel_id,
                empfehlung=_empfehlung_fuer(score),
                score=score,
                begruendung=begruendung,
                bewertet_am=datetime.datetime.now(datetime.UTC).isoformat(),
            )
            self._by_retouren_id[request.retouren_id] = ergebnis

        return ergebnis

    def BewerteZustand(self, request, context):
        return self._validiere_und_bewerte(request, context)

    def GetBewertung(self, request, context):
        with self._lock:
            ergebnis = self._by_retouren_id.get(request.retouren_id)

        if ergebnis is None:
            context.abort(
                grpc.StatusCode.NOT_FOUND,
                f"Keine Bewertung fuer retouren_id '{request.retouren_id}' gefunden",
            )

        return ergebnis

    def BewerteZustandStapel(self, request_iterator, context):
        for request in request_iterator:
            yield self._validiere_und_bewerte(request, context)


def serve(port: int = 50052):
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    acs_grpc.add_ArticleConditionServiceServicer_to_server(ArticleConditionServicer(), server)
    server.add_insecure_port(f"[::]:{port}")
    server.start()
    print(f"ArticleConditionService laeuft auf Port {port}")
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
