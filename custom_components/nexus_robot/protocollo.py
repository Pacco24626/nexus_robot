"""Il protocollo locale Tuya 3.3, quanto serve per parlare con un robot.

Niente Home Assistant qui dentro: solo asyncio e AES, cosi' si prova a tavolino
e contro il robot vero.

Una trama («55AA»):

    000055AA | seq | cmd | lunghezza | [retcode] | carico | crc32 | 0000AA55

- ``lunghezza`` conta carico, crc e coda (piu' il retcode, se c'e').
- Le trame che arrivano dal dispositivo hanno sempre 4 byte di retcode prima
  del carico; quelle che mandiamo noi no.
- Il carico e' JSON cifrato AES-128-ECB (PKCS7) con la chiave locale.
- In 3.3 i comandi CONTROL, e gli stati che il dispositivo spinge da solo
  (STATUS), portano davanti al cifrato l'intestazione ``b"3.3" + 12 zeri``;
  DP_QUERY e HEART_BEAT no.
"""

from __future__ import annotations

import asyncio
import binascii
import json
import logging
import struct
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from hashlib import md5
from typing import Any

from cryptography.hazmat.primitives import padding
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

_LOGGER = logging.getLogger(__name__)

PREFISSO = 0x000055AA
CODA = 0x0000AA55
PORTA = 6668
PORTA_ANNUNCI = 6667

CMD_CONTROL = 0x07
CMD_STATUS = 0x08
CMD_HEART_BEAT = 0x09
CMD_DP_QUERY = 0x0A
CMD_UDP_NEW = 0x13

VERSIONE = "3.3"
INTESTAZIONE_33 = b"3.3" + b"\x00" * 12
_SENZA_INTESTAZIONE = {CMD_DP_QUERY, CMD_HEART_BEAT}

_FORMATO_TESTA = ">4I"
_LUNGHEZZA_TESTA = 16
_LUNGHEZZA_FINE = 8

# Chiave degli annunci UDP: pubblica e uguale per tutti i dispositivi.
CHIAVE_ANNUNCI = md5(b"yGAdlopoPVldABfn").digest()


class ErroreTuya(Exception):
    """Errore di protocollo o di collegamento."""


class ChiaveSbagliata(ErroreTuya):
    """Il dispositivo risponde, ma la chiave locale non decifra le risposte."""


# -----------------------------------------------------------------------------
# Cifratura
# -----------------------------------------------------------------------------
def cifra(chiave: bytes, chiaro: bytes) -> bytes:
    """AES-128-ECB con riempimento PKCS7."""
    riempitore = padding.PKCS7(128).padder()
    dati = riempitore.update(chiaro) + riempitore.finalize()
    cifratore = Cipher(algorithms.AES(chiave), modes.ECB()).encryptor()
    return cifratore.update(dati) + cifratore.finalize()


def decifra(chiave: bytes, cifrato: bytes) -> bytes:
    """Inverso di :func:`cifra`. Solleva ValueError se chiave o dati non tornano."""
    if not cifrato or len(cifrato) % 16:
        raise ValueError("lunghezza non multipla del blocco AES")
    decifratore = Cipher(algorithms.AES(chiave), modes.ECB()).decryptor()
    dati = decifratore.update(cifrato) + decifratore.finalize()
    togli = padding.PKCS7(128).unpadder()
    return togli.update(dati) + togli.finalize()


# -----------------------------------------------------------------------------
# Trame
# -----------------------------------------------------------------------------
@dataclass(frozen=True)
class Trama:
    seq: int
    cmd: int
    retcode: int | None
    carico: bytes


def impacchetta(seq: int, cmd: int, carico: bytes) -> bytes:
    """Una trama da mandare al dispositivo (senza retcode)."""
    testa = struct.pack(_FORMATO_TESTA, PREFISSO, seq, cmd, len(carico) + _LUNGHEZZA_FINE)
    crc = binascii.crc32(testa + carico) & 0xFFFFFFFF
    return testa + carico + struct.pack(">2I", crc, CODA)


def estrai_trame(buffer: bytearray, *, con_retcode: bool = True) -> list[Trama]:
    """Toglie da ``buffer`` le trame complete e le restituisce.

    Quello che resta (una trama a meta') rimane nel buffer per la lettura dopo.
    Byte spuri prima di un prefisso vengono scartati; una trama con il crc
    sbagliato viene scartata anche lei.
    """
    trame: list[Trama] = []
    prefisso = struct.pack(">I", PREFISSO)
    while True:
        inizio = buffer.find(prefisso)
        if inizio < 0:
            # tieni solo gli ultimi 3 byte: potrebbero essere l'inizio di un prefisso
            del buffer[: max(0, len(buffer) - 3)]
            return trame
        if inizio:
            del buffer[:inizio]
        if len(buffer) < _LUNGHEZZA_TESTA:
            return trame
        _, seq, cmd, lunghezza = struct.unpack_from(_FORMATO_TESTA, buffer)
        if lunghezza < _LUNGHEZZA_FINE or lunghezza > 0x10000:
            del buffer[:4]  # lunghezza assurda: non era una trama, cerca il prossimo prefisso
            continue
        totale = _LUNGHEZZA_TESTA + lunghezza
        if len(buffer) < totale:
            return trame
        dati = bytes(buffer[:totale])
        del buffer[:totale]
        crc, coda = struct.unpack_from(">2I", dati, totale - _LUNGHEZZA_FINE)
        if coda != CODA or crc != (binascii.crc32(dati[: totale - _LUNGHEZZA_FINE]) & 0xFFFFFFFF):
            _LOGGER.debug("Trama scartata: crc o coda sbagliati (cmd %s)", cmd)
            continue
        carico = dati[_LUNGHEZZA_TESTA : totale - _LUNGHEZZA_FINE]
        retcode = None
        if con_retcode and len(carico) >= 4:
            retcode = struct.unpack_from(">I", carico)[0]
            carico = carico[4:]
        trame.append(Trama(seq, cmd, retcode, carico))


def _come_dizionario(valore: Any) -> dict[str, Any]:
    return valore if isinstance(valore, dict) else {"valore": valore}


def decodifica_carico(chiave: bytes, carico: bytes) -> dict[str, Any] | None:
    """Il JSON dentro il carico di una trama ricevuta, o None se e' vuoto.

    Si decifra sempre per primo: un cifrato puo' cominciare per caso con «{»
    (con circa una chiave su 256 succede a tutte le risposte), quindi il testo
    in chiaro si prova solo se la decifratura non torna.

    Solleva :class:`ChiaveSbagliata` se il carico c'e' ma non si decifra con
    questa chiave, :class:`ErroreTuya` se si decifra ma non e' JSON (la chiave
    e' giusta, e' il dispositivo che rifiuta la richiesta).
    """
    candidati = [carico]
    if carico.startswith(b"3.3"):
        # intestazione degli STATUS e dei CONTROL; se poi non decifra, si riprova senza toglierla
        candidati.insert(0, carico[len(INTESTAZIONE_33) :])
    if not candidati[0]:
        return None
    errore: ErroreTuya | None = None
    for cifrato in candidati:
        try:
            dati = decifra(chiave, cifrato)
        except ValueError:  # riempimento sbagliato: non e' questa chiave
            continue
        try:
            testo = dati.decode("utf-8")
        except UnicodeDecodeError:
            # un JSON con dentro qualche byte non UTF-8 (un nome con accenti in un'altra
            # codifica) e' comunque la chiave giusta; altri byte a caso no
            if not (dati[:1] == b"{" and dati.rstrip()[-1:] == b"}"):
                continue
            testo = dati.decode("utf-8", errors="replace")
        try:
            return _come_dizionario(json.loads(testo))
        except ValueError:
            if "data unvalid" in testo:
                errore = ErroreTuya("il dispositivo rifiuta la richiesta di stato (tipo «device22», non supportato)")
            elif errore is None:
                errore = ErroreTuya(f"risposta non valida: {testo[:40]!r}")
    if carico.startswith(b"{"):
        # alcuni errori arrivano in chiaro
        try:
            return _come_dizionario(json.loads(carico.decode("utf-8")))
        except ValueError:
            pass
    raise errore or ChiaveSbagliata("carico che non si decifra con questa chiave")


def dps_di(messaggio: dict[str, Any] | None) -> dict[str, Any]:
    """I DP di un messaggio decodificato, con le chiavi come stringhe."""
    if not messaggio:
        return {}
    dps = messaggio.get("dps")
    if dps is None and isinstance(messaggio.get("data"), dict):
        dps = messaggio["data"].get("dps")
    if not isinstance(dps, dict):
        return {}
    return {str(k): v for k, v in dps.items()}


def decodifica_annuncio(datagramma: bytes) -> dict[str, Any] | None:
    """Il contenuto di un annuncio UDP (porta 6667), o None se non lo e'."""
    buffer = bytearray(datagramma)
    for trama in estrai_trame(buffer, con_retcode=True):
        if trama.cmd not in (CMD_UDP_NEW, 0x12):
            continue
        try:
            testo = decifra(CHIAVE_ANNUNCI, trama.carico)
            valore = json.loads(testo)
        except ValueError:
            continue
        if isinstance(valore, dict) and valore.get("gwId"):
            return valore
    return None


# -----------------------------------------------------------------------------
# Collegamento
# -----------------------------------------------------------------------------
class ConnessioneTuya:
    """Un collegamento TCP con un dispositivo Tuya 3.3.

    ``su_dati`` riceve i DP (chiavi stringa) ogni volta che ne arrivano, sia in
    risposta a una richiesta sia spinti dal dispositivo. ``su_chiusura`` viene
    chiamata una volta sola quando il collegamento si chiude, con l'eccezione
    che l'ha fatto cadere (o None se l'abbiamo chiuso noi).
    """

    def __init__(
        self,
        dev_id: str,
        host: str,
        chiave_locale: str,
        *,
        porta: int | None = None,
        su_dati: Callable[[dict[str, Any]], None] | None = None,
        su_chiusura: Callable[[Exception | None], None] | None = None,
    ) -> None:
        self.dev_id = dev_id
        self.host = host
        self.porta = porta or PORTA
        self._chiave = chiave_locale.encode("latin1")
        if len(self._chiave) != 16:
            raise ValueError("la chiave locale deve essere di 16 caratteri")
        self._su_dati = su_dati
        self._su_chiusura = su_chiusura
        self._lettore: asyncio.StreamReader | None = None
        self._scrittore: asyncio.StreamWriter | None = None
        self._compito: asyncio.Task | None = None
        self._seq = 1
        self._attese: dict[int, asyncio.Future] = {}
        # Una richiesta per tipo alla volta: le altre aspettano il loro turno.
        self._lucchetti: dict[int, asyncio.Lock] = {}
        # (cmd, seq) delle richieste scadute: una loro risposta in ritardo non
        # deve chiudere la richiesta dopo.
        self._scadute: deque[tuple[int, int]] = deque(maxlen=16)
        self._chiusa = False
        self.ultimo_dato = 0.0  # time.monotonic() dell'ultima trama ricevuta

    @property
    def aperta(self) -> bool:
        return self._scrittore is not None and not self._chiusa

    async def apri(self, attesa: float = 8.0) -> None:
        try:
            self._lettore, self._scrittore = await asyncio.wait_for(
                asyncio.open_connection(self.host, self.porta), attesa
            )
        except (OSError, TimeoutError, ValueError) as err:
            # ValueError: un indirizzo scritto male («192.168.1..50») fallisce gia' nella codifica del nome
            raise ErroreTuya(f"collegamento a {self.host}:{self.porta} non riuscito: {err}") from err
        self.ultimo_dato = time.monotonic()
        self._compito = asyncio.get_running_loop().create_task(self._leggi(), name=f"nexus_robot {self.host}")

    async def chiudi(self) -> None:
        await self._termina(None)
        if self._compito and self._compito is not asyncio.current_task():
            self._compito.cancel()
            try:
                await self._compito
            except asyncio.CancelledError:
                pass
            except Exception:  # noqa: BLE001
                pass

    # -- richieste ---------------------------------------------------------------
    async def chiedi_stato(self, attesa: float = 6.0) -> dict[str, Any]:
        """DP_QUERY: tutti i DP, in risposta diretta."""
        ora = str(int(time.time()))
        messaggio = await self._richiesta(
            CMD_DP_QUERY,
            {"gwId": self.dev_id, "devId": self.dev_id, "uid": self.dev_id, "t": ora},
            attesa,
        )
        return dps_di(messaggio)

    async def battito(self, attesa: float = 6.0) -> None:
        """HEART_BEAT: tiene vivo il collegamento e dice se il dispositivo c'e'."""
        await self._richiesta(CMD_HEART_BEAT, {"gwId": self.dev_id, "devId": self.dev_id}, attesa)

    async def manda_dp(self, dps: dict[str, Any], attesa: float = 6.0) -> None:
        """CONTROL: imposta uno o piu' DP (chiavi = numero del DP)."""
        ora = str(int(time.time()))
        await self._richiesta(
            CMD_CONTROL,
            {"devId": self.dev_id, "uid": self.dev_id, "t": ora, "dps": {str(k): v for k, v in dps.items()}},
            attesa,
        )

    async def _richiesta(self, cmd: int, corpo: dict[str, Any], attesa: float) -> dict[str, Any] | None:
        # Le risposte si riconoscono dal tipo di comando: due richieste dello
        # stesso tipo insieme si confonderebbero, quindi si mettono in fila.
        async with self._lucchetti.setdefault(cmd, asyncio.Lock()):
            if not self.aperta or self._scrittore is None:
                raise ErroreTuya("collegamento chiuso")
            chiaro = json.dumps(corpo, separators=(",", ":")).encode()
            carico = cifra(self._chiave, chiaro)
            if cmd not in _SENZA_INTESTAZIONE:
                carico = INTESTAZIONE_33 + carico
            seq = self._seq
            trama = impacchetta(seq, cmd, carico)
            self._seq = (self._seq + 1) & 0xFFFFFFFF or 1
            futuro: asyncio.Future = asyncio.get_running_loop().create_future()
            self._attese[cmd] = futuro
            try:
                self._scrittore.write(trama)
                await self._scrittore.drain()
                return await asyncio.wait_for(futuro, attesa)
            except TimeoutError as err:
                self._scadute.append((cmd, seq))
                raise ErroreTuya(f"nessuna risposta al comando {cmd:#x} in {attesa:.0f} s") from err
            except asyncio.CancelledError:
                # annullata dopo l'invio: la sua conferma puo' arrivare ancora
                self._scadute.append((cmd, seq))
                raise
            except OSError as err:
                await self._termina(err)
                raise ErroreTuya(f"scrittura non riuscita: {err}") from err
            finally:
                self._attese.pop(cmd, None)

    # -- lettura -----------------------------------------------------------------
    async def _leggi(self) -> None:
        buffer = bytearray()
        errore: Exception | None = None
        try:
            assert self._lettore is not None
            while True:
                blocco = await self._lettore.read(4096)
                if not blocco:
                    raise ErroreTuya("il dispositivo ha chiuso il collegamento")
                self.ultimo_dato = time.monotonic()
                buffer.extend(blocco)
                for trama in estrai_trame(buffer):
                    self._gestisci(trama)
        except asyncio.CancelledError:
            raise
        except Exception as err:  # noqa: BLE001 - qualsiasi errore chiude il collegamento
            errore = err
        await self._termina(errore)

    def _gestisci(self, trama: Trama) -> None:
        errore: Exception | None = None
        messaggio: dict[str, Any] | None = None
        try:
            messaggio = decodifica_carico(self._chiave, trama.carico)
        except ErroreTuya as err:
            errore = err
        if trama.retcode and errore is None and messaggio is None:
            errore = ErroreTuya(f"il dispositivo ha risposto con errore {trama.retcode}")

        futuro = self._attese.get(trama.cmd)
        if (trama.cmd, trama.seq) in self._scadute:
            # risposta in ritardo a una richiesta gia' scaduta: non e' per quella in corso
            self._scadute.remove((trama.cmd, trama.seq))
            futuro = None
        elif trama.cmd == CMD_DP_QUERY and messaggio is None and errore is None:
            # conferma vuota che alcuni dispositivi mandano prima della risposta vera
            futuro = None
        # Alcuni dispositivi rispondono alla DP_QUERY con una trama STATUS.
        if futuro is None and trama.cmd == CMD_STATUS and messaggio and "dps" in messaggio:
            futuro = self._attese.get(CMD_DP_QUERY)
        if futuro is not None and not futuro.done():
            if errore is not None:
                futuro.set_exception(errore)
            else:
                futuro.set_result(messaggio)
        elif errore is not None:
            _LOGGER.debug("Trama %#x ignorata: %s", trama.cmd, errore)

        dps = dps_di(messaggio)
        if dps and self._su_dati is not None:
            try:
                self._su_dati(dps)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Errore nel gestire i dati ricevuti")

    async def _termina(self, errore: Exception | None) -> None:
        if self._chiusa:
            return
        self._chiusa = True
        for futuro in self._attese.values():
            if not futuro.done():
                futuro.set_exception(errore or ErroreTuya("collegamento chiuso"))
        if self._scrittore is not None:
            try:
                self._scrittore.close()
                await asyncio.wait_for(self._scrittore.wait_closed(), 2)
            except Exception:  # noqa: BLE001
                pass
        if self._su_chiusura is not None:
            try:
                self._su_chiusura(errore)
            except Exception:  # noqa: BLE001
                _LOGGER.exception("Errore nel gestire la chiusura")


async def ascolta_annunci(durata: float, cerca_id: str | None = None) -> dict[str, dict[str, Any]]:
    """Ascolta gli annunci UDP per ``durata`` secondi; torna {id: annuncio}.

    Se ``cerca_id`` e' dato, si ferma appena lo trova. Se la porta non si puo'
    aprire torna vuoto, senza sollevare.
    """
    trovati: dict[str, dict[str, Any]] = {}
    fatto = asyncio.Event()

    class _Protocollo(asyncio.DatagramProtocol):
        def datagram_received(self, data: bytes, addr: tuple[str, int]) -> None:
            annuncio = decodifica_annuncio(data)
            if not annuncio:
                return
            annuncio.setdefault("ip", addr[0])
            trovati[str(annuncio["gwId"])] = annuncio
            if cerca_id and annuncio["gwId"] == cerca_id:
                fatto.set()

    loop = asyncio.get_running_loop()
    trasporti = []
    # I dispositivi 3.3 annunciano cifrato sulla 6667 (la 6666 e' dei 3.1, in chiaro).
    for porta in (PORTA_ANNUNCI,):
        try:
            trasporto, _ = await loop.create_datagram_endpoint(
                _Protocollo, local_addr=("0.0.0.0", porta), reuse_port=_reuse_port_disponibile()
            )
            trasporti.append(trasporto)
        except (OSError, ValueError) as err:
            # ValueError: SO_REUSEPORT dichiarato ma non supportato dal sistema
            _LOGGER.debug("Porta UDP %s non disponibile per gli annunci: %s", porta, err)
    if not trasporti:
        return trovati
    try:
        await asyncio.wait_for(fatto.wait(), durata)
    except TimeoutError:
        pass
    finally:
        for trasporto in trasporti:
            trasporto.close()
    return trovati


def _reuse_port_disponibile() -> bool | None:
    import socket

    return True if hasattr(socket, "SO_REUSEPORT") else None
