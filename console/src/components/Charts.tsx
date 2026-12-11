import { useEffect, useMemo, useState } from "react";
import { geoPath } from "d3-geo";
import { scaleLinear } from "d3-scale";
import { line } from "d3-shape";
import { feature } from "topojson-client";
import type { FeatureCollection, Geometry } from "geojson";
import type { Topology } from "topojson-specification";
import { FIPS, POP_K } from "../lib/fips";

const SERIES_COL: Record<string, string> = {
  "Number portability": "#ffb547", Cramming: "#e4ecea", Privacy: "#93aeb1", Slamming: "#5f8187",
};

export function YearLines({ data, partialLast }: { data: Record<string, Record<string, number>>; partialLast?: string }) {
  const years = Object.keys(data).map(Number).filter((y) => y >= 2015).sort();
  const series = Object.keys(SERIES_COL);
  const W = 640, H = 260, P = { l: 44, r: 120, t: 12, b: 28 };
  const max = Math.max(...years.flatMap((y) => series.map((s) => data[String(y)]?.[s] ?? 0)));
  const x = scaleLinear().domain([years[0]!, years[years.length - 1]!]).range([P.l, W - P.r]);
  const y = scaleLinear().domain([0, max]).nice().range([H - P.b, P.t]);
  const ticks = y.ticks(4);
  return (
    <svg viewBox={`0 0 ${W} ${H}`} width="100%" role="img" aria-label="FCC phone complaints per year by issue">
      {ticks.map((t) => (
        <g key={t}>
          <line x1={P.l} x2={W - P.r} y1={y(t)} y2={y(t)} stroke="#24505a" />
          <text x={P.l - 8} y={y(t) + 4} textAnchor="end" fill="#93aeb1" fontSize="11">{t.toLocaleString()}</text>
        </g>
      ))}
      {years.map((yr) => (yr % 2 === 1 || yr === years[years.length - 1]) && (
        <text key={yr} x={x(yr)} y={H - 8} textAnchor="middle" fill="#93aeb1" fontSize="11">{yr}{String(yr) === partialLast ? "*" : ""}</text>
      ))}
      {series.map((s) => {
        const pts = years.map((yr) => [x(yr), y(data[String(yr)]?.[s] ?? 0)] as [number, number]);
        const last = pts[pts.length - 1]!;
        return (
          <g key={s}>
            <path d={line()(pts) ?? ""} fill="none" stroke={SERIES_COL[s]} strokeWidth={s === "Number portability" ? 2.6 : 1.5} />
            <circle cx={last[0]} cy={last[1]} r={3} fill={SERIES_COL[s]} />
            <text x={last[0] + 8} y={last[1] + 4} fill={SERIES_COL[s]} fontSize="12">{s}</text>
          </g>
        );
      })}
    </svg>
  );
}

export function StateMap({ counts }: { counts: Record<string, Record<string, number>> }) {
  const [topo, setTopo] = useState<Topology | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => { import("us-atlas/states-albers-10m.json").then((m) => setTopo(m.default as unknown as Topology)); }, []);
  const rate = useMemo(() => {
    const r: Record<string, number> = {};
    for (const [st, v] of Object.entries(counts)) {
      const pop = POP_K[st];
      if (pop) r[st] = ((v["Number portability"] ?? 0) / pop) * 100;   // per 100k
    }
    return r;
  }, [counts]);
  if (!topo) return <p className="small">Loading map…</p>;
  const fc = feature(topo, topo.objects.states!) as unknown as FeatureCollection<Geometry, { name: string }>;
  const path = geoPath();
  const vals = Object.values(rate);
  const max = Math.max(...vals), min = Math.min(...vals);
  const col = scaleLinear<string>().domain([Math.sqrt(min), Math.sqrt(max)]).range(["#1b4a54", "#ffb547"]);
  const hv = hover ? { st: hover, r: rate[hover] ?? 0, n: counts[hover]?.["Number portability"] ?? 0 } : null;
  return (
    <div>
      <svg viewBox="0 0 975 610" width="100%" role="img" aria-label="Number-portability complaints per 100,000 residents by state">
        {fc.features.map((f) => {
          const st = FIPS[String(f.id).padStart(2, "0")] ?? "";
          return <path key={String(f.id)} d={path(f) ?? ""} fill={rate[st] != null ? col(Math.sqrt(rate[st]!)) : "#133740"}
                       stroke="#0e2a31" strokeWidth={1} onMouseEnter={() => setHover(st)} onMouseLeave={() => setHover(null)}>
            <title>{`${f.properties.name}: ${(rate[st] ?? 0).toFixed(1)} per 100k`}</title></path>;
        })}
      </svg>
      <p className="small" style={{ minHeight: 20 }}>
        {hv ? `${hv.st}: ${hv.n.toLocaleString()} wireless number-portability complaints since Jan 2025, ${hv.r.toFixed(1)} per 100,000 residents`
          : "Hover a state. Darker to amber means more complaints per resident."}
      </p>
    </div>
  );
}

export function HBar({ label, value, max, hold, right }: { label: string; value: number; max: number; hold?: boolean; right?: string }) {
  return (
    <div style={{ display: "grid", gridTemplateColumns: "180px 1fr 90px", gap: 12, alignItems: "center", margin: "6px 0" }}>
      <span className="small" style={{ color: "var(--chalk)" }}>{label}</span>
      <div className={`bar ${hold ? "hold" : ""}`}><span style={{ width: `${Math.max(1, (100 * value) / max)}%` }} /></div>
      <span className="tab small" style={{ textAlign: "right", color: "var(--chalk)" }}>{right ?? value}</span>
    </div>
  );
}
