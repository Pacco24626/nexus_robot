<img src="icons/logo.png" alt="Nexus Robot Vacuum" width="440">

# Nexus Robot Vacuum

Robot aspirapolvere Tuya comandati in rete locale, senza cloud, con la loro card.

> **Anteprima.** Provata su un robot (modello HG2): lettura dello stato, avvisi, ricambi
> e card. I comandi (avvio, pausa, ritorno alla base…) non sono ancora stati provati sul
> robot vero.

## Perché

L'integrazione Tuya di Home Assistant passa dal cloud: lo stato arriva a scatti
(a volte un'intera pulizia passa senza che Home Assistant veda «pulizia in
corso»), gli avvisi del robot non diventano entità e con internet giù non si
comanda niente.

Nexus Robot Vacuum parla direttamente con il robot nella rete di casa, con il suo
protocollo locale (Tuya 3.3):

- lo stato arriva nell'istante in cui cambia, e i comandi partono anche senza internet;
- gli avvisi del robot (bloccato, sollevato, contenitore pieno, serbatoio vuoto,
  sensore laser sporco…) diventano un sensore e un «problema», pronti per le notifiche;
- i ricambi hanno la percentuale e una stima di quanti giorni durano ancora, al ritmo
  con cui usi il robot.

## Requisiti

- Un robot aspirapolvere Tuya (app Smart Life o Tuya Smart) con protocollo locale 3.3.
- Il robot nella stessa rete di Home Assistant.
- Home Assistant 2025.7 o successivo.

### Con quali robot funziona

Non è legata a un modello: legge dal cloud, una volta sola, la mappa dei dati del tuo
robot e crea solo le entità per i dati che il robot ha. Funziona con i robot Tuya della
categoria «robot aspirapolvere» che parlano il protocollo locale 3.3 e usano i nomi
standard dei dati (`power_go`, `pause`, `switch_charge`, `status`, `electricity_left`,
`fault`…). Molti robot venduti con altri marchi sono robot Tuya, ma il nome commerciale
non basta a capirlo: lo dice la configurazione.

Se il tuo robot usa nomi diversi, le funzioni che mancano semplicemente non compaiono:
per esempio, senza `switch_charge` non c'è il ritorno alla base, senza `electricity_left`
non c'è la batteria. Se lo provi su un altro modello, apri una segnalazione e allega la
diagnostica (*Dispositivi e servizi → Nexus Robot Vacuum → ⋮ → Scarica diagnostica*): non
contiene né chiave, né identificativo, né indirizzo, e contiene la mappa dei dati.

## Installazione

1. In **HACS** (da Home Assistant 2026.11 si chiama **Marketplace**, in *Impostazioni*)
   aggiungi questo repository come *repository personalizzato* di categoria **Integration**:
   `https://github.com/Pacco24626/nexus_robot`, poi installa **Nexus Robot Vacuum**.
2. Riavvia Home Assistant.
3. **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → Nexus Robot Vacuum**.

## Configurazione

**Con l'app (consigliato).** Scrivi il *codice utente* dell'app (Io → Impostazioni →
Account e sicurezza → Codice utente), inquadra il codice QR con l'app e conferma.
L'integrazione legge una volta sola la chiave locale e la mappa dei dati del robot,
ne trova l'indirizzo ascoltando gli annunci in rete e si collega. Il login non
viene conservato: dopo, il cloud non serve più.

**A mano.** Identificativo del dispositivo, indirizzo IP e chiave locale (si leggono,
per esempio, con tinytuya). Senza l'app non c'è la mappa del tuo robot: viene usata
quella del robot su cui è nata l'integrazione, limitata ai dati che il robot manda
davvero. I comandi vanno ai dati per numero, quindi un robot che li numera in un altro
modo viene **rifiutato**: altrimenti, per esempio, «Pausa» potrebbe farlo partire. Anche
su un robot accettato i nomi degli avvisi e le potenze di aspirazione possono non
corrispondere. Se puoi, usa l'app.

Se il robot viene riassociato all'app la chiave cambia: Home Assistant lo segnala con
una notifica e chiede di ricollegarlo, con l'app o scrivendo la chiave nuova. Se cambia
solo l'indirizzo, l'integrazione lo ritrova da sola ascoltando gli annunci del robot.
Indirizzo e chiave si possono cambiare anche da **Configura**.

## La card

Il robot visto dall'alto:

- la ghiera intorno è la **batteria**, e respira mentre si carica;
- mentre pulisce le spazzole girano sotto la scocca, il laser ruota e il pavimento scorre
  (più veloce quando torna alla base);
- al centro la superficie e i minuti della pulizia in corso, oppure la carica;
- i tasti cambiano con quello che sta facendo: *Avvia pulizia* in base, *Pausa* e *Alla base*
  mentre pulisce, *Riprendi* in pausa, *Ferma* e *Pulisci ancora* mentre torna;
- gli avvisi in chiaro, con cosa fare («Spazzola centrale bloccata: togli capelli e fili…»);
- aspirazione, acqua e non disturbare a un tocco;
- i ricambi con la percentuale e la stima; si azzerano con **due tocchi** entro 3 secondi,
  dopo averli cambiati;
- in una tendina **Dati storici**, chiusa di serie, i totali da quando il robot è nuovo
  (pulizie, superficie, ore) e la media per pulizia; sotto, impostazioni e diagnostica.

Segue il tema chiaro o scuro e si stringe bene su un telefono. Un tocco su un totale o su
un'impostazione apre l'entità. Le voci che il robot non ha non compaiono.

```yaml
type: custom:nexus-robot-card
entity: vacuum.turbo
title: Turbo         # facoltativo: senza, il nome del robot
animazioni: true     # facoltativo: false ferma il disegno
```

Basta l'aspirapolvere: le altre entità la card le trova da sola fra quelle dello stesso
robot, anche se sono state rinominate. Si aggiunge anche dall'editor delle plance cercando
**Nexus Robot Vacuum**. La card la serve e la registra l'integrazione: nessuna risorsa da
aggiungere a mano.

## Entità

| Entità | Cosa fa |
|---|---|
| `vacuum.<robot>` | Stato, avvio, pausa, stop, ritorno alla base, «trova», pulizia del punto, potenza di aspirazione |
| `sensor.<robot>_batteria` | Carica della batteria |
| `sensor.<robot>_stato` | Lo stato del robot com'è (in carica, torna alla base, pulizia a zone…) |
| `sensor.<robot>_avviso` | Il primo avviso attivo, in chiaro; nell'attributo `avvisi` tutti, in `codice` il valore grezzo |
| `binary_sensor.<robot>_problema` | Acceso quando c'è almeno un avviso |
| `sensor.<robot>_ultima_pulizia` | Quando è finita l'ultima pulizia |
| `sensor.<robot>_fuori_rete_dal` | Da quando il robot non risponde (diagnostica): l'ora vera anche dopo un riavvio di Home Assistant; vuoto mentre risponde |
| superficie e durata dell'ultima pulizia, totali | Dati del robot |
| `sensor.<robot>_filtro`, `_spazzola_laterale`, `_spazzola_centrale`, `_panno` | Vita residua in %, con `giorni_stimati` e `data_stimata` |
| `select.<robot>_acqua` | Quantità d'acqua per il lavaggio |
| `number.<robot>_volume_della_voce` | Volume |
| `switch.<robot>_non_disturbare`, `_riprendi_dopo_la_ricarica`, `_svuotamento_automatico` | Impostazioni del robot |
| `button.<robot>_azzera_…` | Azzera un ricambio dopo averlo cambiato |

La stima dei ricambi compare dopo qualche giorno: misura i minuti di lavoro al giorno
sugli ultimi 30.

### Comandi grezzi

Per chi conosce i dati del proprio robot, `vacuum.send_command` accetta:

```yaml
action: vacuum.send_command
target:
  entity_id: vacuum.turbo
data:
  command: dps          # DP per numero
  params: {"25": true}
```

oppure un DP per nome: `command: volume_set`, `params: {value: 60}`.

## Limiti

- Solo il protocollo locale 3.3. Configurando con l'app i robot 3.4 vengono riconosciuti
  e rifiutati; a mano danno un errore di collegamento. I 3.5 non vengono trovati in rete.
- Se un aggiornamento del robot cambia il protocollo, il robot resta «non disponibile»:
  nel registro di Home Assistant, con il debug acceso, si vede il motivo.
- La mappa delle stanze non c'è: il robot la manda in un formato chiuso.

## Licenza

Apache 2.0
