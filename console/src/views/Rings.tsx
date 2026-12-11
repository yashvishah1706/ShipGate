import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Network, RefreshCcw } from "lucide-react";
import { real } from "@/api";
import type { Ring } from "@/types";
import { useApi } from "@/lib/useApi";
import { usd } from "@/lib/words";
import { PageHeader, Stat } from "@/components/PageHeader";
import { ErrorState, LoadingBlock } from "@/components/states";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { ScrollArea } from "@/components/ui/scroll-area";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Empty, EmptyDescription, EmptyHeader, EmptyMedia, EmptyTitle } from "@/components/ui/empty";
import { cn } from "@/lib/utils";

type Node = Ring["nodes"][number];

function layout(r: Ring): Map<number, THREE.Vector3> {
  const pos = new Map<number, THREE.Vector3>();
  r.nodes.forEach((n, i) => {
    const a = (i / r.nodes.length) * Math.PI * 2;
    pos.set(n.id, new THREE.Vector3(Math.cos(a) * 30, Math.sin(a) * 30, ((i % 5) - 2) * 10));
  });
  for (let it = 0; it < 320; it++) {
    const f = new Map(r.nodes.map((n) => [n.id, new THREE.Vector3()]));
    for (const a of r.nodes) for (const b of r.nodes) {
      if (a.id >= b.id) continue;
      const d = pos.get(a.id)!.clone().sub(pos.get(b.id)!);
      const l = Math.max(d.length(), 1);
      const push = d.multiplyScalar(700 / (l * l * l));
      f.get(a.id)!.add(push); f.get(b.id)!.sub(push);
    }
    for (const e of r.edges) {
      const d = pos.get(e.b)!.clone().sub(pos.get(e.a)!).multiplyScalar(0.02);
      f.get(e.a)!.add(d); f.get(e.b)!.sub(d);
    }
    for (const n of r.nodes) pos.get(n.id)!.add(f.get(n.id)!.clampLength(0, 3));
  }
  const c = new THREE.Vector3();
  pos.forEach((v) => c.add(v));
  c.divideScalar(Math.max(pos.size, 1));
  pos.forEach((v) => v.sub(c));
  return pos;
}

function css(name: string, fallback: string) {
  const v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  const cv = document.createElement("canvas");
  cv.width = cv.height = 1;
  const probe = cv.getContext("2d", { willReadFrequently: true });
  if (!probe || !v) return new THREE.Color(fallback);
  // Paint one pixel and read it back: the browser converts any CSS colour
  // (the theme uses oklch, which three.js cannot parse) to sRGB.
  probe.fillStyle = v;
  probe.fillRect(0, 0, 1, 1);
  const [r, g, b] = probe.getImageData(0, 0, 1, 1).data;
  return new THREE.Color(r! / 255, g! / 255, b! / 255);
}

function Scene({ ring, via, onPick, resetKey }: { ring: Ring; via: string; onPick: (n: Node | null) => void; resetKey: number }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    let w = el.clientWidth, h = el.clientHeight;
    let renderer: THREE.WebGLRenderer;
    try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
    catch { el.textContent = "3D needs WebGL, which this browser has turned off."; return; }
    renderer.setPixelRatio(Math.min(window.devicePixelRatio || 1, 2));
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const cam = new THREE.PerspectiveCamera(45, w / h, 1, 3000);
    const controls = new OrbitControls(cam, renderer.domElement);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    controls.autoRotate = !reduce; controls.autoRotateSpeed = 0.7; controls.enableDamping = true;
    controls.addEventListener("start", () => { controls.autoRotate = false; });
    scene.add(new THREE.AmbientLight(0xffffff, 0.6));
    const key = new THREE.DirectionalLight(0xffffff, 1.2); key.position.set(40, 60, 80); scene.add(key);
    const HOLD = css("--hold", "#f59e0b"), FG = css("--muted-foreground", "#bbb"), DEV = css("--esc", "#a78bfa"), EM = css("--allow", "#34d399");

    const pos = layout(ring);
    let rad = 10;
    pos.forEach((v) => { rad = Math.max(rad, v.length()); });
    cam.position.set(0, 0, rad * 2.8 + 25);
    const meshes: THREE.Mesh[] = [];
    for (const n of ring.nodes) {
      const r = 2 + Math.min(6, Math.sqrt(n.tx));
      const m = new THREE.Mesh(new THREE.SphereGeometry(r, 32, 24), new THREE.MeshStandardMaterial({
        color: n.fraud > 0 ? HOLD : FG, roughness: 0.45, metalness: 0.15, emissive: n.fraud > 0 ? HOLD.clone().multiplyScalar(0.25) : new THREE.Color(0) }));
      m.position.copy(pos.get(n.id)!); m.userData = n;
      scene.add(m); meshes.push(m);
    }
    for (const e of ring.edges) {
      if (via !== "all" && e.via !== via) continue;
      const g = new THREE.BufferGeometry().setFromPoints([pos.get(e.a)!, pos.get(e.b)!]);
      scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color: e.via === "device" ? DEV : EM, transparent: true, opacity: 0.85 })));
    }
    const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
    const pick = (ev: PointerEvent) => {
      const b = renderer.domElement.getBoundingClientRect();
      mouse.set(((ev.clientX - b.left) / b.width) * 2 - 1, -((ev.clientY - b.top) / b.height) * 2 + 1);
      ray.setFromCamera(mouse, cam);
      const hit = ray.intersectObjects(meshes)[0];
      onPick(hit ? (hit.object.userData as Node) : null);
      renderer.domElement.style.cursor = hit ? "pointer" : "grab";
    };
    renderer.domElement.addEventListener("pointermove", pick);
    const ro = new ResizeObserver(() => { w = el.clientWidth; h = el.clientHeight; renderer.setSize(w, h); cam.aspect = w / h; cam.updateProjectionMatrix(); });
    ro.observe(el);
    let raf = 0;
    const tick = () => { controls.update(); renderer.render(scene, cam); raf = requestAnimationFrame(tick); };
    tick();
    return () => {
      cancelAnimationFrame(raf); ro.disconnect(); renderer.domElement.removeEventListener("pointermove", pick);
      controls.dispose(); renderer.dispose(); scene.traverse((o) => { if (o instanceof THREE.Mesh) { o.geometry.dispose(); (o.material as THREE.Material).dispose(); } });
      el.removeChild(renderer.domElement);
    };
  }, [ring, via, onPick, resetKey]);
  return <div ref={host} className="h-[480px] w-full" role="img" aria-label="3D view of linked accounts" />;
}

export function Rings() {
  const d = useApi(() => real.rings());
  const [sel, setSel] = useState(0);
  const [via, setVia] = useState("all");
  const [node, setNode] = useState<Node | null>(null);
  const [reset, setReset] = useState(0);
  const ring = d.data?.items[sel];
  const test = d.data?.source === "test";
  const who = test ? "accounts" : "card holders";
  const totals = useMemo(() => {
    const it = d.data?.items ?? [];
    return { rings: it.length, fraud: it.filter((r) => r.fraud_transactions > 0).length, holders: it.reduce((a, r) => a + r.holders, 0) };
  }, [d.data]);

  return (
    <>
      {test ? (
        <PageHeader title="Fraud rings: accounts tied together">
          ShipGate's test carrier accounts, joined when they share a payment card or a phone. Amber spheres are accounts
          with fraudulent SIM changes, transfers or orders. Drag to turn, scroll to zoom.
        </PageHeader>
      ) : (
        <PageHeader title="Fraud rings: card holders tied together">
          Real card holders from the IEEE-CIS transactions, joined when they share a device fingerprint or an email
          domain with the same billing zip. Amber spheres have confirmed fraud. Drag to turn, scroll to zoom.
        </PageHeader>
      )}
      {test && (
        <div className="mb-4 flex items-start gap-2 rounded-lg border border-dashed px-4 py-3 text-sm text-muted-foreground">
          <Badge variant="outline" className="shrink-0">Test data</Badge>
          <span>{d.data!.note} These groups come from ShipGate's own test accounts instead. Run the project on your own
            computer to see the real card-holder rings.</span>
        </div>
      )}
      {d.loading && <LoadingBlock rows={1} height="h-[480px]" />}
      {d.error && <ErrorState message={d.error} onRetry={d.retry} />}
      {d.data && !d.data.available && (
        <Card><CardContent><Empty><EmptyHeader><EmptyMedia variant="icon"><Network /></EmptyMedia><EmptyTitle>Not included in this deployment</EmptyTitle>
          <EmptyDescription>{d.data.note} Run the project on your own computer to see the rings.</EmptyDescription></EmptyHeader></Empty></CardContent></Card>
      )}
      {ring && (
        <>
          <div className="mb-4 grid grid-cols-3 gap-3">
            <Stat label="Linked groups shown" value={totals.rings} />
            <Stat label="With confirmed fraud" value={totals.fraud} tone="hold" />
            <Stat label={test ? "Accounts" : "Card holders"} value={totals.holders} />
          </div>
          <div className="grid gap-4 lg:grid-cols-[280px_1fr]">
            <Card className="h-fit">
              <CardHeader><CardTitle className="text-base">Groups</CardTitle><CardDescription>Most fraud first</CardDescription></CardHeader>
              <CardContent className="px-2">
                <ScrollArea className="h-[480px]">
                  {d.data!.items.map((r, i) => (
                    <button key={r.id} onClick={() => { setSel(i); setNode(null); }}
                      className={cn("flex w-full items-center justify-between rounded-lg px-3 py-2.5 text-left hover:bg-accent", i === sel && "bg-accent ring-1 ring-ring/40")}>
                      <div><div className="text-sm font-medium">{r.holders} {who}</div><div className="text-xs text-muted-foreground">{r.transactions} {test ? "actions" : "transactions"}</div></div>
                      {r.fraud_transactions > 0 ? <Badge className="bg-hold text-primary-foreground">{r.fraud_transactions} fraud</Badge> : <Badge variant="outline">clean</Badge>}
                    </button>
                  ))}
                </ScrollArea>
              </CardContent>
            </Card>
            <Card className="overflow-hidden">
              <CardHeader className="flex flex-row items-center justify-between gap-3">
                <div><CardTitle className="text-base">{ring.holders} {who}, {ring.fraud_transactions} fraudulent {test ? "actions" : "transactions"}</CardTitle>
                  <CardDescription>{ring.edges.length} links</CardDescription></div>
                <div className="flex items-center gap-2">
                  <ToggleGroup value={[via]} onValueChange={(v) => v[0] && setVia(v[0])} variant="outline" size="sm" aria-label="Which links to show">
                    <ToggleGroupItem value="all">All links</ToggleGroupItem>
                    <ToggleGroupItem value="device"><span className="mr-1 size-2 rounded-full bg-esc" />Device</ToggleGroupItem>
                    {test ? <ToggleGroupItem value="payment"><span className="mr-1 size-2 rounded-full bg-allow" />Payment card</ToggleGroupItem>
                      : <ToggleGroupItem value="email+zip"><span className="mr-1 size-2 rounded-full bg-allow" />Email + zip</ToggleGroupItem>}
                  </ToggleGroup>
                  <Button variant="ghost" size="icon" aria-label="Reset view" onClick={() => setReset((x) => x + 1)}><RefreshCcw /></Button>
                </div>
              </CardHeader>
              <CardContent className="p-0"><Scene ring={ring} via={via} onPick={setNode} resetKey={reset} /></CardContent>
              <div className="min-h-12 border-t px-6 py-3 text-sm text-muted-foreground">
                {node && test ? <span className="text-foreground">Account {node.id}: customer for {node.tenure_days} days, {node.tx} SIM changes, transfers or orders, {node.held} held by ShipGate, <span className={node.fraud ? "text-hold" : ""}>{node.fraud ? `${node.fraud} fraudulent (${node.fraud_type})` : "none fraudulent"}</span></span>
                  : node ? <span className="text-foreground">Card holder {node.id}: {node.tx} transactions, {usd(node.amount)} spent, <span className={node.fraud ? "text-hold" : ""}>{node.fraud} confirmed fraud</span>, {node.network} card, {node.email}</span>
                  : "Point at a sphere for its details."}
              </div>
            </Card>
          </div>
        </>
      )}
    </>
  );
}
