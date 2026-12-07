<script setup>
import { computed, onMounted, onUnmounted } from 'vue';
import { dashboard, go, startDashboard, tabs } from './shared.js';
import { theme, toggleTheme } from './theme.js';
import LiveView from './components/LiveView.vue';
import SubmissionView from './components/SubmissionView.vue';
import ReplayView from './components/ReplayView.vue';
import SavedHazardsView from './components/SavedHazardsView.vue';
import CalibrationView from './components/CalibrationView.vue';
import RecordsView from './components/RecordsView.vue';
import HazardReportDialog from './components/HazardReportDialog.vue';

const title = computed(() => tabs.find(([id]) => id === dashboard.tab)?.[1]);
const modelPath = computed(() => dashboard.model.path || dashboard.config?.detection?.model_path || 'best.pt');
const modelName = computed(() => modelPath.value.split(/[\\/]/).at(-1));
const modelClasses = computed(() => Object.values(dashboard.model.classes || {}).join(' · '));
let stopDashboard;

function followHash() {
  const hash = location.hash.slice(1);
  if (hash !== 'main') go(hash);
}

onMounted(() => {
  followHash();
  window.addEventListener('hashchange', followHash);
  stopDashboard = startDashboard();
});
onUnmounted(() => {
  window.removeEventListener('hashchange', followHash);
  stopDashboard?.();
});
</script>

<template>
    <aside class="sidebar">
      <a class="brand" href="#live" @click.prevent="go('live')" aria-label="RoadWatch home"><span class="brand-mark"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="m8 3-4 18M16 3l4 18M12 3v4m0 3v4m0 3v4"/></svg></span><span>roadwatch<span class="brand-dot">.</span><small>ROAD INTELLIGENCE</small></span></a>
      <div class="nav-heading">WORKSPACE</div>
      <nav aria-label="Main navigation">
        <button type="button" class="nav-item" data-tab="live" :class="{active: dashboard.tab === 'live'}" :aria-current="dashboard.tab === 'live' ? 'page' : null" @click="go('live')"><svg viewBox="0 0 24 24"><rect x="3" y="4" width="18" height="13" rx="2"/><path d="M8 21h8m-4-4v4m-5-10h3l2-4 3 7 2-3h2"/></svg>Live monitor<span class="nav-live-dot"></span></button>
        <button type="button" class="nav-item" data-tab="submit" :class="{active: dashboard.tab === 'submit'}" :aria-current="dashboard.tab === 'submit' ? 'page' : null" @click="go('submit')" title="Report a hazard"><svg viewBox="0 0 24 24"><path d="M12 3v12m-4-4 4 4 4-4M4 14v7h16v-7"/></svg>Report a hazard</button>
        <button type="button" class="nav-item" data-tab="replay" :class="{active: dashboard.tab === 'replay'}" :aria-current="dashboard.tab === 'replay' ? 'page' : null" @click="go('replay')" title="Video replay"><svg viewBox="0 0 24 24"><path d="M3 12a9 9 0 1 0 3-7M3 2v5h5m2 1 6 4-6 4z"/></svg>Detection replay</button>
        <button type="button" class="nav-item" data-tab="hazards" :class="{active: dashboard.tab === 'hazards'}" :aria-current="dashboard.tab === 'hazards' ? 'page' : null" @click="go('hazards')"><svg viewBox="0 0 24 24"><path d="M6 3h12v18l-6-4-6 4zM12 7v4m0 3h.01"/></svg>Saved hazards</button>
        <button type="button" class="nav-item" data-tab="calibration" :class="{active: dashboard.tab === 'calibration'}" :aria-current="dashboard.tab === 'calibration' ? 'page' : null" @click="go('calibration')"><svg viewBox="0 0 24 24"><path d="M4 7h4l2-3h4l2 3h4v13H4z"/><circle cx="12" cy="13" r="4"/><path d="M12 7v3m0 6v3m-6-6h3m6 0h3"/></svg>Camera calibration</button>
        <button type="button" class="nav-item" data-tab="records" :class="{active: dashboard.tab === 'records'}" :aria-current="dashboard.tab === 'records' ? 'page' : null" @click="go('records')"><svg viewBox="0 0 24 24"><path d="M5 3h10l4 4v14H5zM15 3v5h4M8 12h8m-8 4h8"/></svg>Dataset & records</button>
      </nav>
      <div class="sidebar-project"><span class="tiny-label">ACTIVE MODEL</span><strong id="model-name" :title="modelPath">{{ modelName }}</strong><span id="model-class-count">{{ modelClasses || 'Trained classes load on start' }}</span><div class="model-chip"><span></span><span id="model-status">{{ dashboard.model.status || dashboard.connectionLabel }}</span></div></div>
      <div class="sidebar-footer"><span class="local-dot"></span> Local processing <span class="version">v1.0</span><small>Camera → insight → action</small></div>
    </aside>
    <div class="app-shell">
      <header class="topbar">
        <div class="breadcrumb">Workspace <span>/</span> <strong id="breadcrumb-current">{{ title }}</strong></div>
        <div class="topbar-right">
          <span id="connection-status" class="connection" :class="dashboard.connectionOnline ? 'online' : 'offline'"><span></span>{{ dashboard.connectionLabel }}</span>
          <button class="theme-toggle" type="button" role="switch" aria-label="Dark mode"
                  :aria-checked="theme === 'dark'" :title="theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'"
                  @click="toggleTheme">
            <svg v-if="theme === 'light'" viewBox="0 0 24 24" aria-hidden="true"><path d="M20.9 13.1A9 9 0 0 1 10.9 3.1a9 9 0 1 0 10 10Z" /></svg>
            <svg v-else viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/></svg>
            <span>{{ theme === 'dark' ? 'Light mode' : 'Dark mode' }}</span>
          </button>
          <span class="header-divider"></span><span class="workspace-avatar">RW</span>
        </div>
      </header>
      <main id="main" tabindex="-1">
        <div v-if="dashboard.toast" id="toast" class="toast" :class="{error: dashboard.toast.error}" role="status" aria-live="polite">{{ dashboard.toast.message }}</div>
        <live-view v-show="dashboard.tab === 'live'" :class="{active: dashboard.tab === 'live'}"></live-view>
        <submission-view v-show="dashboard.tab === 'submit'" :class="{active: dashboard.tab === 'submit'}"></submission-view>
        <replay-view v-show="dashboard.tab === 'replay'" :class="{active: dashboard.tab === 'replay'}"></replay-view>
        <saved-hazards-view v-show="dashboard.tab === 'hazards'" :class="{active: dashboard.tab === 'hazards'}"></saved-hazards-view>
        <calibration-view v-show="dashboard.tab === 'calibration'" :class="{active: dashboard.tab === 'calibration'}"></calibration-view>
        <records-view v-show="dashboard.tab === 'records'" :class="{active: dashboard.tab === 'records'}"></records-view>
        <hazard-report-dialog></hazard-report-dialog>
        <footer class="app-footer"><span>roadwatch<span class="brand-dot">.</span> <span>Road hazard intelligence</span></span><span>Distances & positions are estimates · Verify calibration before field use</span></footer>
      </main>
    </div>
</template>
