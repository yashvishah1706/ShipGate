import { useEffect, useRef } from "react";
import type { ReplayItem } from "../types";

// The switchboard: every action enters on the left, passes the checks in
// order, and leaves by one of three exits. Each dot is one recorded decision.
export const STAGES = [
  "Action arrives",
  "Live counts",
  "Find the rule",
  "Read the call",
  "Signed limits",
  "Decide",
  "Check the quote",
];
const EXITS = { ALLOW: "Released", HOLD: "Held for review", ABSTAIN: "Escalated" } as const;
// Colours come from the theme so the canvas follows light and dark mode.
function palette() {
  const cs = getComputedStyle(document.documentElement);
  const v = (n: string, f: string) => cs.getPropertyValue(n).trim() || f;
  return {
    ALLOW: v("--allow", "#34d399"), HOLD: v("--hold", "#fbbf24"), ABSTAIN: v("--esc", "#a78bfa"),
    fg: v("--foreground", "#eee"), mute: v("--muted-foreground", "#999"), line: v("--border", "#333"),
  };
}

interface Dot { item: ReplayItem; x: number; y: number; lane: number; born: number; done: boolean }

export function FlowCanvas({ feed, paused, speed = 1, onExit, onPick }: {
  feed: () => ReplayItem | null;
  paused: boolean;
  speed?: number;
  onExit: (i: ReplayItem) => void;
  onPick: (i: ReplayItem) => void;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const dots = useRef<Dot[]>([]);
  const pausedRef = useRef(paused);
  pausedRef.current = paused;
  const speedRef = useRef(speed);
  speedRef.current = speed;

  useEffect(() => {
    const cv = ref.current;
    if (!cv) return;
    const ctx = cv.getContext("2d");
    if (!ctx) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    let raf = 0, last = performance.now(), spawnAcc = 0, w = 0, h = 0;

    const size = () => {
      const r = cv.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      w = r.width; h = r.height;
      cv.width = w * dpr; cv.height = h * dpr;
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    size();
    const ro = new ResizeObserver(size);
    ro.observe(cv);

    const left = 56, gate = () => w * 0.70, right = () => w - 150;
    const stageX = (i: number) => left + (gate() - left) * (i / (STAGES.length - 1));
    const laneY = (d: string) => (d === "ALLOW" ? h * 0.30 : d === "HOLD" ? h * 0.66 : h * 0.86);
    const midY = () => h * 0.48;

    let COLOR = palette();
    const mo = new MutationObserver(() => { COLOR = palette(); });
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["class"] });
    const draw = (now: number) => {
      const dt = Math.min(64, now - last) * speedRef.current; last = now;
      if (!pausedRef.current) {
        spawnAcc += dt;
        const every = reduce ? 600 : 140;
        while (spawnAcc > every) {
          spawnAcc -= every;
          const it = feed();
          if (it) dots.current.push({ item: it, x: left, y: midY() + (Math.random() - .5) * h * .16,
            lane: Math.random(), born: now, done: false });
        }
      }
      ctx.clearRect(0, 0, w, h);
      // stage columns
      ctx.font = "500 12px 'Geist Variable', sans-serif";
      ctx.textAlign = "center";
      STAGES.forEach((s, i) => {
        const x = stageX(i);
        ctx.strokeStyle = i === 5 ? COLOR.mute : COLOR.line;
        ctx.lineWidth = i === 5 ? 2 : 1;
        ctx.beginPath(); ctx.moveTo(x, h * .14); ctx.lineTo(x, h * .82); ctx.stroke();
        ctx.fillStyle = i === 5 ? COLOR.fg : COLOR.mute;
        ctx.fillText(s, x, h * .08);
      });
      // exits
      ctx.textAlign = "left";
      (Object.keys(EXITS) as Array<keyof typeof EXITS>).forEach((d) => {
        ctx.fillStyle = COLOR[d];
        ctx.font = "600 13px 'Geist Variable', sans-serif";
        ctx.fillText(EXITS[d], right() + 14, laneY(d) + 4);
        ctx.strokeStyle = COLOR[d];
        ctx.globalAlpha = 0.35;
        ctx.lineWidth = 1;
        ctx.beginPath(); ctx.moveTo(gate(), midY()); ctx.bezierCurveTo(gate() + 60, midY(), right() - 60, laneY(d), right(), laneY(d)); ctx.stroke();
        ctx.globalAlpha = 1;
      });
      // dots
      const speed = (gate() - left) / 2600;  // ms to cross the checks
      const keep: Dot[] = [];
      for (const d of dots.current) {
        if (!pausedRef.current) d.x += speed * dt * (d.x < gate() ? 1 : 1.25);
        let y = d.y;
        if (d.x >= gate()) {
          const t = Math.min(1, (d.x - gate()) / (right() - gate()));
          const ty = laneY(d.item.decision) + (d.lane - .5) * 18;
          const e = t * t * (3 - 2 * t);
          y = d.y + (ty - d.y) * e;
        }
        const decided = d.x >= stageX(5);
        const col = decided ? COLOR[d.item.decision] : COLOR.fg;
        const r = d.item.decision === "HOLD" && decided ? 4.2 : 2.6;
        ctx.globalAlpha = d.item.kind === "real" ? 0.75 : 1;
        ctx.fillStyle = col;
        ctx.beginPath(); ctx.arc(d.x, y, r, 0, Math.PI * 2); ctx.fill();
        ctx.globalAlpha = 1;
        (d as Dot & { cy?: number }).cy = y;
        if (d.x > right()) {
          if (!d.done) { d.done = true; onExit(d.item); }
        } else keep.push(d);
      }
      dots.current = keep.slice(-500);
      raf = requestAnimationFrame(draw);
    };
    raf = requestAnimationFrame(draw);

    const click = (ev: MouseEvent) => {
      const r = cv.getBoundingClientRect();
      const x = ev.clientX - r.left, y = ev.clientY - r.top;
      let best: Dot | null = null, bd = 144;
      for (const d of dots.current) {
        const cy = (d as Dot & { cy?: number }).cy ?? d.y;
        const dd = (d.x - x) ** 2 + (cy - y) ** 2;
        if (dd < bd) { bd = dd; best = d; }
      }
      if (best) onPick(best.item);
    };
    cv.addEventListener("click", click);
    return () => { cancelAnimationFrame(raf); ro.disconnect(); mo.disconnect(); cv.removeEventListener("click", click); };
  }, [feed, onExit, onPick]);

  return (
    <canvas ref={ref} style={{ width: "100%", height: 360, display: "block", cursor: "crosshair" }}
            role="img" aria-label="Actions flowing through ShipGate's checks and leaving released, held or escalated" />
  );
}
