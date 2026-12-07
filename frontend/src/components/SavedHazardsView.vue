<script setup>
import { computed, ref, watch } from 'vue';
import { api, dashboard, datasetName } from '../shared.js';
import { coordinateText, distanceText, finite, formatNumber, hazardClass } from '../hazard-format.js';
import { hazardQuery, hazardReportsVersion, incidentPdfUrl, selectedHazardId } from '../hazard-report.js';

const records = ref([]);
const loading = ref(false);
const loadingWeather = ref(false);
const error = ref('');
const weatherError = ref('');
const hazardOptions = ref([]);
const weatherOptions = ref([]);
const refresh = ref(0);
const selection = ref('');
const hazardTypes = ref([]);
const weatherTypes = ref([]);
const openFacet = ref('');
const days = ref(0);
const sortKey = ref('time');
const descending = ref(true);
const page = ref(1);
const pageSize = 25;

const dateFormat = new Intl.DateTimeFormat(undefined, { month: 'short', day: 'numeric', year: 'numeric' });
const timeFormat = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit', timeZoneName: 'short' });
const locationOrder = new Intl.Collator(undefined, { sensitivity: 'base', numeric: true });
const sourceLabels = {
  camera: 'Live camera', stream: 'Live stream', file: 'Video file', dataset: 'Dataset recording',
  manual: 'Manual report', upload_photo: 'Uploaded photo', upload_video: 'Uploaded video',
  replay_detection: 'Detection replay',
};

const detectionTime = (record) => (
  record.observation_time_basis === 'recording' ? record.observation_time : record.detected_at
) || record.created_at?.replace(
  /^(\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}:\d{2}(?:\.\d+)?)$/, '$1T$2Z',
);
const timeBasis = (record) => record.detection_time_basis
  || (record.observation_time_basis === 'recording' || record.observation_time_basis === 'live'
    ? record.observation_time_basis : 'logged');
const timeSource = (record) => ({ recording: 'Recording time', logged: 'First logged' })[timeBasis(record)];
const timestamp = (record) => Date.parse(detectionTime(record) || '');
const condition = (record) => record.weather?.condition || 'Unknown';
const matches = (selected, value) => !selected.length || selected.includes(value);
const gps = (record) => finite(record.latitude) && finite(record.longitude)
  && Math.abs(record.latitude) <= 90 && Math.abs(record.longitude) <= 180;
const source = (record) => record.dataset_id ? datasetName(record.dataset_id)
  : sourceLabels[record.source_type] || 'Saved detection';

function formatTime(value) {
  const time = Date.parse(value || '');
  return Number.isFinite(time) ? `${dateFormat.format(time)} · ${timeFormat.format(time)}` : 'Unavailable';
}

function weatherLabel(record) {
  if (record.weather) return condition(record);
  if (!record.weather_status) return 'Backend update needed';
  if (record.weather_status === 'pending') return weatherError.value ? 'Lookup paused' : 'Looking up…';
  if (!gps(record)) return 'GPS needed';
  if (timeBasis(record) === 'logged' || !detectionTime(record)) return 'Capture time unavailable';
  return 'No hourly estimate';
}

function getCounts(options, filtered, valueOf) {
  const values = new Map(options.map((value) => [value, 0]));
  for (const record of filtered) {
    const value = valueOf(record);
    values.set(value, (values.get(value) || 0) + 1);
  }
  return [...values];
}

const withinDate = computed(() => {
  if (!days.value) return records.value;
  const since = Date.now() - days.value * 86400000;
  return records.value.filter((record) => timestamp(record) >= since);
});
const byHazard = computed(() => withinDate.value.filter((record) => matches(hazardTypes.value, hazardClass(record))));
const byWeather = computed(() => withinDate.value.filter((record) => matches(weatherTypes.value, condition(record))));
const facets = computed(() => [
  { id: 'hazard', label: 'Anomaly type', all: byWeather.value.length, selected: hazardTypes.value,
    options: getCounts(hazardOptions.value, byWeather.value, hazardClass) },
  { id: 'weather', label: 'Weather', all: byHazard.value.length, selected: weatherTypes.value,
    options: getCounts(weatherOptions.value, byHazard.value, condition) },
]);

function setFacet(group, option) {
  const selected = group === 'hazard' ? hazardTypes : weatherTypes;
  if (!option) selected.value = [];
  else if (selected.value.includes(option)) selected.value = selected.value.filter((value) => value !== option);
  else selected.value = [...selected.value, option];
}

function closeFacet(event) {
  event.currentTarget.querySelector('[aria-expanded="true"]')?.focus();
  openFacet.value = '';
}

function compareLocation(a, b) {
  const left = a.address?.trim();
  const right = b.address?.trim();
  if (left && right) return locationOrder.compare(left, right);
  if (left || right) return left ? -1 : 1;
  return Number(a.latitude) - Number(b.latitude) || Number(a.longitude) - Number(b.longitude);
}

function compareRecords(a, b) {
  const location = sortKey.value === 'location';
  const known = (record) => location ? Boolean(record.address?.trim() || gps(record)) : Number.isFinite(timestamp(record));
  if (known(a) !== known(b)) return known(a) ? -1 : 1;
  const order = location ? compareLocation(a, b) : timestamp(a) - timestamp(b);
  return (descending.value ? -order : order) || locationOrder.compare(a.id, b.id);
}

const sorted = computed(() => byHazard.value.filter((record) => matches(weatherTypes.value, condition(record)))
  .sort(compareRecords));
const pageCount = computed(() => Math.max(1, Math.ceil(sorted.value.length / pageSize)));
const displayed = computed(() => sorted.value.slice((page.value - 1) * pageSize, page.value * pageSize));
const selected = computed(() => sorted.value.find((record) => record.id === selection.value));
const sortDirection = computed(() => descending.value ? 'descending' : 'ascending');

watch([hazardTypes, weatherTypes, days, sortKey, descending], () => { page.value = 1; });
watch(pageCount, (count) => { page.value = Math.min(page.value, count); });

watch([() => dashboard.tab, hazardReportsVersion, refresh], async ([tab], _, onCleanup) => {
  if (tab !== 'hazards') return;
  const controller = new AbortController();
  const { signal } = controller;
  onCleanup(() => controller.abort());
  loading.value = true;
  loadingWeather.value = false;
  error.value = '';
  weatherError.value = '';
  try {
    const result = await api('/api/hazards', { signal });
    if (signal.aborted) return;
    records.value = result.hazards;
    hazardOptions.value = result.hazard_types ?? [];
    weatherOptions.value = result.weather_conditions ?? [];
  } catch (err) {
    if (!signal.aborted) error.value = err.message;
    return;
  } finally {
    if (!signal.aborted) loading.value = false;
  }

  const pending = records.value.filter((record) => record.weather_status === 'pending');
  loadingWeather.value = pending.length > 0;
  try {
    for (const record of pending) {
      const result = await api('/api/hazard-weather' + hazardQuery(record.id), { method: 'POST', signal });
      if (signal.aborted) return;
      Object.assign(record, result);
    }
  } catch (err) {
    if (!signal.aborted) weatherError.value = err.message;
  } finally {
    if (!signal.aborted) loadingWeather.value = false;
  }
});
</script>

<template>
  <section id="tab-hazards" class="tab-panel" aria-labelledby="hazards-title">
    <div class="page-heading">
      <div><h1 id="hazards-title">Saved hazards</h1><p>Browse detections and manual reports saved by RoadWatch.</p></div>
      <button class="button secondary" type="button" :disabled="loading" @click="refresh++">Refresh</button>
    </div>

    <div class="saved-layout">
      <div class="panel saved-list">
        <div class="saved-filters" @keydown.esc.prevent.stop="closeFacet">
          <div class="saved-toolbar">
            <div class="saved-filter-triggers">
              <button v-for="group in facets" :id="'saved-filter-' + group.id" :key="group.id"
                      type="button" class="saved-filter-trigger" :aria-expanded="openFacet === group.id"
                      :aria-controls="'saved-options-' + group.id"
                      @click="openFacet = openFacet === group.id ? '' : group.id">
                <span>{{ group.label }}</span>
                <span v-if="group.selected.length" class="saved-filter-summary">{{ group.selected.length }} selected</span>
                <span class="saved-filter-expand" aria-hidden="true">{{ openFacet === group.id ? '−' : '+' }}</span>
              </button>
            </div>
            <select v-model="days" aria-label="Detection date range">
              <option :value="0">All time</option>
              <option :value="1">Last 24 hours</option>
              <option :value="7">Last 7 days</option>
              <option :value="30">Last 30 days</option>
            </select>
            <select v-model="sortKey" aria-label="Sort hazards by" @change="descending = sortKey === 'time'">
              <option value="time">Sort by detection time</option>
              <option value="location">Sort by location</option>
            </select>
            <button type="button" class="saved-order" :aria-label="'Sort order: ' + sortDirection"
                    :title="'Sort order: ' + sortDirection" @click="descending = !descending">
              <span aria-hidden="true">{{ descending ? '↓' : '↑' }}</span>
            </button>
            <span class="saved-count" aria-live="polite">{{ sorted.length }} {{ sorted.length === 1 ? 'hazard' : 'hazards' }}</span>
          </div>
          <fieldset v-for="group in facets" v-show="openFacet === group.id" :id="'saved-options-' + group.id"
                    :key="group.id" class="saved-facet">
            <legend class="sr-only">{{ group.label }}</legend>
            <div class="saved-chips">
              <button type="button" class="saved-chip" :aria-pressed="!group.selected.length"
                      @click="setFacet(group.id, null)">
                <span class="saved-chip-check" aria-hidden="true">{{ !group.selected.length ? '✓' : '' }}</span>
                All <span class="saved-chip-count">{{ group.all }}</span>
              </button>
              <span class="saved-chip-divider" aria-hidden="true"></span>
              <button v-for="[value, count] in group.options" :key="value" type="button" class="saved-chip"
                      :aria-pressed="!group.selected.length || group.selected.includes(value)"
                      @click="setFacet(group.id, value)">
                <span class="saved-chip-check" aria-hidden="true">{{ !group.selected.length || group.selected.includes(value) ? '✓' : '' }}</span>
                {{ value }} <span class="saved-chip-count">{{ count }}</span>
              </button>
            </div>
          </fieldset>
        </div>
        <p v-if="error" class="saved-message video-error" role="alert">{{ error }}</p>
        <p v-else-if="loading && !records.length" class="saved-message" role="status">Loading saved hazards…</p>
        <p v-else-if="!records.length" class="saved-message">No saved hazards yet.</p>
        <p v-else-if="!sorted.length" class="saved-message">No hazards match these filters.</p>
        <div v-else class="saved-table-wrap" tabindex="0" aria-label="Saved hazards table">
          <table class="saved-table">
            <caption class="sr-only">Saved hazard detections and incident reports</caption>
            <thead>
              <tr>
                <th scope="col" :aria-sort="sortKey === 'time' ? sortDirection : undefined">Detection time</th>
                <th scope="col">Anomaly</th>
                <th scope="col">Weather</th>
                <th scope="col" :aria-sort="sortKey === 'location' ? sortDirection : undefined">Location / GPS</th>
                <th scope="col">Report</th>
              </tr>
            </thead>
            <tbody>
              <tr v-for="record in displayed" :key="record.id" :class="{ 'saved-selected': selection === record.id }"
                  @click="selection = record.id">
                <td v-if="Number.isFinite(timestamp(record))">
                  <strong>{{ dateFormat.format(timestamp(record)) }}</strong>
                  <small>{{ timeFormat.format(timestamp(record)) }}</small>
                  <small v-if="timeSource(record)">{{ timeSource(record) }}</small>
                </td>
                <td v-else>Time not recorded</td>
                <td>
                  <button class="saved-record-button" type="button" :aria-pressed="selection === record.id"
                          @click.stop="selection = record.id">
                    {{ record.title || hazardClass(record) }}
                  </button>
                  <small>
                    <span v-if="record.title && record.title !== hazardClass(record)">{{ hazardClass(record) }} · </span>{{ source(record) }}
                    <span v-if="finite(record.confidence)"> · {{ formatNumber(100 * record.confidence, 0) }}%</span>
                  </small>
                </td>
                <td>
                  <span>{{ weatherLabel(record) }}</span>
                  <small v-if="finite(record.weather?.temperature_c)">{{ formatNumber(record.weather.temperature_c) }} °C</small>
                </td>
                <td>
                  <strong v-if="record.address">{{ record.address }}</strong>
                  <small v-if="record.address || gps(record)" class="saved-coordinates">{{ coordinateText(record) }}</small>
                  <span v-else>Unavailable</span>
                </td>
                <td><a class="saved-pdf" :href="incidentPdfUrl(record.id)" target="_blank" rel="noopener" @click.stop>
                  Incident report <span aria-hidden="true">↗</span><span class="sr-only"> PDF opens in a new tab</span>
                </a></td>
              </tr>
            </tbody>
          </table>
        </div>
        <div v-if="pageCount > 1" class="saved-pagination">
          <button type="button" class="button secondary" :disabled="page === 1" @click="page--">Previous</button>
          <span>Page {{ page }} of {{ pageCount }}</span>
          <button type="button" class="button secondary" :disabled="page === pageCount" @click="page++">Next</button>
        </div>
        <div v-if="loadingWeather || weatherError || records.some(record => record.weather)" class="saved-credit">
          <span v-if="loadingWeather" role="status">Looking up weather…</span>
          <span v-else-if="weatherError" role="status">{{ weatherError }}. Use Refresh to retry.</span>
          <a v-else href="https://open-meteo.com/" target="_blank" rel="noopener">Hourly weather estimates by Open-Meteo ↗</a>
        </div>
      </div>

      <aside class="panel saved-detail" aria-labelledby="saved-detail-title">
        <h2 id="saved-detail-title">Selected record</h2>
        <p v-if="!selected" class="saved-placeholder">Select a hazard to see details.</p>
        <template v-else>
          <h3>{{ selected.title || hazardClass(selected) }}</h3>
          <img v-if="selected.thumbnail_url" :src="selected.thumbnail_url" alt="Saved evidence frame" class="saved-thumbnail">
          <dl>
            <div><dt>Anomaly</dt><dd>{{ hazardClass(selected) }}
              <small v-if="selected.hazard_category === 'Other' && (selected.class_name || selected.hazard_type)">
                {{ selected.class_name || selected.hazard_type }}
              </small>
            </dd></div>
            <div><dt>Source</dt><dd>{{ source(selected) }}<span v-if="selected.recording_id"> · {{ selected.recording_id }}</span></dd></div>
            <div><dt>Detection time</dt><dd>{{ formatTime(detectionTime(selected)) }}
              <small v-if="detectionTime(selected) && timeSource(selected)">{{ timeSource(selected) }}</small>
            </dd></div>
            <div><dt>Location / GPS</dt><dd>
              <span v-if="selected.address">{{ selected.address }}<br></span>{{ coordinateText(selected) }}
              <small v-if="finite(selected.gps_accuracy_m)">Reported accuracy ±{{ formatNumber(selected.gps_accuracy_m) }} m</small>
            </dd></div>
            <div><dt>Weather</dt><dd>
              {{ weatherLabel(selected) }}
              <span v-if="finite(selected.weather?.temperature_c)"> · {{ formatNumber(selected.weather.temperature_c) }} °C</span>
              <small v-if="selected.weather">Open-Meteo estimate · {{ formatTime(selected.weather.time_utc) }}</small>
            </dd></div>
            <div><dt>Confidence</dt><dd>{{ finite(selected.confidence) ? formatNumber(100 * selected.confidence, 0) + '%' : 'Unavailable' }}</dd></div>
            <div><dt>Distance</dt><dd>{{ distanceText(selected) || 'Unavailable' }}</dd></div>
            <div><dt>Priority</dt><dd class="hazard-kind">{{ selected.severity }}</dd></div>
            <div><dt>Evidence</dt><dd>{{ selected.evidence_count }} {{ selected.evidence_count === 1 ? 'frame' : 'frames' }}</dd></div>
          </dl>
          <p v-if="selected.notes" class="saved-notes">{{ selected.notes }}</p>
          <div class="saved-detail-actions">
            <button class="button secondary" type="button" @click="selectedHazardId = selected.id">Edit details</button>
            <a class="button primary" :href="incidentPdfUrl(selected.id)" target="_blank" rel="noopener">Incident report PDF ↗</a>
          </div>
        </template>
      </aside>
    </div>
  </section>
</template>

<style scoped>
.saved-layout {
  display: grid;
  grid-template-columns: minmax(0, 1fr) minmax(245px, 0.33fr);
  gap: 18px;
  align-items: start;
}

.saved-list { overflow: hidden; }
.saved-filter-triggers { display: flex; align-items: stretch; gap: 8px; }
.saved-filter-trigger {
  display: inline-flex;
  align-items: center;
  gap: 8px;
  min-height: 30px;
  padding: 4px 10px;
  background: transparent;
  color: var(--accent);
  border: 1px solid var(--accent-border);
  border-radius: 20px;
  font-size: 13px;
  font-weight: 600;
}
.saved-filter-summary { color: var(--muted); font-size: 13px; font-weight: 400; }
.saved-filter-expand { display: inline-flex; align-items: center; justify-content: center; width: 16px; font-size: 18px; line-height: 1; font-weight: 400; }
.saved-filter-trigger[aria-expanded="true"] { border-color: var(--accent); }
.saved-filter-trigger:hover { border-color: var(--accent); }
.saved-filter-trigger:focus-visible, .saved-chip:focus-visible { outline: 2px solid var(--accent); outline-offset: 3px; }
.saved-facet { padding: 14px 18px; border: 0; border-bottom: 1px solid var(--border); margin: 0; min-inline-size: 0; }
.saved-chips { display: flex; flex-wrap: wrap; align-items: center; gap: 7px; }
.saved-chip, .saved-toolbar select, .saved-order {
  color: var(--text);
  background: var(--input);
  border: 1px solid var(--border);
  border-radius: 20px;
  min-height: 30px;
  padding: 4px 10px;
  font-size: 13px;
}
.saved-chip { display: inline-flex; align-items: center; gap: 6px; }
.saved-chip-count { background: var(--panel-raised); min-width: 16px; border-radius: 10px; padding: 0 4px; color: var(--muted); }
.saved-chip-check { display: inline-flex; justify-content: center; align-items: center; width: 13px; height: 13px; border: 1px solid var(--border); border-radius: 3px; font-size: 12px; }
.saved-chip-divider { width: 1px; height: 22px; margin-inline: 3px; background: var(--border); }
.saved-chip:hover, .saved-order:hover { border-color: var(--accent); }
.saved-chip[aria-pressed="true"] { background: var(--accent-soft); border-color: var(--accent-border); color: var(--accent); }
.saved-chip[aria-pressed="true"] .saved-chip-count { color: var(--accent); background: var(--accent-badge); }
.saved-chip[aria-pressed="true"] .saved-chip-check { border-color: var(--accent-border); background: var(--accent-badge); }
.hazard-kind { text-transform: capitalize; }
.saved-toolbar {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 8px;
  padding: 10px 18px;
  background: var(--panel-raised);
  border-bottom: 1px solid var(--border);
}
.saved-order { width: 30px; padding: 0; font-size: 15px; line-height: 1; }
.saved-count { margin-inline-start: auto; color: var(--muted); font-size: 13px; }
.saved-table-wrap { position: relative; overflow: auto; }
.saved-table { width: 100%; min-width: 610px; border-collapse: collapse; text-align: left; font-size: 12px; }
.saved-table th, .saved-table td { padding: 12px 12px; text-align: left; vertical-align: top; }
.saved-table th:first-child, .saved-table td:first-child { padding-left: 18px; white-space: nowrap; }
.saved-table th { color: var(--muted); font-size: 12px; letter-spacing: 0.05em; text-transform: uppercase; }
.saved-table tbody tr { border-top: 1px solid var(--border); cursor: pointer; }
.saved-table tbody tr:hover, .saved-table tr.saved-selected { background: var(--panel-raised); }
.saved-selected td:first-child { box-shadow: inset 2px 0 var(--accent); }
.saved-table strong { display: block; font-weight: 600; }
.saved-table small, .saved-detail dd small { display: block; color: var(--muted); line-height: 1.4; margin-top: 2px; }
.saved-coordinates { font-variant-numeric: tabular-nums; }
.saved-record-button {
  padding: 0;
  border: 0;
  border-radius: 3px;
  background: transparent;
  text-align: left;
  color: var(--text);
  font-weight: 650;
  overflow-wrap: anywhere;
}
.saved-record-button:hover { color: var(--accent); }
.saved-pdf { white-space: nowrap; color: var(--accent); font-size: 13px; }
.saved-pdf:hover, .saved-credit a:hover { text-decoration: underline; }
.saved-pagination, .saved-credit { border-top: 1px solid var(--border); padding: 10px 18px; color: var(--muted); font-size: 13px; }
.saved-pagination { display: flex; align-items: center; justify-content: center; gap: 10px; }
.saved-pagination .button { padding: 4px 10px; }
.saved-credit a { color: var(--blue); }
.saved-message { padding: 18px; margin: 0; }

.saved-detail { padding: 18px; min-width: 0; }
.saved-detail h2 { color: var(--accent); font-size: 13px; letter-spacing: 0.07em; text-transform: uppercase; }
.saved-detail h3 { margin-top: 12px; overflow-wrap: anywhere; }
.saved-placeholder { padding: 13px; background: var(--input); border: 1px solid var(--border); border-radius: 8px; }
.saved-thumbnail { width: 100%; max-height: 175px; object-fit: contain; background: var(--input); border-radius: 6px; margin-top: 10px; }
.saved-detail dl { font-size: 12px; margin: 12px 0; }
.saved-detail dl div { display: grid; grid-template-columns: 78px minmax(0, 1fr); gap: 7px; padding: 6px 0; border-bottom: 1px solid var(--border); }
.saved-detail dt { color: var(--muted); }
.saved-detail dd { margin: 0; overflow-wrap: anywhere; }
.saved-notes { white-space: pre-wrap; overflow-wrap: anywhere; }
.saved-detail-actions { margin-top: 14px; display: flex; flex-wrap: wrap; gap: 7px; }
.saved-detail-actions .button { padding: 7px 10px; }

@media (max-width: 1150px) {
  .saved-layout { grid-template-columns: minmax(0, 1fr); }
}

@media (max-width: 520px) {
  .saved-filter-triggers { gap: 7px; }
  .saved-filter-trigger { flex: 1; justify-content: space-between; gap: 5px; padding: 8px; }
  .saved-filter-summary { font-size: 12px; }
}
</style>
