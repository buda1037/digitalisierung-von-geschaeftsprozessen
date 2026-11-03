import sys
from concurrent import futures
from pathlib import Path

import grpc
import pytest

sys.path.insert(0, str(Path(__file__).parent.parent / "generated"))
sys.path.insert(0, str(Path(__file__).parent.parent))

import article_condition_service_pb2 as acs
import article_condition_service_pb2_grpc as acs_grpc

from article_condition_server import ArticleConditionServicer


@pytest.fixture
def stub():
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
    acs_grpc.add_ArticleConditionServiceServicer_to_server(ArticleConditionServicer(), server)
    port = server.add_insecure_port("localhost:0")
    server.start()

    channel = grpc.insecure_channel(f"localhost:{port}")
    yield acs_grpc.ArticleConditionServiceStub(channel)

    channel.close()
    server.stop(None)


def neuwertiger_zustand():
    return acs.ArtikelZustand(
        verpackung=acs.INTAKT,
        vollstaendigkeit=acs.VOLLSTAENDIG,
        nutzungsgrad=acs.KEINE_SPUREN,
        funktionsstatus=acs.FUNKTIONSFAEHIG,
    )


def stark_beschaedigter_zustand():
    return acs.ArtikelZustand(
        verpackung=acs.FEHLT,
        vollstaendigkeit=acs.UNVOLLSTAENDIG,
        nutzungsgrad=acs.STARKE_SPUREN,
        funktionsstatus=acs.DEFEKT,
        sichtbare_maengel=True,
    )


def grenzfall_zustand():
    return acs.ArtikelZustand(
        verpackung=acs.BESCHAEDIGT,
        vollstaendigkeit=acs.VOLLSTAENDIG,
        nutzungsgrad=acs.LEICHTE_SPUREN,
        funktionsstatus=acs.FUNKTIONSFAEHIG,
    )


def test_bewerte_zustand_neuwertig_wird_angenommen(stub):
    antwort = stub.BewerteZustand(
        acs.BewerteZustandRequest(
            retouren_id="RET-1", artikel_id="ART-1", zustand=neuwertiger_zustand()
        )
    )

    assert antwort.empfehlung == acs.ANNEHMEN
    assert antwort.score == 100
    assert antwort.bewertungs_id
    assert antwort.bewertet_am


def test_bewerte_zustand_stark_beschaedigt_wird_abgelehnt(stub):
    antwort = stub.BewerteZustand(
        acs.BewerteZustandRequest(
            retouren_id="RET-2", artikel_id="ART-2", zustand=stark_beschaedigter_zustand()
        )
    )

    assert antwort.empfehlung == acs.ABLEHNEN


def test_bewerte_zustand_grenzfall_wird_manuell_geprueft(stub):
    antwort = stub.BewerteZustand(
        acs.BewerteZustandRequest(
            retouren_id="RET-3", artikel_id="ART-3", zustand=grenzfall_zustand()
        )
    )

    assert antwort.empfehlung == acs.MANUELL_PRUEFEN


def test_bewerte_zustand_geoeffneter_hygieneartikel_wird_immer_abgelehnt(stub):
    zustand = neuwertiger_zustand()
    zustand.hygieneartikel_geoeffnet = True

    antwort = stub.BewerteZustand(
        acs.BewerteZustandRequest(retouren_id="RET-4", artikel_id="ART-4", zustand=zustand)
    )

    assert antwort.empfehlung == acs.ABLEHNEN
    assert antwort.score == 0


def test_bewerte_zustand_ohne_retouren_id_schlaegt_fehl(stub):
    with pytest.raises(grpc.RpcError) as exc_info:
        stub.BewerteZustand(
            acs.BewerteZustandRequest(artikel_id="ART-1", zustand=neuwertiger_zustand())
        )

    assert exc_info.value.code() == grpc.StatusCode.INVALID_ARGUMENT


def test_bewerte_zustand_doppelt_schlaegt_fehl(stub):
    stub.BewerteZustand(
        acs.BewerteZustandRequest(
            retouren_id="RET-5", artikel_id="ART-5", zustand=neuwertiger_zustand()
        )
    )

    with pytest.raises(grpc.RpcError) as exc_info:
        stub.BewerteZustand(
            acs.BewerteZustandRequest(
                retouren_id="RET-5", artikel_id="ART-5", zustand=neuwertiger_zustand()
            )
        )

    assert exc_info.value.code() == grpc.StatusCode.ALREADY_EXISTS


def test_get_bewertung_findet_vorhandene_bewertung(stub):
    stub.BewerteZustand(
        acs.BewerteZustandRequest(
            retouren_id="RET-6", artikel_id="ART-6", zustand=neuwertiger_zustand()
        )
    )

    antwort = stub.GetBewertung(acs.GetBewertungRequest(retouren_id="RET-6"))

    assert antwort.empfehlung == acs.ANNEHMEN


def test_get_bewertung_unbekannte_retoure_not_found(stub):
    with pytest.raises(grpc.RpcError) as exc_info:
        stub.GetBewertung(acs.GetBewertungRequest(retouren_id="unbekannt"))

    assert exc_info.value.code() == grpc.StatusCode.NOT_FOUND


def test_bewerte_zustand_stapel_bewertet_mehrere_retouren(stub):
    requests = [
        acs.BewerteZustandRequest(
            retouren_id="RET-7", artikel_id="ART-7", zustand=neuwertiger_zustand()
        ),
        acs.BewerteZustandRequest(
            retouren_id="RET-8", artikel_id="ART-8", zustand=stark_beschaedigter_zustand()
        ),
    ]

    antworten = list(stub.BewerteZustandStapel(iter(requests)))

    assert len(antworten) == 2
    assert antworten[0].retouren_id == "RET-7"
    assert antworten[0].empfehlung == acs.ANNEHMEN
    assert antworten[1].retouren_id == "RET-8"
    assert antworten[1].empfehlung == acs.ABLEHNEN
