export const finite = (value) => value != null && value !== '' && Number.isFinite(Number(value));
export const formatNumber = (value, digits = 1) => finite(value) ? Number(value).toFixed(digits) : 'Unknown';
export const hazardClass = (item) => item.hazard_category || item.class_name || item.hazard_type || 'Unknown';

export function coordinateText(item) {
  const { latitude, longitude, location_reference: reference } = item;
  if (!finite(latitude) || !finite(longitude) || Math.abs(latitude) > 90 || Math.abs(longitude) > 180) return 'GPS unavailable';
  const label = reference === 'capture' ? 'Camera GPS: ' : reference === 'hazard' ? 'Reported hazard GPS: ' : '';
  return label + formatNumber(latitude, 6) + ', ' + formatNumber(longitude, 6);
}

export function distanceText(item) {
  if (finite(item.distance_m)) return formatNumber(item.distance_m) + (item.provisional ? ' m (provisional)' : ' m estimated');
  return item.projection_reason ? 'Distance unavailable: ' + item.projection_reason : '';
}
