/**
 * I casi di prova della card: un finto Home Assistant con le entita' come le
 * crea l'integrazione. Il caso «base» usa i valori letti dal robot vero il
 * 29-30/12/2026; gli altri cambiano solo quello che serve al caso.
 */

export const VAC = "vacuum.turbo";
const DISPOSITIVO = "dev_turbo";

// entita' sorelle: id -> [chiave di traduzione, categoria]
const SORELLE = {
  "sensor.turbo_alert": "avviso",
  "sensor.turbo_status": "stato",
  "sensor.turbo_last_cleaning_area": "area_pulizia",
  "sensor.turbo_last_cleaning_duration": "tempo_pulizia",
  "sensor.turbo_total_area": "area_totale",
  "sensor.turbo_total_working_time": "tempo_totale",
  "sensor.turbo_total_cleanings": "pulizie_totali",
  "sensor.turbo_last_cleaning": "ultima_pulizia",
  "sensor.turbo_filter": "ricambio_filtro",
  "sensor.turbo_side_brush": "ricambio_spazzola_laterale",
  "sensor.turbo_main_brush": "ricambio_spazzola_centrale",
  "sensor.turbo_mop_cloth": "ricambio_panno",
  "button.turbo_reset_filter": "azzera_filtro",
  "button.turbo_reset_side_brush": "azzera_spazzola_laterale",
  "button.turbo_reset_main_brush": "azzera_spazzola_centrale",
  "button.turbo_reset_mop_cloth": "azzera_panno",
  "select.turbo_water": "acqua",
  "number.turbo_voice_volume": "volume",
  "switch.turbo_do_not_disturb": "non_disturbare",
  "switch.turbo_resume_after_recharge": "riprendi_dopo_ricarica",
  "switch.turbo_auto_empty": "svuotamento_automatico",
  "binary_sensor.turbo_problem": "problema",
  "sensor.turbo_offline_since": "fuori_rete_dal",
};

const ETICHETTE_FAULT = [
  "low_power", "poweroff", "wheel_trap", "cannot_upgrade", "collision_stuck", "dust_station_full", "tile_error",
  "lidar_speed_err", "lidar_cover", "lidar_point_err", "front_wall_dirty", "psd_dirty", "middle_sweep", "side_sweep",
  "fan_speed", "dustbox_out", "dustbox_full", "no_dust_box", "dustbox_fullout", "trapped", "pick_up",
  "no_dust_water_box", "water_box_empty", "forbid_area", "land_check", "findcharge_fail", "battery_err", "kit_wheel",
  "kit_lidar", "kit_water_pump",
];
const ATTIVITA = { cleaning: "cleaning", paused: "paused", goto_charge: "returning", charging: "docked", charge_done: "docked", standby: "idle", sleep: "idle" };

// PAUSE|STOP|RETURN_HOME|FAN_SPEED|SEND_COMMAND|LOCATE|STATE|START (niente CLEAN_SPOT: Turbo non ha «part»)
export const FUNZIONI_TURBO = 4 | 8 | 16 | 32 | 256 | 512 | 4096 | 8192;

const BASE = {
  online: true, status: "charge_done", bat: 100, min: 42, mq: 45, asp: "normal", acq: "middle", dnd: false, fault: [],
  ric: { filtro: [7285, 9000], spazzola_laterale: [7183, 9000], spazzola_centrale: [16270, 18000], panno: [7229, 9000] },
  giorni: { filtro: null, spazzola_laterale: null, spazzola_centrale: null, panno: null },
  totali: { n: 48, area: 1714, ore: 29.1333 }, volume: 95, riprendi: true, svuota: false,
  ultima: null, funzioni: FUNZIONI_TURBO, acque: ["closed", "low", "middle", "high"], sorelle: true, sconosciuto: false,
  cambiato: 0, fuoriRete: null, statoHa: null, unitaArea: "m²", sensoreArea: null, unitaTempo: "min", sensoreTempo: null,
};

const st = (entity_id, state, attributes = {}, last_changed) => ({
  entity_id, state: String(state), attributes, last_changed: last_changed || new Date().toISOString(),
});

/** Gli stati di un caso. */
export function stati(caso) {
  const c = { ...BASE, ...caso, ric: { ...BASE.ric, ...(caso.ric || {}) }, giorni: { ...BASE.giorni, ...(caso.giorni || {}) } };
  const quando = new Date(Date.now() - c.cambiato * 60000).toISOString();
  const tutti = {};
  const metti = (s) => { tutti[s.entity_id] = s; };
  const off = !c.online;
  const val = (v) => (off ? "unavailable" : v);
  const attivita = c.statoHa || (c.fault.length && !["charging", "charge_done"].includes(c.status) ? "error" : ATTIVITA[c.status] || "idle");
  // da non disponibile HA tiene gli attributi di capacita' (fan_speed_list), non gli altri
  metti(st(VAC, off ? "unavailable" : attivita, off ? { friendly_name: "Turbo", supported_features: c.funzioni, fan_speed_list: ["gentle", "normal", "strong"] } : {
    friendly_name: "Turbo", supported_features: c.funzioni, fan_speed_list: ["gentle", "normal", "strong"], fan_speed: c.asp,
    stato_robot: c.status, batteria: c.bat, avvisi: c.fault, area_pulizia: c.mq, tempo_pulizia: c.min, acqua: c.acq,
  }, quando));
  if (!c.sorelle) return tutti;
  metti(st("sensor.turbo_alert", val(c.sconosciuto ? "sconosciuto" : c.fault[0] || "nessuno"), { avvisi: c.fault }));
  metti(st("sensor.turbo_status", val(c.status)));
  // i sensori mostrano nell'unita' scelta in HA; l'aspirapolvere porta i valori del robot
  metti(st("sensor.turbo_last_cleaning_area", val(c.sensoreArea ?? c.mq), { unit_of_measurement: c.unitaArea }));
  metti(st("sensor.turbo_last_cleaning_duration", val(c.sensoreTempo ?? c.min), { unit_of_measurement: c.unitaTempo }));
  // «Fuori rete dal» resta disponibile: sconosciuto mentre il robot risponde
  metti(st("sensor.turbo_offline_since", off && c.fuoriRete ? c.fuoriRete : "unknown", { device_class: "timestamp" }));
  metti(st("sensor.turbo_total_area", val(c.totali.area), { unit_of_measurement: "m²" }));
  metti(st("sensor.turbo_total_working_time", val(c.totali.ore), { unit_of_measurement: "h" }));
  metti(st("sensor.turbo_total_cleanings", val(c.totali.n)));
  metti(st("sensor.turbo_last_cleaning", val(c.ultima || "unknown")));
  const ric = { filtro: "sensor.turbo_filter", spazzola_laterale: "sensor.turbo_side_brush", spazzola_centrale: "sensor.turbo_main_brush", panno: "sensor.turbo_mop_cloth" };
  Object.entries(ric).forEach(([k, id]) => {
    const [resto, max] = c.ric[k];
    metti(st(id, val(Math.round((resto / max) * 100)), { unit_of_measurement: "%", minuti_residui: resto, minuti_totali: max, giorni_stimati: c.giorni[k] }));
  });
  ["filter", "side_brush", "main_brush", "mop_cloth"].forEach((k) => metti(st(`button.turbo_reset_${k}`, val("unknown"))));
  metti(st("select.turbo_water", val(c.acq), { options: c.acque }));
  metti(st("number.turbo_voice_volume", val(c.volume), { unit_of_measurement: "%" }));
  if (c.dnd !== null) metti(st("switch.turbo_do_not_disturb", c.dnd === "ignoto" ? "unavailable" : val(c.dnd ? "on" : "off")));
  metti(st("switch.turbo_resume_after_recharge", val(c.riprendi ? "on" : "off")));
  metti(st("switch.turbo_auto_empty", val(c.svuota ? "on" : "off")));
  metti(st("binary_sensor.turbo_problem", val(c.fault.length ? "on" : "off")));
  return tutti;
}

/** Il registro delle entita' come lo vede il frontend. */
export function registro(conSorelle = true) {
  const reg = { [VAC]: { entity_id: VAC, device_id: DISPOSITIVO, platform: "nexus_robot", translation_key: "robot" } };
  if (conSorelle) {
    Object.entries(SORELLE).forEach(([id, tk]) => { reg[id] = { entity_id: id, device_id: DISPOSITIVO, platform: "nexus_robot", translation_key: tk }; });
  }
  // un'entita' di un'altra integrazione sullo stesso dispositivo non deve confondere
  reg["sensor.altro"] = { entity_id: "sensor.altro", device_id: DISPOSITIVO, platform: "template", translation_key: "acqua" };
  return reg;
}

/** Un hass finto: stati, registro, dispositivi, tema, servizi registrati. */
export function fintoHass(caso, scuro = false) {
  const chiamate = [];
  const s = stati(caso);
  const formatta = (stato) => {
    if (!stato || ["unknown", "unavailable"].includes(stato.state)) return stato && stato.state === "unknown" ? "Sconosciuto" : "Non disponibile";
    const u = stato.attributes.unit_of_measurement;
    const n = Number(stato.state);
    if (Number.isFinite(n)) {
      const testo = n.toLocaleString("it-IT", { maximumFractionDigits: u === "h" ? 0 : 1 });
      return u ? `${testo}${u === "%" ? " %" : ` ${u}`}` : testo;
    }
    return stato.state;
  };
  const reg = registro(caso.sorelle !== false);
  if (caso.dnd === null) delete reg["switch.turbo_do_not_disturb"];
  return {
    states: s,
    entities: reg,
    devices: { [DISPOSITIVO]: { id: DISPOSITIVO, name: "Turbo", name_by_user: null } },
    themes: { darkMode: scuro },
    locale: { language: "it" },
    formatEntityState: formatta,
    chiamate,
    callService: (dominio, servizio, dati) => {
      chiamate.push({ dominio, servizio, dati });
      if (caso.rifiuta) return Promise.reject(new Error("Turbo non e' raggiungibile in rete locale"));
      return new Promise((r) => setTimeout(r, 150));
    },
  };
}

const ieri = (ore = 21, minuti = 40) => { const d = new Date(); d.setDate(d.getDate() - 1); d.setHours(ore, minuti, 0, 0); return d.toISOString(); };

export const CASI = {
  base: ["In base, carica completa (dati veri)", {}],
  carica: ["In carica", { status: "charging", bat: 64, ultima: ieri() }],
  pulisce: ["Pulizia in corso", { status: "cleaning", bat: 78, min: 12, mq: 9 }],
  pausa: ["In pausa da 4 minuti", { status: "paused", bat: 71, min: 21, mq: 18, cambiato: 4 }],
  rientra: ["Torna alla base", { status: "goto_charge", bat: 41, min: 44, mq: 47 }],
  bloccato: ["Bloccato sotto il divano", { status: "paused", bat: 58, min: 27, mq: 23, fault: ["trapped"] }],
  pieno: ["Contenitore pieno e serbatoio vuoto", { status: "paused", bat: 52, min: 31, mq: 26, fault: ["dustbox_full", "water_box_empty"] }],
  senza_nome: ["Avviso senza nome, in pulizia", { status: "cleaning", bat: 60, min: 5, mq: 4, sconosciuto: true }],
  in_base_avviso: ["In base con la base di svuotamento piena", { fault: ["dust_station_full"] }],
  ricambio: ["Filtro quasi finito, stime pronte", { ric: { filtro: [540, 9000] }, giorni: { filtro: 2, spazzola_laterale: 19, spazzola_centrale: 120, panno: 20 } }],
  attesa: ["Fermo fuori base (standby)", { status: "standby", bat: 88 }],
  // HA riavviato da 95 minuti (last_changed), ma il robot tace da ieri sera
  offline: ["Non raggiungibile da ieri sera, HA riavviato dopo", { online: false, cambiato: 95, fuoriRete: ieri(22, 12) }],
  tre_acque: ["Acqua con tre valori, niente non disturbare", { acque: ["low", "middle", "high"], dnd: null }],
  solo_vac: ["Solo l'aspirapolvere (registro senza sorelle)", { sorelle: false }],
  rifiuta: ["Il robot non accetta i comandi", { rifiuta: true }],
  // dalla revisione del 30/12
  ambra_pulisce: ["Pulisce con la base di svuotamento piena", { status: "cleaning", bat: 70, min: 9, mq: 8, fault: ["dust_station_full"] }],
  bloccato_pulendo: ["Bloccato, ma il robot dice «pulisce»", { status: "cleaning", bat: 66, min: 14, mq: 11, fault: ["trapped"] }],
  batteria_in_base: ["In carica con «batteria scarica» ancora acceso", { status: "charging", bat: 9, fault: ["low_power"] }],
  stato_nuovo: ["Stato che HA non sa tradurre (unknown)", { status: "remote_ctrl", statoHa: "unknown", bat: 80 }],
  unita_us: ["Superficie in ft² e durata in ore nei sensori", { status: "cleaning", bat: 75, min: 42, mq: 45, sensoreArea: 484, unitaArea: "ft²", sensoreTempo: 0.7, unitaTempo: "h" }],
  dnd_ignoto: ["Non disturbare senza valore", { dnd: "ignoto", acque: ["low", "middle", "high"] }],
  senza_aspirazione: ["Acqua a 4 valori, senza aspirazione", { funzioni: FUNZIONI_TURBO & ~32 }],
};
