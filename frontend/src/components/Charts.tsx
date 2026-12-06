import type { Row } from "../api";

// Small hand-drawn SVG charts. They only ever plot rows returned by /api/ask.

const num = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

function ticks(min: number, max: number, count = 4): number[] {
  if (min === max) return [min];
  const step = (max - min) / count;
  return Array.from({ length: count + 1 }, (_, i) => min + step * i);
}

const fmt = (v: number) => (Math.abs(v) >= 100 ? v.toFixed(0) : Math.abs(v) >= 10 ? v.toFixed(1) : v.toFixed(2));

interface DepthProps { rows: Row[]; variable: string; color: string; unit: string }

/** Variable vs pressure, pressure increasing downward (oceanographic convention). */
export function DepthProfile({ rows, variable, color, unit }: DepthProps) {
  const pts = rows
    .map((r) => [num(r[variable]), num(r.pressure)] as const)
    .filter((p): p is readonly [number, number] => p[0] !== null && p[1] !== null)
    .sort((a, b) => a[1] - b[1]);
  if (pts.length < 3) return null;
  const W = 300, H = 320, L = 46, R = 12, T = 28, B = 14;
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const x0 = Math.min(...xs), x1 = Math.max(...xs), y1 = Math.max(...ys);
  const sx = (v: number) => L + ((v - x0) / (x1 - x0 || 1)) * (W - L - R);
  const sy = (v: number) => T + (v / (y1 || 1)) * (H - T - B);
  const ids = new Set(rows.map((r) => `${r.float_id ?? ""}-${r.cycle_number ?? ""}`));
  const single = ids.size <= 1;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${variable} against pressure, ${pts.length} readings`}>
      <g className="axis">
        {ticks(x0, x1, 3).map((t) => (
          <g key={`x${t}`}>
            <line x1={sx(t)} x2={sx(t)} y1={T} y2={H - B} strokeDasharray="2 4" />
            <text x={sx(t)} y={T - 8} textAnchor="middle">{fmt(t)}</text>
          </g>
        ))}
        {ticks(0, y1, 4).map((t) => (
          <g key={`y${t}`}>
            <text x={L - 6} y={sy(t) + 3} textAnchor="end">{t.toFixed(0)}</text>
          </g>
        ))}
        <text x={L} y={10} style={{ fill: color }}>{variable} {unit}</text>
        <text x={6} y={H / 2} transform={`rotate(-90 6 ${H / 2})`} textAnchor="middle" dy="4">dbar</text>
      </g>
      {single ? (
        <polyline fill="none" stroke={color} strokeWidth="1.4" points={pts.map((p) => `${sx(p[0])},${sy(p[1])}`).join(" ")} />
      ) : (
        pts.map((p, i) => <circle key={i} cx={sx(p[0])} cy={sy(p[1])} r="1.6" fill={color} opacity=".7" />)
      )}
    </svg>
  );
}

interface BarProps { rows: Row[]; label: string; value: string }

/** One bar per row for small grouped results (year → count, float → average). */
export function Bars({ rows, label, value }: BarProps) {
  const data = rows
    .map((r) => ({ k: String(r[label] ?? "—"), v: num(r[value]) }))
    .filter((d): d is { k: string; v: number } => d.v !== null);
  if (data.length < 2) return null;
  const max = Math.max(...data.map((d) => d.v), 0);
  const rowH = 22, L = 90, W = 420, H = data.length * rowH + 8;
  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${value} by ${label}`}>
      <g className="axis">
        {data.map((d, i) => (
          <g key={d.k + i} transform={`translate(0 ${i * rowH + 4})`}>
            <text x={L - 8} y={13} textAnchor="end">{d.k}</text>
            <rect x={L} y={4} height={12} rx="2" width={max > 0 ? Math.max(1, (d.v / max) * (W - L - 70)) : 1} fill="#d4a84b" opacity=".75" />
            <text x={L + (max > 0 ? (d.v / max) * (W - L - 70) : 0) + 6} y={13}>{fmt(d.v)}</text>
          </g>
        ))}
      </g>
    </svg>
  );
}
