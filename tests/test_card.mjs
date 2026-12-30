/**
 * Prove a tavolino dei calcoli della card: quelli che sbaglierebbero in
 * silenzio, senza che il disegno lo dia a vedere.
 *
 *     node tests/test_card.mjs
 *
 * La card e' fatta per il browser: qui si mettono al loro posto le poche cose
 * che cerca al caricamento, poi si importa il file vero (non una copia).
 * Il disegno si collauda in tests/card/prova_card.html.
 */

globalThis.HTMLElement = class {
  attachShadow() {
    return { innerHTML: "", querySelector: () => null, querySelectorAll: () => [] };
  }
};
const definite = {};
globalThis.customElements = { get: (n) => definite[n], define: (n, c) => { definite[n] = c; } };
globalThis.window = globalThis;
globalThis.document = { createElement: () => ({}) };
const registroConsole = [];
console.info = (...righe) => registroConsole.push(righe.join(" "));

const carta = await import("../custom_components/nexus_robot/www/nexus-robot-card.js");
const casi = await import("./card/casi.js");
const {
  fase, avvisiAttivi, avvisoInfo, coloreFase, pastiglia, comandi, ricambioVista, durataStimata, mediaPulizia,
  trovaEntita, trovaAspirapolvere, inMinuti, daQuanto, quandoGiorno, numero, valido, supporta, testoSicuro,
  etichettaVelocita, etichettaAcqua, FUNZIONE, AVVISI, VERSIONE_CARD, disegnoRobot,
} = carta;

let passate = 0;
const fallite = [];
function v(descrizione, condizione) {
  if (condizione) {
    passate += 1;
    console.log(`  ok   ${descrizione}`);
  } else {
    fallite.push(descrizione);
    console.log(`  NO   ${descrizione}`);
  }
}
const vac = (caso) => casi.stati(caso)[casi.VAC];

console.log("\n1. Leggere gli stati");
v("un numero e' un numero", numero({ state: "48" }) === 48);
v("«unavailable» non e' zero", numero({ state: "unavailable" }) === null);
v("un booleano non e' un numero", numero(true) === null);
v("lo zero resta zero", numero(0) === 0);
v("valido su un numero, non su «unknown»", valido({ state: "3" }) && !valido({ state: "unknown" }));
v("il testo pericoloso si neutralizza", testoSicuro(`<b a="x">'`) === "&lt;b a=&quot;x&quot;&gt;&#39;");

console.log("\n2. La fase dallo stato del robot");
v("carica completa -> completa", fase(vac({})) === "completa");
v("in carica -> carica", fase(vac({ status: "charging" })) === "carica");
v("pulizia -> pulisce", fase(vac({ status: "cleaning" })) === "pulisce");
v("pulizia a zone -> pulisce", fase(vac({ status: "zone_clean" })) === "pulisce");
v("pausa -> pausa", fase(vac({ status: "paused" })) === "pausa");
v("torna alla base -> rientra", fase(vac({ status: "goto_charge" })) === "rientra");
v("standby -> attesa", fase(vac({ status: "standby" })) === "attesa");
v("non disponibile -> spento", fase(vac({ online: false })) === "spento");
v("senza stato -> spento", fase(null) === "spento");
v("stato grezzo ignoto: decide l'attivita' di HA", fase({ state: "returning", attributes: { stato_robot: "nuovo_stato" } }) === "rientra");
v("stato di un altro robot (base_charging) -> carica", fase({ state: "docked", attributes: { stato_robot: "base_charging" } }) === "carica");

console.log("\n3. Avvisi");
v("nessun avviso in base", avvisiAttivi(vac({}), null).length === 0);
v("gli avvisi con nome arrivano dall'aspirapolvere", avvisiAttivi(vac({ status: "paused", fault: ["trapped"] })).join() === "trapped");
v("un bit senza nome dal sensore «Avviso» e' comunque un avviso", avvisiAttivi(vac({ status: "cleaning" }), { state: "sconosciuto" }).join() === "sconosciuto");
v("lo stato «error» senza nomi e' un avviso", avvisiAttivi({ state: "error", attributes: { avvisi: [] } }, null).join() === "sconosciuto");
v("spento: nessun avviso (non si sa)", avvisiAttivi(vac({ online: false, fault: ["trapped"] })).length === 0);
v("tutti e 30 gli avvisi del robot hanno un testo", ["low_power", "poweroff", "wheel_trap", "cannot_upgrade", "collision_stuck", "dust_station_full", "tile_error", "lidar_speed_err", "lidar_cover", "lidar_point_err", "front_wall_dirty", "psd_dirty", "middle_sweep", "side_sweep", "fan_speed", "dustbox_out", "dustbox_full", "no_dust_box", "dustbox_fullout", "trapped", "pick_up", "no_dust_water_box", "water_box_empty", "forbid_area", "land_check", "findcharge_fail", "battery_err", "kit_wheel", "kit_lidar", "kit_water_pump"].every((k) => AVVISI[k]));
v("il nome del robot entra nel titolo", avvisoInfo("trapped", "Turbo").titolo === "Turbo è bloccato");
v("un avviso ignoto ha un testo generico, non vuoto", avvisoInfo("nuovo_bit", "Turbo").cosa.length > 10);
v("bloccato e' rosso, contenitore pieno ambra", avvisoInfo("trapped").colore === "rosso" && avvisoInfo("dustbox_full").colore === "ambra");

console.log("\n4. Colore e pastiglia");
v("pulizia blu", coloreFase("pulisce", []) === "blu");
v("in base verde", coloreFase("completa", []) === "verde");
v("un avviso rosso vince sull'ambra", coloreFase("pausa", ["dustbox_full", "trapped"]) === "rosso");
v("in base un avviso non cambia il colore", coloreFase("completa", ["dust_station_full"]) === "verde");
v("fermo con avviso: «serve aiuto»", pastiglia("pausa", "paused", ["trapped"]).testo.includes("serve aiuto"));
v("in base con avviso: resta «In base»", pastiglia("completa", "charge_done", ["dust_station_full"]).testo === "In base");
v("pulizia a zone ha il suo nome", pastiglia("pulisce", "zone_clean", []).testo === "Pulizia a zone");
v("spento: «Non raggiungibile»", pastiglia("spento", "", []).testo === "Non raggiungibile");

console.log("\n5. Comandi");
const nomi = (f, caso) => comandi(f, vac(caso)).map((c) => c.azione).join(",");
v("in base: solo Avvia", nomi("completa", {}) === "avvia");
v("in pulizia: Pausa e Alla base", nomi("pulisce", { status: "cleaning" }) === "pausa,base");
v("in pausa: Riprendi e Alla base", comandi("pausa", vac({ status: "paused" })).map((c) => c.testo).join(",") === "Riprendi,Alla base");
v("mentre rientra: Ferma e Pulisci ancora", comandi("rientra", vac({ status: "goto_charge" })).map((c) => c.testo).join(",") === "Ferma,Pulisci ancora");
v("in attesa: Avvia e Alla base", nomi("attesa", { status: "standby" }) === "avvia,base");
v("senza la funzione «pausa» il tasto non c'e'", nomi("pulisce", { status: "cleaning", funzioni: FUNZIONE.START | FUNZIONE.RETURN_HOME }) === "base");
v("spento: «Avvia» come segnaposto", nomi("spento", { online: false }) === "avvia");
v("Turbo sa trovare, non pulire un punto", supporta(vac({}), FUNZIONE.LOCATE) && !supporta(vac({}), FUNZIONE.CLEAN_SPOT));

console.log("\n6. Ricambi");
const ric = (resto, max, giorni) => ({ state: String(Math.round((resto / max) * 100)), attributes: { minuti_residui: resto, minuti_totali: max, giorni_stimati: giorni } });
v("81 % senza stima: ore di lavoro e stima che arrivera'", ricambioVista(ric(7285, 9000, null), false).testo.startsWith("Ancora 121 ore"));
v("con la stima: in giorni", ricambioVista(ric(7285, 9000, 19), false).testo === "Al ritmo di adesso, circa 19 giorni");
v("stima lunga: in mesi", durataStimata(120) === "circa 4 mesi");
v("stima di un giorno: «a giorni»", durataStimata(0.6) === "da cambiare a giorni");
v("sotto il 10 % e' basso", ricambioVista(ric(540, 9000, 2), false).basso === true);
v("basso: dice le ore che restano", ricambioVista(ric(540, 9000, 2), false).testo === "Da cambiare: ancora 9 ore di lavoro");
v("in conferma: lo dice", ricambioVista(ric(7285, 9000, null), true).testo.startsWith("Tocca ancora"));
v("non disponibile: niente percentuale", ricambioVista({ state: "unavailable", attributes: {} }, false).pc === null);

console.log("\n7. Media e tempi");
const tot = casi.stati({});
const media = mediaPulizia(tot["sensor.turbo_total_cleanings"], tot["sensor.turbo_total_area"], tot["sensor.turbo_total_working_time"]);
v("media dei dati veri: 36 m² in 36 min", media && media.area === 36 && media.minuti === 36);
v("nessuna pulizia: nessuna media", mediaPulizia({ state: "0" }, { state: "10" }, { state: "1", attributes: {} }) === null);
v("secondi in minuti", inMinuti(120, "s") === 2);
v("ore in minuti", inMinuti(2, "h") === 120);
v("senza unita': minuti", inMinuti(42, null) === 42);
v("millisecondi in minuti (HA li ammette per le durate)", inMinuti(2520000, "ms") === 42);
v("microsecondi in minuti, con μ greca e µ micro", inMinuti(2520000000, "\u03BCs") === 42 && inMinuti(2520000000, "\u00B5s") === 42);
const ora = Date.parse("2026-12-30T10:00:00");
v("da poco", daQuanto("2026-12-30T09:59:40", ora) === "da poco");
v("da 4 minuti", daQuanto("2026-12-30T09:56:00", ora) === "da 4 minuti");
v("da 1 minuto (singolare)", daQuanto("2026-12-30T09:59:00", ora) === "da 1 minuto");
v("da 2 ore", daQuanto("2026-12-30T07:30:00", ora) === "da 2 ore");
v("oggi alle", quandoGiorno("2026-12-30T08:05:00", ora, "it").startsWith("oggi alle 08:05"));
v("ieri alle", quandoGiorno("2026-12-29T21:40:00", ora, "it").startsWith("ieri alle 21:40"));
v("piu' indietro: la data", quandoGiorno("2026-12-26T21:40:00", ora, "it") === "26 dicembre");
v("data non valida: vuoto", quandoGiorno("unknown", ora, "it") === "");
v("non risponde dalle 08:05", carta.nonRispondeDa("2026-12-30T08:05:00", ora, "it") === "Non risponde dalle 08:05");
v("non risponde da ieri alle 21:40", carta.nonRispondeDa("2026-12-29T21:40:00", ora, "it") === "Non risponde da ieri alle 21:40");
v("non risponde dal 26 dicembre", carta.nonRispondeDa("2026-12-26T21:40:00", ora, "it") === "Non risponde dal 26 dicembre");
v("non risponde, senza data", carta.nonRispondeDa(undefined, ora, "it") === "Non risponde in rete locale");

console.log("\n8. Correzioni della revisione del 30/12");
const { raggiungibile, fermoPerAvviso, poiPerFase, puliziaInCorso } = carta;
// 1: avviso ambra mentre pulisce o rientra: il robot continua, la card non lo ferma
v("ambra mentre pulisce: non e' «fermo»", !fermoPerAvviso("pulisce", ["dust_station_full"]));
v("ambra mentre pulisce: pastiglia della fase", pastiglia("pulisce", "cleaning", ["dust_station_full"]).testo === "Pulizia in corso");
v("ambra mentre pulisce: colore blu", coloreFase("pulisce", ["dust_station_full"]) === "blu");
v("ambra mentre rientra: «Torna alla base»", !pastiglia("rientra", "goto_charge", ["low_power"]).testo.includes("serve aiuto"));
v("rosso mentre «pulisce»: fermo, serve aiuto", fermoPerAvviso("pulisce", ["trapped"]) && pastiglia("pulisce", "cleaning", ["trapped"]).colore === "rosso");
v("ambra in pausa: fermo, serve aiuto", fermoPerAvviso("pausa", ["dustbox_full"]) && coloreFase("pausa", ["dustbox_full"]) === "ambra");
v("nessun avviso: mai fermo", !fermoPerAvviso("pausa", []));
// 2: «unknown» col robot che risponde non e' spento
const ignoto = { state: "unknown", attributes: { stato_robot: "remote_ctrl", batteria: 80 } };
v("unknown con gli attributi del robot: raggiungibile", raggiungibile(ignoto) && fase(ignoto) === "attesa");
v("unknown senza attributi: spento", !raggiungibile({ state: "unknown", attributes: {} }) && fase({ state: "unknown", attributes: {} }) === "spento");
v("unknown con stato_robot noto: la sua fase", fase({ state: "unknown", attributes: { stato_robot: "cleaning" } }) === "pulisce");
v("unknown: gli avvisi si leggono", avvisiAttivi({ state: "unknown", attributes: { stato_robot: "paused", avvisi: ["trapped"] } }).join() === "trapped");
v("unavailable resta spento", !raggiungibile({ state: "unavailable", attributes: { stato_robot: "cleaning" } }));
// 3: superficie e tempo dai sensori, nella loro unita'
const us = casi.stati({ status: "cleaning", mq: 45, min: 42, sensoreArea: 484, unitaArea: "ft²", sensoreTempo: 0.7, unitaTempo: "h" });
const inCorso = puliziaInCorso(us[casi.VAC], us["sensor.turbo_last_cleaning_area"], us["sensor.turbo_last_cleaning_duration"]);
v("unita' US: 484 ft², non 45 ft²", inCorso.area === 484 && inCorso.unitaArea === "ft²");
v("durata in ore: 0,7 h = 42 min", inCorso.minuti === 42);
const senzaSensori = puliziaInCorso({ attributes: { area_pulizia: 9, tempo_pulizia: 12 } }, null, null);
v("senza sensori: dall'aspirapolvere, m² e minuti", senzaSensori.area === 9 && senzaSensori.unitaArea === "m²" && senzaSensori.minuti === 12);
const sensoreGiu = puliziaInCorso({ attributes: { area_pulizia: 9, tempo_pulizia: 12 } }, { state: "unavailable", attributes: { unit_of_measurement: "ft²" } }, null);
v("sensore non disponibile: dall'aspirapolvere, in m²", sensoreGiu.area === 9 && sensoreGiu.unitaArea === "m²");
// 4 e 16: il tasto da premere solo se c'e'
v("in pausa: «, poi premi Riprendi.»", avvisoInfo("trapped", "Turbo", poiPerFase("pausa", vac({ status: "paused" }))).cosa === "Liberalo e appoggialo per terra, poi premi Riprendi.");
v("in attesa: «, poi premi Avvia pulizia.»", poiPerFase("attesa", vac({ status: "standby" })) === ", poi premi Avvia pulizia.");
v("mentre pulisce: nessun tasto nominato", avvisoInfo("dustbox_full", "Turbo", poiPerFase("pulisce", vac({ status: "cleaning" }))).cosa === "Svuotalo e rimettilo.");
v("senza la funzione «avvia»: nessun tasto nominato", poiPerFase("pausa", vac({ status: "paused", funzioni: FUNZIONE.PAUSE })) === ".");
v("senza seguito: la frase finisce col punto", avvisoInfo("pick_up").cosa === "Rimettilo per terra.");
v("ruota bloccata: si dice di rimettere il robot per terra", avvisoInfo("wheel_trap").cosa === "Togli quello che la blocca e rimetti il robot per terra.");
v("nessun testo con «premi Riprendi» fisso", Object.values(AVVISI).every((voce) => !voce[2].includes("Riprendi")));
v("nessun {poi} rimasto nei testi", Object.keys(AVVISI).every((k) => !avvisoInfo(k, "Turbo", ".").cosa.includes("{")));
// 5: in base non ha senso «batteria scarica», «si spegne», «non trova la base»
v("in carica: «batteria scarica» nascosto", avvisiAttivi(vac({ status: "charging", fault: ["low_power"] })).length === 0);
v("in base: si spegne e non trova la base nascosti", avvisiAttivi(vac({ fault: ["poweroff", "findcharge_fail", "dust_station_full"] })).join() === "dust_station_full");
v("fuori base: «batteria scarica» resta", avvisiAttivi(vac({ status: "paused", fault: ["low_power"] })).join() === "low_power");
// 8: dall'8, dall'11, dall'1
v("non risponde dall'8 dicembre", carta.nonRispondeDa("2026-12-08T10:00:00", ora, "it") === "Non risponde dall'8 dicembre");
v("non risponde dall'11 dicembre", carta.nonRispondeDa("2026-12-11T10:00:00", ora, "it") === "Non risponde dall'11 dicembre");
v("non risponde dall'1 dicembre", carta.nonRispondeDa("2026-12-01T10:00:00", ora, "it") === "Non risponde dall'1 dicembre");
v("non risponde dal 18 dicembre (niente apostrofo)", carta.nonRispondeDa("2026-12-18T10:00:00", ora, "it") === "Non risponde dal 18 dicembre");
// 9: meno di un'ora
v("ricambio con 20 minuti: «Da cambiare subito»", ricambioVista(ric(20, 9000, 0.1), false).testo === "Da cambiare subito");
v("ricambio con 90 minuti: ancora 2 ore", ricambioVista(ric(90, 9000, 0.3), false).testo === "Da cambiare: ancora 2 ore di lavoro");

console.log("\n9. Entita' sorelle e registrazione");
const hass = casi.fintoHass({});
const sorelle = trovaEntita(hass, casi.VAC);
v("trova i 4 ricambi", ["filtro", "spazzola_laterale", "spazzola_centrale", "panno"].every((k) => sorelle[`sensor.ricambio_${k}`]));
v("trova i 4 azzeramenti", ["filtro", "spazzola_laterale", "spazzola_centrale", "panno"].every((k) => sorelle[`button.azzera_${k}`]));
v("trova acqua, volume, interruttori, totali", ["select.acqua", "number.volume", "switch.non_disturbare", "switch.riprendi_dopo_ricarica", "switch.svuotamento_automatico", "sensor.pulizie_totali", "sensor.area_totale", "sensor.tempo_totale", "sensor.ultima_pulizia", "sensor.avviso", "sensor.fuori_rete_dal"].every((k) => sorelle[k]));
v("un'entita' di un'altra integrazione sullo stesso dispositivo non entra", sorelle["sensor.acqua"] === undefined && sorelle["select.acqua"] === "select.turbo_water");
v("senza registro: niente sorelle, nessun errore", Object.keys(trovaEntita({ states: {} }, casi.VAC)).length === 0);
v("l'aspirapolvere per la card nuova si trova dal registro", trovaAspirapolvere(hass) === casi.VAC);
v("senza registro si trova dagli attributi", trovaAspirapolvere({ states: casi.stati({}) }) === casi.VAC);
v("etichette: delicata, normale, forte", ["gentle", "normal", "strong"].map(etichettaVelocita).join() === "Delicata,Normale,Forte");
v("etichetta di un valore ignoto: leggibile", etichettaVelocita("super_max") === "Super max");
v("acqua chiusa: «Chiusa»", etichettaAcqua("closed") === "Chiusa");
v("la card e l'editor sono registrati", Boolean(definite["nexus-robot-card"]) && Boolean(definite["nexus-robot-card-editor"]));
v("la card compare nel selettore delle card", (globalThis.customCards || []).some((c) => c.type === "nexus-robot-card"));
v("si presenta con la versione in console", registroConsole.some((r) => r.includes(VERSIONE_CARD)));
v("la card nuova propone l'aspirapolvere giusto", definite["nexus-robot-card"].getStubConfig(hass).entity === casi.VAC);
v("ogni disegno ha id suoi (due card in una plancia)", (() => { const a = disegnoRobot(); const b = disegnoRobot(); const id = (t) => (t.match(/id="(nr\d+)-corpo"/) || [])[1]; return id(a) && id(b) && id(a) !== id(b); })());

console.log(`\n${passate} passate, ${fallite.length} fallite`);
if (fallite.length) {
  fallite.forEach((f) => console.log(`  - ${f}`));
  process.exit(1);
}
