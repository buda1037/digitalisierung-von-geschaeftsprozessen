from google.protobuf.internal import enum_type_wrapper as _enum_type_wrapper
from google.protobuf import descriptor as _descriptor
from google.protobuf import message as _message
from collections.abc import Mapping as _Mapping
from typing import ClassVar as _ClassVar, Optional as _Optional, Union as _Union

DESCRIPTOR: _descriptor.FileDescriptor

class Empfehlung(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    EMPFEHLUNG_UNBEKANNT: _ClassVar[Empfehlung]
    ANNEHMEN: _ClassVar[Empfehlung]
    ABLEHNEN: _ClassVar[Empfehlung]
    MANUELL_PRUEFEN: _ClassVar[Empfehlung]

class VerpackungsZustand(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    VERPACKUNG_UNBEKANNT: _ClassVar[VerpackungsZustand]
    INTAKT: _ClassVar[VerpackungsZustand]
    BESCHAEDIGT: _ClassVar[VerpackungsZustand]
    FEHLT: _ClassVar[VerpackungsZustand]

class Vollstaendigkeit(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    VOLLSTAENDIGKEIT_UNBEKANNT: _ClassVar[Vollstaendigkeit]
    VOLLSTAENDIG: _ClassVar[Vollstaendigkeit]
    TEILWEISE: _ClassVar[Vollstaendigkeit]
    UNVOLLSTAENDIG: _ClassVar[Vollstaendigkeit]

class Nutzungsgrad(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    NUTZUNGSGRAD_UNBEKANNT: _ClassVar[Nutzungsgrad]
    KEINE_SPUREN: _ClassVar[Nutzungsgrad]
    LEICHTE_SPUREN: _ClassVar[Nutzungsgrad]
    STARKE_SPUREN: _ClassVar[Nutzungsgrad]

class Funktionsstatus(int, metaclass=_enum_type_wrapper.EnumTypeWrapper):
    __slots__ = ()
    FUNKTIONSSTATUS_UNBEKANNT: _ClassVar[Funktionsstatus]
    FUNKTIONSFAEHIG: _ClassVar[Funktionsstatus]
    DEFEKT: _ClassVar[Funktionsstatus]
    NICHT_GETESTET: _ClassVar[Funktionsstatus]
EMPFEHLUNG_UNBEKANNT: Empfehlung
ANNEHMEN: Empfehlung
ABLEHNEN: Empfehlung
MANUELL_PRUEFEN: Empfehlung
VERPACKUNG_UNBEKANNT: VerpackungsZustand
INTAKT: VerpackungsZustand
BESCHAEDIGT: VerpackungsZustand
FEHLT: VerpackungsZustand
VOLLSTAENDIGKEIT_UNBEKANNT: Vollstaendigkeit
VOLLSTAENDIG: Vollstaendigkeit
TEILWEISE: Vollstaendigkeit
UNVOLLSTAENDIG: Vollstaendigkeit
NUTZUNGSGRAD_UNBEKANNT: Nutzungsgrad
KEINE_SPUREN: Nutzungsgrad
LEICHTE_SPUREN: Nutzungsgrad
STARKE_SPUREN: Nutzungsgrad
FUNKTIONSSTATUS_UNBEKANNT: Funktionsstatus
FUNKTIONSFAEHIG: Funktionsstatus
DEFEKT: Funktionsstatus
NICHT_GETESTET: Funktionsstatus

class ArtikelZustand(_message.Message):
    __slots__ = ("verpackung", "vollstaendigkeit", "nutzungsgrad", "funktionsstatus", "sichtbare_maengel", "hygieneartikel_geoeffnet")
    VERPACKUNG_FIELD_NUMBER: _ClassVar[int]
    VOLLSTAENDIGKEIT_FIELD_NUMBER: _ClassVar[int]
    NUTZUNGSGRAD_FIELD_NUMBER: _ClassVar[int]
    FUNKTIONSSTATUS_FIELD_NUMBER: _ClassVar[int]
    SICHTBARE_MAENGEL_FIELD_NUMBER: _ClassVar[int]
    HYGIENEARTIKEL_GEOEFFNET_FIELD_NUMBER: _ClassVar[int]
    verpackung: VerpackungsZustand
    vollstaendigkeit: Vollstaendigkeit
    nutzungsgrad: Nutzungsgrad
    funktionsstatus: Funktionsstatus
    sichtbare_maengel: bool
    hygieneartikel_geoeffnet: bool
    def __init__(self, verpackung: _Optional[_Union[VerpackungsZustand, str]] = ..., vollstaendigkeit: _Optional[_Union[Vollstaendigkeit, str]] = ..., nutzungsgrad: _Optional[_Union[Nutzungsgrad, str]] = ..., funktionsstatus: _Optional[_Union[Funktionsstatus, str]] = ..., sichtbare_maengel: _Optional[bool] = ..., hygieneartikel_geoeffnet: _Optional[bool] = ...) -> None: ...

class BewerteZustandRequest(_message.Message):
    __slots__ = ("retouren_id", "artikel_id", "zustand")
    RETOUREN_ID_FIELD_NUMBER: _ClassVar[int]
    ARTIKEL_ID_FIELD_NUMBER: _ClassVar[int]
    ZUSTAND_FIELD_NUMBER: _ClassVar[int]
    retouren_id: str
    artikel_id: str
    zustand: ArtikelZustand
    def __init__(self, retouren_id: _Optional[str] = ..., artikel_id: _Optional[str] = ..., zustand: _Optional[_Union[ArtikelZustand, _Mapping]] = ...) -> None: ...

class BewertungsErgebnis(_message.Message):
    __slots__ = ("bewertungs_id", "retouren_id", "artikel_id", "empfehlung", "score", "begruendung", "bewertet_am")
    BEWERTUNGS_ID_FIELD_NUMBER: _ClassVar[int]
    RETOUREN_ID_FIELD_NUMBER: _ClassVar[int]
    ARTIKEL_ID_FIELD_NUMBER: _ClassVar[int]
    EMPFEHLUNG_FIELD_NUMBER: _ClassVar[int]
    SCORE_FIELD_NUMBER: _ClassVar[int]
    BEGRUENDUNG_FIELD_NUMBER: _ClassVar[int]
    BEWERTET_AM_FIELD_NUMBER: _ClassVar[int]
    bewertungs_id: str
    retouren_id: str
    artikel_id: str
    empfehlung: Empfehlung
    score: int
    begruendung: str
    bewertet_am: str
    def __init__(self, bewertungs_id: _Optional[str] = ..., retouren_id: _Optional[str] = ..., artikel_id: _Optional[str] = ..., empfehlung: _Optional[_Union[Empfehlung, str]] = ..., score: _Optional[int] = ..., begruendung: _Optional[str] = ..., bewertet_am: _Optional[str] = ...) -> None: ...

class GetBewertungRequest(_message.Message):
    __slots__ = ("retouren_id",)
    RETOUREN_ID_FIELD_NUMBER: _ClassVar[int]
    retouren_id: str
    def __init__(self, retouren_id: _Optional[str] = ...) -> None: ...
