"""Il protocollo a tavolino e contro il robot finto."""

from __future__ import annotations

import asyncio
import json
import struct

import pytest

from custom_components.nexus_robot import protocollo as P
from tests.finto_robot import CHIAVE, ID, trama_dal_robot


def test_cifra_decifra_andata_e_ritorno():
    chiave = CHIAVE.encode()
    for testo in (b"", b"{}", b'{"dps":{"1":true}}', b"x" * 16, b"y" * 33):
        assert P.decifra(chiave, P.cifra(chiave, testo)) == testo


def test_decifra_con_chiave_sbagliata():
    cifrato = P.cifra(CHIAVE.encode(), b'{"dps":{"1":true}}')
    with pytest.raises(ValueError):
        P.decifra(b"fedcba9876543210", cifrato)


def test_trame_spezzate_e_rumore():
    """Trame arrivate a pezzi, con byte spuri davanti e una trama rotta in mezzo."""
    a = trama_dal_robot(1, P.CMD_HEART_BEAT, b"")
    b = trama_dal_robot(2, P.CMD_STATUS, b"ciao")
    rotta = bytearray(trama_dal_robot(3, P.CMD_STATUS, b"rotta"))
    rotta[-6] ^= 0xFF  # crc sbagliato
    flusso = b"\x01\x02" + a + bytes(rotta) + b
    buffer = bytearray()
    trame = []
    for i in range(0, len(flusso), 7):
        buffer.extend(flusso[i : i + 7])
        trame += P.estrai_trame(buffer)
    assert [(t.seq, t.cmd, t.retcode, t.carico) for t in trame] == [
        (1, P.CMD_HEART_BEAT, 0, b""),
        (2, P.CMD_STATUS, 0, b"ciao"),
    ]
    assert not buffer


def test_impacchetta_come_tinytuya():
    """La trama di un DP_QUERY ha testa, lunghezza, crc e coda al posto giusto."""
    trama = P.impacchetta(5, P.CMD_DP_QUERY, b"A" * 32)
    prefisso, seq, cmd, lunghezza = struct.unpack(">4I", trama[:16])
    assert (prefisso, seq, cmd, lunghezza) == (P.PREFISSO, 5, P.CMD_DP_QUERY, 40)
    assert trama[-4:] == b"\x00\x00\xaa\x55"
    buffer = bytearray(trama)
    (t,) = P.estrai_trame(buffer, con_retcode=False)
    assert t.carico == b"A" * 32


def test_annuncio_udp():
    """Un annuncio costruito come quello vero (chiave pubblica, cmd 0x13)."""
    corpo = {"ip": "192.168.1.50", "gwId": ID, "active": 2, "encrypt": True, "productKey": "abc", "version": "3.3"}
    carico = P.cifra(P.CHIAVE_ANNUNCI, json.dumps(corpo).encode())
    datagramma = trama_dal_robot(0, P.CMD_UDP_NEW, carico)
    assert P.decodifica_annuncio(datagramma)["gwId"] == ID
    assert P.decodifica_annuncio(b"rumore") is None


async def test_collegamento_col_finto(finto):
    ricevuti = []
    chiusure = []
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE, su_dati=ricevuti.append, su_chiusura=chiusure.append)
    await conn.apri()
    dps = await conn.chiedi_stato()
    assert dps["5"] == "charge_done" and dps["8"] == 100
    await conn.battito()
    assert finto.battiti == 1
    await conn.manda_dp({"25": True})
    await asyncio.sleep(0.05)
    assert finto.comandi == [{"25": True}]
    assert {"25": True} in ricevuti  # lo STATUS spinto dopo il comando
    await finto.spingi({"8": 99})
    await asyncio.sleep(0.05)
    assert ricevuti[-1] == {"8": 99}
    await conn.chiudi()
    assert chiusure == [None]


async def test_chiave_sbagliata(finto):
    conn = P.ConnessioneTuya(ID, "127.0.0.1", "fedcba9876543210")
    await conn.apri()
    with pytest.raises(P.ChiaveSbagliata):
        await conn.chiedi_stato()
    await conn.chiudi()


async def test_nessuna_risposta(finto):
    finto.risponde = False
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
    await conn.apri()
    with pytest.raises(P.ErroreTuya):
        await conn.chiedi_stato(attesa=0.3)
    await conn.chiudi()


async def test_il_robot_chiude(finto):
    chiusure = []
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE, su_chiusura=chiusure.append)
    await conn.apri()
    await conn.chiedi_stato()
    await finto.scollega_tutti()
    for _ in range(50):
        if chiusure:
            break
        await asyncio.sleep(0.02)
    assert len(chiusure) == 1 and isinstance(chiusure[0], P.ErroreTuya)
    assert not conn.aperta
    with pytest.raises(P.ErroreTuya):
        await conn.battito()
    await conn.chiudi()


async def test_indirizzo_che_non_risponde(socket_enabled):
    vecchia = P.PORTA
    P.PORTA = 1  # nessuno in ascolto
    try:
        conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
        with pytest.raises(P.ErroreTuya):
            await conn.apri(attesa=1)
    finally:
        P.PORTA = vecchia


# -- dalla revisione del 29/12 --------------------------------------------------------
def _chiave_con_primo_byte(primo: int, chiaro: bytes) -> bytes:
    """Una chiave con cui il cifrato di ``chiaro`` comincia con il byte ``primo``."""
    import os

    while True:
        chiave = os.urandom(8).hex().encode()  # 16 caratteri ASCII, come le chiavi vere
        if P.cifra(chiave, chiaro)[0] == primo:
            return chiave


def test_cifrato_che_comincia_con_graffa():
    """Con circa una chiave su 256 il cifrato comincia con «{»: va decifrato lo stesso."""
    chiaro = json.dumps({"devId": ID, "dps": {"8": 100}}).encode()
    chiave = _chiave_con_primo_byte(ord("{"), chiaro)
    cifrato = P.cifra(chiave, chiaro)
    assert cifrato.startswith(b"{")
    assert P.decodifica_carico(chiave, cifrato) == {"devId": ID, "dps": {"8": 100}}
    assert P.decodifica_carico(chiave, P.INTESTAZIONE_33 + cifrato)["dps"] == {"8": 100}


def test_errore_in_chiaro_e_risposte_non_json():
    chiave = CHIAVE.encode()
    # un errore in chiaro, in JSON
    assert P.decodifica_carico(chiave, b'{"err":"x"}') == {"err": "x"}
    # si decifra ma non e' JSON: la chiave e' giusta, e' il dispositivo che rifiuta
    with pytest.raises(P.ErroreTuya) as info:
        P.decodifica_carico(chiave, P.cifra(chiave, b"json obj data unvalid"))
    assert not isinstance(info.value, P.ChiaveSbagliata)
    assert "device22" in str(info.value)
    with pytest.raises(P.ErroreTuya) as info:
        P.decodifica_carico(chiave, P.cifra(chiave, b"qualcosa d'altro"))
    assert not isinstance(info.value, P.ChiaveSbagliata)
    # non si decifra: chiave sbagliata
    with pytest.raises(P.ChiaveSbagliata):
        P.decodifica_carico(b"fedcba9876543210", P.cifra(chiave, b'{"dps":{}}'))
    with pytest.raises(P.ChiaveSbagliata):
        P.decodifica_carico(chiave, b"data format error")


def test_intestazione_con_byte_non_zero():
    """«3.3» + 12 byte qualsiasi davanti al cifrato: si tolgono comunque."""
    chiave = CHIAVE.encode()
    carico = b"3.3" + bytes(range(1, 13)) + P.cifra(chiave, b'{"dps":{"5":"cleaning"}}')
    assert P.decodifica_carico(chiave, carico) == {"dps": {"5": "cleaning"}}


async def test_due_comandi_insieme_arrivano_tutti(finto):
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
    await conn.apri()
    await asyncio.gather(conn.manda_dp({"25": True}), conn.manda_dp({"38": True}), conn.manda_dp({"26": 50}))
    assert sorted(map(str, finto.comandi)) == sorted(map(str, [{"25": True}, {"38": True}, {"26": 50}]))
    await conn.chiudi()


async def test_conferma_vuota_prima_dello_stato(finto):
    finto.conferma_vuota_allo_stato = True
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
    await conn.apri()
    dps = await conn.chiedi_stato()
    assert dps["5"] == "charge_done"
    await conn.chiudi()


async def test_conferma_in_ritardo_non_chiude_il_comando_dopo(finto):
    """La conferma tardiva di un comando scaduto non deve passare per quella del successivo."""
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
    await conn.apri()
    finto.ritardo_conferma_comandi = 0.3
    with pytest.raises(P.ErroreTuya):
        await conn.manda_dp({"25": True}, attesa=0.1)
    finto.ritardo_conferma_comandi = 0.6
    inizio = asyncio.get_running_loop().time()
    await conn.manda_dp({"25": False}, attesa=2)
    # la conferma del primo arriva a ~0.3 s ed e' scartata; si aspetta quella giusta (~0.6 s)
    assert asyncio.get_running_loop().time() - inizio >= 0.45
    await conn.chiudi()


async def test_indirizzo_scritto_male(socket_enabled, monkeypatch):
    """«192.168.1..50» fa fallire la codifica del nome (UnicodeError, un ValueError).

    Il banco blocca la risoluzione dei nomi, quindi l'errore lo si simula com'e'
    in Home Assistant vero.
    """

    async def apri_male(host, porta, **kw):
        "192.168.1..50".encode("idna")  # UnicodeError: label empty
        raise AssertionError("non arriva qui")

    monkeypatch.setattr(P.asyncio, "open_connection", apri_male)
    conn = P.ConnessioneTuya(ID, "192.168.1..50", CHIAVE)
    with pytest.raises(P.ErroreTuya):
        await conn.apri(attesa=1)


# -- dalla verifica delle correzioni (30/12) ---------------------------------------------
def test_json_con_byte_non_utf8():
    """Un nome con accenti in un'altra codifica: la chiave e' giusta, il messaggio si legge."""
    chiave = CHIAVE.encode()
    chiaro = b'{"dps":{"5":"standby","36":"caf\xe9"}}'
    for carico in (P.cifra(chiave, chiaro), P.INTESTAZIONE_33 + P.cifra(chiave, chiaro)):
        dati = P.decodifica_carico(chiave, carico)
        assert dati["dps"]["5"] == "standby" and dati["dps"]["36"].startswith("caf")
    # byte non UTF-8 che non sono nemmeno un JSON: e' quello che da' una chiave sbagliata
    # quando per caso il riempimento torna (una volta su 256), quindi vale come tale
    with pytest.raises(P.ChiaveSbagliata):
        P.decodifica_carico(chiave, P.cifra(chiave, b"\xff\xfe errore"))


async def test_comando_annullato_non_chiude_il_successivo(finto):
    """Un comando annullato (automazione riavviata): la sua conferma non vale per il seguente."""
    conn = P.ConnessioneTuya(ID, "127.0.0.1", CHIAVE)
    await conn.apri()
    finto.ritardo_conferma_comandi = 0.3
    primo = asyncio.ensure_future(conn.manda_dp({"25": True}, attesa=2))
    await asyncio.sleep(0.1)
    primo.cancel()
    with pytest.raises(asyncio.CancelledError):
        await primo
    finto.ritardo_conferma_comandi = 0.6
    inizio = asyncio.get_running_loop().time()
    await conn.manda_dp({"25": False}, attesa=2)
    assert asyncio.get_running_loop().time() - inizio >= 0.45
    await conn.chiudi()


async def test_annunci_con_porta_che_non_si_apre(monkeypatch):
    """SO_REUSEPORT dichiarato ma non supportato: ValueError, e la ricerca torna vuota."""
    loop = asyncio.get_running_loop()

    async def endpoint_rotto(*args, **kwargs):
        raise ValueError("reuse_port not supported by socket module")

    monkeypatch.setattr(loop, "create_datagram_endpoint", endpoint_rotto)
    assert await P.ascolta_annunci(0.1, cerca_id=ID) == {}
