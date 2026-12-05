import { useMemo, useState } from "react";
import { geoEquirectangular, geoGraticule10, geoPath } from "d3-geo";
import { feature } from "topojson-client";
import type { GeometryCollection, Topology } from "topojson-specification";
import type { FeatureCollection } from "geojson";
import land110 from "world-atlas/land-110m.json";
import type { FloatPos } from "../api";

// Natural Earth 110m land (public domain) via world-atlas. Equirectangular, cropped to 20E..160W and
// 35N..70S: the Indian Ocean plus the Southern Ocean track that floats 2902222/2902223 follow to the dateline.
const W = 960;
const CENTER_LON = 110;
const SPAN_LON = 180;
const NORTH = 35;
const SOUTH = -70;
const H = Math.round(((NORTH - SOUTH) / SPAN_LON) * W);
const SCALE = W / ((SPAN_LON * Math.PI) / 180);

const topo = land110 as unknown as Topology<{ land: GeometryCollection }>;
const LAND = feature(topo, topo.objects.land) as unknown as FeatureCollection;

export interface MapPoint { lat: number; lon: number }

interface Props {
  floats: FloatPos[];
  points?: MapPoint[];
  activeId?: number | null;
  onPick?: (f: FloatPos) => void;
  label: string;
}

export default function FloatMap({ floats, points = [], activeId, onPick, label }: Props) {
  const [hover, setHover] = useState<FloatPos | null>(null);
  const { project, landD, gratD } = useMemo(() => {
    const projection = geoEquirectangular()
      .rotate([-CENTER_LON, 0])
      .scale(SCALE)
      .translate([W / 2, (SCALE * NORTH * Math.PI) / 180])
      .clipExtent([[0, 0], [W, H]]);
    const p = geoPath(projection);
    return {
      project: (lon: number, lat: number) => projection([lon, lat]),
      landD: p(LAND) ?? "",
      gratD: p(geoGraticule10()) ?? "",
    };
  }, []);

  const shown = hover ?? floats.find((f) => f.float_id === activeId) ?? null;
  const tip = shown ? project(shown.lon, shown.lat) : null;

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={label}>
      <defs>
        <radialGradient id="glow" cx="50%" cy="45%" r="55%">
          <stop offset="0" stopColor="#d4a84b" stopOpacity=".09" />
          <stop offset="1" stopColor="#d4a84b" stopOpacity="0" />
        </radialGradient>
      </defs>
      <rect width={W} height={H} fill="url(#glow)" />
      <path d={gratD} className="graticule" />
      <path d={landD} className="land" />
      <rect x=".5" y=".5" width={W - 1} height={H - 1} rx="10" className="sphere" />
      {points.map((p, i) => {
        const xy = project(p.lon, p.lat);
        return xy ? <circle key={i} cx={xy[0]} cy={xy[1]} r={2.4} className="result-dot" /> : null;
      })}
      {floats.map((f) => {
        const xy = project(f.lon, f.lat);
        if (!xy) return null;
        return (
          <circle
            key={f.float_id}
            cx={xy[0]}
            cy={xy[1]}
            r={f.float_id === activeId ? 7 : 5}
            className={`float-dot${f.float_id === activeId ? " active" : ""}`}
            tabIndex={onPick ? 0 : -1}
            aria-label={`Float ${f.float_id}`}
            onMouseEnter={() => setHover(f)}
            onMouseLeave={() => setHover(null)}
            onFocus={() => setHover(f)}
            onBlur={() => setHover(null)}
            onClick={() => onPick?.(f)}
            onKeyDown={(e) => e.key === "Enter" && onPick?.(f)}
          />
        );
      })}
      {shown && tip && (
        <g transform={`translate(${Math.min(Math.max(tip[0], 120), W - 120)}, ${tip[1] < 60 ? tip[1] + 30 : tip[1] - 34})`}>
          <rect x="-112" y="-17" width="224" height="34" rx="6" fill="#15120e" stroke="rgba(212,168,75,.45)" />
          <text className="tooltip" textAnchor="middle" y="4">
            {shown.float_id} · {shown.profiles ?? "—"} profiles · {shown.last_date?.slice(0, 10) ?? "—"}
          </text>
        </g>
      )}
    </svg>
  );
}
