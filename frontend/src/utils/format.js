/** Number, price and date formatting shared by every view. */
const finite = (v) => v !== null && v !== undefined && Number.isFinite(v);

export function pct(value, digits = 1, signed = true) {
  if (!finite(value)) return '–';
  const text = (value * 100).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
  return `${signed && value > 0 ? '+' : ''}${text}%`;
}

export function num(value, digits = 2) {
  if (!finite(value)) return '–';
  return value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function intFmt(value) {
  return finite(value) ? Math.round(value).toLocaleString() : '–';
}

/** Large count or amount in short form: 1,284 / 12.9K / 4.2M / 1.71B. */
export function compact(value) {
  if (!finite(value)) return '–';
  const size = Math.abs(value);
  if (size < 10000) return Math.round(value).toLocaleString();
  const [unit, scale, digits] = size >= 1e9 ? ['B', 1e9, 2] : size >= 1e6 ? ['M', 1e6, 1] : ['K', 1e3, 1];
  return `${(value / scale).toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })}${unit}`;
}

/** A model threshold on one-minute returns. */
export function thr(value) {
  if (!finite(value)) return '–';
  return `${value >= 0 ? '+' : ''}${value.toFixed(4)}`;
}

export function pValue(value) {
  if (!finite(value)) return '–';
  if (value === 0) return '< 1e-300';
  return value < 0.001 ? value.toExponential(1) : value.toFixed(3);
}

/** Dollar price with more decimals for cheaper coins. */
export function price(value) {
  if (!finite(value)) return '–';
  const digits = value >= 100 ? 2 : value >= 1 ? 4 : 6;
  return `$${value.toLocaleString(undefined, { minimumFractionDigits: digits, maximumFractionDigits: digits })}`;
}

/** Theme colour of a signed result. */
export const signColor = (value) => {
  if (!finite(value) || value === 0) return 'text.primary';
  return value > 0 ? 'success.main' : 'error.main';
};

export const utcDateTime = (ms) => (ms ? `${new Date(ms).toISOString().slice(0, 16).replace('T', ' ')} UTC` : '–');

const pad = (n) => String(n).padStart(2, '0');

export function localDate(isoString) {
  if (!isoString) return 'N/A';
  const date = new Date(isoString);
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function localDateTime(isoString) {
  if (!isoString) return 'N/A';
  const date = new Date(isoString);
  return `${localDate(isoString)} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/** Time left until `ms` (or since, when it has passed): 4d 23h / 3h 20m / 12 min. */
export function countdown(ms, now = Date.now()) {
  if (!finite(ms)) return '–';
  const minutes = Math.round(Math.abs(ms - now) / 60000);
  if (minutes < 60) return `${minutes} min`;
  const hours = Math.floor(minutes / 60);
  if (hours < 48) return `${hours}h ${pad(minutes % 60)}m`;
  return `${Math.floor(hours / 24)}d ${hours % 24}h`;
}
