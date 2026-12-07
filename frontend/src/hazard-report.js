import { ref } from 'vue';

export const selectedHazardId = ref('');
export const hazardReportsVersion = ref(0);
export const hazardQuery = (id) => '?hazard_id=' + encodeURIComponent(id);
export const incidentPdfUrl = (id) => '/api/incident-report.pdf' + hazardQuery(id);
