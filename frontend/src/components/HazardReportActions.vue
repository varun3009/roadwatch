<script setup>
import { selectedHazardId, incidentPdfUrl } from '../hazard-report.js';

const props = defineProps({ hazardId: { type: String, required: true } });

function openReport() {
  selectedHazardId.value = props.hazardId;
}
</script>

<template>
    <div class="hazard-report-actions" @click.stop>
      <button type="button" class="button secondary" @click="openReport">Report hazard</button>
      <a class="button secondary" :href="incidentPdfUrl(hazardId)" target="_blank" rel="noopener"
         title="Open the incident report PDF in a new tab">Incident report PDF</a>
    </div>
</template>
