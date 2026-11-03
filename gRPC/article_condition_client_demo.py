import sys
from pathlib import Path

import grpc

sys.path.insert(0, str(Path(__file__).parent / "generated"))

import article_condition_service_pb2 as acs
import article_condition_service_pb2_grpc as acs_grpc


def main():
    with grpc.insecure_channel("localhost:50052") as channel:
        stub = acs_grpc.ArticleConditionServiceStub(channel)

        print("-- Szenario 1: neuwertiger Artikel -> ANNEHMEN --")
        print(
            stub.BewerteZustand(
                acs.BewerteZustandRequest(
                    retouren_id="RET-1001",
                    artikel_id="ART-1",
                    zustand=acs.ArtikelZustand(
                        verpackung=acs.INTAKT,
                        vollstaendigkeit=acs.VOLLSTAENDIG,
                        nutzungsgrad=acs.KEINE_SPUREN,
                        funktionsstatus=acs.FUNKTIONSFAEHIG,
                    ),
                )
            )
        )

        print("-- Szenario 2: stark beschaedigt, unvollstaendig -> ABLEHNEN --")
        print(
            stub.BewerteZustand(
                acs.BewerteZustandRequest(
                    retouren_id="RET-1002",
                    artikel_id="ART-2",
                    zustand=acs.ArtikelZustand(
                        verpackung=acs.FEHLT,
                        vollstaendigkeit=acs.UNVOLLSTAENDIG,
                        nutzungsgrad=acs.STARKE_SPUREN,
                        funktionsstatus=acs.DEFEKT,
                        sichtbare_maengel=True,
                    ),
                )
            )
        )

        print("-- Szenario 3: Grenzfall (leichte Spuren, Verpackung beschaedigt) --")
        print(
            stub.BewerteZustand(
                acs.BewerteZustandRequest(
                    retouren_id="RET-1003",
                    artikel_id="ART-3",
                    zustand=acs.ArtikelZustand(
                        verpackung=acs.BESCHAEDIGT,
                        vollstaendigkeit=acs.VOLLSTAENDIG,
                        nutzungsgrad=acs.LEICHTE_SPUREN,
                        funktionsstatus=acs.FUNKTIONSFAEHIG,
                    ),
                )
            )
        )

        print("-- Szenario 4: geoeffneter Hygieneartikel -> immer ABLEHNEN --")
        print(
            stub.BewerteZustand(
                acs.BewerteZustandRequest(
                    retouren_id="RET-1004",
                    artikel_id="ART-4",
                    zustand=acs.ArtikelZustand(
                        verpackung=acs.INTAKT,
                        vollstaendigkeit=acs.VOLLSTAENDIG,
                        nutzungsgrad=acs.KEINE_SPUREN,
                        funktionsstatus=acs.FUNKTIONSFAEHIG,
                        hygieneartikel_geoeffnet=True,
                    ),
                )
            )
        )

        print("-- GetBewertung fuer RET-1001 --")
        print(stub.GetBewertung(acs.GetBewertungRequest(retouren_id="RET-1001")))

        print("-- Fehlerfall: leere retouren_id -> INVALID_ARGUMENT --")
        try:
            stub.BewerteZustand(
                acs.BewerteZustandRequest(artikel_id="ART-5", zustand=acs.ArtikelZustand())
            )
        except grpc.RpcError as exc:
            print(f"Erwarteter Fehler: {exc.code()} - {exc.details()}")

        print("-- Fehlerfall: unbekannte Retoure bei GetBewertung -> NOT_FOUND --")
        try:
            stub.GetBewertung(acs.GetBewertungRequest(retouren_id="unbekannt"))
        except grpc.RpcError as exc:
            print(f"Erwarteter Fehler: {exc.code()} - {exc.details()}")

        print("-- Szenario 5: Batch-Bewertung mehrerer Retouren im Stream --")
        batch_requests = [
            acs.BewerteZustandRequest(
                retouren_id="RET-2001",
                artikel_id="ART-6",
                zustand=acs.ArtikelZustand(
                    verpackung=acs.INTAKT,
                    vollstaendigkeit=acs.VOLLSTAENDIG,
                    nutzungsgrad=acs.KEINE_SPUREN,
                    funktionsstatus=acs.FUNKTIONSFAEHIG,
                ),
            ),
            acs.BewerteZustandRequest(
                retouren_id="RET-2002",
                artikel_id="ART-7",
                zustand=acs.ArtikelZustand(
                    verpackung=acs.FEHLT,
                    vollstaendigkeit=acs.UNVOLLSTAENDIG,
                    nutzungsgrad=acs.STARKE_SPUREN,
                    funktionsstatus=acs.DEFEKT,
                ),
            ),
        ]
        for ergebnis in stub.BewerteZustandStapel(iter(batch_requests)):
            print(ergebnis)


if __name__ == "__main__":
    main()
