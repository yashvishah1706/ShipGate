import { useEffect, useMemo, useState } from "react";
import { geoPath } from "d3-geo";
import { feature } from "topojson-client";
import type { FeatureCollection, Geometry } from "geojson";
import type { Topology } from "topojson-specification";
import { FIPS, POP_K } from "@/lib/fips";

export function StateMap({ counts, issue = "Number portability" }: { counts: Record<string, Record<string, number>>; issue?: string }) {
  const [topo, setTopo] = useState<Topology | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => { import("us-atlas/states-albers-10m.json").then((m) => setTopo(m.default as unknown as Topology)); }, []);
  const rate = useMemo(() => {
    const r: Record<string, number> = {};
    for (const [st, v] of Object.entries(counts)) if (POP_K[st]) r[st] = ((v[issue] ?? 0) / POP_K[st]!) * 100;
    return r;
  }, [counts, issue]);
  if (!topo) return <div className="aspect-[975/610] w-full animate-pulse rounded-lg bg-muted" />;
  const fc = feature(topo, topo.objects.states!) as unknown as FeatureCollection<Geometry, { name: string }>;
  const path = geoPath();
  const vals = Object.values(rate), lo = Math.sqrt(Math.min(...vals)), hi = Math.sqrt(Math.max(...vals));
  const op = (v: number) => 0.12 + 0.88 * ((Math.sqrt(v) - lo) / Math.max(hi - lo, 1e-9));
  const top = Object.entries(rate).sort((a, b) => b[1] - a[1]).slice(0, 5);
  const hv = hover ? { st: hover, r: rate[hover] ?? 0, n: counts[hover]?.[issue] ?? 0 } : null;
  return (
    <div className="grid gap-3">
      <svg viewBox="0 0 975 610" className="w-full" role="img" aria-label={`${issue} complaints per 100,000 residents by state`}>
        {fc.features.map((f) => {
          const st = FIPS[String(f.id).padStart(2, "0")] ?? "";
          return <path key={String(f.id)} d={path(f) ?? ""} fill="var(--hold)" fillOpacity={rate[st] != null ? op(rate[st]!) : 0.04}
                       stroke="var(--background)" strokeWidth={hover === st ? 2.5 : 1}
                       onMouseEnter={() => setHover(st)} onMouseLeave={() => setHover(null)}>
            <title>{`${f.properties.name}: ${(rate[st] ?? 0).toFixed(1)} per 100k`}</title></path>;
        })}
      </svg>
      <div className="min-h-5 text-sm text-muted-foreground">
        {hv ? <><span className="font-medium text-foreground">{hv.st}</span>: {hv.n.toLocaleString()} complaints, {hv.r.toFixed(1)} per 100,000 residents</>
          : <>Highest per resident: {top.map(([s, v]) => `${s} ${v.toFixed(0)}`).join(", ")}</>}
      </div>
    </div>
  );
}
