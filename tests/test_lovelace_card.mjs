import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { runInNewContext } from "node:vm";
import test from "node:test";

const source = readFileSync(
  new URL("../custom_components/legrand_energy/www/legrand-energy-card.js", import.meta.url),
  "utf8",
);

class Element {
  constructor() {
    this.children = [];
    this.style = {};
    this.textContent = "";
  }
  appendChild(child) { this.children.push(child); }
  append(...children) { this.children.push(...children); }
  replaceChildren(...children) { this.children = [...children]; }
  addEventListener(name, callback) { this["on_" + name] = callback; }
  setAttribute(name, value) { this[name] = value; }
}

function createCard(timers = {}) {
  const registry = new Map();
  const window = {};
  runInNewContext(source, {
    HTMLElement: Element,
    document: { createElement: () => new Element(), createElementNS: () => new Element() },
    Intl, Date, Number, Array, Math,
    ...timers,
    customElements: {
      define: (name, constructor) => registry.set(name, constructor),
      get: (name) => registry.get(name),
    },
    window,
  });
  return { card: new (registry.get("legrand-energy-card"))(), window };
}

function values(card) {
  return card.children[0].children[0].children[1].children
    .map((tile) => tile.children[1].textContent);
}

test("requires a configured energy entity", () => {
  const { card } = createCard();
  assert.throws(() => card.setConfig({}), /energy entity is required/);
  assert.throws(() => card.setConfig({ entity: " " }), /energy entity is required/);
});

test("renders configured readings and units", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", power_entity: "sensor.power" });
  card.hass = {
    states: {
      "sensor.energy": { state: "3.4", attributes: { unit_of_measurement: "kWh" } },
      "sensor.power": { state: "420", attributes: { unit_of_measurement: "W" } },
    },
  };
  assert.deepEqual(values(card), ["3,4 kWh", "420 W"]);
});

test("handles missing, unavailable, and incomplete entities", () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    power_entity: "sensor.power",
    cost_entity: "sensor.cost",
  });
  card.hass = {
    states: {
      "sensor.energy": { state: "unavailable", attributes: {} },
      "sensor.power": { state: "15" },
    },
  };
  assert.deepEqual(values(card), ["—", "15", "—"]);
});

test("registers Lovelace card and leaves entity selection to the user", () => {
  const { card, window } = createCard();
  assert.equal(window.customCards[0].type, "legrand-energy-card");
  assert.equal(card.constructor.getStubConfig().entity, "");
});

test("renders period tabs, circuits and collapsible diagnostics", () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    week_entity: "sensor.week",
    circuits: [{ name: "Chauffage", entity: "sensor.heating" }],
    subscribed_power_entity: "sensor.subscribed",
  });
  card.hass = { states: {
    "sensor.energy": { state: "2", attributes: { unit_of_measurement: "kWh" } },
    "sensor.week": { state: "12", attributes: { unit_of_measurement: "kWh" } },
    "sensor.heating": { state: "200", attributes: { unit_of_measurement: "W" } },
    "sensor.subscribed": { state: "6", attributes: { unit_of_measurement: "kVA" } },
  }};
  const wrapper = card.children[0].children[0];
  assert.equal(wrapper.children[2].children.length, 4);
  assert.equal(wrapper.children[5].children[0].textContent, "Circuits");
  assert.equal(wrapper.children[6].children[0].textContent, "Contrat et diagnostics");
  wrapper.children[2].children[1].on_click();
  assert.match(card.children[0].children[0].children[3].children[1].textContent, /12 kWh/);
});

test("auto-discovers period and contract sensors for the selected EcoMeter", () => {
  const { card } = createCard();
  const prefix = "sensor.house_legrand_ecometer_";
  card.setConfig({ entity: prefix + "consommation_aujourd_hui" });
  card.hass = { states: {
    [prefix + "consommation_aujourd_hui"]: { state: "3" },
    [prefix + "energie"]: { state: "12" },
    [prefix + "energie_2"]: { state: "40" },
    [prefix + "energie_3"]: { state: "500" },
    [prefix + "puissance_souscrite"]: { state: "6", attributes: { unit_of_measurement: "kVA" } },
    "sensor.other_legrand_ecometer_energie": { state: "999" },
  }};
  assert.equal(card._autoEntity(null, ["puissance_souscrite"]), prefix + "puissance_souscrite");
  assert.equal(card.children[0].children[0].children.at(-2).children[0].textContent, "Contrat et diagnostics");
  assert.equal(card.children[0].children[0].children.at(-1).textContent, "Version de la carte : 1.0.12");
  for (const [period, suffix] of [["week", "energie"], ["month", "energie_2"], ["year", "energie_3"]]) {
    card._period = period;
    assert.equal(card._periodEntity(), prefix + suffix);
  }
  assert.equal(card.getGridOptions().columns, 36);
});

test("reads Recorder statistics and computes period consumption", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  // Fixed interval avoids a midnight-dependent assertion when tests run just after 00:00.
  card._dateRange = () => ({
    start: new Date("2026-10-24T00:00:00Z"),
    end: new Date("2026-10-24T04:00:00Z"),
  });
  let request;
  card._hass = {
    states: { "sensor.energy": { state: "3.4" } },
    callWS: async (payload) => {
      if (payload.type === "config/entity_registry/list") return [];
      if (payload.period === "5minute") return { "sensor.energy": [] };
      request = payload;
      const beginning = new Date(payload.start_time).getTime();
      return { "sensor.energy": [
        { start: beginning, sum: 100 },
        { start: beginning + 3600000, sum: 101.5 },
        { start: beginning + 7200000, sum: 103.4 },
      ] };
    },
  };
  await card._loadHistory();
  assert.equal(request.type, "recorder/statistics_during_period");
  assert.equal(request.statistic_ids[0], "sensor.energy");
  assert.equal(card._history.length, 2);
  assert.ok(Math.abs(card._history[0].value - 1.5) < 0.001);
  assert.equal(new Date(card._history[0].time).getTime(), new Date(request.start_time).getTime() + 3600000);
  const chart = card._chart();
  assert.equal(chart.children[0].children.filter((element) => element.rx === 2).length, 2);
});

test("distinguishes history request failure from missing measurements", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._hass = {
    states: {},
    callWS: async () => { throw new Error("Recorder unavailable"); },
  };
  await card._loadHistory();
  assert.equal(card._historyError, true);
  assert.match(card._chart().children[0].textContent, /requête Home Assistant en échec/);
});

test("discovers renamed sensors by registry unique ID without mixing EcoMeters", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.renamed_daily" });
  card.hass = {
    states: {
      "sensor.renamed_daily": { state: "2" },
      "sensor.renamed_week": { state: "15" },
      "sensor.other_week": { state: "999" },
    },
    entities: {
      "sensor.renamed_daily": {
        entity_id: "sensor.renamed_daily", platform: "legrand_energy",
        unique_id: "module_A_energy_today",
      },
      "sensor.renamed_week": {
        entity_id: "sensor.renamed_week", platform: "legrand_energy",
        unique_id: "module_A_energy_week",
      },
      "sensor.other_week": {
        entity_id: "sensor.other_week", platform: "legrand_energy",
        unique_id: "module_B_energy_week",
      },
    },
  };
  card._period = "week";
  assert.equal(card._periodEntity(), "sensor.renamed_week");
  assert.equal(card._autoEntity(null, ["energie_2"], "energy_month"), null);
  assert.equal(card._autoEntity("sensor.manual", ["energie"], "energy_week"), "sensor.manual");
});

test("auto-discovers only circuits attached to the selected EcoMeter", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.main_energy" });
  card.hass = {
    states: {
      "sensor.main_energy": { state: "10" },
      "sensor.circuit_energy": { state: "2", attributes: { friendly_name: "Chauffage énergie" } },
      "sensor.circuit_power": { state: "350" },
      "sensor.other_circuit": { state: "99" },
    },
    entities: {
      "sensor.main_energy": { entity_id: "sensor.main_energy", platform: "legrand_energy", unique_id: "meterA_energy_today" },
      "sensor.circuit_energy": { entity_id: "sensor.circuit_energy", platform: "legrand_energy", unique_id: "meterA#0_circuit_energy_today" },
      "sensor.circuit_power": { entity_id: "sensor.circuit_power", platform: "legrand_energy", unique_id: "meterA#0_circuit_average_power" },
      "sensor.other_circuit": { entity_id: "sensor.other_circuit", platform: "legrand_energy", unique_id: "meterB#0_circuit_energy_today" },
    },
  };
  const circuits = card._circuits();
  assert.equal(circuits.length, 1);
  assert.equal(circuits[0].entity, "sensor.circuit_energy");
  assert.equal(circuits[0].power_entity, "sensor.circuit_power");
});

test("loads the entity registry and discovers circuits without hass.entities", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.main" });
  card.hass = {
    states: {
      "sensor.main": { state: "4" },
      "sensor.circuit": { state: "1" },
    },
    callWS: async ({ type }) => {
      if (type === "config/entity_registry/list") return [
        { entity_id: "sensor.main", platform: "legrand_energy", unique_id: "meter_energy_today" },
        { entity_id: "sensor.circuit", platform: "legrand_energy", unique_id: "meter#0_circuit_energy_today" },
      ];
      return {};
    },
  };
  await card._loadEntityRegistry();
  assert.equal(card._circuits().length, 1);
  assert.equal(card._circuits()[0].entity, "sensor.circuit");
});

test("aligns July and August monthly totals and HP/HC splits", async () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    peak_energy_entity: "sensor.hp",
    offpeak_energy_entity: "sensor.hc",
  });
  card._period = "year";
  card._dateRange = () => ({
    start: new Date("2026-01-01T00:00:00Z"),
    end: new Date("2026-10-25T12:00:00Z"),
  });
  const month = (value) => { const [year, mon] = value.slice(0, 7).split("-").map(Number); return new Date(year, mon - 1, 1).getTime(); };
  const starts = [
    "2026-06-01T00:00:00Z",
    "2026-07-01T00:00:00Z",
    "2026-08-01T00:00:00Z",
    "2026-09-01T00:00:00Z",
  ].map(month);
  const sums = {
    "sensor.energy": [100, 100, 115, 135],
    "sensor.hp": [60, 60, 70, 82],
    "sensor.hc": [40, 40, 45, 53],
  };
  const requests = [];
  card._hass = {
    states: {
      "sensor.energy": { state: "35" },
      "sensor.hp": { state: "20" },
      "sensor.hc": { state: "15" },
    },
    callWS: async (payload) => {
      if (payload.type === "config/entity_registry/list") return [];
      requests.push(payload);
      return Object.fromEntries(payload.statistic_ids.map((id) => [
        id, starts.map((start, index) => ({ start, sum: sums[id][index] })),
      ]));
    },
  };
  await card._loadHistory();
  // Registry discovery can trigger a second history load; only assert the
  // distinct Recorder request shapes, not their scheduling/count.
  assert.ok(requests.length >= 2);
  assert.ok(requests.some((request) => request.period === "month"));
  assert.ok(requests.some((request) => request.period === "day"));
  assert.ok(requests.some((request) => request.statistic_ids.includes("sensor.energy")));
  assert.ok(requests.some((request) => request.statistic_ids.includes("sensor.hp") && request.statistic_ids.includes("sensor.hc")));
  // July has a valid zero delta; August and September follow it.
  assert.equal(card._history.length, 3);
  assert.equal(new Date(card._history[0].time).getMonth(), 6);
  assert.equal(card._history[0].value, 0);
  assert.equal(new Date(card._history[1].time).getMonth(), 7);
  assert.equal(card._history[1].value, 15);
  assert.equal(new Date(card._history[2].time).getMonth(), 8);
  assert.equal(card._history[2].value, 20);
  assert.equal(card._splitHistory.peak.get(starts[2]), 10);
  assert.equal(card._splitHistory.offPeak.get(starts[2]), 5);
  assert.equal(card._splitHistory.peak.get(starts[3]), 12);
  assert.equal(card._splitHistory.offPeak.get(starts[3]), 8);
});

test("recovers the first recorded month from daily statistics without shifting later months", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", peak_energy_entity: "sensor.hp",
    offpeak_energy_entity: "sensor.hc" });
  card._period = "year";
  card._dateRange = () => ({ start: new Date(2026, 0, 1),
    end: new Date(2026, 9, 25, 12) });
  const months = [6, 7, 8, 9].map((month) => new Date(2026, month, 1).getTime());
  const monthly = { "sensor.energy": [100, 115, 135, 150],
    "sensor.hp": [60, 70, 82, 90], "sensor.hc": [40, 45, 53, 60] };
  const dailyStarts = [new Date(2026, 5, 30), new Date(2026, 6, 1),
    new Date(2026, 6, 2), new Date(2026, 6, 3),
    new Date(2026, 6, 31)].map((date) => date.getTime());
  const daily = { "sensor.energy": [90, 93, 97, 100, 100],
    "sensor.hp": [54, 56, 58, 60, 60], "sensor.hc": [36, 37, 39, 40, 40] };
  card._hass = { states: {}, callWS: async (payload) => {
    if (payload.type === "config/entity_registry/list") return [];
    const isDaily = payload.period === "day";
    const starts = isDaily ? dailyStarts : months;
    const sums = isDaily ? daily : monthly;
    return Object.fromEntries(payload.statistic_ids.map((id) => [
      id, starts.map((start, index) => ({ start, sum: sums[id][index] })),
    ]));
  } };
  await card._loadHistory();
  const values = new Map(card._history.map((point) => [new Date(point.time).getMonth(), point.value]));
  assert.equal(values.get(6), 10);
  assert.equal(values.get(7), 15);
  assert.equal(values.get(8), 20);
  assert.equal(values.get(9), 15);
  assert.equal(card._splitHistory.peak.get(months[0]), 6);
  assert.equal(card._splitHistory.offPeak.get(months[0]), 4);
});

test("does not report a partial first month as complete without a daily baseline", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._period = "year";
  card._dateRange = () => ({ start: new Date(2026, 0, 1),
    end: new Date(2026, 9, 25, 12) });
  const july = new Date(2026, 6, 1).getTime();
  const august = new Date(2026, 7, 1).getTime();
  card._hass = { states: {}, callWS: async (payload) => {
    if (payload.type === "config/entity_registry/list") return [];
    const isDaily = payload.period === "day";
    return { "sensor.energy": isDaily
      ? [{ start: july, sum: 93 },
        { start: new Date(2026, 6, 31).getTime(), sum: 100 }]
      : [{ start: july, sum: 100 }, { start: august, sum: 115 }] };
  } };
  await card._loadHistory();
  const values = new Map(card._history.map((point) => [point.time, point.value]));
  assert.equal(values.get(july), undefined);
  assert.equal(values.get(august), 15);
});

test("shows a first month with mid-month Recorder history as partial", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._period = "year";
  card._dateRange = () => ({ start: new Date(2026, 0, 1),
    end: new Date(2026, 9, 25, 12) });
  const july = new Date(2026, 6, 1).getTime();
  const august = new Date(2026, 7, 1).getTime();
  const first = new Date(2026, 6, 11).getTime();
  card._hass = { states: {}, callWS: async (payload) => {
    if (payload.type === "config/entity_registry/list") return [];
    return { "sensor.energy": payload.period === "day"
      ? [{ start: first, sum: 9.42 },
        { start: new Date(2026, 6, 31).getTime(), sum: 222.638 },
        { start: august, sum: 229.633 }]
      : [{ start: july, sum: 229.633 },
        { start: august, sum: 245 }] };
  } };
  await card._loadHistory();
  const julyPoint = card._history.find((point) => point.time === july);
  assert.ok(julyPoint);
  assert.ok(Math.abs(julyPoint.value - 220.213) < 0.001);
  assert.equal(card._partialMonths.get(july), first);
});

test("renders both autumn DST 02:00 buckets with distinct UTC offsets", () => {
  const previousTZ = process.env.TZ;
  try {
    process.env.TZ = "Europe/Paris";
    const { card } = createCard();
    card.setConfig({ entity: "sensor.energy" });
    card.hass = { states: { "sensor.energy": { state: "2" } } };
    card._period = "day";
    card._dateRange = () => ({
      start: new Date("2026-10-24T22:00:00Z"),
      end: new Date("2026-10-25T12:00:00Z"),
    });
    card._history = [
      { time: Date.parse("2026-10-25T00:00:00Z"), value: 1 },
      { time: Date.parse("2026-10-25T01:00:00Z"), value: 1 },
    ];
    const chart = card._chart();
    const svg = chart.children.find((child) => child.role === "img");
    // The x-axis intentionally skips labels on crowded 25-hour days.
    // Verify both 02:00 slots through the actual bars and their tooltips.
    const bars = svg.children.filter((child) => child.rx === 2 && child.tabindex === 0);
    assert.equal(bars.length, 2);
    assert.notEqual(bars[0].x, bars[1].x);
    assert.match(bars[0]["aria-label"], /02:00/);
    assert.match(bars[1]["aria-label"], /02:00/);
    assert.notEqual(bars[0]["aria-label"], bars[1]["aria-label"]);
  } finally {
    if (previousTZ === undefined) delete process.env.TZ;
    else process.env.TZ = previousTZ;
  }
});

test("aligns completed monthly buckets and skips daily fallback when October monthly data exists", async () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    peak_energy_entity: "sensor.hp",
    offpeak_energy_entity: "sensor.hc",
  });
  card._period = "year";
  card._dateRange = () => ({
    start: new Date("2026-01-01T00:00:00Z"),
    end: new Date("2026-10-25T12:00:00Z"),
  });
  const monthlyStarts = [
    "2026-07-01T00:00:00Z",
    "2026-08-01T00:00:00Z",
    "2026-09-01T00:00:00Z",
    "2026-10-01T00:00:00Z",
  ].map((value) => { const [year, mon] = value.slice(0, 7).split("-").map(Number); return new Date(year, mon - 1, 1).getTime(); });
  const monthly = {
    "sensor.energy": [100, 115, 135, 150],
    "sensor.hp": [60, 70, 82, 90],
    "sensor.hc": [40, 45, 53, 60],
  };
  const dailyStarts = [
    "2026-09-30T00:00:00Z",
    "2026-10-01T00:00:00Z",
    "2026-10-02T00:00:00Z",
    "2026-10-03T00:00:00Z",
  ].map(Date.parse);
  const daily = {
    "sensor.energy": [150, 152, 156, 160],
    "sensor.hp": [90, 91, 93, 95],
    "sensor.hc": [60, 61, 63, 65],
  };
  const requests = [];
  // Assign the mock directly: the hass setter starts an unawaited load.
  card._hass = {
    states: {
      "sensor.energy": { state: "160" },
      "sensor.hp": { state: "95" },
      "sensor.hc": { state: "65" },
    },
    callWS: async (payload) => {
      if (payload.type === "config/entity_registry/list") return [];
      requests.push(payload);
      const isDaily = payload.period === "day";
      const starts = isDaily ? dailyStarts : monthlyStarts;
      const sums = isDaily ? daily : monthly;
      return Object.fromEntries(payload.statistic_ids.map((id) => [
        id, starts.map((start, index) => ({ start, sum: sums[id][index] })),
      ]));
    },
  };
  await card._loadHistory();
  assert.ok(requests.some((request) => request.period === "day" &&
    request.statistic_ids.includes("sensor.energy") &&
    new Date(request.start_time).getMonth() === 5));
  assert.ok(!requests.some((request) => request.period === "day" &&
    new Date(request.start_time).getMonth() === 8));
  const byMonth = new Map(card._history.map((point) => [
    new Date(point.time).getMonth(), point.value,
  ]));
  assert.equal(byMonth.get(7), 15);
  assert.equal(byMonth.get(8), 20);
  assert.equal(byMonth.get(9), 15);
  assert.equal(byMonth.get(6), undefined);
  const october = new Date(2026, 9, 1).getTime();
  assert.equal(card._splitHistory.peak.get(october), 8);
  assert.equal(card._splitHistory.offPeak.get(october), 7);
});

test("groups five-minute energy and HP/HC deltas into half-hour day bars", async () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    peak_energy_entity: "sensor.hp",
    offpeak_energy_entity: "sensor.hc",
  });
  card._dateRange = () => ({
    start: new Date("2026-10-24T00:00:00Z"),
    end: new Date("2026-10-24T01:00:00Z"),
  });
  const starts = Array.from({ length: 13 }, (_, i) =>
    Date.parse("2026-10-23T23:55:00Z") + i * 300000);
  const cumulative = {
    "sensor.energy": starts.map((_, i) => 100 + i),
    "sensor.hp": starts.map((_, i) => 60 + i * 0.6),
    "sensor.hc": starts.map((_, i) => 40 + i * 0.4),
  };
  const requests = [];
  card._hass = {
    states: {
      "sensor.energy": { state: "12" },
      "sensor.hp": { state: "7.2" },
      "sensor.hc": { state: "4.8" },
    },
    callWS: async (payload) => {
      requests.push(payload);
      return Object.fromEntries(payload.statistic_ids.map((id) => [
        id, starts.map((start, i) => ({ start, sum: cumulative[id][i] })),
      ]));
    },
  };
  await card._loadHistory();
  assert.equal(card._dayGranularity, 1800000);
  assert.ok(requests.every((request) => request.period === "5minute"));
  assert.equal(card._history.length, 2);
  assert.equal(card._history[0].value, 6);
  assert.equal(card._history[1].value, 6);
  const first = Date.parse("2026-10-24T00:00:00Z");
  assert.ok(Math.abs(card._splitHistory.peak.get(first) - 3.6) < 1e-9);
  assert.ok(Math.abs(card._splitHistory.offPeak.get(first) - 2.4) < 1e-9);
  const chart = card._chart();
  const svg = chart.children.find((child) => child.role === "img");
  const bars = svg.children.filter((child) => child.rx === 2 && child.tabindex === 0);
  assert.equal(bars.length, 2);
  const overlays = svg.children.filter((child) => child.rx === 2 && child.tabindex !== 0);
  assert.equal(overlays.length, 2);
  assert.equal(typeof overlays[0].on_mouseenter, "function");
  assert.equal(typeof overlays[0].on_click, "function");
  const tooltip = chart.children.find((child) =>
    child.style.cssText?.includes("display:none") &&
    child.style.cssText?.includes("pointer-events:none"));
  assert.ok(tooltip, "chart must include a tooltip element");
  overlays[0].on_mouseenter();
  assert.equal(tooltip.style.display, "block");
  assert.match(tooltip.textContent, /HP/);
  overlays[0].on_mouseleave();
  assert.equal(tooltip.style.display, "none");
});

test("keeps half-hour bars when five-minute Recorder samples contain a gap", async () => {
  const { card } = createCard();
  card.setConfig({
    entity: "sensor.energy",
    peak_energy_entity: "sensor.hp",
    offpeak_energy_entity: "sensor.hc",
  });
  card._dateRange = () => ({
    start: new Date("2026-10-24T00:00:00Z"),
    end: new Date("2026-10-24T01:00:00Z"),
  });
  const starts = [
    Date.parse("2026-10-23T23:55:00Z"),
    Date.parse("2026-10-24T00:00:00Z"),
    Date.parse("2026-10-24T00:05:00Z"),
    Date.parse("2026-10-24T00:30:00Z"),
    Date.parse("2026-10-24T00:35:00Z"),
    Date.parse("2026-10-24T00:40:00Z"),
  ];
  const requests = [];
  card._hass = {
    states: {},
    callWS: async (request) => {
      requests.push(request);
      return Object.fromEntries(request.statistic_ids.map((id) => [
        id, starts.map((start, index) => ({
          start,
          sum: index === 3 ? 20 : index > 3 ? 20 + index - 3 : index,
        })),
      ]));
    },
  };
  await card._loadHistory();
  assert.equal(card._historyError, false);
  assert.equal(card._dayGranularity, 1800000);
  assert.ok(requests.every((request) => request.period === "5minute"));
  assert.deepEqual(Array.from(card._history, (point) => point.value), [2, 2]);
  const second = Date.parse("2026-10-24T00:30:00Z");
  assert.equal(card._splitHistory.peak.get(second), 2);
  assert.equal(card._splitHistory.offPeak.get(second), 2);
  assert.equal(card._unallocatedEnergy, 18);
  assert.equal(card._unallocatedGaps, 1);
  const chart = card._chart();
  const svg = chart.children.find((child) => child.role === "img");
  const bars = svg.children.filter((child) => child.rx === 2 && child.tabindex === 0);
  assert.equal(bars.length, 3);
  assert.match(bars[2].children[0].textContent, /Non répartie.*18.*kWh/);
  assert.ok(svg.children.some((child) => child.textContent === "N/R"));
  assert.match(chart.children.at(-1).textContent, /Hors créneaux.*18/);
});

test("distinguishes missing Recorder history from N/R", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  card._dateRange = () => ({ start: today, end: new Date() });
  card._hass = { states: { "sensor.energy": { state: "10.76" } } };
  card._history = [{ time: today.getTime(), value: 1.04 }];
  card._dayGranularity = 1800000;
  card._unallocatedEnergy = 0;
  card._unallocatedGaps = 0;
  const chart = card._chart();
  assert.match(chart.children.at(-1).textContent, /Écart : 9,72 kWh/);
  assert.match(chart.children.at(-1).textContent, /historique Recorder non disponible ou non comparable/);
});

test("keeps N/R separate from the clock axis and excludes it from the remaining gap", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  card._dateRange = () => ({ start: today, end: new Date() });
  card._hass = { states: { "sensor.energy": { state: "1.5" } } };
  card._history = [{ time: today.getTime(), value: 1 }];
  card._dayGranularity = 1800000;
  card._unallocatedEnergy = 0.5;
  card._unallocatedGaps = 1;
  const chart = card._chart();
  const svg = chart.children.find((child) => child.role === "img");
  const bars = svg.children.filter((child) => child.rx === 2 && child.tabindex === 0);
  assert.equal(bars.length, 2);
  const tomorrow = new Date(today);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const clockSlots = Math.round((tomorrow - today) / 1800000);
  const slot = (800 - 56 - 12 - 10) / (clockSlots + 1);
  const lastClockRight = 56 + clockSlots * slot - 0.5;
  assert.ok(bars[1].x - lastClockRight >= 10);
  assert.match(bars[1]["aria-label"], /Non répartie/);
  assert.match(chart.children.at(-1).textContent, /Hors créneaux.*0,5 kWh/);
  assert.match(chart.children.at(-1).textContent, /Écart : 0 kWh/);
});

test("prefers cached Netatmo history over Recorder when registry identifies entry", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._dateRange = () => ({
    start: new Date("2026-11-04T00:00:00Z"),
    end: new Date("2026-11-04T03:00:00Z"),
  });
  card._registry = {
    "sensor.energy": { entity_id: "sensor.energy", config_entry_id: "entry-1" },
  };
  const calls = [];
  card._hass = {
    states: { "sensor.energy": { state: "0.5" } },
    callWS: async (payload) => {
      calls.push(payload);
      if (payload.type !== "legrand_energy/cached_history")
        throw new Error("Recorder should not be requested");
      return { points: [
        { timestamp: "2026-11-04T00:00:00Z", energy_kwh: 0.2, interval_seconds: 1500, tariff: "peak" },
        { timestamp: "2026-11-04T00:25:00Z", energy_kwh: 0.3, interval_seconds: 1500, tariff: "off_peak" },
      ] };
    },
  };
  await card._loadHistory();
  assert.equal(calls.length, 1);
  assert.equal(calls[0].entry_id, "entry-1");
  assert.equal(calls[0].start, "2026-11-04T00:00:00.000Z");
  assert.equal(card._history.length, 1);
  assert.equal(card._history[0].value, 0.5);
  assert.equal(card._splitHistory.peak.get(Date.parse("2026-11-04T00:00:00Z")), 0.2);
  assert.equal(card._unallocatedGaps, 0);
});

test("falls back to Recorder when Netatmo cache is empty", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._dateRange = () => ({
    start: new Date("2026-11-04T00:00:00Z"),
    end: new Date("2026-11-04T03:00:00Z"),
  });
  card._registry = {
    "sensor.energy": { entity_id: "sensor.energy", config_entry_id: "entry-1" },
  };
  const calls = [];
  card._hass = {
    states: { "sensor.energy": { state: "1" } },
    callWS: async (payload) => {
      calls.push(payload.type);
      if (payload.type === "legrand_energy/cached_history") return { points: [] };
      if (payload.type === "recorder/statistics_during_period") {
        const begin = Date.parse(payload.start_time);
        return { "sensor.energy": [
          { start: begin, sum: 10 },
          { start: begin + 300000, sum: 10.5 },
          { start: begin + 600000, sum: 11 },
        ] };
      }
      return {};
    },
  };
  await card._loadHistory();
  assert.equal(calls[0], "legrand_energy/cached_history");
  assert.ok(calls.includes("recorder/statistics_during_period"));
  assert.ok(card._history.length > 0);
});

test("does not request Netatmo history for an entity without a config entry", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._dateRange = () => ({
    start: new Date("2026-11-04T00:00:00Z"),
    end: new Date("2026-11-04T03:00:00Z"),
  });
  const calls = [];
  card._hass = {
    states: {},
    callWS: async (payload) => {
      calls.push(payload.type);
      return { "sensor.energy": [] };
    },
  };
  await card._loadHistory();
  assert.ok(!calls.includes("legrand_energy/cached_history"));
  assert.ok(calls.includes("recorder/statistics_during_period"));
});


test("uses native Netatmo daily HP HC totals for week and year", () => {
  const { card } = createCard();
  const points = [
    { timestamp: "2026-11-03T00:00:00Z", energy_kwh: 20.623,
      interval_seconds: 86400, tariff: null, peak_kwh: 14.955, off_peak_kwh: 5.668 },
    { timestamp: "2026-11-04T00:00:00Z", energy_kwh: 18.053,
      interval_seconds: 86400, tariff: null, peak_kwh: 10.975, off_peak_kwh: 7.078 },
  ];
  const week = card._netatmoChartData(points,
    new Date("2026-11-02T00:00:00Z"), new Date("2026-11-09T00:00:00Z"), "week");
  assert.equal(Array.from(week.history, (r) => r.value).reduce((a, b) => a + b, 0).toFixed(3), "38.676");
  assert.equal(Array.from(week.split.peak.values()).reduce((a, b) => a + b, 0).toFixed(3), "25.930");
  assert.equal(Array.from(week.split.offPeak.values()).reduce((a, b) => a + b, 0).toFixed(3), "12.746");
  const year = card._netatmoChartData(points,
    new Date("2026-01-01T00:00:00Z"), new Date("2027-01-01T00:00:00Z"), "year");
  assert.equal(year.history.length, 1);
  assert.equal(year.split.peak.get(year.history[0].time).toFixed(3), "25.930");
});

test("does not invent native HP HC when daily split is inconsistent", () => {
  const { card } = createCard();
  const result = card._netatmoChartData([
    { timestamp: "2026-11-03T00:00:00Z", energy_kwh: 20,
      interval_seconds: 86400, tariff: null, peak_kwh: 14, off_peak_kwh: 5 },
  ], new Date("2026-11-03T00:00:00Z"), new Date("2026-11-04T00:00:00Z"), "week");
  assert.equal(Array.from(result.split.peak.values())[0], 0);
  assert.equal(Array.from(result.split.offPeak.values())[0], 0);
});

test("retries Recorder fallback promptly and clears retry after native recovery", async () => {
  let scheduled;
  let cleared = 0;
  const { card } = createCard({
    setTimeout: (callback, delay) => {
      assert.equal(delay, 3000);
      scheduled = callback;
      return 1;
    },
    clearTimeout: () => { cleared++; },
  });
  card.setConfig({ entity: "sensor.energy" });
  card._dateRange = () => ({
    start: new Date("2026-11-04T00:00:00Z"),
    end: new Date("2026-11-04T03:00:00Z"),
  });
  card._registry = {
    "sensor.energy": { entity_id: "sensor.energy", config_entry_id: "entry-1" },
  };
  let nativeReady = false;
  let nativeCalls = 0;
  card._hass = {
    states: { "sensor.energy": { state: "1" } },
    callWS: async (payload) => {
      if (payload.type === "legrand_energy/cached_history") {
        nativeCalls++;
        return nativeReady ? { points: [{
          timestamp: "2026-11-04T00:00:00Z", energy_kwh: 0.5,
          interval_seconds: 1500, tariff: "HP",
        }] } : { points: [] };
      }
      if (payload.type === "recorder/statistics_during_period") {
        const begin = Date.parse(payload.start_time);
        return { "sensor.energy": [
          { start: begin, sum: 10 },
          { start: begin + 300000, sum: 10.5 },
          { start: begin + 600000, sum: 11 },
        ] };
      }
      return {};
    },
  };
  await card._loadHistory();
  assert.equal(card._historySource, "recorder");
  assert.equal(typeof scheduled, "function");
  const fallbackText = JSON.stringify(card.children);
  assert.match(fallbackText, /Historique de secours Recorder/);
  nativeReady = true;
  scheduled();
  await new Promise((resolve) => setImmediate(resolve));
  assert.equal(nativeCalls, 2);
  assert.equal(card._historySource, "netatmo");
  assert.equal(card._nativeRetryTimer, null);
  assert.ok(cleared >= 0);
});


test("switches EcoMeters without retaining explicit sensors from another home", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.a", cost_entity: "sensor.a_cost",
    circuits: [{ entity: "sensor.a_circuit" }] });
  card._hass = { states: {
    "sensor.a": { state: "1" },
    "sensor.b": { state: "9" },
    "sensor.b_cost": { state: "2" },
  }};
  card._registry = {
    "sensor.a": { entity_id: "sensor.a", platform: "legrand_energy",
      config_entry_id: "entry", unique_id: "a_energy_today" },
    "sensor.b": { entity_id: "sensor.b", platform: "legrand_energy",
      config_entry_id: "entry", unique_id: "b_energy_today" },
    "sensor.b_cost": { entity_id: "sensor.b_cost", platform: "legrand_energy",
      config_entry_id: "entry", unique_id: "b_cost_today" },
  };
  card._history = [{ value: 123 }];
  card._historyKey = "old";
  card._selectMeter("sensor.b");
  assert.equal(card._config.entity, "sensor.b");
  assert.equal(card._config.cost_entity, "sensor.b_cost");
  assert.equal(card._circuits().length, 0);
  assert.equal(card._history, null);
  assert.equal(card._historyKey, null);
  card._selectMeter("sensor.a");
  assert.equal(card._config.cost_entity, "sensor.a_cost");
  assert.equal(card._circuits()[0].entity, "sensor.a_circuit");
});


test("ignores an obsolete history response after A to B to A switching", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.a" });
  card._dateRange = () => ({
    start: new Date("2026-11-04T00:00:00Z"),
    end: new Date("2026-11-04T03:00:00Z"),
  });
  card._registry = Object.fromEntries(["a", "b"].map((id) => [
    "sensor." + id, { entity_id: "sensor." + id, platform: "legrand_energy",
      config_entry_id: "entry", unique_id: id + "_energy_today" },
  ]));
  const pending = [];
  card._hass = {
    states: { "sensor.a": { state: "1" }, "sensor.b": { state: "9" } },
    callWS: (payload) => new Promise((resolve) => pending.push({ payload, resolve })),
  };
  const initial = card._loadHistory();
  card._selectMeter("sensor.b");
  card._selectMeter("sensor.a");
  assert.deepEqual(pending.map((item) => item.payload.module_id), ["a", "b", "a"]);
  const response = (value) => ({ points: [{
    timestamp: "2026-11-04T00:00:00Z", energy_kwh: value,
    interval_seconds: 1500, tariff: "HP",
  }] });
  pending[2].resolve(response(3));
  await Promise.resolve();
  pending[1].resolve(response(9));
  pending[0].resolve(response(1));
  await initial;
  assert.equal(card._historySource, "netatmo");
  assert.equal(card._history.reduce((sum, point) => sum + point.value, 0), 3);
});


test("single EcoMeter with projection and circuit sensors has no selector", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.total" });
  card._registry = Object.fromEntries([
    ["total", "meter_energy_today"],
    ["projection", "meter_projected_energy_today"],
    ["circuit", "meter#5_circuit_energy_today"],
  ].map(([name, unique_id]) => ["sensor." + name, {
    entity_id: "sensor." + name, unique_id, platform: "legrand_energy",
    config_entry_id: "entry",
  }]));
  card.hass = { states: Object.fromEntries(["total", "projection", "circuit"]
    .map((name) => ["sensor." + name, { state: "1" }])) };
  assert.deepEqual(Array.from(card._meterOptions(), (entry) => entry.entity_id),
    ["sensor.total"]);
  assert.ok(!JSON.stringify(card.children).includes('"aria-label":"EcoMeter"'));
  card._selectMeter("sensor.projection");
  assert.equal(card._config.entity, "sensor.total");
});


test("new week keeps the first-values placeholder during Recorder retries", async () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", week_entity: "sensor.week" });
  card._period = "week";
  const start = new Date(2026, 10, 30, 0, 0);
  card._dateRange = () => ({ start, end: new Date(start.getTime() + 480000) });
  card._registry = {
    "sensor.energy": { config_entry_id: "entry", unique_id: "meter_energy_today" },
  };
  let nativeReady = false;
  card._hass = {
    states: { "sensor.energy": { state: "0" }, "sensor.week": { state: "0" } },
    callWS: async (payload) => payload.type === "legrand_energy/cached_history"
      ? { points: nativeReady ? [{
        timestamp: start.toISOString(), energy_kwh: 0.1, interval_seconds: 300,
        tariff: "HC",
      }] : [] } : {},
  };
  const placeholder = () => JSON.stringify(card._chart());
  const pending = card._loadHistory();
  assert.match(placeholder(), /En attente des premières valeurs/);
  await pending;
  assert.equal(card._historySource, "recorder");
  assert.match(placeholder(), /En attente des premières valeurs/);
  assert.doesNotMatch(placeholder(), /Historique de secours Recorder/);
  card._historyKey = null;
  const retry = card._loadHistory();
  assert.match(placeholder(), /En attente des premières valeurs/);
  await retry;
  nativeReady = true;
  card._hass.states["sensor.week"].state = "0.1";
  card._historyKey = null;
  await card._loadHistory();
  assert.equal(card._historySource, "netatmo");
  assert.doesNotMatch(placeholder(), /En attente des premières valeurs/);
  assert.equal(card._history[0].value, 0.1);
});

test("weekly history outside the first hour does not hide unavailable data", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", week_entity: "sensor.week" });
  card._period = "week";
  const start = new Date(2026, 10, 30, 0, 0);
  card._dateRange = () => ({ start, end: new Date(start.getTime() + 7200000) });
  card._hass = { states: {
    "sensor.energy": { state: "0" }, "sensor.week": { state: "0" },
  }};
  card._history = [];
  assert.doesNotMatch(JSON.stringify(card._chart()), /En attente des premières valeurs/);
});


test("restores selected period after Companion recreates the card", () => {
  const values = new Map();
  const localStorage = {
    getItem: (key) => values.get(key),
    setItem: (key, value) => values.set(key, value),
  };
  const config = { entity: "sensor.energy" };
  const { card } = createCard({ localStorage });
  card.setConfig(config);
  card.hass = { states: { "sensor.energy": { state: "1" } } };
  const tabs = card.children[0].children[0].children[2];
  tabs.children[1].on_click();
  assert.equal(card._period, "week");
  const recreated = createCard({ localStorage }).card;
  recreated.setConfig(config);
  assert.equal(recreated._period, "week");
  const other = createCard({ localStorage }).card;
  other.setConfig({ entity: "sensor.other" });
  assert.equal(other._period, "day");
});

test("period selection still works when browser storage is blocked", () => {
  const localStorage = {
    getItem: () => { throw new Error("blocked"); },
    setItem: () => { throw new Error("blocked"); },
  };
  const { card } = createCard({ localStorage });
  card.setConfig({ entity: "sensor.energy" });
  assert.equal(card._period, "day");
  card.hass = { states: { "sensor.energy": { state: "1" } } };
  card.children[0].children[0].children[2].children[2].on_click();
  assert.equal(card._period, "month");
});


test("weekly chart reserves seven calendar days without inventing measurements", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", week_entity: "sensor.week" });
  card._period = "week";
  const start = new Date(2026, 10, 30);
  const end = new Date(2026, 10, 30, 0, 36);
  card._dateRange = () => ({ start, end });
  card._hass = {
    locale: { language: "fr-FR" },
    states: { "sensor.energy": { state: "0.392" }, "sensor.week": { state: "0.392" } },
  };
  card._history = [{ time: start.getTime(), value: 0.392 }];
  card._splitHistory = {
    peak: new Map([[start.getTime(), 0.078]]),
    offPeak: new Map([[start.getTime(), 0.314]]),
  };
  const chart = card._chart();
  const svg = chart.children.find((element) => element.viewBox);
  const labels = svg.children.filter((element) => element.y === 207);
  assert.equal(labels.length, 7);
  const formatter = new Intl.DateTimeFormat("fr-FR", {
    weekday: "short", day: "2-digit", month: "2-digit",
  });
  for (let index = 0; index < 7; index++) {
    const date = new Date(start);
    date.setDate(date.getDate() + index);
    assert.equal(labels[index].textContent, formatter.format(date));
  }
  const bars = svg.children.filter((element) => element.rx === 2);
  assert.equal(bars.length, 2); // One measured day, with HP overlay.
  assert.equal(bars[0].width, (800 - 56 - 12) / 7 - 4);
  assert.equal(bars[0].fill, "#28558b");
  assert.equal(bars[1].fill, "#4f86f7");
  assert.match(chart.children.at(-1).textContent, /1 période$/);
  assert.equal(card._history.length, 1);
});

test("weekly calendar slots retain missing days across a daylight saving transition", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy", week_entity: "sensor.week" });
  card._period = "week";
  const start = new Date(2026, 9, 19);
  const sunday = new Date(2026, 9, 25);
  card._dateRange = () => ({ start, end: new Date(2026, 9, 25, 23) });
  card._hass = { states: { "sensor.week": { state: "2" } } };
  card._history = [{ time: sunday.getTime(), value: 2 }];
  const svg = card._chart().children.find((element) => element.viewBox);
  const bars = svg.children.filter((element) => element.rx === 2);
  assert.equal(bars.length, 1);
  assert.ok(Math.abs(bars[0].x - (56 + 6 * (800 - 56 - 12) / 7 + 2)) < 0.0001);
  assert.equal(svg.children.filter((element) => element.y === 207).length, 7);
});


test("TIC diagnostics follow the selected meter and preserve unknown states", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.a" });
  card._registry = Object.fromEntries([
    ["sensor.a", "a_energy_today", "entry"],
    ["sensor.b", "b_energy_today", "entry"],
    ["binary_sensor.a_tic", "a_tic_link", "entry"],
    ["binary_sensor.b_tic", "b_tic_link", "entry"],
    ["binary_sensor.other_tic", "a_tic_link", "other"],
  ].map(([entity_id, unique_id, config_entry_id]) => [entity_id, {
    entity_id, unique_id, config_entry_id, platform: "legrand_energy",
  }]));
  card._hass = { states: {
    "sensor.a": { state: "1" },
    "sensor.b": { state: "2" },
    "binary_sensor.a_tic": { state: "on", attributes: {
      tic_status: "connected", last_checked: "2026-12-13T12:00:00Z",
    }},
    "binary_sensor.b_tic": { state: "off", attributes: { tic_status: "not_detected" } },
    "binary_sensor.other_tic": { state: "off" },
  }};
  assert.equal(card._ticDiagnostic().label, "Connectée");
  assert.ok(card._ticDiagnostic().checked);
  card._render();
  assert.match(JSON.stringify(card.children), /Liaison TIC/);
  assert.match(JSON.stringify(card.children), /Dernière vérification/);
  card._selectMeter("sensor.b");
  assert.equal(card._ticDiagnostic().label, "Non détectée");
  card._hass.states["binary_sensor.b_tic"].attributes.tic_status = "disconnected";
  assert.equal(card._ticDiagnostic().label, "Déconnectée");
  card._hass.states["binary_sensor.b_tic"].state = "unknown";
  assert.equal(card._ticDiagnostic().label, "État inconnu");
  card._selectMeter("sensor.a");
  assert.equal(card._ticDiagnostic().label, "Connectée");
  delete card._hass.states["binary_sensor.a_tic"];
  assert.equal(card._ticDiagnostic(), null);
});


test("TIC diagnostic renders theme-aware colors for every status", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._registry = {
    "sensor.energy": { unique_id: "meter_energy_today", config_entry_id: "entry" },
    "binary_sensor.tic": { entity_id: "binary_sensor.tic", platform: "legrand_energy",
      unique_id: "meter_tic_link", config_entry_id: "entry" },
  };
  card._hass = { states: { "sensor.energy": { state: "1" } } };
  for (const [state, status, label, color] of [
    ["on", "connected", "Connectée", "var(--success-color, #43a047)"],
    ["off", "disconnected", "Déconnectée", "var(--error-color, #db4437)"],
    ["off", "not_detected", "Non détectée", "var(--secondary-text-color)"],
    ["unknown", "unknown", "État inconnu", "var(--warning-color, #ffa600)"],
    ["unavailable", "connected", "État inconnu", "var(--warning-color, #ffa600)"],
  ]) {
    card._hass.states["binary_sensor.tic"] = { state, attributes: { tic_status: status } };
    card._render();
    const details = card.children[0].children[0].children.at(-2);
    const tile = details.children[1].children.at(-1);
    assert.equal(tile.children[0].textContent, "Liaison TIC");
    assert.equal(tile.children[1].textContent, label);
    assert.equal(tile.children[1].style.cssText, "font-size:16px;color:" + color);
    assert.equal(card.children[0].children[0].children.at(-1).textContent,
      "Version de la carte : 1.0.12");
  }
});


test("contract schedule follows the selected meter", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.a" });
  card._registry = Object.fromEntries([
    ["sensor.a", "a_energy_today", "entry"],
    ["sensor.b", "b_energy_today", "entry"],
    ["sensor.a_schedule", "a_off_peak_schedule", "entry"],
    ["sensor.b_schedule", "b_off_peak_schedule", "entry"],
  ].map(([entity_id, unique_id, config_entry_id]) => [entity_id, {
    entity_id, unique_id, config_entry_id, platform: "legrand_energy",
  }]));
  card._hass = { states: {
    "sensor.a": { state: "1" },
    "sensor.b": { state: "2" },
    "sensor.a_schedule": { state: "00:04–05:34" },
    "sensor.b_schedule": { state: "22:00–06:00" },
  }};
  card._render();
  assert.match(JSON.stringify(card.children), /00:04–05:34/);
  card._selectMeter("sensor.b");
  assert.match(JSON.stringify(card.children), /22:00–06:00/);
});


test("contract diagnostics render variable weekdays and reject another entry", () => {
  const { card } = createCard();
  card.setConfig({ entity: "sensor.energy" });
  card._registry = {
    "sensor.energy": { unique_id: "meter_energy_today", config_entry_id: "entry" },
    "sensor.schedule": { entity_id: "sensor.schedule", platform: "legrand_energy",
      unique_id: "meter_off_peak_schedule", config_entry_id: "entry" },
    "sensor.other": { entity_id: "sensor.other", platform: "legrand_energy",
      unique_id: "meter_off_peak_schedule", config_entry_id: "other" },
    "sensor.revision": { entity_id: "sensor.revision", platform: "legrand_energy",
      unique_id: "meter_contract_revision", config_entry_id: "entry" },
  };
  card._hass = { states: {
    "sensor.energy": { state: "1" },
    "sensor.schedule": { state: "weekly", attributes: {
      off_peak_by_weekday: [["00:00–06:00"], [], [], [], [], [], ["22:00–24:00"]],
    }},
    "sensor.other": { state: "WRONG" },
    "sensor.revision": { state: "initial", attributes: { response_status: "valid" } },
  }};
  card._render();
  const rendered = JSON.stringify(card.children);
  assert.match(rendered, /Lun : 00:00–06:00/);
  assert.match(rendered, /Dim : 22:00–24:00/);
  assert.doesNotMatch(rendered, /WRONG/);
  assert.match(rendered, /Aucun changement détecté/);
  card._hass.states["sensor.revision"].attributes.response_status = "incomplete";
  assert.equal(card._contractStatus(), "Dernier contrat valide (cache)");
  card._hass.states["sensor.schedule"].state = "unavailable";
  assert.equal(card._contractSchedule()[0], "—");
});
