/**
 * Nexus Robot Vacuum — card del robot aspirapolvere.
 *
 * Il robot visto dall'alto: la ghiera e' la batteria, le spazzole girano sotto
 * la scocca e il pavimento scorre mentre pulisce. Sotto: i comandi giusti per
 * quello che sta facendo, l'avviso in chiaro con cosa fare, aspirazione, acqua,
 * non disturbare, i ricambi con la stima e l'azzeramento a doppio tocco, i
 * totali, e in fondo impostazioni e diagnostica.
 *
 * Si configura con la sola entita' aspirapolvere: le altre (ricambi, acqua,
 * interruttori, totali) le trova da se' fra quelle dello stesso dispositivo,
 * per chiave di traduzione, quindi funziona anche se le entita' sono state
 * rinominate. Quelle che il robot non ha semplicemente non compaiono.
 *
 * Le funzioni di calcolo sono esportate e si provano a tavolino: tests/test_card.mjs
 * Il disegno si collauda in tests/card/prova_card.html.
 */

const VERSIONE_CARD = "0.1.1";
const DOMINIO = "nexus_robot";
const NOME_INTEGRAZIONE = "Nexus Robot Vacuum";
const DESCRIZIONE_CARD = "Il robot aspirapolvere in una card: stato animato, comandi, avvisi con cosa fare, ricambi con stima.";

// Funzioni dell'entita' aspirapolvere (VacuumEntityFeature di Home Assistant)
export const FUNZIONE = { PAUSE: 4, STOP: 8, RETURN_HOME: 16, FAN_SPEED: 32, LOCATE: 512, CLEAN_SPOT: 1024, START: 8192 };

// -----------------------------------------------------------------------------
// Logica: tutto cio' che si puo' sbagliare in silenzio, e che si prova da solo
// -----------------------------------------------------------------------------
const NON_VALIDI = new Set(["unknown", "unavailable", "none", ""]);

/** Vero se lo stato c'e' ed e' utilizzabile. */
export function valido(stato) {
  return Boolean(stato) && !NON_VALIDI.has(String(stato.state).trim().toLowerCase());
}

/** Il numero di uno stato o di un valore, o null se non e' un numero. */
export function numero(valore) {
  if (valore === null || valore === undefined) return null;
  const grezzo = typeof valore === "object" ? valore.state : valore;
  if (grezzo === null || grezzo === undefined || typeof grezzo === "boolean") return null;
  const testo = String(grezzo).trim();
  if (NON_VALIDI.has(testo.toLowerCase())) return null;
  const n = Number(testo.replace(",", "."));
  return Number.isFinite(n) ? n : null;
}

/** Vero se l'aspirapolvere dichiara la funzione (bit di supported_features). */
export function supporta(vac, bit) {
  const f = Number(vac && vac.attributes ? vac.attributes.supported_features : 0) || 0;
  return (f & bit) === bit;
}

/** Testo sicuro dentro l'HTML. */
export function testoSicuro(testo) {
  return String(testo === null || testo === undefined ? "" : testo)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

// Lo stato grezzo del robot (DP «status») -> la fase che la card disegna.
// Sono gli stati della mappa standard e quelli che altri robot Tuya dichiarano.
const FASI = {
  pulisce: ["cleaning", "zone_clean", "part_clean", "goto_pos", "pos_arrived", "pos_unarrive", "smart_clean",
    "edge", "explore", "explore_clean", "mop_clean", "pick_zone_clean", "random", "smart", "spot_clean",
    "wall_clean", "wall_follow"],
  pausa: ["paused"],
  rientra: ["goto_charge", "docking"],
  carica: ["charging", "adapter_charging", "base_charging", "chargego", "continuation_charging"],
  completa: ["charge_done", "chargecompleted", "adapter_sleeping", "base_sleeping"],
  attesa: ["standby", "sleep"],
};
const FASE_DA_STATO = {};
Object.entries(FASI).forEach(([fase, stati]) => stati.forEach((s) => { FASE_DA_STATO[s] = fase; }));
// Se lo stato grezzo non dice niente, si guarda l'attivita' di Home Assistant.
const FASE_DA_ATTIVITA = { cleaning: "pulisce", paused: "pausa", returning: "rientra", docked: "completa", idle: "attesa", error: "pausa" };

/**
 * Vero se il robot risponde. «unknown» con gli attributi del robot non e' un
 * robot spento: e' un robot collegato che dice uno stato che Home Assistant
 * non sa tradurre in attivita'.
 */
export function raggiungibile(vac) {
  if (!vac) return false;
  const s = String(vac.state).trim().toLowerCase();
  if (s === "unavailable" || s === "") return false;
  if (s === "unknown" || s === "none") return Boolean(vac.attributes && "stato_robot" in vac.attributes);
  return true;
}

/** La fase: pulisce, pausa, rientra, carica, completa, attesa, spento. */
export function fase(vac) {
  if (!raggiungibile(vac)) return "spento";
  const grezzo = String((vac.attributes && vac.attributes.stato_robot) || "");
  return FASE_DA_STATO[grezzo] || FASE_DA_ATTIVITA[vac.state] || "attesa";
}

/** In base: in carica o carico. */
export function inBase(f) {
  return f === "carica" || f === "completa";
}

// Quello che il robot sta facendo, quando lo stato grezzo e' piu' preciso della fase.
const DETTAGLIO_STATO = {
  zone_clean: "Pulizia a zone",
  part_clean: "Pulizia localizzata",
  spot_clean: "Pulizia localizzata",
  goto_pos: "Va al punto",
  pos_arrived: "Arrivato al punto",
  pos_unarrive: "Punto non raggiunto",
  edge: "Pulizia dei bordi",
  wall_clean: "Lungo le pareti",
  wall_follow: "Lungo le pareti",
  mop_clean: "Lavaggio in corso",
  explore: "Esplora la casa",
  explore_clean: "Esplora e pulisce",
  docking: "Si aggancia alla base",
  sleep: "A riposo",
};

// Gli avvisi del robot: colore, titolo e cosa fare. {nome} e' il nome del robot;
// {poi} e' il seguito che dice quale tasto premere, solo se quel tasto c'e'
// (vedi poiPerFase). Rosso: il robot e' fermo e serve una mano; ambra: da
// sistemare, ma spesso il robot continua a lavorare.
const AVVISI = {
  low_power: ["ambra", "Batteria scarica", "Mandalo alla base a ricaricarsi."],
  poweroff: ["ambra", "{nome} si sta spegnendo", "Rimettilo in base o accendilo dal suo tasto."],
  wheel_trap: ["rosso", "Una ruota è bloccata", "Togli quello che la blocca e rimetti il robot per terra{poi}"],
  cannot_upgrade: ["ambra", "Aggiornamento non riuscito", "Riprova dall'app, con il robot in base e carico."],
  collision_stuck: ["rosso", "Il paraurti è bloccato", "Libera il paraurti davanti{poi}"],
  dust_station_full: ["ambra", "Base di svuotamento piena", "Cambia il sacchetto della base."],
  tile_error: ["ambra", "Errore di un sensore", "Pulisci i sensori sotto il robot con un panno asciutto."],
  lidar_speed_err: ["rosso", "Il laser non gira bene", "Controlla che la torretta del laser giri libera."],
  lidar_cover: ["rosso", "Il laser è coperto", "Togli quello che copre la torretta del laser."],
  lidar_point_err: ["ambra", "Il laser legge male", "Pulisci la torretta del laser con un panno asciutto."],
  front_wall_dirty: ["ambra", "Sensore davanti sporco", "Pulisci il sensore sul paraurti con un panno asciutto."],
  psd_dirty: ["ambra", "Sensore di distanza sporco", "Pulisci i sensori con un panno asciutto."],
  middle_sweep: ["rosso", "Spazzola centrale bloccata", "Togli capelli e fili dalla spazzola centrale{poi}"],
  side_sweep: ["rosso", "Spazzola laterale bloccata", "Libera la spazzola laterale{poi}"],
  fan_speed: ["ambra", "La ventola non va bene", "Svuota il contenitore e pulisci il filtro."],
  dustbox_out: ["ambra", "Contenitore della polvere tolto", "Rimettilo al suo posto."],
  dustbox_full: ["ambra", "Contenitore della polvere pieno", "Svuotalo e rimettilo{poi}"],
  no_dust_box: ["ambra", "Manca il contenitore della polvere", "Rimettilo al suo posto."],
  dustbox_fullout: ["ambra", "Contenitore pieno o tolto", "Controlla il contenitore della polvere."],
  trapped: ["rosso", "{nome} è bloccato", "Liberalo e appoggialo per terra{poi}"],
  pick_up: ["rosso", "{nome} è stato sollevato", "Rimettilo per terra{poi}"],
  no_dust_water_box: ["ambra", "Manca il serbatoio", "Rimetti il serbatoio al suo posto."],
  water_box_empty: ["ambra", "Serbatoio dell'acqua vuoto", "Riempilo per continuare a lavare."],
  forbid_area: ["ambra", "È in una zona vietata", "Spostalo fuori dalla zona vietata."],
  land_check: ["rosso", "Sensori anticaduta", "Pulisci i sensori sotto il robot e spostalo dal bordo del gradino."],
  findcharge_fail: ["ambra", "Non trova la base", "Portalo vicino alla base o mettilo sui contatti."],
  battery_err: ["rosso", "Batteria guasta", "Serve l'assistenza."],
  kit_wheel: ["rosso", "Modulo delle ruote guasto", "Serve l'assistenza."],
  kit_lidar: ["rosso", "Modulo del laser guasto", "Serve l'assistenza."],
  kit_water_pump: ["rosso", "Pompa dell'acqua guasta", "Serve l'assistenza."],
  sconosciuto: ["ambra", "{nome} segnala un avviso", "Il robot non dice quale: guarda l'app del robot."],
};

/**
 * Colore, titolo e cosa fare di un avviso; uno sconosciuto resta un avviso.
 * «poi» completa la frase con il tasto da premere (poiPerFase); senza, la frase finisce li'.
 */
export function avvisoInfo(etichetta, nome, poi = ".") {
  const voce = AVVISI[etichetta] || AVVISI.sconosciuto;
  const chi = nome || "Il robot";
  return { colore: voce[0], titolo: voce[1].replace("{nome}", chi), cosa: voce[2].replace("{poi}", poi), etichetta };
}

/** Il seguito di «cosa fare»: il tasto da premere dopo, solo se nella card c'e'. */
export function poiPerFase(f, vac) {
  if (!supporta(vac, FUNZIONE.START)) return ".";
  if (f === "pausa") return ", poi premi Riprendi.";
  if (f === "attesa") return ", poi premi Avvia pulizia.";
  return ".";
}

// Avvisi che col robot in base non hanno piu' senso: batteria scarica mentre si
// ricarica, «portalo alla base», «si sta spegnendo».
const SOLO_FUORI_BASE = new Set(["low_power", "poweroff", "findcharge_fail"]);

/**
 * Gli avvisi accesi. L'aspirapolvere porta quelli con un nome; un bit senza
 * nome lo dice il sensore «Avviso» (sconosciuto) o lo stato «error».
 */
export function avvisiAttivi(vac, sensoreAvviso) {
  if (!raggiungibile(vac)) return [];
  const tutti = Array.isArray(vac.attributes && vac.attributes.avvisi) ? [...vac.attributes.avvisi] : [];
  if (!tutti.length) {
    const sconosciuto = sensoreAvviso && sensoreAvviso.state === "sconosciuto";
    if (sconosciuto || vac.state === "error") tutti.push("sconosciuto");
  }
  return inBase(fase(vac)) ? tutti.filter((a) => !SOLO_FUORI_BASE.has(a)) : tutti;
}

/**
 * Fermo per un avviso: un avviso qualsiasi con il robot fermo fuori base, o
 * un avviso rosso anche se il robot dice che pulisce. Con un avviso ambra il
 * robot che pulisce o rientra continua: la card lo disegna al lavoro, con
 * l'avviso sotto.
 */
export function fermoPerAvviso(f, avvisi) {
  if (!avvisi || !avvisi.length || f === "spento" || inBase(f)) return false;
  if (f === "pausa" || f === "attesa") return true;
  return avvisi.some((a) => avvisoInfo(a).colore === "rosso");
}

/** Il colore della fase: ghiera e pastiglia. */
export function coloreFase(f, avvisi) {
  if (f === "spento") return "pale";
  if (fermoPerAvviso(f, avvisi)) {
    return avvisi.some((a) => avvisoInfo(a).colore === "rosso") ? "rosso" : "ambra";
  }
  if (f === "pulisce") return "blu";
  if (f === "pausa" || f === "rientra") return "ambra";
  if (f === "attesa") return "pale";
  return "verde";
}

/** La pastiglia in alto a sinistra: testo e colore. */
export function pastiglia(f, grezzo, avvisi) {
  if (f === "spento") return { testo: "Non raggiungibile", colore: "" };
  if (fermoPerAvviso(f, avvisi)) return { testo: "Fermo \u00B7 serve aiuto", colore: coloreFase(f, avvisi) };
  const dettaglio = DETTAGLIO_STATO[grezzo];
  switch (f) {
    case "pulisce": return { testo: dettaglio || "Pulizia in corso", colore: "blu" };
    case "pausa": return { testo: "In pausa", colore: "ambra" };
    case "rientra": return { testo: dettaglio || "Torna alla base", colore: "ambra" };
    case "carica": return { testo: "In base \u00B7 in carica", colore: "verde" };
    case "completa": return { testo: "In base", colore: "verde" };
    default: return { testo: dettaglio || "In attesa", colore: "" };
  }
}

/** Un tempo nell'unita' dichiarata, in minuti (senza unita': minuti). */
export function inMinuti(valore, unita) {
  const n = numero(valore);
  if (n === null) return null;
  const u = String(unita || "min").trim().toLowerCase();
  // HA ammette per le durate anche ms e μs (l'utente puo' sceglierle per il sensore)
  if (u === "ms") return n / 60000;
  if (["\u03BCs", "\u00B5s", "us"].includes(u)) return n / 60000000;
  if (["s", "sec", "second", "seconds"].includes(u)) return n / 60;
  if (["h", "hour", "hours"].includes(u)) return n * 60;
  if (["d", "day", "days"].includes(u)) return n * 1440;
  return n;
}

/** I comandi grandi per la fase: [{azione, testo, icona, classe}]. */
export function comandi(f, vac) {
  const pausa = { azione: "pausa", testo: "Pausa", icona: "mdi:pause", classe: "ambra", bit: FUNZIONE.PAUSE };
  const base = { azione: "base", testo: "Alla base", icona: "mdi:home-import-outline", classe: "base", bit: FUNZIONE.RETURN_HOME };
  const avvia = { azione: "avvia", testo: "Avvia pulizia", icona: "mdi:play", classe: "verde", bit: FUNZIONE.START };
  let elenco;
  switch (f) {
    case "pulisce": elenco = [pausa, base]; break;
    case "pausa": elenco = [{ ...avvia, testo: "Riprendi" }, base]; break;
    case "rientra": elenco = [{ ...pausa, testo: "Ferma" }, { ...avvia, testo: "Pulisci ancora" }]; break;
    case "attesa": elenco = [avvia, base]; break;
    default: elenco = [avvia];
  }
  // spento: si mostra «Avvia» disattivato, come segnaposto; altrimenti solo cio' che il robot sa fare
  const utili = f === "spento" ? elenco : elenco.filter((c) => supporta(vac, c.bit));
  return utili.map((c) => ({ azione: c.azione, testo: c.testo, icona: c.icona, classe: c.classe }));
}

/** Un ricambio come lo mostra la card. */
export function ricambioVista(stato, inConferma) {
  const pc = valido(stato) ? numero(stato) : null;
  const a = (stato && stato.attributes) || {};
  const minuti = numero(a.minuti_residui);
  const giorni = numero(a.giorni_stimati);
  const ore = minuti === null ? null : Math.round(minuti / 60);
  const basso = pc !== null && pc <= 10;
  let testo;
  if (inConferma) testo = "Tocca ancora per azzerarlo: fallo solo dopo averlo cambiato";
  else if (pc === null) testo = "Nessun dato dal robot";
  else if (basso && minuti !== null && minuti < 60) testo = "Da cambiare subito";
  else if (basso) testo = ore === null ? "Da cambiare" : `Da cambiare: ancora ${ore} ${ore === 1 ? "ora" : "ore"} di lavoro`;
  else if (giorni !== null) testo = `Al ritmo di adesso, ${durataStimata(giorni)}`;
  else if (ore !== null) testo = `Ancora ${ore} ore di lavoro \u00B7 la stima dopo qualche giorno d'uso`;
  else testo = "";
  return { pc, basso, testo };
}

/** «circa 9 giorni», «circa 4 mesi», «a giorni». */
export function durataStimata(giorni) {
  const g = Math.round(giorni);
  if (g <= 1) return "da cambiare a giorni";
  if (g > 60) return `circa ${Math.round(g / 30)} mesi`;
  return `circa ${g} giorni`;
}

/**
 * Superficie e minuti della pulizia in corso. Dai sensori, con l'unita' che
 * mostrano (l'utente puo' cambiarla, e con le unita' US l'area e' in ft²);
 * senza sensori, dagli attributi dell'aspirapolvere, nelle unita' del robot.
 */
export function puliziaInCorso(vac, sensoreArea, sensoreTempo) {
  const a = (vac && vac.attributes) || {};
  let area = numero(a.area_pulizia);
  let unitaArea = "m²";
  if (valido(sensoreArea)) {
    area = numero(sensoreArea);
    unitaArea = (sensoreArea.attributes && sensoreArea.attributes.unit_of_measurement) || unitaArea;
  }
  let minuti = numero(a.tempo_pulizia);
  if (valido(sensoreTempo)) minuti = inMinuti(sensoreTempo, sensoreTempo.attributes && sensoreTempo.attributes.unit_of_measurement);
  return { area, unitaArea, minuti: minuti === null ? null : Math.round(minuti) };
}

/** Media per pulizia dai totali: {area, minuti} o null. */
export function mediaPulizia(pulizie, area, tempo) {
  const n = numero(pulizie);
  if (!n || n <= 0) return null;
  const mq = numero(area);
  const unita = tempo && tempo.attributes ? tempo.attributes.unit_of_measurement : null;
  const minuti = inMinuti(tempo, unita);
  return {
    area: mq === null ? null : Math.round(mq / n),
    minuti: minuti === null ? null : Math.round(minuti / n),
  };
}

/**
 * Le entita' sorelle dell'aspirapolvere: stesso dispositivo, piattaforma
 * nexus_robot, per «dominio.chiave_di_traduzione» (sensor.ricambio_filtro...).
 */
export function trovaEntita(hass, vacId) {
  const registro = (hass && hass.entities) || {};
  const vac = registro[vacId];
  const trovate = {};
  if (!vac || !vac.device_id) return trovate;
  Object.entries(registro).forEach(([id, e]) => {
    if (!e || e.device_id !== vac.device_id || e.platform !== DOMINIO || !e.translation_key) return;
    const chiave = `${id.split(".")[0]}.${e.translation_key}`;
    if (!trovate[chiave]) trovate[chiave] = id;
  });
  return trovate;
}

/** Il primo aspirapolvere di Nexus Robot Vacuum, per la card appena aggiunta. */
export function trovaAspirapolvere(hass) {
  const registro = (hass && hass.entities) || {};
  const dalRegistro = Object.keys(registro).find((id) => id.startsWith("vacuum.") && registro[id].platform === DOMINIO);
  if (dalRegistro) return dalRegistro;
  const stati = (hass && hass.states) || {};
  return Object.keys(stati).find((id) => id.startsWith("vacuum.") && stati[id].attributes && "stato_robot" in stati[id].attributes) || "";
}

// Aspirazione e acqua: le parole della card per i valori del robot.
const VELOCITA = { closed: "Spenta", quiet: "Silenziosa", gentle: "Delicata", low: "Bassa", normal: "Normale", standard: "Normale", strong: "Forte", high: "Alta", max: "Massima", turbo: "Turbo" };
const ACQUA = { closed: "Chiusa", low: "Bassa", middle: "Media", high: "Alta" };
const ACQUA_LUNGA = { closed: "chiusa", low: "bassa", middle: "media", high: "alta" };
const parolaCapitale = (v) => { const t = String(v || "").replace(/_/g, " "); return t.charAt(0).toUpperCase() + t.slice(1); };
export const etichettaVelocita = (v) => VELOCITA[v] || parolaCapitale(v);
export const etichettaAcqua = (v) => ACQUA[v] || parolaCapitale(v);
const parolaAcqua = (v) => ACQUA_LUNGA[v] || String(v || "").replace(/_/g, " ");

const RICAMBI = [
  { chiave: "filtro", icona: "mdi:air-filter", nome: "Filtro", azzerato: "azzerato" },
  { chiave: "spazzola_laterale", icona: "mdi:broom", nome: "Spazzola laterale", azzerato: "azzerata" },
  { chiave: "spazzola_centrale", icona: "mdi:rotate-orbit", nome: "Spazzola centrale", azzerato: "azzerata" },
  { chiave: "panno", icona: "mdi:water-outline", nome: "Panno", azzerato: "azzerato" },
];

/** «da poco», «da 5 minuti», «da 2 ore». */
export function daQuanto(quando, ora) {
  const t = Date.parse(quando);
  if (!Number.isFinite(t)) return "";
  const minuti = Math.floor((ora - t) / 60000);
  if (minuti < 1) return "da poco";
  if (minuti < 60) return `da ${minuti} ${minuti === 1 ? "minuto" : "minuti"}`;
  const ore = Math.floor(minuti / 60);
  return `da ${ore} ${ore === 1 ? "ora" : "ore"}`;
}

/** «oggi alle 9:12», «ieri alle 23:05», «26 dicembre». */
export function quandoGiorno(quando, ora, lingua) {
  const t = Date.parse(quando);
  if (!Number.isFinite(t)) return "";
  const d = new Date(t);
  const oggi = new Date(ora);
  const giorni = Math.round((new Date(oggi.getFullYear(), oggi.getMonth(), oggi.getDate()) - new Date(d.getFullYear(), d.getMonth(), d.getDate())) / 86400000);
  const lang = lingua || "it";
  let orario;
  try {
    orario = d.toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" });
  } catch (_e) {
    orario = `${d.getHours()}:${String(d.getMinutes()).padStart(2, "0")}`;
  }
  if (giorni === 0) return `oggi alle ${orario}`;
  if (giorni === 1) return `ieri alle ${orario}`;
  try {
    return d.toLocaleDateString(lang, { day: "numeric", month: "long" });
  } catch (_e) {
    return d.toDateString();
  }
}

/** «Non risponde dalle 05:49», «... da ieri alle 21:40», «... dal 26 dicembre», «... dall'8 dicembre». */
export function nonRispondeDa(quando, ora, lingua) {
  const giorno = quandoGiorno(quando, ora, lingua);
  if (!giorno) return "Non risponde in rete locale";
  if (giorno.startsWith("oggi alle ")) return `Non risponde dalle ${giorno.slice(10)}`;
  if (giorno.startsWith("ieri")) return `Non risponde da ${giorno}`;
  // l'1, l'8 e l'11 vogliono l'apostrofo: dall'8 dicembre
  return /^(1|8|11)\s/.test(giorno) ? `Non risponde dall'${giorno}` : `Non risponde dal ${giorno}`;
}

// -----------------------------------------------------------------------------
// Disegno del robot
// -----------------------------------------------------------------------------
let contatoreDisegni = 0;
const R_GHIERA = 104;
const C_GHIERA = 2 * Math.PI * R_GHIERA;

/** Il robot visto dall'alto, con le spazzole sotto la scocca. */
function disegnoRobot() {
  const n = (contatoreDisegni += 1);
  const id = (nome) => `nr${n}-${nome}`;
  // Tre bracci per spazzola, ognuno un ciuffo di setole a ventaglio.
  const spazzola = (x, y, lato) => `<g class="spazzola ${lato}">${
    [0, 120, 240].map((a) => [-7, 0, 7].map((d) => {
      const t = ((a + d) * Math.PI) / 180;
      return `<line x1="${x}" y1="${y}" x2="${(x + 27 * Math.cos(t)).toFixed(1)}" y2="${(y + 27 * Math.sin(t)).toFixed(1)}" class="setola"/>`;
    }).join("")).join("")
  }</g>`;
  // Pavimento a listoni che scorre verso il basso: il robot avanza.
  let listoni = "";
  for (let y = -30; y <= 270; y += 30) {
    listoni += `<line x1="0" y1="${y}" x2="240" y2="${y}"/>`;
    const off = ((y / 30) % 2 + 2) % 2 ? 40 : 100;
    listoni += `<line x1="${off}" y1="${y}" x2="${off}" y2="${y + 30}"/><line x1="${off + 120}" y1="${y}" x2="${off + 120}" y2="${y + 30}"/>`;
  }
  return `<svg viewBox="0 0 240 240" aria-hidden="true" focusable="false">
    <defs>
      <radialGradient id="${id("corpo")}" cx="40%" cy="30%" r="75%"><stop offset="0" class="corpo1"/><stop offset="1" class="corpo2"/></radialGradient>
      <clipPath id="${id("dentro")}"><circle cx="120" cy="120" r="98"/></clipPath>
      <radialGradient id="${id("sfuma")}" cx="50%" cy="50%" r="50%"><stop offset=".6" stop-color="#fff" stop-opacity="1"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></radialGradient>
      <mask id="${id("bordo")}"><circle cx="120" cy="120" r="98" fill="url(#${id("sfuma")})"/></mask>
    </defs>
    <g clip-path="url(#${id("dentro")})" mask="url(#${id("bordo")})"><g class="pavimento">${listoni}</g></g>
    <circle class="fondo-ghiera" cx="120" cy="120" r="${R_GHIERA}" fill="none" stroke-width="9"/>
    <circle class="arco" cx="120" cy="120" r="${R_GHIERA}" fill="none" stroke-width="9" stroke-linecap="round" stroke-dasharray="0 ${C_GHIERA.toFixed(1)}" transform="rotate(-90 120 120)"/>
    ${spazzola(83.3, 67.6, "sx")}${spazzola(156.7, 67.6, "dx")}
    <circle cx="120" cy="124" r="74" fill="#000" opacity=".10"/>
    <circle class="scocca" cx="120" cy="120" r="74" fill="url(#${id("corpo")})" stroke-width="1.5"/>
    <path class="fascia" d="M52.9 88.7A74 74 0 0 1 187.1 88.7" fill="none" stroke-width="7" stroke-linecap="round" opacity=".55"/>
    <circle class="torretta" cx="120" cy="78" r="15"/><circle class="torretta-dentro" cx="120" cy="78" r="9.5"/>
    <g class="laser"><circle class="punto-laser" cx="120" cy="68.5" r="2.4"/></g>
  </svg>`;
}

// -----------------------------------------------------------------------------
// Stile
// -----------------------------------------------------------------------------
const STILE = `
:host{display:block}
ha-card{overflow:hidden;height:100%}
.c{position:relative;container-type:inline-size;padding-bottom:16px;
  --verde:#2e9e6b;--ambra:#e39b32;--rosso:#de4a51;--blu:#2f7fd8;
  --verde-t:#1f7a51;--ambra-t:#9a6312;--rosso-t:#b8323a;--blu-t:#1d5fa8;
  --corpo1:#ffffff;--corpo2:#d5dce4;--fascia:#aeb8c3;
  --ink:var(--primary-text-color,#1f2933);--mute:var(--secondary-text-color,#56616f);
  --line:var(--divider-color,#e1e6ec);--card:var(--ha-card-background,var(--card-background-color,#fff));
  --pale:color-mix(in srgb,var(--mute) 72%,transparent);--soft:color-mix(in srgb,var(--ink) 5%,var(--card));
  color:var(--ink)}
.c.scuro{--verde-t:#5cc996;--ambra-t:#f0b85e;--rosso-t:#f07b80;--blu-t:#7db6f0;--corpo1:#3a4552;--corpo2:#1d242c;--fascia:#11161c}
*{box-sizing:border-box;min-width:0}
ha-icon{--mdc-icon-size:20px;display:inline-flex;flex:none}
button{font:inherit;color:inherit;-webkit-tap-highlight-color:transparent}
button:focus-visible,summary:focus-visible{outline:3px solid var(--blu);outline-offset:2px}
.testa{display:flex;align-items:center;gap:10px;padding:14px 16px 6px}
.testa h3{margin:0;font-size:20px;font-weight:500;flex:1;line-height:1.25;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.sc{display:inline-flex;align-items:center;gap:6px;font-size:12px;color:var(--mute);white-space:nowrap}
.sc i{width:8px;height:8px;border-radius:50%;background:var(--pale);display:inline-block}
.sc.on i{background:var(--verde)}
.scena{position:relative;margin:4px 16px 0;background:var(--soft);border:1px solid var(--line);border-radius:14px;padding:12px 10px 10px;display:grid;justify-items:center}
.pill{position:absolute;top:10px;left:12px;z-index:1;padding:4px 10px;border-radius:999px;font-size:13px;font-weight:600;background:color-mix(in srgb,var(--mute) 12%,transparent);color:var(--mute);max-width:calc(100% - 24px);overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.pill.blu{background:color-mix(in srgb,var(--blu) 14%,transparent);color:var(--blu-t)}
.pill.ambra{background:color-mix(in srgb,var(--ambra) 16%,transparent);color:var(--ambra-t)}
.pill.verde{background:color-mix(in srgb,var(--verde) 15%,transparent);color:var(--verde-t)}
.pill.rosso{background:color-mix(in srgb,var(--rosso) 15%,transparent);color:var(--rosso-t)}
.robot{position:relative;width:min(230px,62%);aspect-ratio:1}
.robot svg{display:block;width:100%;height:100%}
.centro{position:absolute;inset:0;display:grid;place-content:center;justify-items:center;text-align:center;pointer-events:none;padding-top:26px}
.centro b{font-size:clamp(28px,8cqi,38px);line-height:1;font-weight:700;font-variant-numeric:tabular-nums}
.centro b small{font-size:16px;font-weight:500;margin-left:2px}
.centro span{font-size:13px;color:var(--mute);margin-top:4px;white-space:nowrap}
.centro ha-icon{--mdc-icon-size:34px;color:var(--mute)}
.spento .robot{opacity:.5;filter:grayscale(1)}
.corpo1{stop-color:var(--corpo1)}.corpo2{stop-color:var(--corpo2)}
.scocca{stroke:var(--line)}
.fascia{stroke:var(--fascia)}
.torretta{fill:var(--fascia)}.torretta-dentro{fill:var(--corpo2)}
.punto-laser{fill:transparent}
.lavora .punto-laser{fill:var(--rosso)}
.fondo-ghiera{stroke:color-mix(in srgb,var(--mute) 18%,transparent)}
.arco{stroke:var(--verde);transition:stroke-dasharray .6s,stroke .3s}
.arco.blu{stroke:var(--blu)}.arco.ambra{stroke:var(--ambra)}.arco.rosso{stroke:var(--rosso)}.arco.pale{stroke:var(--pale)}
.setola{stroke:var(--mute);stroke-width:1.4;stroke-linecap:round;opacity:.85}
.pavimento{stroke:color-mix(in srgb,var(--mute) 34%,transparent);stroke-width:1.3;opacity:0;transition:opacity .4s}
.spazzola{transform-box:view-box}
.spazzola.sx{transform-origin:83.3px 67.6px}
.spazzola.dx{transform-origin:156.7px 67.6px}
.laser{transform-box:view-box;transform-origin:120px 78px}
/* la sinistra gira in senso orario, la destra al contrario: tirano lo sporco verso il centro */
.lavora .spazzola{animation:gira .55s linear infinite}
.lavora .spazzola.dx{animation-direction:reverse}
.lavora .laser{animation:gira 1.4s linear infinite}
.lavora .pavimento{opacity:1;animation:avanza 1.6s linear infinite}
.lavora.rientra .pavimento{animation-duration:1s}
.carica .arco{animation:respira 2.4s ease-in-out infinite}
@keyframes gira{to{transform:rotate(360deg)}}
@keyframes avanza{to{transform:translateY(30px)}}
@keyframes respira{50%{opacity:.45}}
.senza-moto .spazzola,.senza-moto .laser,.senza-moto .pavimento,.senza-moto .arco{animation:none!important}
@media (prefers-reduced-motion:reduce){.spazzola,.laser,.pavimento,.arco{animation:none!important}}
.sotto{font-size:13px;color:var(--mute);margin-top:6px;text-align:center;min-height:20px}
.banner{margin:10px 16px 0;padding:10px 12px;border-radius:10px;font-size:14px;line-height:1.4;display:flex;gap:10px;align-items:flex-start}
.banner b{display:block;font-weight:600}
.banner.ambra{background:color-mix(in srgb,var(--ambra) 14%,var(--card));color:var(--ambra-t)}
.banner.rosso{background:color-mix(in srgb,var(--rosso) 13%,var(--card));color:var(--rosso-t)}
.banner.grigio{background:var(--soft);color:var(--mute)}
.banner + .banner{margin-top:6px}
.blocco{margin:12px 16px 0}
.cap{font-size:11px;font-weight:700;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);margin-bottom:6px;display:flex;justify-content:space-between;gap:8px}
.cap span{font-weight:500;letter-spacing:0;text-transform:none;text-align:right}
.cmd{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:14px 16px 0}
.cmd button{border:0;border-radius:14px;min-height:54px;font-size:16px;font-weight:700;display:flex;align-items:center;justify-content:center;gap:8px;cursor:pointer;padding:0 10px}
.cmd ha-icon{--mdc-icon-size:22px}
.cmd .verde{background:var(--verde);color:#fff;box-shadow:0 2px 6px rgba(46,158,107,.35)}
.cmd .ambra{background:var(--ambra);color:#fff}
.cmd .base{background:var(--card);color:var(--blu-t);border:1.5px solid var(--blu)}
.cmd button:disabled{background:var(--soft);color:var(--pale);box-shadow:none;border:1px solid var(--line);cursor:not-allowed}
.cmd .largo{grid-column:1/-1}
.piccoli{display:flex;gap:8px;margin:8px 16px 0}
.piccoli button{font-size:14px;flex:1;min-height:40px;border-radius:10px;border:1px solid var(--line);background:var(--soft);cursor:pointer;display:flex;align-items:center;justify-content:center;gap:6px}
.piccoli ha-icon{--mdc-icon-size:18px;color:var(--mute)}
.piccoli button:disabled{color:var(--pale);cursor:not-allowed}
.attesa{opacity:.6;cursor:progress!important}
.riscontro{margin:4px 16px 0;min-height:18px;font-size:13px;line-height:18px;color:var(--mute)}
.riscontro + [data-s="opz"] > .blocco{margin-top:6px}
.riscontro.errore{color:var(--rosso-t)}
.opz{display:grid;gap:8px;grid-template-columns:minmax(0,1.7fr) minmax(0,1.4fr) minmax(0,1fr)}
.opz.n2{grid-template-columns:repeat(2,minmax(0,1fr))}
.opz.n1{grid-template-columns:minmax(0,1fr)}
/* acqua con 4 valori: aspirazione e acqua a meta' ciascuna, non disturbare sotto, in riga */
.opz.q4{grid-template-columns:repeat(2,minmax(0,1fr))}
.opz.q4 .riq.dnd,.opz.n3.q4 .riq.dnd{grid-column:1/-1}
.opz.q4 .riq.dnd,.opz.n1 .riq.dnd{display:flex;align-items:center;gap:10px}
.opz.q4 .riq.dnd .t,.opz.n1 .riq.dnd .t{flex:1;font-size:14px;color:var(--ink)}
.opz.q4 .riq.dnd .n,.opz.n1 .riq.dnd .n{order:-1;display:none}
.riq{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:8px 10px;display:grid;gap:6px;align-content:start}
.riq .t{font-size:12px;color:var(--mute);white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.seg{display:grid;grid-template-columns:repeat(var(--n,3),minmax(0,1fr));background:var(--soft);border-radius:9px;padding:2px}
.seg button{font-size:13px;border:0;background:none;color:var(--mute);border-radius:7px;min-height:34px;cursor:pointer;padding:0 2px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.seg button.on{background:var(--card);color:var(--ink);font-weight:600;box-shadow:0 1px 2px rgba(0,0,0,.15)}
.seg button:disabled{cursor:not-allowed}
.sw{justify-self:start;width:46px;height:28px;border-radius:14px;border:0;background:color-mix(in srgb,var(--mute) 30%,transparent);position:relative;cursor:pointer;padding:0}
.sw::after{content:"";position:absolute;top:3px;left:3px;width:22px;height:22px;border-radius:50%;background:#fff;box-shadow:0 1px 3px rgba(0,0,0,.3);transition:left .15s}
.sw.on{background:var(--verde)}
.sw.on::after{left:21px}
.sw:disabled{cursor:not-allowed;opacity:.6}
/* valore non noto: la levetta sta in mezzo, ne' accesa ne' spenta */
.sw.ignoto{background:color-mix(in srgb,var(--mute) 16%,transparent)}
.sw.ignoto::after{left:12px;box-shadow:none;opacity:.7}
.riq .n{font-size:12px;color:var(--pale);white-space:nowrap}
.ricambi{display:grid;gap:6px}
.ric{display:grid;grid-template-columns:26px minmax(0,1fr) auto;align-items:center;gap:4px 10px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px 10px;text-align:left;cursor:pointer;width:100%}
.ric > ha-icon{color:var(--mute);grid-row:span 2}
.ric b{font-size:14px;font-weight:500}
.ric .pc{font-size:14px;font-weight:600;font-variant-numeric:tabular-nums;text-align:right}
.ric .barra{grid-column:2/4;height:6px;border-radius:3px;background:color-mix(in srgb,var(--mute) 18%,transparent);overflow:hidden}
.ric .barra i{display:block;height:100%;border-radius:3px;background:var(--verde);transition:width .4s}
.ric.basso .barra i{background:var(--ambra)}
.ric.basso .pc{color:var(--ambra-t)}
.ric .st{grid-column:2/4;font-size:12px;color:var(--mute)}
.ric.conferma{border-color:var(--ambra);background:color-mix(in srgb,var(--ambra) 8%,var(--card))}
.ric.conferma .st{color:var(--ambra-t)}
.info{display:grid;grid-template-columns:repeat(var(--n,3),minmax(0,1fr));gap:8px;margin:12px 16px 0}
.info .riq{cursor:pointer;text-align:left}
.info .v{font-size:15px;font-weight:500;display:flex;align-items:center;gap:6px;white-space:nowrap;overflow:hidden}
.info .v ha-icon{color:var(--pale)}
details.imp{margin:12px 16px 0;background:var(--card);border:1px solid var(--line);border-radius:14px}
details.imp[hidden]{display:none}
details.storici .nota{padding:0 14px 8px;font-size:12px;color:var(--mute)}
details.storici .info{margin:0 14px 12px}
details.storici .info + .righe{margin-top:-4px}
details.imp summary{list-style:none;cursor:pointer;padding:12px 14px;font-size:13px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--mute);display:flex;align-items:center;gap:8px;border-radius:14px}
details.imp summary::-webkit-details-marker{display:none}
details.imp summary .freccia{margin-left:auto;transition:transform .2s}
details.imp[open] summary .freccia{transform:rotate(180deg)}
.righe{padding:0 14px 8px}
.riga{display:flex;align-items:center;justify-content:space-between;gap:10px;padding:9px 0;border:0;border-top:1px solid var(--line);font-size:14px;width:100%;background:none;text-align:left}
button.riga{cursor:pointer}
.riga span:last-child{color:var(--mute);white-space:nowrap}
.avviso-card{padding:16px;font-size:14px;color:var(--mute)}
@container (max-width:440px){
  /* stretta: la pastiglia sta sopra il robot, non sulla ghiera */
  .scena{padding-top:40px}
  .robot{width:min(230px,70%)}
  .opz{grid-template-columns:minmax(0,1fr) minmax(0,1fr)}
  .opz.n3 .riq.dnd{grid-column:1/-1;display:flex;align-items:center;gap:10px}
  .opz.n3 .riq.dnd .t{flex:1;font-size:14px;color:var(--ink)}
  .opz.n3 .riq.dnd .n{display:none}
  /* stretta e con 4 valori d'acqua: una riga ciascuno, i nomi interi */
  .opz.a4{grid-template-columns:minmax(0,1fr)}
  .opz.a4 .riq.dnd{grid-column:1/-1;display:flex;align-items:center;gap:10px}
  .opz.a4 .riq.dnd .t{flex:1;font-size:14px;color:var(--ink)}
  .opz.a4 .riq.dnd .n{display:none}
  .info .v{font-size:14px}
  /* nella tendina i riquadri sono piu' stretti: via le icone, resta il numero intero */
  details.storici .info .v ha-icon{display:none}
}
`;

// -----------------------------------------------------------------------------
// La card
// -----------------------------------------------------------------------------
const icona = (nome) => `<ha-icon icon="${testoSicuro(nome)}"></ha-icon>`;

class NexusRobotCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._sezioni = {};
    this._occupato = new Set();
    this._messaggio = null;
    this._conferma = null;
    this._timer = {};
    this._registro = null;
    this._sorelle = {};
  }

  static getConfigElement() {
    return document.createElement("nexus-robot-card-editor");
  }

  static getStubConfig(hass) {
    return { entity: trovaAspirapolvere(hass) };
  }

  setConfig(config) {
    if (!config || !config.entity) throw new Error(`Indica l'aspirapolvere di ${NOME_INTEGRAZIONE}`);
    if (!String(config.entity).startsWith("vacuum.")) throw new Error("L'entità deve essere un aspirapolvere (vacuum.*)");
    this._config = { ...config };
    this._costruita = false;
    this._registro = null;
    this.shadowRoot.innerHTML = "";
    if (this._hass) this._aggiorna();
  }

  set hass(hass) {
    this._hass = hass;
    this._aggiorna();
  }

  getCardSize() {
    return 13;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  connectedCallback() {
    // I testi «ferma da 3 minuti» e «non risponde da» invecchiano anche se in casa
    // non cambia niente: si rinfrescano ogni mezzo minuto, solo a card attaccata.
    if (!this._orologio) this._orologio = setInterval(() => this._aggiorna(), 30000);
    this._aggiorna();
  }

  disconnectedCallback() {
    if (this._orologio) clearInterval(this._orologio);
    this._orologio = null;
  }

  // -- dati ------------------------------------------------------------------
  _vac() {
    return this._hass && this._config ? this._hass.states[this._config.entity] : null;
  }

  _entita(chiave) {
    if (!this._hass) return null;
    // il registro cambia di rado: le sorelle si ricalcolano solo allora
    if (this._registro !== this._hass.entities) {
      this._registro = this._hass.entities;
      this._sorelle = trovaEntita(this._hass, this._config.entity);
    }
    return this._sorelle[chiave] || null;
  }

  _stato(chiave) {
    const id = this._entita(chiave);
    return id && this._hass ? this._hass.states[id] || null : null;
  }

  _nome() {
    const vac = this._vac();
    const reg = this._hass && this._hass.entities ? this._hass.entities[this._config.entity] : null;
    const dispositivo = reg && reg.device_id && this._hass.devices ? this._hass.devices[reg.device_id] : null;
    if (dispositivo && (dispositivo.name_by_user || dispositivo.name)) return dispositivo.name_by_user || dispositivo.name;
    return (vac && vac.attributes && vac.attributes.friendly_name) || "Robot";
  }

  _titolo() {
    if (this._config.title !== undefined && this._config.title !== null) return String(this._config.title);
    return this._nome();
  }

  _lingua() {
    return (this._hass && this._hass.locale && this._hass.locale.language) || "it";
  }

  _num(valore, decimali = 0) {
    try {
      return Number(valore).toLocaleString(this._lingua(), { maximumFractionDigits: decimali });
    } catch (_e) {
      return String(valore);
    }
  }

  _formatta(stato) {
    if (!stato) return "\u2014";
    if (typeof this._hass.formatEntityState === "function") {
      try {
        return this._hass.formatEntityState(stato);
      } catch (_e) {
        /* si continua col ripiego */
      }
    }
    if (!valido(stato)) return "\u2014";
    const unita = stato.attributes && stato.attributes.unit_of_measurement;
    return unita ? `${stato.state} ${unita}` : String(stato.state);
  }

  // -- costruzione -----------------------------------------------------------
  _costruisci() {
    this.shadowRoot.innerHTML = `<style>${STILE}</style>
      <ha-card>
        <div class="c">
          <div class="testa" data-s="testa"></div>
          <div class="scena">
            <span class="pill" data-s="pill"></span>
            <div class="robot">${disegnoRobot()}<div class="centro" data-s="centro"></div></div>
            <div class="sotto" data-s="sotto"></div>
          </div>
          <div data-s="banner"></div>
          <div class="cmd" data-s="cmd"></div>
          <div class="piccoli" data-s="piccoli"></div>
          <div class="riscontro" data-s="riscontro" role="status" aria-live="polite"></div>
          <div data-s="opz"></div>
          <div data-s="ricambi"></div>
          <details class="imp storici">
            <summary><ha-icon icon="mdi:history"></ha-icon>Dati storici<ha-icon class="freccia" icon="mdi:chevron-down"></ha-icon></summary>
            <div data-s="info"></div>
          </details>
          <details class="imp">
            <summary><ha-icon icon="mdi:tune-variant"></ha-icon>Impostazioni e diagnostica<ha-icon class="freccia" icon="mdi:chevron-down"></ha-icon></summary>
            <div class="righe" data-s="righe"></div>
          </details>
        </div>
      </ha-card>`;
    const radice = this.shadowRoot;
    this._c = radice.querySelector(".c");
    this._scena = radice.querySelector(".scena");
    this._arco = radice.querySelector(".arco");
    this._storici = radice.querySelector("details.storici");
    this._sezioni = {};
    radice.querySelectorAll("[data-s]").forEach((nodo) => { this._sezioni[nodo.dataset.s] = { nodo, html: null }; });
    this._c.addEventListener("click", (evento) => this._clic(evento));
    this._costruita = true;
  }

  _scrivi(sezione, html) {
    const s = this._sezioni[sezione];
    if (!s || s.html === html) return;
    // Chi usa la tastiera non deve perdere il punto: se il tasto col focus sta
    // nella sezione riscritta, il focus torna sul tasto equivalente.
    const firma = (n) => ["a", "v", "apri"].map((k) => n.dataset[k] || "").join("|");
    const attivo = this.shadowRoot.activeElement;
    const tenere = attivo && attivo.dataset && s.nodo.contains(attivo) ? firma(attivo) : null;
    s.html = html;
    s.nodo.innerHTML = html;
    if (tenere !== null && tenere !== "||") {
      const uguale = [...s.nodo.querySelectorAll("button")].find((n) => firma(n) === tenere);
      if (uguale) uguale.focus({ preventScroll: true });
    }
  }

  _avvisoCard(testo) {
    this._costruita = false;
    this.shadowRoot.innerHTML = `<style>${STILE}</style><ha-card><div class="avviso-card">${testoSicuro(testo)}</div></ha-card>`;
  }

  // -- aggiornamento ---------------------------------------------------------
  _aggiorna() {
    if (!this._config || !this._hass) return;
    const vac = this._vac();
    if (!vac) {
      this._avvisoCard(`${this._config.entity} non esiste: controlla l'integrazione ${NOME_INTEGRAZIONE}.`);
      return;
    }
    if (!this._costruita) this._costruisci();
    try {
      this._disegna(vac);
    } catch (errore) {
      console.error(`${NOME_INTEGRAZIONE}: card non aggiornata`, errore);
    }
  }

  _disegna(vac) {
    const ora = Date.now();
    const f = fase(vac);
    const a = vac.attributes || {};
    const grezzo = String(a.stato_robot || "");
    const avvisi = avvisiAttivi(vac, this._stato("sensor.avviso"));
    const colore = coloreFase(f, avvisi);
    const online = f !== "spento";
    const bat = online ? numero(a.batteria) : null;
    const nome = this._nome();
    const lavora = online && (f === "pulisce" || f === "rientra") && !fermoPerAvviso(f, avvisi);

    // scena: classi, ghiera e punto laser sul disegno che resta (le animazioni non ripartono)
    this._c.classList.toggle("scuro", Boolean(this._hass.themes && this._hass.themes.darkMode));
    this._c.classList.toggle("senza-moto", this._config.animazioni === false);
    this._scena.classList.toggle("spento", !online);
    this._scena.classList.toggle("lavora", lavora);
    this._scena.classList.toggle("rientra", lavora && f === "rientra");
    this._scena.classList.toggle("carica", online && f === "carica");
    const tratto = bat === null ? 0 : (C_GHIERA * Math.max(0, Math.min(100, bat))) / 100;
    const dash = `${tratto.toFixed(1)} ${C_GHIERA.toFixed(1)}`;
    if (this._arco.getAttribute("stroke-dasharray") !== dash) this._arco.setAttribute("stroke-dasharray", dash);
    this._arco.setAttribute("class", `arco ${colore}`);
    this._arco.style.opacity = tratto > 0 ? "" : "0";

    this._scrivi("testa", `<h3>${testoSicuro(this._titolo())}</h3><span class="sc ${online ? "on" : ""}"><i></i>${online ? "In rete locale" : "Non raggiungibile"}</span>`);

    const p = pastiglia(f, grezzo, avvisi);
    const pill = this._sezioni.pill;
    if (pill && pill.html !== `${p.testo}|${p.colore}`) {
      pill.html = `${p.testo}|${p.colore}`;
      pill.nodo.className = `pill ${p.colore}`;
      pill.nodo.textContent = p.testo;
    }

    this._scrivi("centro", this._centro(f, vac, bat));
    this._scrivi("sotto", testoSicuro(this._sotto(f, vac, ora)));
    this._scrivi("banner", this._banner(f, avvisi, nome, vac));
    this._scrivi("cmd", this._comandi(f, vac));
    this._scrivi("piccoli", this._piccoli(f, vac));
    this._scrivi("riscontro", this._messaggio ? testoSicuro(this._messaggio.testo) : "");
    this._sezioni.riscontro.nodo.classList.toggle("errore", Boolean(this._messaggio && this._messaggio.errore));
    this._scrivi("opz", this._opzioni(f, vac));
    this._scrivi("ricambi", this._ricambi(online));
    const storici = this._info();
    this._scrivi("info", storici);
    // senza totali (robot che non li manda) la tendina non c'e'
    this._storici.hidden = !storici;
    this._scrivi("righe", this._righe(online, ora));
  }

  _pulizia(vac) {
    return puliziaInCorso(vac, this._stato("sensor.area_pulizia"), this._stato("sensor.tempo_pulizia"));
  }

  _centro(f, vac, bat) {
    const batTesto = bat === null ? "\u2014" : this._num(bat);
    if (f === "spento") return `${icona("mdi:wifi-off")}<span>Non raggiungibile</span>`;
    if (f === "pulisce" || f === "pausa") {
      const { area, unitaArea, minuti } = this._pulizia(vac);
      const sopra = area === null ? `<b>${batTesto}<small>%</small></b>` : `<b>${this._num(area, 1)}<small>${testoSicuro(unitaArea)}</small></b>`;
      const sottoTesto = [minuti === null ? null : `${this._num(minuti)} min`, area === null ? null : `batteria ${batTesto} %`].filter(Boolean).join(" \u00B7 ");
      return `${sopra}<span>${testoSicuro(sottoTesto || (f === "pausa" ? "in pausa" : "pulizia in corso"))}</span>`;
    }
    if (f === "rientra") return `${icona("mdi:home-import-outline")}<span>verso la base \u00B7 ${batTesto} %</span>`;
    const dove = f === "carica" ? "in carica" : f === "completa" ? "carica completa" : "in attesa";
    return `<b>${batTesto}<small>%</small></b><span>${dove}</span>`;
  }

  _sotto(f, vac, ora) {
    const a = vac.attributes || {};
    const lingua = this._lingua();
    if (f === "spento") {
      // l'ora vera la tiene l'integrazione (sensore «Fuori rete dal»): il
      // last_changed dell'aspirapolvere dopo un riavvio di HA e' l'ora del riavvio
      const fuori = this._stato("sensor.fuori_rete_dal");
      return nonRispondeDa(valido(fuori) ? fuori.state : null, ora, lingua);
    }
    const velocita = a.fan_speed ? etichettaVelocita(a.fan_speed).toLowerCase() : null;
    const acqua = a.acqua ? parolaAcqua(a.acqua) : null;
    const { area, unitaArea, minuti } = this._pulizia(vac);
    const fatto = area !== null && minuti !== null ? `${this._num(area, 1)} ${unitaArea} in ${this._num(minuti)} min` : "";
    if (f === "pulisce") return [velocita && `Aspirazione ${velocita}`, acqua && `acqua ${acqua}`].filter(Boolean).join(" \u00B7 ");
    if (f === "pausa") return [`Fermo ${daQuanto(vac.last_changed, ora)}`.trim(), velocita && `aspirazione ${velocita}`].filter(Boolean).join(" \u00B7 ");
    if (f === "rientra") return fatto ? `Ha pulito ${fatto}` : "";
    const ultima = this._stato("sensor.ultima_pulizia");
    const quando = valido(ultima) ? quandoGiorno(ultima.state, ora, lingua) : "";
    if (quando && fatto) return `Ultima pulizia: ${quando}, ${fatto}`;
    if (fatto) return `Ultima pulizia: ${fatto}`;
    return quando ? `Ultima pulizia: ${quando}` : "";
  }

  _banner(f, avvisi, nome, vac) {
    if (f === "spento") {
      return `<div class="banner grigio">${icona("mdi:information-outline")}<span>${testoSicuro(nome)} non risponde in rete. Se è acceso e in base, controlla che il Wi-Fi arrivi fin lì.</span></div>`;
    }
    const poi = poiPerFase(f, vac);
    return avvisi.map((etichetta) => {
      const info = avvisoInfo(etichetta, nome, poi);
      return `<div class="banner ${info.colore}">${icona("mdi:alert-circle-outline")}<span><b>${testoSicuro(info.titolo)}</b>${testoSicuro(info.cosa)}</span></div>`;
    }).join("");
  }

  // Un tasto: «disabled» solo se non si puo' usare (robot spento); mentre il
  // comando parte e' «aria-disabled», cosi' tiene il focus della tastiera.
  _statoTasto(spento, occupato) {
    if (spento) return "disabled";
    return occupato ? 'aria-disabled="true"' : "";
  }

  _comandi(f, vac) {
    const elenco = comandi(f, vac);
    const spento = f === "spento";
    return elenco.map((c) => {
      const occupato = this._occupato.has(c.azione);
      const largo = elenco.length === 1 ? " largo" : "";
      return `<button class="${c.classe}${largo}${occupato ? " attesa" : ""}" data-a="${c.azione}" ${this._statoTasto(spento, occupato)}>${icona(c.icona)}${testoSicuro(c.testo)}</button>`;
    }).join("");
  }

  _piccoli(f, vac) {
    const spento = f === "spento";
    const tasti = [];
    if (supporta(vac, FUNZIONE.LOCATE)) tasti.push(["trova", "mdi:map-marker-radius-outline", "Trova"]);
    if (supporta(vac, FUNZIONE.CLEAN_SPOT) && !inBase(f)) tasti.push(["spot", "mdi:target", "Pulisci qui"]);
    return tasti.map(([azione, ic, testo]) => {
      const occupato = this._occupato.has(azione);
      return `<button data-a="${azione}" class="${occupato ? "attesa" : ""}" ${this._statoTasto(spento, occupato)}>${icona(ic)}${testo}</button>`;
    }).join("");
  }

  _opzioni(f, vac) {
    const a = vac.attributes || {};
    const spento = f === "spento";
    const riquadri = [];
    const velocita = Array.isArray(a.fan_speed_list) ? a.fan_speed_list : [];
    const conAspirazione = supporta(vac, FUNZIONE.FAN_SPEED) && velocita.length > 0;
    if (conAspirazione) {
      const occ = this._occupato.has("velocita");
      riquadri.push(`<div class="riq"><span class="t">Aspirazione</span><div class="seg" role="group" aria-label="Aspirazione" style="--n:${velocita.length}">${velocita.map((v) =>
        `<button data-a="velocita" data-v="${testoSicuro(v)}" class="${a.fan_speed === v ? "on" : ""}${occ ? " attesa" : ""}" aria-pressed="${a.fan_speed === v}" ${this._statoTasto(spento, occ)}>${testoSicuro(etichettaVelocita(v))}</button>`).join("")}</div></div>`);
    }
    const acqua = this._stato("select.acqua");
    let quattro = false;
    let acque4 = false;
    if (acqua && acqua.attributes && Array.isArray(acqua.attributes.options) && acqua.attributes.options.length) {
      const opzioni = acqua.attributes.options;
      // a4: da stretta l'acqua a 4 valori prende tutta la riga (i nomi interi);
      // q4: da larga, aspirazione e acqua a meta' e non disturbare sotto, solo se c'e' l'aspirazione
      acque4 = opzioni.length > 3;
      quattro = acque4 && conAspirazione;
      const occ = this._occupato.has("acqua");
      riquadri.push(`<div class="riq acqua"><span class="t">Acqua</span><div class="seg" role="group" aria-label="Acqua" style="--n:${opzioni.length}">${opzioni.map((v) =>
        `<button data-a="acqua" data-v="${testoSicuro(v)}" class="${acqua.state === v ? "on" : ""}${occ ? " attesa" : ""}" aria-pressed="${acqua.state === v}" title="Acqua ${testoSicuro(parolaAcqua(v))}" ${this._statoTasto(spento || !valido(acqua), occ)}>${testoSicuro(etichettaAcqua(v))}</button>`).join("")}</div></div>`);
    }
    const dnd = this._stato("switch.non_disturbare");
    if (dnd) {
      // se il valore non si conosce, la levetta non mente: ne' accesa ne' spenta
      const noto = valido(dnd);
      const on = noto && dnd.state === "on";
      const occ = this._occupato.has("dnd");
      const classe = !noto ? "ignoto" : on ? "on" : "";
      const spunta = noto ? `aria-checked="${on}"` : "";
      riquadri.push(`<div class="riq dnd"><span class="t">Non disturbare</span><button class="sw ${classe}${occ ? " attesa" : ""}" data-a="dnd" role="switch" ${spunta} aria-label="Non disturbare" ${this._statoTasto(spento || !noto, occ)}></button><span class="n">${!noto ? "\u2014" : on ? "attivo" : "spento"}</span></div>`);
    }
    if (!riquadri.length) return "";
    return `<div class="blocco opz n${riquadri.length}${quattro ? " q4" : ""}${acque4 ? " a4" : ""}">${riquadri.join("")}</div>`;
  }

  _ricambi(online) {
    const righe = [];
    let azzerabili = 0;
    RICAMBI.forEach((r) => {
      const stato = this._stato(`sensor.ricambio_${r.chiave}`);
      if (!stato) return;
      const azzera = this._entita(`button.azzera_${r.chiave}`);
      if (azzera) azzerabili += 1;
      const conf = this._conferma === r.chiave;
      const v = ricambioVista(stato, conf);
      const pc = v.pc === null ? 0 : Math.max(0, Math.min(100, v.pc));
      const occ = this._occupato.has(`azzera_${r.chiave}`);
      const dati = azzera && online ? `data-a="ricambio" data-v="${r.chiave}"` : `data-apri="${testoSicuro(stato.entity_id)}"`;
      righe.push(`<button class="ric${v.basso ? " basso" : ""}${conf ? " conferma" : ""}${occ ? " attesa" : ""}" ${dati} ${this._statoTasto(false, occ)}>${icona(r.icona)}<b>${testoSicuro(r.nome)}</b><span class="pc">${v.pc === null ? "\u2014" : `${this._num(v.pc)} %`}</span><span class="barra"><i style="width:${pc}%"></i></span><span class="st">${testoSicuro(v.testo)}</span></button>`);
    });
    if (!righe.length) return "";
    const nota = azzerabili && online ? "<span>tocca per azzerare dopo il cambio</span>" : "";
    return `<div class="blocco"><div class="cap">Ricambi${nota}</div><div class="ricambi">${righe.join("")}</div></div>`;
  }

  // I totali da quando il robot e' nuovo: stanno nella tendina «Dati storici»,
  // chiusa di serie (non servono sempre sotto gli occhi).
  _info() {
    const voci = [
      ["sensor.pulizie_totali", "Pulizie", "mdi:counter"],
      ["sensor.area_totale", "Superficie", "mdi:texture-box"],
      ["sensor.tempo_totale", "Tempo", "mdi:timer-outline"],
    ].map(([chiave, titolo, ic]) => [this._stato(chiave), titolo, ic]).filter(([s]) => s);
    if (!voci.length) return "";
    // nei riquadri piccoli «Non disponibile» non ci sta: un trattino, come nei ricambi
    const riquadri = `<div class="info" style="--n:${voci.length}">${voci.map(([s, titolo, ic]) =>
      `<button class="riq" data-apri="${testoSicuro(s.entity_id)}"><span class="t">${titolo}</span><span class="v">${icona(ic)}${testoSicuro(valido(s) ? this._formatta(s) : "\u2014")}</span></button>`).join("")}</div>`;
    const media = mediaPulizia(this._stato("sensor.pulizie_totali"), this._stato("sensor.area_totale"), this._stato("sensor.tempo_totale"));
    let sotto = "";
    if (media && media.area !== null && media.minuti !== null) {
      const unita = (this._stato("sensor.area_totale").attributes || {}).unit_of_measurement || "m²";
      sotto = `<div class="righe">${this._riga("Media per pulizia", `${this._num(media.area)} ${unita} in ${this._num(media.minuti)} min`)}</div>`;
    }
    return `<div class="nota">Da quando il robot è nuovo, tutte le pulizie insieme</div>${riquadri}${sotto}`;
  }

  _riga(titolo, valore, apri) {
    return apri
      ? `<button class="riga" data-apri="${testoSicuro(apri)}"><span>${testoSicuro(titolo)}</span><span>${testoSicuro(valore)}</span></button>`
      : `<div class="riga"><span>${testoSicuro(titolo)}</span><span>${testoSicuro(valore)}</span></div>`;
  }

  _righe(online, ora) {
    const righe = [];
    const riga = (titolo, valore, apri) => this._riga(titolo, valore, apri);
    const siNo = (s) => (!valido(s) ? "\u2014" : s.state === "on" ? "S\u00EC" : "No");
    const volume = this._stato("number.volume");
    if (volume) righe.push(riga("Volume della voce", this._formatta(volume), volume.entity_id));
    const riprendi = this._stato("switch.riprendi_dopo_ricarica");
    if (riprendi) righe.push(riga("Riprende dopo la ricarica", siNo(riprendi), riprendi.entity_id));
    const svuota = this._stato("switch.svuotamento_automatico");
    if (svuota) righe.push(riga("Svuotamento automatico nella base", siNo(svuota), svuota.entity_id));
    const avviso = this._stato("sensor.avviso");
    if (avviso) righe.push(riga("Avviso", this._formatta(avviso), avviso.entity_id));
    righe.push(riga("Collegamento", online ? "Rete locale, senza cloud" : "Non raggiungibile", this._config.entity));
    const fuori = this._stato("sensor.fuori_rete_dal");
    if (fuori) {
      // mentre risponde, il robot manda dati ogni pochi secondi
      const ultimo = online ? "adesso" : (valido(fuori) && quandoGiorno(fuori.state, ora, this._lingua())) || "\u2014";
      righe.push(riga("Ultimo dato", ultimo, fuori.entity_id));
    }
    return righe.join("");
  }

  // -- azioni ----------------------------------------------------------------
  _clic(evento) {
    const nodo = evento.target && evento.target.closest ? evento.target.closest("button, [data-apri]") : null;
    if (!nodo || nodo.disabled || nodo.getAttribute("aria-disabled") === "true") return;
    if (nodo.dataset.apri) {
      this._apri(nodo.dataset.apri);
      return;
    }
    const azione = nodo.dataset.a;
    if (!azione) return;
    const valore = nodo.dataset.v;
    const id = this._config.entity;
    const vac = this._vac();
    const nome = this._nome();
    switch (azione) {
      case "avvia": {
        const ripresa = fase(vac) === "pausa";
        this._chiama(azione, "vacuum", "start", { entity_id: id }, ripresa ? "Ripresa." : "Pulizia avviata.");
        break;
      }
      case "pausa": this._chiama(azione, "vacuum", "pause", { entity_id: id }, "In pausa."); break;
      case "base": this._chiama(azione, "vacuum", "return_to_base", { entity_id: id }, `${nome} torna alla base.`); break;
      case "trova": this._chiama(azione, "vacuum", "locate", { entity_id: id }, `Richiesta mandata: ${nome} si fa sentire.`); break;
      case "spot": this._chiama(azione, "vacuum", "clean_spot", { entity_id: id }, "Pulizia del punto in cui si trova."); break;
      case "velocita":
        this._chiama(azione, "vacuum", "set_fan_speed", { entity_id: id, fan_speed: valore }, `Aspirazione: ${etichettaVelocita(valore).toLowerCase()}.`);
        break;
      case "acqua": {
        const acqua = this._entita("select.acqua");
        if (acqua) this._chiama(azione, "select", "select_option", { entity_id: acqua, option: valore }, `Acqua: ${parolaAcqua(valore)}.`);
        break;
      }
      case "dnd": {
        const dnd = this._stato("switch.non_disturbare");
        if (!dnd) break;
        const accendi = dnd.state !== "on";
        this._chiama(azione, "switch", accendi ? "turn_on" : "turn_off", { entity_id: dnd.entity_id }, accendi ? "Non disturbare attivo." : "Non disturbare spento.");
        break;
      }
      case "ricambio": this._ricambio(valore); break;
      default: break;
    }
  }

  _ricambio(chiave) {
    const r = RICAMBI.find((x) => x.chiave === chiave);
    const azzera = this._entita(`button.azzera_${chiave}`);
    if (!r || !azzera) return;
    clearTimeout(this._timer.conferma);
    if (this._conferma !== chiave) {
      // primo tocco: si chiede conferma per 3 secondi
      this._conferma = chiave;
      this._timer.conferma = setTimeout(() => { this._conferma = null; this._aggiorna(); }, 3000);
      this._aggiorna();
      return;
    }
    this._conferma = null;
    this._chiama(`azzera_${chiave}`, "button", "press", { entity_id: azzera }, `${r.nome}: ${r.azzerato}.`);
  }

  async _chiama(azione, dominio, servizio, dati, riuscito) {
    if (!this._hass || this._occupato.has(azione)) return;
    this._occupato.add(azione);
    this._aggiorna();
    try {
      await this._hass.callService(dominio, servizio, dati);
      this._dice(riuscito, false);
    } catch (errore) {
      const motivo = (errore && (errore.message || errore.error || errore.code)) || "errore sconosciuto";
      this._dice(`Non riuscito: ${motivo}`, true);
    } finally {
      this._occupato.delete(azione);
      this._aggiorna();
    }
  }

  _dice(testo, errore) {
    clearTimeout(this._timer.messaggio);
    this._messaggio = { testo, errore };
    this._timer.messaggio = setTimeout(() => { this._messaggio = null; this._aggiorna(); }, errore ? 10000 : 6000);
  }

  _apri(id) {
    if (!id || !this._hass || !this._hass.states[id]) return;
    this.dispatchEvent(new CustomEvent("hass-more-info", { detail: { entityId: id }, bubbles: true, composed: true }));
  }
}

// -----------------------------------------------------------------------------
// Editor
// -----------------------------------------------------------------------------
const SCHEMA_EDITOR = [
  { name: "entity", required: true, selector: { entity: { integration: DOMINIO, domain: "vacuum" } } },
  { name: "title", selector: { text: {} } },
  { name: "animazioni", selector: { boolean: {} } },
];
const ETICHETTE_EDITOR = {
  entity: "Robot",
  title: "Titolo (vuoto: il nome del robot)",
  animazioni: "Animazioni",
};

class NexusRobotCardEditor extends HTMLElement {
  setConfig(config) {
    this._config = config;
    this._aggiorna();
  }

  set hass(hass) {
    this._hass = hass;
    this._aggiorna();
  }

  _aggiorna() {
    if (!this._config || !this._hass) return;
    if (!this._form) {
      this._form = document.createElement("ha-form");
      this._form.schema = SCHEMA_EDITOR;
      this._form.computeLabel = (voce) => ETICHETTE_EDITOR[voce.name] || voce.name;
      this._form.addEventListener("value-changed", (evento) => {
        const valore = { ...evento.detail.value };
        if (valore.animazioni !== false) delete valore.animazioni;
        if (!valore.title) delete valore.title;
        this.dispatchEvent(new CustomEvent("config-changed", { detail: { config: valore }, bubbles: true, composed: true }));
      });
      this.appendChild(this._form);
    }
    this._form.hass = this._hass;
    this._form.data = { ...this._config, animazioni: this._config.animazioni !== false };
  }
}

// -----------------------------------------------------------------------------
// Registrazione: idempotente e non fatale
// -----------------------------------------------------------------------------
try {
  if (!customElements.get("nexus-robot-card")) {
    customElements.define("nexus-robot-card", NexusRobotCard);
    customElements.define("nexus-robot-card-editor", NexusRobotCardEditor);
    window.customCards = window.customCards || [];
    window.customCards.push({
      type: "nexus-robot-card",
      name: NOME_INTEGRAZIONE,
      description: DESCRIZIONE_CARD,
      preview: true,
      documentationURL: `https://github.com/Pacco24626/${DOMINIO}`,
    });
    console.info(
      `%c NEXUS-ROBOT-CARD %c ${VERSIONE_CARD} `,
      "color:#fff;background:#3b5bdb;font-weight:700;",
      "color:#3b5bdb;background:#edf2ff;font-weight:700;"
    );
  }
} catch (errore) {
  console.error(`${NOME_INTEGRAZIONE}: registrazione della card non riuscita`, errore);
}

export { NexusRobotCard, NexusRobotCardEditor, VERSIONE_CARD, AVVISI, RICAMBI, disegnoRobot };
