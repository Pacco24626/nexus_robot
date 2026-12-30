"""Un robot Tuya 3.3 finto: un server TCP che parla come quello vero.

Risponde a DP_QUERY con tutti i DP, a HEART_BEAT con un battito, a CONTROL
applicando i DP e spingendo una trama STATUS con quelli cambiati. Tiene
l'elenco dei comandi ricevuti, cosi' le prove possono controllare che cosa e'
stato mandato. Le trame sono costruite come le costruisce il robot vero
(retcode davanti al carico, intestazione 3.3 negli STATUS).
"""

from __future__ import annotations

import asyncio
import json
import struct
from typing import Any

from custom_components.nexus_robot import protocollo as P

ID = "bfd6d1finto0000robot"
CHIAVE = "0123456789abcdef"

DPS_INIZIALI: dict[str, Any] = {
    "1": False, "2": False, "3": False, "4": "goto_charge", "5": "charge_done",
    "6": 42, "7": 45, "8": 100, "9": "normal", "10": "middle",
    "17": 7183, "19": 16270, "21": 7285, "23": 7229,
    "25": False, "26": 95, "27": True, "28": 0,
    "29": 1714, "30": 48, "31": 1748, "37": 1, "38": False, "39": False,
    "40": "installed", "41": "both_work", "45": True, "101": 0, "128": "normal",
}


def trama_dal_robot(seq: int, cmd: int, carico: bytes, retcode: int = 0) -> bytes:
    corpo = struct.pack(">I", retcode) + carico
    testa = struct.pack(">4I", P.PREFISSO, seq, cmd, len(corpo) + 8)
    import binascii

    crc = binascii.crc32(testa + corpo) & 0xFFFFFFFF
    return testa + corpo + struct.pack(">2I", crc, P.CODA)


class FintoRobot:
    def __init__(self, chiave: str = CHIAVE, dev_id: str = ID) -> None:
        self.chiave = chiave.encode()
        self.dev_id = dev_id
        self.dps: dict[str, Any] = dict(DPS_INIZIALI)
        self.comandi: list[dict[str, Any]] = []
        self.battiti = 0
        self.query = 0
        self.server: asyncio.base_events.Server | None = None
        self.porta = 0
        self._scrittori: set[asyncio.StreamWriter] = set()
        self._compiti: set[asyncio.Task] = set()
        self.risponde = True  # False: accetta il collegamento ma tace
        self.risponde_al_battito = True  # False: tace solo ai battiti
        self.conferma_vuota_allo_stato = False  # True: prima della risposta alla DP_QUERY, una trama vuota
        self.ritardo_conferma_comandi = 0.0  # secondi prima di confermare un CONTROL
        self.spinta_prima_della_risposta: dict[str, Any] | None = None  # STATUS spinto prima della risposta alla DP_QUERY
        self.muto = False  # True: dopo il collegamento non manda piu' niente (ne' risposte ne' battiti)

    async def avvia(self) -> int:
        self.server = await asyncio.start_server(self._cliente, "127.0.0.1", 0)
        self.porta = self.server.sockets[0].getsockname()[1]
        return self.porta

    async def ferma(self) -> None:
        await self.scollega_tutti()
        if self.server:
            self.server.close()
            await self.server.wait_closed()
        # un cliente fermo in una pausa (spinta prima della risposta) non vede la chiusura
        for compito in list(self._compiti):
            compito.cancel()
        await asyncio.gather(*self._compiti, return_exceptions=True)
        self._compiti.clear()

    async def scollega_tutti(self) -> None:
        for w in list(self._scrittori):
            w.close()
        self._scrittori.clear()
        await asyncio.sleep(0)

    def _cifrato(self, oggetto: dict[str, Any]) -> bytes:
        return P.cifra(self.chiave, json.dumps(oggetto, separators=(",", ":")).encode())

    async def spingi(self, dps: dict[str, Any]) -> None:
        """Cambia DP e li spinge a tutti i collegati, come fa il robot vero."""
        self.dps.update(dps)
        carico = P.INTESTAZIONE_33 + self._cifrato({"devId": self.dev_id, "dps": dps, "t": 1})
        for w in list(self._scrittori):
            w.write(trama_dal_robot(0, P.CMD_STATUS, carico))
            await w.drain()

    async def _cliente(self, lettore: asyncio.StreamReader, scrittore: asyncio.StreamWriter) -> None:
        self._scrittori.add(scrittore)
        compito = asyncio.current_task()
        if compito is not None:
            self._compiti.add(compito)
            compito.add_done_callback(self._compiti.discard)
        buffer = bytearray()
        try:
            while True:
                blocco = await lettore.read(4096)
                if not blocco:
                    break
                buffer.extend(blocco)
                for trama in P.estrai_trame(buffer, con_retcode=False):
                    if not self.risponde or self.muto:
                        continue
                    await self._rispondi(trama, scrittore)
        except (ConnectionError, OSError):
            pass
        finally:
            self._scrittori.discard(scrittore)
            scrittore.close()

    async def _rispondi(self, trama: P.Trama, w: asyncio.StreamWriter) -> None:
        carico = trama.carico
        if carico.startswith(b"3.3"):
            carico = carico[len(P.INTESTAZIONE_33):]
        try:
            richiesta = json.loads(P.decifra(self.chiave, carico))
        except ValueError:
            # chiave sbagliata: il robot vero risponde con un errore in chiaro
            w.write(trama_dal_robot(trama.seq, trama.cmd, b"data format error", retcode=1))
            await w.drain()
            return
        if trama.cmd == P.CMD_DP_QUERY:
            self.query += 1
            if self.spinta_prima_della_risposta:
                # il robot vero spinge command_trans ogni ~3 s: puo' capitare proprio qui
                carico_spinta = P.INTESTAZIONE_33 + self._cifrato(
                    {"devId": self.dev_id, "dps": self.spinta_prima_della_risposta, "t": 1}
                )
                w.write(trama_dal_robot(0, P.CMD_STATUS, carico_spinta))
                await w.drain()
                await asyncio.sleep(0.05)
            if self.conferma_vuota_allo_stato:
                w.write(trama_dal_robot(trama.seq, P.CMD_DP_QUERY, b""))
                await w.drain()
                await asyncio.sleep(0.05)
            w.write(trama_dal_robot(trama.seq, P.CMD_DP_QUERY, self._cifrato({"devId": self.dev_id, "dps": self.dps})))
        elif trama.cmd == P.CMD_HEART_BEAT:
            self.battiti += 1
            if not self.risponde_al_battito:
                return
            w.write(trama_dal_robot(trama.seq, P.CMD_HEART_BEAT, b""))
        elif trama.cmd == P.CMD_CONTROL:
            dps = {str(k): v for k, v in richiesta.get("dps", {}).items()}
            self.comandi.append(dps)
            if self.ritardo_conferma_comandi:
                # conferma in ritardo, senza fermare la lettura delle altre trame
                asyncio.get_running_loop().create_task(self._conferma_dopo(trama.seq, dps, w))
                return
            w.write(trama_dal_robot(trama.seq, P.CMD_CONTROL, b""))
            await w.drain()
            await self.spingi(dps)
            return
        await w.drain()

    async def _conferma_dopo(self, seq: int, dps: dict[str, Any], w: asyncio.StreamWriter) -> None:
        await asyncio.sleep(self.ritardo_conferma_comandi)
        try:
            w.write(trama_dal_robot(seq, P.CMD_CONTROL, b""))
            await w.drain()
        except (ConnectionError, OSError):
            pass
