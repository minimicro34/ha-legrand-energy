/* Legrand Energy Lovelace card — bundled with the integration. */
const LEGRAND_ENERGY_CARD_VERSION = "1.0.12";
class LegrandEnergyCard extends HTMLElement {
  setConfig(config) {
    if (!config || typeof config.entity !== "string" || !config.entity.trim()) {
      throw new Error("Legrand Energy: an energy entity is required");
    }
    this._clearNativeRetry();
    this._baseConfig = { ...config };
    this._config = { ...config };
    this._period = this._period || this._restorePeriod(config) || "day";
    this._history = null;
    this._historyKey = null;
    this._historySource = null;
    this._lastEnergyAvailable = false;
    this._lastNativeRetry = 0;
    this._nativeRetryTimer = null;
    this._partialMonths = new Map();
    this._tariffHistory = null;
    this._splitHistory = null;
    this._unallocatedEnergy = 0;
    this._unallocatedGaps = 0;
    this._render();
  }

  _periodStorageKey(config = this._baseConfig) {
    return "legrand-energy:period:" + JSON.stringify([
      config?.entity, config?.title || "",
    ]);
  }

  _restorePeriod(config) {
    try {
      const period = localStorage.getItem(this._periodStorageKey(config));
      return ["day", "week", "month", "year"].includes(period) ? period : null;
    } catch (_error) {
      return null;
    }
  }

  _rememberPeriod() {
    try {
      localStorage.setItem(this._periodStorageKey(), this._period);
    } catch (_error) {
      // Storage may be disabled or unavailable in the browser.
    }
  }

  set hass(hass) {
    const wasAvailable = this._lastEnergyAvailable;
    this._hass = hass;
    const isAvailable = Boolean(this._state(this._config?.entity));
    this._lastEnergyAvailable = isAvailable;
    const entryId = (this._registry || hass.entities)?.[this._config?.entity]?.config_entry_id;
    if (this._historySource === "recorder" && entryId && isAvailable &&
        (!wasAvailable || !this._lastNativeRetry)) {
      this._retryNativeHistory();
    }
    this._render();
    this._loadHistory();
    this._loadEntityRegistry();
  }

  disconnectedCallback() {
    this._clearNativeRetry();
  }

  _clearNativeRetry() {
    if (this._nativeRetryTimer !== null && typeof clearTimeout === "function") {
      clearTimeout(this._nativeRetryTimer);
    }
    this._nativeRetryTimer = null;
  }

  _retryNativeHistory() {
    if (this._historySource !== "recorder") return;
    this._clearNativeRetry();
    this._lastNativeRetry = Date.now();
    this._historyKey = null;
    void this._loadHistory();
  }

  _scheduleNativeRetry() {
    this._clearNativeRetry();
    const entryId = (this._registry || this._hass?.entities)?.[this._config?.entity]?.config_entry_id;
    if (this._historySource !== "recorder" || !entryId ||
        typeof setTimeout !== "function") return;
    // Local cached-history request only; no extra private Netatmo API polling.
    this._nativeRetryTimer = setTimeout(() => {
      this._nativeRetryTimer = null;
      this._retryNativeHistory();
    }, 3000);
  }

  async _loadEntityRegistry() {
    if (!this._hass?.callWS || this._registry || this._registryLoading) return;
    this._registryLoading = true;
    try {
      const entries = await this._hass.callWS({ type: "config/entity_registry/list" });
      if (Array.isArray(entries)) {
        this._registry = Object.fromEntries(entries.map((entry) => [entry.entity_id, entry]));
        // The initial statistics request may have run before registry discovery,
        // leaving the HP/HC entity IDs unresolved. Retry with the real IDs.
        // Only reload when tariff sensors can now be resolved. Avoid
        // invalidating an in-flight Recorder request unnecessarily.
        const peak = this._autoEntity(this._config?.peak_energy_entity,
          ["consommation_hp_aujourdhui", "consommation_heures_pleines_aujourd_hui"],
          "energy_peak_today");
        const offPeak = this._autoEntity(this._config?.offpeak_energy_entity,
          ["consommation_hc_aujourdhui", "consommation_heures_creuses_aujourd_hui"],
          "energy_off_peak_today");
        if (peak && offPeak) {
          this._historyKey = null;
          this._loadHistory();
        }
        this._render();
      }
    } catch (_error) {
      // Manual circuit configuration remains available if registry access fails.
    } finally {
      this._registryLoading = false;
    }
  }

  getCardSize() { return 7; }
  getGridOptions() { return { columns: 36, min_columns: 12 }; }
  static getStubConfig() { return { entity: "" }; }

  _state(id) {
    const state = this._hass?.states?.[id];
    return state && !["unknown", "unavailable"].includes(state.state)
      ? state : null;
  }

  _value(id, digits = 2) {
    const state = this._state(id);
    if (!state) return "—";
    const number = Number(state.state);
    const value = Number.isFinite(number)
      ? new Intl.NumberFormat(this._hass?.locale?.language || "fr-FR", {
          maximumFractionDigits: digits,
        }).format(number)
      : state.state;
    return value + (state.attributes?.unit_of_measurement
      ? " " + state.attributes.unit_of_measurement : "");
  }

  _powerFreshness(id) {
    const state = this._state(id);
    const attrs = state?.attributes;
    if (!attrs?.last_measurement) return null;
    const timestamp = new Date(attrs.last_measurement);
    if (!Number.isFinite(timestamp.getTime())) return null;
    const age = Math.max(0, (Date.now() - timestamp.getTime()) / 60000);
    const freshness = age <= 10 ? "Fraîche" : age <= 30 ? "Retardée" :
      age <= 60 ? "Ancienne" : "Expirée";
    return {
      label: freshness + " · " + Math.floor(age) + " min",
      tooltip: "Dernière mesure Legrand : " +
        new Intl.DateTimeFormat(this._hass?.locale?.language || "fr-FR", {
          day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
        }).format(timestamp),
    };
  }

  _freshnessElement(id) {
    const info = this._powerFreshness(id);
    if (!info) return null;
    const indicator = this._element("span", " · " + info.label,
      "font-size:11px;font-weight:400;color:var(--secondary-text-color)");
    indicator.title = info.tooltip;
    return indicator;
  }

  _contractEntity(key) {
    const registry = this._registry || this._hass?.entities;
    const anchor = registry?.[this._config?.entity];
    if (!anchor?.unique_id?.endsWith("_energy_today")) return null;
    const moduleId = anchor.unique_id.slice(0, -"_energy_today".length);
    const matches = Object.values(registry).filter((entry) =>
      entry.platform === "legrand_energy" &&
      entry.config_entry_id === anchor.config_entry_id &&
      entry.unique_id === moduleId + "_" + key &&
      this._hass?.states?.[entry.entity_id]
    );
    return matches.length === 1 ? this._hass.states[matches[0].entity_id] : null;
  }

  _contractSchedule() {
    const state = this._contractEntity("off_peak_schedule");
    if (!state) return null;
    if (["unknown", "unavailable"].includes(state.state)) return ["—"];
    const days = state.attributes?.off_peak_by_weekday;
    if (state.state !== "weekly" || !Array.isArray(days) || days.length !== 7) {
      return [state.state === "weekly" ? "Calendrier hebdomadaire" : state.state];
    }
    const names = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"];
    return days.map((ranges, index) =>
      names[index] + " : " + (Array.isArray(ranges) && ranges.length ? ranges.join(" · ") : "—"));
  }

  _contractStatus() {
    const state = this._contractEntity("contract_revision");
    if (!state) return null;
    if (["unknown", "unavailable"].includes(state.state)) return "État inconnu";
    if (state.attributes?.response_status !== "valid") return "Dernier contrat valide (cache)";
    if (state.state === "initial") return "Aucun changement détecté";
    const raw = state.attributes?.observed_at;
    const date = raw ? new Date(raw) : null;
    return date && Number.isFinite(date.getTime())
      ? "Changement détecté : " + new Intl.DateTimeFormat(
          this._hass?.locale?.language || "fr-FR",
          { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" },
        ).format(date)
      : "Changement détecté";
  }

  _ticDiagnostic() {
    const registry = this._registry || this._hass?.entities;
    const anchor = registry?.[this._config?.entity];
    if (!anchor?.unique_id?.endsWith("_energy_today")) return null;
    const moduleId = anchor.unique_id.slice(0, -"_energy_today".length);
    const matches = Object.values(registry).filter((entry) =>
      entry.platform === "legrand_energy" &&
      entry.config_entry_id === anchor.config_entry_id &&
      entry.unique_id === moduleId + "_tic_link" &&
      this._hass?.states?.[entry.entity_id]
    );
    if (matches.length !== 1) return null;
    const state = this._hass.states[matches[0].entity_id];
    const label = state.state === "on" ? "Connectée" :
      state.state === "off" ? (state.attributes?.tic_status === "not_detected"
        ? "Non détectée" : "Déconnectée") : "État inconnu";
    const color = state.state === "on" ? "var(--success-color, #43a047)" :
      state.state === "off" ? (state.attributes?.tic_status === "not_detected"
        ? "var(--secondary-text-color)" : "var(--error-color, #db4437)") :
      "var(--warning-color, #ffa600)";
    const raw = state.attributes?.last_checked;
    const date = raw ? new Date(raw) : null;
    const checked = date && Number.isFinite(date.getTime())
      ? new Intl.DateTimeFormat(this._hass?.locale?.language || "fr-FR", {
          day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit",
        }).format(date) : null;
    return { label, checked, color };
  }

  _nextTariffChange() {
    const id = this._autoEntity(this._config.next_tariff_change_entity,
      ["prochain_changement_de_tarif"], "next_tariff_change");
    const raw = this._state(id)?.state;
    if (!raw) return null;
    const date = new Date(raw);
    if (!Number.isFinite(date.getTime())) return raw;
    return new Intl.DateTimeFormat(this._hass?.locale?.language || "fr-FR", {
      hour: "2-digit", minute: "2-digit", day: "2-digit", month: "2-digit",
    }).format(date);
  }

  _element(tag, text, css) {
    const el = document.createElement(tag);
    if (text !== undefined) el.textContent = text;
    if (css) el.style.cssText = css;
    return el;
  }

  _row(label, value) {
    const row = this._element("div", undefined,
      "display:flex;justify-content:space-between;gap:12px;padding:8px 0;border-bottom:1px solid var(--divider-color)");
    row.title = label + " : " + value;
    row.append(this._element("span", label), this._element("strong", value));
    return row;
  }

  _autoEntity(explicit, suffixes, registryKey) {
    if (explicit) return explicit;
    const base = this._config?.entity || "";
    const entities = this._registry || this._hass?.entities;
    const anchor = entities?.[base];
    // Registry unique IDs are stable across renames and translations.
    // Restrict matches to the exact EcoMeter module of the selected entity.
    if (anchor?.unique_id?.endsWith("_energy_today") && registryKey) {
      const moduleId = anchor.unique_id.slice(0, -"_energy_today".length);
      const matches = Object.values(entities).filter((entry) =>
        entry.platform === "legrand_energy" &&
        entry.unique_id === moduleId + "_" + registryKey &&
        this._hass?.states?.[entry.entity_id]
      );
      if (matches.length === 1) return matches[0].entity_id;
      // If the registry does not expose the expected unique ID, fall back to
      // the configured module prefix only, never a global entity search.
      // This also supports legacy translated HP/HC entity IDs.
    }
    // Compatibility fallback for older HA frontends without registry metadata.
    const prefix = base.replace(/consommation_aujourd_hui$/, "");
    if (prefix === base) return null;
    for (const suffix of suffixes) {
      const id = prefix + suffix;
      if (this._hass?.states?.[id]) return id;
    }
    return null;
  }

  _meterOptions() {
    const registry = this._registry || this._hass?.entities;
    const anchor = registry?.[this._baseConfig?.entity];
    if (!anchor?.config_entry_id) return [];
    return Object.values(registry).filter((entry) =>
      entry.platform === "legrand_energy" &&
      entry.config_entry_id === anchor.config_entry_id &&
      typeof entry.unique_id === "string" &&
      entry.unique_id.endsWith("_energy_today") &&
      !entry.unique_id.endsWith("_circuit_energy_today") &&
      !entry.unique_id.endsWith("_projected_energy_today") &&
      this._hass?.states?.[entry.entity_id]
    );
  }

  _selectMeter(entity) {
    if (!this._meterOptions().some((entry) => entry.entity_id === entity)) return;
    const base = this._baseConfig;
    if (entity === base.entity) {
      this.setConfig(base);
    } else {
      this.setConfig({ entity, title: base.title });
      this._baseConfig = base;
      const fields = {
        power_entity: "average_power", cost_entity: "cost_today",
        tariff_entity: "current_tariff", current_price_entity: "current_price",
      };
      for (const [key, suffix] of Object.entries(fields)) {
        this._config[key] = this._autoEntity(null, [], suffix);
      }
    }
    this._render();
    void this._loadHistory();
  }

  _circuits() {
    if (Array.isArray(this._config?.circuits) && this._config.circuits.length) {
      return this._config.circuits;
    }
    const registry = this._registry || this._hass?.entities;
    const anchor = registry?.[this._config?.entity];
    if (!anchor?.unique_id?.endsWith("_energy_today")) return [];
    const moduleId = anchor.unique_id.slice(0, -"_energy_today".length);
    const entries = Object.values(registry).filter((entry) =>
      entry.platform === "legrand_energy" &&
      typeof entry.unique_id === "string" &&
      entry.unique_id.startsWith(moduleId + "#") &&
      entry.unique_id.endsWith("_circuit_energy_today") &&
      this._hass?.states?.[entry.entity_id]
    );
    return entries.map((entry) => {
      const moduleKey = entry.unique_id.slice(0, -"_circuit_energy_today".length);
      const power = Object.values(registry).find((candidate) =>
        candidate.platform === "legrand_energy" &&
        candidate.unique_id === moduleKey + "_circuit_average_power" &&
        this._hass?.states?.[candidate.entity_id]
      );
      const friendly = this._hass.states[entry.entity_id].attributes?.friendly_name;
      return {
        name: entry.name || friendly || entry.entity_id,
        entity: entry.entity_id,
        power_entity: power?.entity_id,
      };
    }).sort((a, b) => a.name.localeCompare(b.name));
  }

  _periodEntity() {
    const c = this._config;
    return {
      day: c.entity,
      week: this._autoEntity(c.week_entity, ["energie"], "energy_week"),
      month: this._autoEntity(c.month_entity, ["energie_2"], "energy_month"),
      year: this._autoEntity(c.year_entity, ["energie_3"], "energy_year"),
    }[this._period];
  }

  _dateRange() {
    const now = new Date();
    const start = new Date(now);
    start.setHours(0, 0, 0, 0);
    if (this._period === "week") {
      start.setDate(start.getDate() - ((start.getDay() + 6) % 7));
    } else if (this._period === "month") {
      start.setDate(1);
    } else if (this._period === "year") {
      start.setMonth(0, 1);
    }
    return { start, end: now };
  }

  // Netatmo reports interval energy (Wh decoded to kWh), not cumulative Recorder sums.
  // Keep every timestamp in UTC milliseconds to distinguish repeated DST hours.
  _netatmoBuckets(points, start, end, bucketMs) {
    const buckets = new Map();
    const startMs = start.getTime();
    const endMs = end.getTime();
    if (!(bucketMs > 0) || !(endMs > startMs)) return [];
    for (const point of points) {
      const timestamp = Date.parse(point.timestamp);
      const energy = Number(point.energy_kwh);
      const interval = Number(point.interval_seconds);
      if (!Number.isFinite(timestamp) || timestamp < startMs || timestamp >= endMs ||
          !Number.isFinite(energy) || energy < 0 || !Number.isFinite(interval) || interval <= 0)
        continue;
      // Do not spread a measurement over unreported intervals.
      const bucketStart = startMs + Math.floor((timestamp - startMs) / bucketMs) * bucketMs;
      const previous = buckets.get(bucketStart) || { start: bucketStart, energy_kwh: 0, peak_kwh: 0, offpeak_kwh: 0 };
      previous.energy_kwh += energy;
      if (point.tariff === "HP" || point.tariff === "peak") previous.peak_kwh += energy;
      if (point.tariff === "HC" || point.tariff === "off_peak") previous.offpeak_kwh += energy;
      buckets.set(bucketStart, previous);
    }
    return [...buckets.values()].sort((a, b) => a.start - b.start);
  }

  _netatmoChartData(points, start, end, period = this._period) {
    // Calendar buckets use the browser's local timezone, like the period tabs.
    // Day buckets use elapsed UTC milliseconds to preserve both autumn 02:00 hours.
    const buckets = new Map();
    const startMs = start.getTime();
    const endMs = end.getTime();
    for (const point of points) {
      const timestamp = Date.parse(point.timestamp);
      const energy = Number(point.energy_kwh);
      if (!Number.isFinite(timestamp) || timestamp < startMs || timestamp >= endMs ||
          !Number.isFinite(energy) || energy < 0 ||
          !Number.isFinite(Number(point.interval_seconds)) ||
          Number(point.interval_seconds) <= 0) continue;
      const date = new Date(timestamp);
      const bucket = period === "day"
        ? startMs + Math.floor((timestamp - startMs) / 1800000) * 1800000
        : period === "year"
          ? new Date(date.getFullYear(), date.getMonth(), 1).getTime()
          : new Date(date.getFullYear(), date.getMonth(), date.getDate()).getTime();
      const row = buckets.get(bucket) || { time: bucket, value: 0, peak: 0, offPeak: 0 };
      row.value += energy;
      const nativePeak = point.peak_kwh == null ? 0 : Number(point.peak_kwh);
      const nativeOffPeak = point.off_peak_kwh == null ? 0 : Number(point.off_peak_kwh);
      const nativeValid = Number.isFinite(nativePeak) && Number.isFinite(nativeOffPeak) &&
        nativePeak >= 0 && nativeOffPeak >= 0 &&
        (point.peak_kwh != null || point.off_peak_kwh != null) &&
        Math.abs(nativePeak + nativeOffPeak - energy) < 0.00001;
      if (nativeValid) {
        row.peak += nativePeak;
        row.offPeak += nativeOffPeak;
      } else {
        if (point.tariff === "HP" || point.tariff === "peak") row.peak += energy;
        if (point.tariff === "HC" || point.tariff === "off_peak") row.offPeak += energy;
      }
      buckets.set(bucket, row);
    }
    const rows = [...buckets.values()].sort((a, b) => a.time - b.time);
    return {
      history: rows.map(({ time, value }) => ({ time, value })),
      split: {
        peak: new Map(rows.map((row) => [row.time, row.peak])),
        offPeak: new Map(rows.map((row) => [row.time, row.offPeak])),
      },
    };
  }

  async _loadHistory() {
    if (!this._hass?.callWS || !this._config) return;
    const entity = this._config.entity;
    const { start, end } = this._dateRange();
    const period = this._period === "day" ? "5minute" :
      this._period === "year" ? "month" : "day";
    // Include the preceding bucket to calculate the first visible delta.
    const queryStart = new Date(start);
    if (period === "5minute") queryStart.setTime(queryStart.getTime() - 300000);
    else if (period === "month") queryStart.setMonth(queryStart.getMonth() - 1);
    else queryStart.setDate(queryStart.getDate() - 1);
    const key = [entity, this._period, start.toISOString(), Math.floor(end.getTime() / 300000)].join("|");
    if (key === this._historyKey) return;
    this._historyKey = key;
    const request = Symbol();
    this._historyRequest = request;
    const isCurrent = () => this._historyRequest === request && this._historyKey === key;
    this._clearNativeRetry();
    const startedAvailable = Boolean(this._state(entity));
    this._historySource = null;
    this._history = null;
    this._partialMonths = new Map();
    this._historyError = false;
    this._tariffHistory = null;
    this._splitHistory = null;
    this._render();
    // Prefer the integration's cached Netatmo intervals. Never fetch private API
    // measurements from the card; Recorder remains the compatibility fallback.
    const entryId = (this._registry || this._hass.entities)?.[entity]?.config_entry_id;
    if (entryId) {
      try {
        const result = await this._hass.callWS({
          type: "legrand_energy/cached_history",
          entry_id: entryId,
          ...((this._registry || this._hass.entities)?.[entity]?.unique_id?.endsWith("_energy_today")
            ? { module_id: (this._registry || this._hass.entities)[entity].unique_id.slice(0, -"_energy_today".length) }
            : {}),
          start: start.toISOString(),
          end: end.toISOString(),
        });
        if (!isCurrent()) return;
        if (Array.isArray(result?.points) && result.points.length) {
          const chart = this._netatmoChartData(result.points, start, end);
          if (chart.history.length) {
            this._history = chart.history;
            this._historySource = "netatmo";
            this._clearNativeRetry();
            this._splitHistory = chart.split;
            this._dayGranularity = 1800000;
            this._unallocatedEnergy = 0;
            this._unallocatedGaps = 0;
            this._render();
            return;
          }
        }
      } catch (_error) {
        // Older integration versions or unavailable private history use Recorder.
      }
    }
    if (!isCurrent()) return;
    let historyPeriod = period;
    let monthlyRows = [];
    try {
      // Five-minute cumulative samples are grouped into real half-hour
      // buckets. Fall back to hourly Recorder data if fine stats are absent.
      let result;
      try {
        result = await this._hass.callWS({
          type: "recorder/statistics_during_period",
          start_time: queryStart.toISOString(),
          end_time: end.toISOString(),
          statistic_ids: [entity],
          period,
          types: ["sum"],
        });
        if (period === "5minute" && !(result?.[entity]?.length > 1))
          throw new Error("No five-minute statistics");
      } catch (error) {
        if (period !== "5minute") throw error;
        historyPeriod = "hour";
        const hourlyStart = new Date(start.getTime() - 3600000);
        result = await this._hass.callWS({
          type: "recorder/statistics_during_period",
          start_time: hourlyStart.toISOString(),
          end_time: end.toISOString(),
          statistic_ids: [entity],
          period: "hour",
          types: ["sum"],
        });
      }
      if (!isCurrent()) return;
      this._dayGranularity = historyPeriod === "5minute" ? 1800000 : 3600000;
      const rows = result?.[entity] || [];
      if (period === "month") monthlyRows = rows;
      if (historyPeriod === "5minute") {
        const stamp = (value) => typeof value === "number"
          ? (value > 1e11 ? value : value * 1000) : Date.parse(value);
        let unallocatedEnergy = 0;
        let unallocatedGaps = 0;
        for (let i = 1; i < rows.length; i++) {
          const gap = stamp(rows[i].start) - stamp(rows[i - 1].start);
          const delta = Number(rows[i].sum) - Number(rows[i - 1].sum);
          if (gap > 300000 && Number.isFinite(delta) && delta >= 0) {
            unallocatedEnergy += delta;
            unallocatedGaps++;
          }
        }
        // Publish a complete result, never accumulate across overlapping loads.
        this._unallocatedEnergy = unallocatedEnergy;
        this._unallocatedGaps = unallocatedGaps;
      }
      this._history = rows.map((row, index) => {
        const previous = index ? rows[index - 1] : null;
        const timestamp = (value) => typeof value === "number"
          ? (value > 1e11 ? value : value * 1000) : Date.parse(value);
        // A delta spanning missing five-minute samples cannot be assigned
        // reliably to a single half-hour bucket.
        const contiguous = historyPeriod !== "5minute" || !previous ||
          timestamp(row.start) - timestamp(previous.start) <= 300000;
        const sum = Number(row.sum);
        const before = Number(previous?.sum);
        return {
          // Recorder's monthly cumulative delta is assigned to the
          // month named by the current row's start timestamp. Preserve
          // the existing alignment for hourly and daily statistics.
          time: (() => {
            const boundary = row.start;
            return typeof boundary === "number"
              ? (boundary > 1e11 ? boundary : boundary * 1000)
              : Date.parse(boundary);
          })(),
          value: previous && contiguous && Number.isFinite(before) && Number.isFinite(sum)
            ? Math.max(0, sum - before) : null,
        };
      }).filter((point) => Number.isFinite(point.time) &&
        point.time >= start.getTime() && point.time <= end.getTime() &&
        point.value !== null && Number.isFinite(point.value));
      if (historyPeriod === "5minute") {
        const buckets = new Map();
        for (const point of this._history) {
          const bucket = Math.floor(point.time / 1800000) * 1800000;
          buckets.set(bucket, (buckets.get(bucket) || 0) + point.value);
        }
        this._history = [...buckets].map(([time, value]) => ({ time, value }))
          .sort((a, b) => a.time - b.time);
      }
    } catch (_error) {
      if (!isCurrent()) return;
      this._history = [];
      this._historyError = true;
    }
    // Read actual HP/HC cumulative energy statistics. The tariff transition
    // time alone cannot tell how much energy was used on either side.
    if (!this._historyError) {
      const peakId = this._autoEntity(this._config.peak_energy_entity,
        ["consommation_hp_aujourdhui", "consommation_heures_pleines_aujourd_hui"], "energy_peak_today");
      const offPeakId = this._autoEntity(this._config.offpeak_energy_entity,
        ["consommation_hc_aujourdhui", "consommation_heures_creuses_aujourd_hui"], "energy_off_peak_today");
      if (peakId && offPeakId) {
        try {
          const splitResult = await this._hass.callWS({
            type: "recorder/statistics_during_period",
            start_time: (historyPeriod === "hour" && period === "5minute"
              ? new Date(start.getTime() - 3600000) : queryStart).toISOString(),
            end_time: end.toISOString(),
            statistic_ids: [peakId, offPeakId],
            period: historyPeriod,
            types: ["sum"],
          });
          if (isCurrent()) {
            const deltas = (id) => {
              const rows = splitResult?.[id] || [];
              const values = new Map();
              rows.forEach((row, index) => {
                if (!index || row.sum == null || rows[index - 1].sum == null) return;
                const stamp = (value) => typeof value === "number"
                  ? (value > 1e11 ? value : value * 1000) : Date.parse(value);
                if (historyPeriod === "5minute" &&
                    stamp(row.start) - stamp(rows[index - 1].start) > 300000) return;
                const boundary = row.start;
                const time = typeof boundary === "number"
                  ? (boundary > 1e11 ? boundary : boundary * 1000)
                  : Date.parse(boundary);
                const delta = Number(row.sum) - Number(rows[index - 1].sum);
                if (Number.isFinite(time) && Number.isFinite(delta) && delta >= 0)
                  values.set(time, delta);
              });
              return values;
            };
            const group = (values) => {
              if (historyPeriod !== "5minute") return values;
              const buckets = new Map();
              for (const [time, value] of values) {
                const bucket = Math.floor(time / 1800000) * 1800000;
                buckets.set(bucket, (buckets.get(bucket) || 0) + value);
              }
              return buckets;
            };
            this._splitHistory = { peak: group(deltas(peakId)),
              offPeak: group(deltas(offPeakId)), peakId, offPeakId };
          }
        } catch (_error) {
          // No invented HP/HC split when Recorder has insufficient data.
        }
      }
    }
    if (!isCurrent()) return;
    // The first monthly cumulative sample has no earlier monthly baseline.
    // Reconstruct only that month from daily cumulative statistics.
    if (period === "month" && !this._historyError && monthlyRows.length) {
      const stamp = (v) => typeof v === "number" ? (v > 1e11 ? v : v * 1000) : Date.parse(v);
      const first = new Date(stamp(monthlyRows[0].start));
      const monthStart = new Date(first.getFullYear(), first.getMonth(), 1);
      const monthTime = monthStart.getTime();
      if (monthTime >= start.getTime() && monthTime <= end.getTime() &&
          !this._history.some((point) => point.time === monthTime)) {
        const next = new Date(first.getFullYear(), first.getMonth() + 1, 1);
        const from = new Date(monthStart);
        from.setDate(from.getDate() - 1);
        const peakId = this._splitHistory?.peakId;
        const offPeakId = this._splitHistory?.offPeakId;
        try {
          const daily = await this._hass.callWS({
            type: "recorder/statistics_during_period",
            start_time: from.toISOString(),
            end_time: new Date(Math.min(next.getTime(), end.getTime())).toISOString(),
            statistic_ids: [entity, ...(peakId && offPeakId ? [peakId, offPeakId] : [])],
            period: "day",
            types: ["sum"],
          });
          if (!isCurrent()) return;
          const sum = (id) => {
            const entries = (daily?.[id] || []).filter((row) =>
              row.sum != null && Number.isFinite(Number(row.sum)) &&
              Number.isFinite(stamp(row.start)))
              .sort((a, b) => stamp(a.start) - stamp(b.start));
            // Without a pre-month baseline, the first day's consumption
            // cannot be recovered. Do not present an incomplete sum as a
            // full month. Completed months also need an end-of-month sample.
            if (!entries.length || stamp(entries[0].start) >= monthTime) return null;
            const lastDay = new Date(next);
            lastDay.setDate(lastDay.getDate() - 1);
            if (next.getTime() <= end.getTime() &&
                !entries.some((row) => stamp(row.start) >= lastDay.getTime() &&
                  stamp(row.start) < next.getTime())) return null;
            let value = 0, count = 0;
            for (let i = 1; i < entries.length; i++) {
              const time = stamp(entries[i].start);
              const delta = Number(entries[i].sum) - Number(entries[i - 1].sum);
              if (time >= monthTime && time < next.getTime() &&
                  Number.isFinite(delta) && delta >= 0) {
                value += delta;
                count++;
              }
            }
            return count ? value : null;
          };
          let total = sum(entity);
          let partialFrom = null;
          if (total === null) {
            // Show the recorded part of a first month without claiming a full total.
            const entries = (daily?.[entity] || []).filter((row) =>
              row.sum != null && Number.isFinite(Number(row.sum)) &&
              Number.isFinite(stamp(row.start)))
              .sort((a, b) => stamp(a.start) - stamp(b.start));
            const firstRow = entries[0];
            const endRow = entries.find((row) => stamp(row.start) >= next.getTime());
            if (firstRow && endRow &&
                stamp(firstRow.start) > monthTime &&
                stamp(firstRow.start) < next.getTime()) {
              const delta = Number(endRow.sum) - Number(firstRow.sum);
              if (Number.isFinite(delta) && delta >= 0) {
                total = delta;
                partialFrom = stamp(firstRow.start);
              }
            }
          }
          if (total !== null) {
            if (partialFrom !== null) this._partialMonths.set(monthTime, partialFrom);
            this._history.push({ time: monthTime, value: total });
            this._history.sort((a, b) => a.time - b.time);
            if (peakId && offPeakId && this._splitHistory) {
              const hp = sum(peakId), hc = sum(offPeakId);
              if (hp !== null && hc !== null) {
                this._splitHistory.peak.set(monthTime, hp);
                this._splitHistory.offPeak.set(monthTime, hc);
              }
            }
          }
        } catch (_error) {
          // Do not fabricate a month without daily Recorder evidence.
        }
      }
    }
    if (!isCurrent()) return;
    // Monthly Recorder buckets are closed at the next month's boundary.
    // The ongoing month has no closing bucket yet: derive its partial
    // consumption from daily cumulative Recorder statistics instead.
    if (period === "month" && !this._historyError) {
      const monthStart = new Date(end.getFullYear(), end.getMonth(), 1);
      const monthTime = monthStart.getTime();
      const dailyStart = new Date(monthStart);
      dailyStart.setDate(dailyStart.getDate() - 1);
      const peakId = this._splitHistory?.peakId;
      const offPeakId = this._splitHistory?.offPeakId;
      // Prefer the Recorder monthly delta when already available for the
      // current month; daily reconstruction is only a fallback.
      const hasMonthlyCurrent = this._history.some((point) => point.time === monthTime);
      if (hasMonthlyCurrent) { this._render(); return; }
      try {
        const ids = [entity, ...(peakId && offPeakId ? [peakId, offPeakId] : [])];
        const daily = await this._hass.callWS({
          type: "recorder/statistics_during_period",
          start_time: dailyStart.toISOString(),
          end_time: end.toISOString(),
          statistic_ids: ids,
          period: "day",
          types: ["sum"],
        });
        if (!isCurrent()) return;
        const partial = (id) => {
          const rows = daily?.[id] || [];
          const stamp = (value) => typeof value === "number"
            ? (value > 1e11 ? value : value * 1000) : Date.parse(value);
          // Some Recorder responses contain a single cumulative monthly
          // boundary or sparse rows. They cannot establish October usage.
          const inMonth = rows.filter((row) => {
            const time = stamp(row.start);
            return Number.isFinite(time) && time >= monthTime &&
              time <= end.getTime() && row.sum != null;
          });
          if (inMonth.length < 2) return null;
          let total = 0;
          let count = 0;
          for (let i = 1; i < rows.length; i++) {
            const previous = rows[i - 1];
            const current = rows[i];
            if (previous.sum == null || current.sum == null) continue;
            const time = typeof current.start === "number"
              ? (current.start > 1e11 ? current.start : current.start * 1000)
              : Date.parse(current.start);
            const delta = Number(current.sum) - Number(previous.sum);
            if (time >= monthTime && time <= end.getTime() &&
                Number.isFinite(delta) && delta >= 0) {
              total += delta;
              count++;
            }
          }
          return count ? total : null;
        };
        const total = partial(entity);
        if (total !== null) {
          this._history = this._history.filter((point) => point.time !== monthTime);
          this._history.push({ time: monthTime, value: total });
          this._history.sort((a, b) => a.time - b.time);
          if (peakId && offPeakId && this._splitHistory) {
            const peak = partial(peakId);
            const offPeak = partial(offPeakId);
            if (peak !== null && offPeak !== null) {
              this._splitHistory.peak.set(monthTime, peak);
              this._splitHistory.offPeak.set(monthTime, offPeak);
            }
          }
        }
      } catch (_error) {
        // Never fabricate a partial month if daily Recorder data is missing.
      }
    }
    if (!isCurrent()) return;
    this._historySource = "recorder";
    this._scheduleNativeRetry();
    // If startup completed during the Recorder request, retry native data.
    if (!startedAvailable && this._lastEnergyAvailable) {
      this._lastEnergyAvailable = true;
      this._retryNativeHistory();
      return;
    }
    // Historical tariff states are needed: today's current HP/HC state cannot
    // reliably classify earlier hourly consumption.
    if (this._period === "day" && !this._historyError) {
      const tariffEntity = this._autoEntity(this._config.tariff_entity,
        ["tarif_actuel"], "current_tariff");
      if (tariffEntity) {
        try {
          const history = await this._hass.callWS({
            type: "history/history_during_period",
            start_time: start.toISOString(),
            end_time: end.toISOString(),
            entity_ids: [tariffEntity],
            minimal_response: false,
            no_attributes: true,
            significant_changes_only: false,
          });
          if (isCurrent()) {
            const entries = (Array.isArray(history) ? history[0] : []) || [];
            this._tariffHistory = entries.map((entry) => ({
              time: Date.parse(entry.last_changed || entry.last_updated),
              state: entry.s === "HP" || entry.state === "HP" ? "HP" :
                entry.s === "HC" || entry.state === "HC" ? "HC" : null,
            })).filter((entry) => Number.isFinite(entry.time))
              .sort((a, b) => a.time - b.time);
          }
        } catch (_error) {
          // The graph remains usable with neutral bars if history is unavailable.
        }
      }
    }
    this._render();
  }

  _hourTariff(time) {
    const entries = this._tariffHistory;
    if (!entries?.length) return null;
    let state = null;
    for (const entry of entries) {
      if (entry.time <= time) state = entry.state;
      else if (entry.time < time + 3600000) return null; // Mixed hour.
      else break;
    }
    return state;
  }

  _chart() {
    const box = this._element("div", undefined, "position:relative");
    const recorded = this._history || [];
    const { start: today, end: now } = this._dateRange();
    const liveEnergy = Number(this._state(this._config.entity)?.state);
    // A new calendar period may lack its first native and Recorder samples.
    // Keep the placeholder stable across automatic history retries.
    const periodState = this._state(this._periodEntity())?.state;
    const periodEnergy = Number(periodState);
    const elapsed = now.getTime() - today.getTime();
    const waitingForFirstValues = elapsed >= 0 && elapsed < 3600000 &&
      periodState != null && periodState !== "" &&
      Number.isFinite(periodEnergy) && periodEnergy === 0 &&
      !recorded.some((point) => point.time >= today.getTime() && Number(point.value) > 0);
    if (waitingForFirstValues) {
      box.appendChild(this._element("div", "En attente des premières valeurs…",
        "font-size:12px;color:var(--secondary-text-color);padding:4px 0 8px"));
      return box;
    }
    const nativeEntryId = (this._registry || this._hass?.entities)?.[this._config?.entity]?.config_entry_id;
    if (this._historySource === "recorder" && nativeEntryId && !this._historyError) {
      box.appendChild(this._element("div",
        "Historique de secours Recorder — répartition HP/HC en cours de chargement",
        "font-size:12px;color:var(--secondary-text-color);padding:4px 0 8px"));
    }
    // During the first hour, the day sensor itself is the exact partial-hour
    // total. Never add it to Recorder data, which would double-count energy.
    const firstHour = this._period === "day" && now.getHours() === 0 &&
      !recorded.some((point) => point.time >= today.getTime()) &&
      Number.isFinite(liveEnergy) && liveEnergy >= 0 && !this._historyError;
    const displayRecorded = firstHour
      ? [{ time: today.getTime(), value: liveEnergy, live: true }]
      : recorded;
    // Keep the full calendar week and year visible; missing statistics are not zero.
    // Absolute UTC hour boundaries preserve both 02:00 occurrences on DST
    // fallback days (25 slots) and skip the missing hour in spring (23 slots).
    const dayEnd = new Date(today);
    dayEnd.setDate(dayEnd.getDate() + 1);
    const points = this._period === "day"
      ? Array.from({ length: Math.round((dayEnd.getTime() - today.getTime()) / (this._dayGranularity || 3600000)) },
        (_, index) => {
          const time = today.getTime() + index * (this._dayGranularity || 3600000);
          return displayRecorded.find((point) => point.time === time) ||
            { time, value: null };
        })
      : this._period === "week" && displayRecorded.length
        ? Array.from({ length: 7 }, (_, index) => {
          const date = new Date(today);
          date.setDate(date.getDate() + index);
          const matching = displayRecorded.find((point) =>
            new Date(point.time).toDateString() === date.toDateString());
          return matching || { time: date.getTime(), value: null };
        })
      : this._period === "year" && displayRecorded.length
        ? Array.from({ length: 12 }, (_, month) => {
          const year = this._dateRange().start.getFullYear();
          const matching = displayRecorded.find((point) => {
            const date = new Date(point.time);
            return date.getFullYear() === year && date.getMonth() === month;
          });
          return matching || { time: new Date(year, month, 1).getTime(), value: null };
        })
        : displayRecorded;
    // A separate, non-temporal bar preserves the exact measured total
    // without assigning an interrupted interval to an invented half-hour.
    const unallocated = this._period === "day" && this._dayGranularity === 1800000
      ? this._unallocatedEnergy || 0 : 0;
    if (unallocated > 0 && points.length) {
      points.push({ time: null, value: unallocated, unallocated: true });
    }
    if (!displayRecorded.length) {
      box.appendChild(this._element("div",
        this._history === null ? "Chargement des statistiques…" :
          this._historyError ? "Statistiques indisponibles (requête Home Assistant en échec)." :
          "Aucune statistique disponible pour cette période.",
        "padding:24px 0;color:var(--secondary-text-color);text-align:center"));
      return box;
    }
    const locale = this._hass?.locale?.language || "fr-FR";
    const width = 800, height = 230, left = 56, right = 12, top = 18, bottom = 46;
    const plotHeight = height - top - bottom;
    const max = Math.max(0.001, ...points.map((point) => point.value || 0));
    const scale = Math.pow(10, Math.floor(Math.log10(max)));
    const step = Math.max(0.001, Math.ceil(max / scale / 4) * scale);
    const ceiling = Math.ceil(max / step) * step;
    const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    svg.setAttribute("viewBox", "0 0 " + width + " " + height);
    svg.setAttribute("role", "img");
    svg.setAttribute("aria-label", "Consommation par période en kWh");
    svg.style.cssText = "width:100%;height:auto;display:block";
    const make = (tag, attrs, text) => {
      const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
      for (const [key, value] of Object.entries(attrs)) el.setAttribute(key, value);
      if (text !== undefined) el.textContent = text;
      svg.appendChild(el);
      return el;
    };
    const format = new Intl.NumberFormat(locale, { maximumFractionDigits: 2 });
    for (let tick = 0; tick <= 4; tick++) {
      const value = ceiling * tick / 4;
      const y = top + plotHeight * (1 - tick / 4);
      make("line", { x1: left, y1: y, x2: width - right, y2: y,
        stroke: "var(--divider-color)", "stroke-width": 1 });
      make("text", { x: left - 8, y: y + 4, "text-anchor": "end",
        fill: "var(--secondary-text-color)", "font-size": 11 }, format.format(value));
    }
    make("text", { x: 4, y: 12, fill: "var(--secondary-text-color)", "font-size": 11 }, "kWh");
    // Give the non-temporal N/R bar its own visual separation from the
    // last clock slot; it is not another half-hour of the day.
    const unallocatedGap = unallocated > 0 ? 10 : 0;
    const slot = (width - left - right - unallocatedGap) / points.length;
    // Compact day bars while retaining the complete 24/25-hour timeline.
    const barGap = this._period === "day" ? 1 : 4;
    const barInset = barGap / 2;
    const formatter = new Intl.DateTimeFormat(locale,
      this._period === "day" ? { hour: "2-digit", minute: "2-digit" } :
        this._period === "year" ? { month: "short" } :
          this._period === "week" ? { weekday: "short", day: "2-digit", month: "2-digit" } :
            { day: "2-digit", month: "2-digit" });
    const fullDate = new Intl.DateTimeFormat(locale, {
      weekday: "short", day: "2-digit", month: "short", year: "numeric",
      hour: "2-digit", minute: "2-digit",
      ...(this._period === "day" ? { timeZoneName: "shortOffset" } : {}),
    });
    // The repeated 02:00 on autumn DST fallback must have distinct labels.
    const hourCounts = new Map();
    if (this._period === "day") {
      for (const point of points) {
        if (point.unallocated) continue;
        const label = formatter.format(new Date(point.time));
        hourCounts.set(label, (hourCounts.get(label) || 0) + 1);
      }
    }
    const hourWithOffset = new Intl.DateTimeFormat(locale, {
      hour: "2-digit", minute: "2-digit", timeZoneName: "shortOffset",
    });
    const tooltip = this._element("div", undefined,
      "display:none;position:absolute;z-index:2;pointer-events:none;background:var(--card-background-color);color:var(--primary-text-color);border:1px solid var(--divider-color);border-radius:8px;padding:8px 12px;box-shadow:0 2px 12px #0005;font-size:13px;max-width:240px");
    points.forEach((point, index) => {
      const x = left + index * slot + (point.unallocated ? unallocatedGap : 0);
      const date = point.unallocated ? null : new Date(point.time);
      if (point.value !== null) {
        const barHeight = plotHeight * point.value / ceiling;
        const split = point.unallocated ? null : this._splitHistory;
        let hp = split?.peak.get(point.time);
        let hc = split?.offPeak.get(point.time);
        if (point.live && split) {
          const hpState = this._state(split.peakId);
          const hcState = this._state(split.offPeakId);
          hp = hpState ? Number(hpState.state) : NaN;
          hc = hcState ? Number(hcState.state) : NaN;
        }
        const splitValid = Number.isFinite(hp) &&
          Number.isFinite(hc) && hp >= 0 && hc >= 0 &&
          Math.abs(hp + hc - point.value) <= Math.max(0.005, point.value * 0.02);
        const tariff = this._period === "day" && !point.unallocated ? this._hourTariff(point.time) : null;
        const partialFrom = this._period === "year" ? this._partialMonths?.get(point.time) : null;
        // Prices are current contract rates, not historical billed prices.
        const readPrice = (configured, suffix, fallback) => {
          const id = this._autoEntity(configured, [suffix], fallback);
          const raw = id ? this._state(id)?.state : null;
          if (raw == null || raw === "" || raw === "unknown" || raw === "unavailable") return null;
          const value = Number(raw);
          return Number.isFinite(value) && value >= 0 ? value : null;
        };
        const peakPrice = readPrice(this._config.peak_price_entity, "prix_heures_pleines", "peak_price");
        const offPeakPrice = readPrice(this._config.offpeak_price_entity, "prix_heures_creuses", "off_peak_price");
        const estimatedCost = splitValid && peakPrice != null && offPeakPrice != null
          ? hp * peakPrice + hc * offPeakPrice
          : tariff === "HP" && peakPrice != null ? point.value * peakPrice
            : tariff === "HC" && offPeakPrice != null ? point.value * offPeakPrice : null;
        const info = (point.unallocated ? "Non répartie (mesures manquantes)" : fullDate.format(date)) +
          (partialFrom != null ? " · Partiel (depuis le " +
            new Intl.DateTimeFormat(locale, { day: "2-digit", month: "long" }).format(new Date(partialFrom)) + ")" : "") +
          " : " + new Intl.NumberFormat(locale, { maximumFractionDigits: 3 }).format(point.value) + " kWh" +
          (splitValid ? " · HP " + format.format(hp) + " · HC " + format.format(hc)
            : tariff ? " · " + tariff : "") +
          (estimatedCost != null ? " · Coût estimé " + new Intl.NumberFormat(locale, {
            style: "currency", currency: "EUR", minimumFractionDigits: 2, maximumFractionDigits: 3,
          }).format(estimatedCost) : "");
        const bar = make("rect", { x: x + barInset, y: top + plotHeight - barHeight,
          width: Math.max(1, slot - barGap), height: barHeight,
          fill: point.unallocated || partialFrom != null ? "var(--secondary-text-color)" : splitValid ? "#28558b" :
            tariff === "HP" ? "#4f86f7" : tariff === "HC" ? "#28558b" :
              "var(--primary-color)", rx: 2, tabindex: 0 });
        const peakOverlay = splitValid && hp > 0 && partialFrom == null ? make("rect", {
          x: x + barInset, y: top + plotHeight - barHeight,
          width: Math.max(1, slot - barGap), height: plotHeight * hp / ceiling,
          fill: "#4f86f7", rx: 2,
        }) : null;
        bar.setAttribute("aria-label", info);
        const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
        title.textContent = info;
        bar.appendChild(title);
        const show = () => {
          tooltip.textContent = info;
          tooltip.style.display = "block";
          tooltip.style.left = Math.min(75, Math.max(5, 100 * (x + slot / 2) / width)) + "%";
          tooltip.style.bottom = "25px";
        };
        const hide = () => { tooltip.style.display = "none"; };
        bar.addEventListener("mouseenter", show);
        bar.addEventListener("mouseleave", hide);
        bar.addEventListener("focus", show);
        bar.addEventListener("blur", hide);
        const toggle = () => {
          if (tooltip.style.display === "block") hide(); else show();
        };
        bar.addEventListener("click", toggle);
        if (peakOverlay) {
          peakOverlay.setAttribute("aria-label", info);
          peakOverlay.addEventListener("mouseenter", show);
          peakOverlay.addEventListener("mouseleave", hide);
          peakOverlay.addEventListener("focus", show);
          peakOverlay.addEventListener("blur", hide);
          peakOverlay.addEventListener("click", toggle);
        }
      }
      const labelEvery = this._period === "year" ? 1 : Math.max(1, Math.ceil(points.length / 10));
      if (point.unallocated || index % labelEvery === 0 || index === points.length - 1) {
        make("text", { x: x + slot / 2, y: height - 23,
          "text-anchor": "middle", fill: "var(--secondary-text-color)",
          "font-size": 11 }, point.unallocated ? "N/R" : this._period === "day" &&
            hourCounts.get(formatter.format(date)) > 1
            ? hourWithOffset.format(date) : formatter.format(date));
      }
    });
    if (this._splitHistory || (this._period === "day" && this._tariffHistory?.length)) {
      const legend = this._element("div", undefined,
        "display:flex;flex-wrap:wrap;gap:12px;align-items:center;font-size:12px;color:var(--secondary-text-color);padding:6px 0");
      for (const [label, color] of [
        ["HP", "#4f86f7"],
        ["HC", "#28558b"],
        ["Indéterminé", "var(--primary-color)"],
      ]) {
        const item = this._element("span", undefined, "display:inline-flex;align-items:center;gap:5px");
        item.appendChild(this._element("span", undefined,
          "display:inline-block;width:10px;height:10px;flex-shrink:0;border-radius:2px;background:" + color));
        item.appendChild(this._element("span", label));
        legend.appendChild(item);
      }
      box.appendChild(legend);
    }
    box.appendChild(svg);
    box.appendChild(tooltip);
    if (this._period === "day") {
      const total = Number(this._state(this._config.entity)?.state);
      const measured = displayRecorded.reduce((sum, point) => sum + point.value, 0);
      const isToday = today.toDateString() === new Date().toDateString();
      const missing = this._unallocatedEnergy || 0;
      const gapInfo = this._dayGranularity === 1800000 && this._unallocatedGaps > 0
        ? " · Hors créneaux (mesures manquantes) : " + format.format(missing) +
          " kWh (" + this._unallocatedGaps + " interruption" +
          (this._unallocatedGaps > 1 ? "s" : "") + ")"
        : "";
      const remaining = total - measured - missing;
      const hasDailyTotal = isToday && Number.isFinite(total) && total >= 0;
      const message = "Somme des barres : " + format.format(measured) + " kWh" +
        gapInfo +
        (hasDailyTotal
          ? " · Total Legrand : " + format.format(total) + " kWh" +
            " · Écart : " + format.format(remaining) + " kWh" +
            (remaining > 0.01
              ? " (historique Recorder non disponible ou non comparable ; non inclus dans N/R)"
              : "")
          : "") + " · " + displayRecorded.length + (displayRecorded.length === 1 ? " période" : " périodes");
      box.appendChild(this._element("div", message,
        "font-size:12px;color:var(--secondary-text-color);text-align:right;margin-top:6px"));
    } else {
      box.appendChild(this._element("div",
        "Consommation par " + (this._period === "year" ? "mois" : "jour") +
        " · " + displayRecorded.length + (displayRecorded.length === 1 ? " période" : " périodes"),
        "font-size:12px;color:var(--secondary-text-color);text-align:right"));
    }
    return box;
  }

  _render() {
    if (!this._config) return;
    if (!this._card) {
      this._card = document.createElement("ha-card");
      this.appendChild(this._card);
    }
    const openSections = new Set();
    for (const child of this._card.children[0]?.children || []) {
      if (child.tagName === "DETAILS" && child.open) openSections.add(child.children[0]?.textContent);
    }
    this._card.replaceChildren();
    const wrapper = this._element("div", undefined, "padding:16px");
    wrapper.appendChild(this._element("h2", this._config.title || "Legrand Energy",
      "margin:0 0 12px"));
    const meters = this._meterOptions();
    if (meters.length > 1) {
      const selector = this._element("select", undefined,
        "width:100%;margin-bottom:12px;padding:8px;color:var(--primary-text-color);background:var(--card-background-color)");
      selector.setAttribute("aria-label", "EcoMeter");
      for (const meter of meters) {
        const option = this._element("option",
          this._hass.states[meter.entity_id]?.attributes?.friendly_name || meter.entity_id);
        option.value = meter.entity_id;
        option.selected = meter.entity_id === this._config.entity;
        selector.appendChild(option);
      }
      selector.addEventListener("change", () => this._selectMeter(selector.value));
      wrapper.appendChild(selector);
    }

    const metrics = this._element("div", undefined,
      "display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;margin-bottom:16px");
    for (const [label, id, digits] of [
      ["Énergie aujourd'hui", this._config.entity, 3],
      ["Puissance moyenne", this._config.power_entity, 0],
      ["Coût aujourd'hui", this._config.cost_entity, 2],
      ["Tarif actuel", this._config.tariff_entity, 2],
    ]) {
      if (!id) continue;
      const tile = this._element("div", undefined,
        "padding:12px;border:1px solid var(--divider-color);border-radius:10px;min-width:0");
      tile.title = label + " · " + (id || "Capteur non configuré") + " · " + this._value(id, digits);
      tile.append(this._element("div", label,
        "font-size:12px;color:var(--secondary-text-color)"),
        this._element("div", this._value(id, digits),
          "font-size:20px;font-weight:600;overflow-wrap:anywhere"));
      if (id === this._config.power_entity) {
        const freshness = this._freshnessElement(id);
        if (freshness) tile.appendChild(freshness);
      }
      metrics.appendChild(tile);
    }
    wrapper.appendChild(metrics);
    const tariff = this._state(this._config.tariff_entity)?.state;
    const nextChange = this._nextTariffChange();
    if (tariff || nextChange) {
      const line = this._element("div", undefined,
        "display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;padding:10px 12px;margin-bottom:14px;border:1px solid var(--divider-color);border-radius:10px");
      line.appendChild(this._element("strong",
        tariff === "HP" ? "Heures pleines (HP)" : tariff === "HC" ? "Heures creuses (HC)" : tariff || "Tarif en cours"));
      if (nextChange) line.appendChild(this._element("span", "Prochain changement : " + nextChange));
      wrapper.appendChild(line);
    }

    const tabs = this._element("div", undefined,
      "display:flex;gap:6px;margin-bottom:12px;flex-wrap:wrap");
    for (const [period, label] of [
      ["day", "Jour"], ["week", "Semaine"],
      ["month", "Mois"], ["year", "Année"],
    ]) {
      const button = this._element("button", label,
        "border:1px solid var(--divider-color);border-radius:8px;padding:7px 12px;cursor:pointer;background:" +
        (this._period === period ? "var(--primary-color)" : "var(--card-background-color)") +
        ";color:" + (this._period === period ? "white" : "var(--primary-text-color)"));
      button.addEventListener("click", () => {
        this._period = period;
        this._rememberPeriod();
        this._historyKey = null;
        this._history = null;
        this._render();
        this._loadHistory();
      });
      tabs.appendChild(button);
    }
    wrapper.appendChild(tabs);
    const periodEntity = this._periodEntity();
    wrapper.appendChild(this._row("Consommation " +
      { day: "du jour", week: "de la semaine", month: "du mois", year: "de l'année" }[this._period],
      periodEntity ? this._value(periodEntity, 3) : "Capteur non configuré"));
    if (periodEntity) wrapper.appendChild(this._chart());

    const circuits = this._circuits();
    if (Array.isArray(circuits) && circuits.length) {
      const details = this._element("details", undefined, "margin-top:16px");
      details.open = openSections.has("Circuits");
      details.appendChild(this._element("summary", "Circuits",
        "cursor:pointer;font-weight:600;padding:8px 0"));
      const total = Number(this._state(this._config.entity)?.state);
      const measured = circuits.filter((circuit) => circuit?.entity &&
        !/total/i.test(circuit.name || "") && circuit.entity !== this._config.entity);
      const values = measured.map((circuit) => ({
        ...circuit, energy: Number(this._state(circuit.entity)?.state),
      }));
      const allValid = Number.isFinite(total) && total >= 0 &&
        values.every((circuit) => this._state(circuit.entity) &&
          Number.isFinite(circuit.energy) && circuit.energy >= 0);
      const remainder = allValid
        ? Math.max(0, total - values.reduce((sum, circuit) => sum + circuit.energy, 0))
        : null;
      const locale = this._hass?.locale?.language || "fr-FR";
      const fmt = new Intl.NumberFormat(locale, { maximumFractionDigits: 3 });
      const addCircuit = (name, energy, powerEntity, fallbackEntity) => {
        const tile = this._element("div", undefined, "padding:10px 0;border-bottom:1px solid var(--divider-color)");
        const heading = this._element("div", undefined, "display:flex;justify-content:space-between;gap:12px;font-weight:600");
        heading.append(this._element("span", name),
          this._element("span", Number.isFinite(energy) ? fmt.format(energy) + " kWh" :
            fallbackEntity ? this._value(fallbackEntity, 3) : "—"));
        tile.appendChild(heading);
        if (Number.isFinite(energy) && Number.isFinite(total) && total > 0) {
          const track = this._element("div", undefined,
            "height:7px;border-radius:5px;background:var(--divider-color);margin-top:8px;overflow:hidden");
          const fill = this._element("div", undefined,
            "height:100%;background:var(--primary-color);width:" +
            Math.min(100, Math.max(0, energy / total * 100)) + "%");
          track.appendChild(fill);
          tile.appendChild(track);
        }
        if (powerEntity) {
          const powerLine = this._element("div",
            "Puissance moyenne : " + this._value(powerEntity, 0),
            "font-size:12px;color:var(--secondary-text-color);margin-top:5px");
          const freshness = this._freshnessElement(powerEntity);
          if (freshness) powerLine.appendChild(freshness);
          tile.appendChild(powerLine);
        }
        details.appendChild(tile);
      };
      for (const circuit of values) {
        const name = (circuit.name || circuit.entity)
          .replace(/\s+Consommation aujourd['’]hui$/i, "");
        addCircuit(name, this._state(circuit.entity) ? circuit.energy : NaN,
          circuit.power_entity, circuit.entity);
      }
      if (remainder !== null) {
        // The remainder has no physical power sensor. Estimate its average
        // only when all circuit readings belong to the same measurement batch.
        const totalPowerId = this._autoEntity(
          this._config.power_entity, ["puissance_moyenne"], "average_power");
        const powerIds = values.map((circuit) => circuit.power_entity);
        const powerStates = [totalPowerId, ...powerIds].map((id) =>
          id ? this._state(id) : null);
        const powers = powerStates.map((state) => state ? Number(state.state) : NaN);
        const timestamps = powerStates.map((state) =>
          state ? Date.parse(state.last_updated) : NaN);
        const validPowers = powerStates.every((state) =>
          state?.attributes?.unit_of_measurement === "W") &&
          powers.every((power) => Number.isFinite(power) && power >= 0) &&
          timestamps.every(Number.isFinite) &&
          Math.max(...timestamps) - Math.min(...timestamps) <= 120000;
        const remainingPower = validPowers
          ? powers[0] - powers.slice(1).reduce((sum, power) => sum + power, 0)
          : null;
        addCircuit("Reste de la maison", remainder, null, null);
        if (remainingPower !== null && remainingPower >= 0) {
          const tile = details.lastElementChild;
          tile.appendChild(this._element("div",
            "Puissance moyenne estimée : " + fmt.format(remainingPower) + " W",
            "font-size:12px;color:var(--secondary-text-color);margin-top:5px"));
        }
      }
      wrapper.appendChild(details);
    }

    const diagnostics = [
      ["Puissance souscrite", this._autoEntity(this._config.subscribed_power_entity, ["puissance_souscrite"], "contract_power")],
      ["Option tarifaire", this._autoEntity(this._config.tariff_option_entity, ["option_tarifaire"], "contract_option")],
      ["Prix actuel", this._autoEntity(this._config.current_price_entity, ["prix_actuel"], "current_price")],
      ["Prix heures pleines", this._autoEntity(this._config.peak_price_entity, ["prix_heures_pleines"], "peak_price")],
      ["Prix heures creuses", this._autoEntity(this._config.offpeak_price_entity, ["prix_heures_creuses"], "off_peak_price")],
      ["Prochain changement", this._autoEntity(this._config.next_tariff_change_entity, ["prochain_changement_de_tarif"], "next_tariff_change")],
      ["Type de contrat", this._autoEntity(this._config.contract_entity, ["type_de_contrat"], "contract_type")],
    ].filter((item) => item[1]);
    const tic = this._ticDiagnostic();
    const schedule = this._contractSchedule();
    const contractStatus = this._contractStatus();
    if (diagnostics.length || tic || schedule || contractStatus) {
      const details = this._element("details", undefined, "margin-top:16px");
      details.open = openSections.has("Contrat et diagnostics");
      details.appendChild(this._element("summary", "Contrat et diagnostics",
        "cursor:pointer;font-weight:600;padding:8px 0"));
      const grid = this._element("div", undefined,
        "display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,230px),1fr));gap:12px;margin-top:12px");
      for (const [label, id] of diagnostics) {
        const tile = this._element("div", undefined,
          "padding:14px;border:1px solid var(--divider-color);border-radius:12px;background:var(--secondary-background-color,var(--card-background-color))");
        tile.appendChild(this._element("div", label,
          "font-size:12px;color:var(--secondary-text-color);margin-bottom:8px"));
        tile.appendChild(this._element("strong", label === "Prochain changement" ? (this._nextTariffChange() || "—") : this._value(id, label.startsWith("Prix ") ? 4 : 2),
          "font-size:16px;overflow-wrap:anywhere"));
        grid.appendChild(tile);
      }
      if (schedule || contractStatus) {
        for (const [label, lines] of [
          ["Plages heures creuses", schedule],
          ["Surveillance du contrat", contractStatus ? [contractStatus] : null],
        ]) {
          if (!lines) continue;
          const tile = this._element("div", undefined,
            "padding:14px;border:1px solid var(--divider-color);border-radius:12px;background:var(--secondary-background-color,var(--card-background-color))");
          tile.appendChild(this._element("div", label,
            "font-size:12px;color:var(--secondary-text-color);margin-bottom:8px"));
          for (const line of lines) tile.appendChild(this._element("div", line,
            "font-size:14px;overflow-wrap:anywhere"));
          grid.appendChild(tile);
        }
      }
      if (tic) {
        const tile = this._element("div", undefined,
          "padding:14px;border:1px solid var(--divider-color);border-radius:12px;background:var(--secondary-background-color,var(--card-background-color))");
        tile.appendChild(this._element("div", "Liaison TIC",
          "font-size:12px;color:var(--secondary-text-color);margin-bottom:8px"));
        tile.appendChild(this._element("strong", tic.label, "font-size:16px;color:" + tic.color));
        if (tic.checked) tile.appendChild(this._element("div", "Dernière vérification : " + tic.checked,
          "font-size:12px;color:var(--secondary-text-color);margin-top:5px"));
        grid.appendChild(tile);
      }
      details.appendChild(grid);
      wrapper.appendChild(details);
    }
    wrapper.appendChild(this._element("div",
      "Version de la carte : " + LEGRAND_ENERGY_CARD_VERSION,
      "font-size:12px;color:var(--secondary-text-color);margin-top:16px"));
    this._card.appendChild(wrapper);
  }
}
if (!customElements.get("legrand-energy-card")) {
  customElements.define("legrand-energy-card", LegrandEnergyCard);
}
window.customCards = window.customCards || [];
if (!window.customCards.some((card) => card.type === "legrand-energy-card")) {
  window.customCards.push({
    type: "legrand-energy-card",
    name: "Legrand Energy",
    description: "Legrand EcoMeter consumption history, circuits and tariff details",
  });
}
