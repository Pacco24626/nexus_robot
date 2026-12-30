"""Le regole, senza Home Assistant: si provano a tavolino.

- dalla mappa del cloud alla mappa codice -> DP;
- dai DP grezzi ai valori, e ritorno;
- attivita', avvisi, ricambi in percentuale, stima della durata.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

from .const import (
    CODICI_GREZZI,
    CODICI_SOLO_COMANDO,
    MAPPA_STANDARD,
    STATO_ATTIVITA,
    STIMA_FINESTRA_GIORNI,
    STIMA_GIORNI_MINIMI,
)


def mappa_da_cloud(strategia: dict[Any, dict]) -> dict[str, dict]:
    """La mappa codice -> {dp, tipo, valori, max, etichette} dalla «local_strategy» del cloud.

    ``strategia`` e' il dizionario che tuya_sharing mette in ``device.local_strategy``:
    {dp: {"status_code": ..., "config_item": {"valueType": ..., "valueDesc": "..."}}}.

    I limiti (min, max, step) sono gia' nella scala dei valori convertiti: con
    ``scale`` 1 un max grezzo di 1000 diventa 100.0.
    """
    mappa: dict[str, dict] = {}
    for dp, voce in strategia.items():
        if not isinstance(voce, dict) or not voce.get("status_code"):
            continue
        conf = voce.get("config_item")
        if not isinstance(conf, dict):
            conf = {}
        descr = conf.get("valueDesc") or {}
        if isinstance(descr, str):
            try:
                descr = json.loads(descr) if descr else {}
            except ValueError:
                descr = {}
        if not isinstance(descr, dict):
            descr = {}
        riga: dict[str, Any] = {"dp": str(dp), "tipo": conf.get("valueType") or "Raw"}
        if isinstance(descr.get("range"), list):
            riga["valori"] = [str(v) for v in descr["range"]]
        if isinstance(descr.get("label"), list):
            riga["etichette"] = [str(v) for v in descr["label"]]
        scala = descr.get("scale")
        scala = int(scala) if isinstance(scala, (int, float)) and not isinstance(scala, bool) and 0 < scala < 10 else 0
        if scala:
            riga["scale"] = scala
        for chiave in ("min", "max", "step"):
            numero = descr.get(chiave)
            if isinstance(numero, (int, float)) and not isinstance(numero, bool):
                riga[chiave] = numero / 10**scala if scala else numero
        if isinstance(descr.get("unit"), str) and descr["unit"].strip():
            riga["unita"] = descr["unit"].strip()
        mappa[str(voce["status_code"])] = riga
    return mappa


def mappa_completa(mappa: dict[str, dict] | None) -> dict[str, dict]:
    """La mappa da usare: quella data, o la standard se manca."""
    return dict(mappa) if mappa else {k: dict(v) for k, v in MAPPA_STANDARD.items()}


def converti(riga: dict, valore: Any) -> Any:
    """Un valore grezzo di un DP nel tipo giusto (gli interi a volte arrivano come stringa).

    Un intero con ``scale`` viene diviso per 10^scale: 125 con scale 1 e' 12.5.
    """
    tipo = riga.get("tipo")
    if valore is None:
        return None
    if tipo in ("Integer", "Bitmap"):
        try:
            numero = int(valore)
        except (TypeError, ValueError):
            return None
        scala = riga.get("scale") if tipo == "Integer" else 0
        return numero / 10**scala if scala else numero
    if tipo == "Boolean":
        if isinstance(valore, str):
            return valore.lower() == "true"
        return bool(valore)
    return valore


def grezzo(riga: dict, valore: Any) -> Any:
    """Il contrario di :func:`converti` per un valore da mandare: 12.5 con scale 1 e' 125."""
    scala = riga.get("scale")
    if riga.get("tipo") == "Integer" and isinstance(valore, (int, float)) and not isinstance(valore, bool):
        return int(round(valore * 10**scala)) if scala else int(round(valore))
    return valore


# Unita' di tempo che i robot dichiarano, in minuti.
_MINUTI_PER_UNITA = {"min": 1.0, "mins": 1.0, "minute": 1.0, "minutes": 1.0, "h": 60.0, "hour": 60.0,
                     "hours": 60.0, "s": 1 / 60, "sec": 1 / 60, "second": 1 / 60, "seconds": 1 / 60}


def in_minuti(valore: float | None, unita: str | None) -> float | None:
    """Un tempo nell'unita' dichiarata dal robot, in minuti (senza unita': minuti)."""
    if valore is None:
        return None
    return valore * _MINUTI_PER_UNITA.get((unita or "min").strip().lower(), 1.0)


def attivita(status: str | None, fault: int | None) -> str | None:
    """L'attivita' di Home Assistant: cleaning, docked, idle, paused, returning, error.

    Un avviso attivo fa «error», tranne quando il robot e' in base: li' un
    avviso come «batteria scarica» non e' un guasto da segnalare come tale.
    """
    base = STATO_ATTIVITA.get(status or "")
    if fault and base != "docked":
        return "error"
    return base


def avvisi(fault: int | None, etichette: list[str] | None) -> list[str]:
    """Le etichette dei bit accesi del DP «fault», nell'ordine dichiarato."""
    if not fault or not etichette:
        return []
    return [nome for bit, nome in enumerate(etichette) if fault & (1 << bit)]


def avviso_principale(fault: int | None, etichette: list[str] | None) -> str:
    """Il primo avviso acceso; «sconosciuto» se il robot segnala un bit senza nome."""
    elenco = avvisi(fault, etichette)
    if elenco:
        return elenco[0]
    return "sconosciuto" if fault else "nessuno"


def mappa_ridotta(visti: set[str]) -> dict[str, dict]:
    """La mappa standard ridotta ai DP che il robot ha mandato davvero.

    Serve alla configurazione a mano, dove non c'e' la mappa del cloud: senza,
    un DP che il robot non ha darebbe un'entita' per sempre non disponibile.
    Restano i DP di solo comando, che spesso non compaiono nello stato.
    """
    return {
        codice: dict(riga)
        for codice, riga in MAPPA_STANDARD.items()
        if riga["dp"] in visti or codice in CODICI_SOLO_COMANDO or codice in CODICI_GREZZI
    }


def _tipo_giusto(valore: Any, tipo: str) -> bool:
    if tipo == "Boolean":
        return isinstance(valore, bool)
    if tipo in ("Integer", "Bitmap"):
        return isinstance(valore, int) and not isinstance(valore, bool)
    return isinstance(valore, str)  # Enum, Raw, String


def mappa_compatibile(dps: dict[str, Any]) -> bool:
    """Il robot parla con la numerazione della mappa standard?

    Senza la mappa del cloud i comandi vanno ai DP per numero: su un robot con
    un'altra numerazione «Pausa» lo farebbe partire e «Trova» azzererebbe un
    ricambio. Si accetta solo se lo stato (DP 5) e' uno stato noto e ogni DP
    arrivato ha il tipo della mappa (si', no, numero o testo). I valori degli
    altri DP non si guardano: anche il robot di riferimento ne manda fuori elenco.
    """
    stato = dps.get(MAPPA_STANDARD["status"]["dp"])
    if not isinstance(stato, str) or stato not in STATO_ATTIVITA:
        return False
    return all(
        _tipo_giusto(dps[riga["dp"]], riga["tipo"]) for riga in MAPPA_STANDARD.values() if riga["dp"] in dps
    )


def percentuale(residuo: float | None, massimo: float | None) -> int | None:
    if residuo is None or not massimo:
        return None
    return max(0, min(100, round(residuo * 100 / massimo)))


def ritmo_giornaliero(campioni: dict[str, float], oggi: date) -> float | None:
    """Minuti di lavoro al giorno, misurati sul contatore totale del robot.

    ``campioni`` e' {"AAAA-MM-GG": minuti totali di lavoro quel giorno}.
    Si confronta il campione di oggi (o l'ultimo) con il piu' vecchio dentro
    la finestra; servono almeno ``STIMA_GIORNI_MINIMI`` giorni di distanza.
    """
    dentro: list[tuple[date, float]] = []
    limite = oggi - timedelta(days=STIMA_FINESTRA_GIORNI)
    for testo, valore in campioni.items():
        try:
            giorno = date.fromisoformat(testo)
            numero = float(valore)
        except (TypeError, ValueError):
            continue
        if limite <= giorno <= oggi:
            dentro.append((giorno, numero))
    if len(dentro) < 2:
        return None
    dentro.sort()
    (primo, v_primo), (ultimo, v_ultimo) = dentro[0], dentro[-1]
    giorni = (ultimo - primo).days
    if giorni < STIMA_GIORNI_MINIMI:
        return None
    ritmo = (v_ultimo - v_primo) / giorni
    return ritmo if ritmo > 0 else 0.0


def giorni_rimasti(residuo_min: float | None, ritmo: float | None) -> int | None:
    """Giorni prima che il ricambio arrivi a zero, al ritmo misurato."""
    if residuo_min is None or ritmo is None or ritmo <= 0:
        return None
    return int(residuo_min / ritmo)


def pota_campioni(campioni: dict[str, float], oggi: date, giorni: int = 90) -> dict[str, float]:
    limite = (oggi - timedelta(days=giorni)).isoformat()
    return {k: v for k, v in campioni.items() if k >= limite}
