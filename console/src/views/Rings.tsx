import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { real } from "../api";
import type { Ring } from "../types";
import { usd } from "../lib/words";

// A small force layout in 3D: linked nodes pull together, all nodes push apart.
function layout(r: Ring): Map<number, THREE.Vector3> {
  const pos = new Map<number, THREE.Vector3>();
  r.nodes.forEach((n, i) => {
    const a = (i / r.nodes.length) * Math.PI * 2;
    pos.set(n.id, new THREE.Vector3(Math.cos(a) * 30, Math.sin(a) * 30, ((i % 5) - 2) * 8));
  });
  for (let it = 0; it < 300; it++) {
    const f = new Map<number, THREE.Vector3>(r.nodes.map((n) => [n.id, new THREE.Vector3()]));
    for (const a of r.nodes) for (const b of r.nodes) {
      if (a.id >= b.id) continue;
      const d = pos.get(a.id)!.clone().sub(pos.get(b.id)!);
      const l = Math.max(d.length(), 1);
      const push = d.multiplyScalar(600 / (l * l * l));
      f.get(a.id)!.add(push); f.get(b.id)!.sub(push);
    }
    for (const e of r.edges) {
      const d = pos.get(e.b)!.clone().sub(pos.get(e.a)!);
      const pull = d.multiplyScalar(0.02);
      f.get(e.a)!.add(pull); f.get(e.b)!.sub(pull);
    }
    for (const n of r.nodes) pos.get(n.id)!.add(f.get(n.id)!.clampLength(0, 3));
  }
  return pos;
}

function Scene({ ring, onHover }: { ring: Ring; onHover: (s: string | null) => void }) {
  const host = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = host.current;
    if (!el) return;
    const w = el.clientWidth, h = 460;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(window.devicePixelRatio || 1);
    renderer.setSize(w, h);
    el.appendChild(renderer.domElement);
    const scene = new THREE.Scene();
    const cam = new THREE.PerspectiveCamera(45, w / h, 1, 2000);
    cam.position.set(0, 0, 120);
    const controls = new OrbitControls(cam, renderer.domElement);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    controls.autoRotate = !reduce;
    controls.autoRotateSpeed = 0.6;
    controls.enableDamping = true;
    controls.addEventListener("start", () => { controls.autoRotate = false; });
    scene.add(new THREE.AmbientLight(0xffffff, 0.55));
    const key = new THREE.DirectionalLight(0xffffff, 1.1); key.position.set(40, 60, 80); scene.add(key);

    const pos = layout(ring);
    const c = new THREE.Vector3();
    pos.forEach((v) => c.add(v));
    c.divideScalar(pos.size);
    let rad = 10;
    pos.forEach((v) => { v.sub(c); rad = Math.max(rad, v.length()); });
    cam.position.set(0, 0, rad * 2.9 + 20);
    const meshes: THREE.Mesh[] = [];
    for (const n of ring.nodes) {
      const r = 2 + Math.min(6, Math.sqrt(n.tx));
      const m = new THREE.Mesh(new THREE.SphereGeometry(r, 24, 18),
        new THREE.MeshStandardMaterial({ color: n.fraud > 0 ? 0xffb547 : 0xc9d6d4, roughness: 0.5, metalness: 0.1,
          emissive: n.fraud > 0 ? 0x553300 : 0x000000 }));
      m.position.copy(pos.get(n.id)!);
      m.userData = n;
      scene.add(m); meshes.push(m);
    }
    for (const e of ring.edges) {
      const g = new THREE.BufferGeometry().setFromPoints([pos.get(e.a)!, pos.get(e.b)!]);
      scene.add(new THREE.Line(g, new THREE.LineBasicMaterial({ color: e.via === "device" ? 0xb9a3ff : 0x6fd39a, transparent: true, opacity: 0.8 })));
    }
    const ray = new THREE.Raycaster(), mouse = new THREE.Vector2();
    const move = (ev: PointerEvent) => {
      const r = renderer.domElement.getBoundingClientRect();
      mouse.set(((ev.clientX - r.left) / r.width) * 2 - 1, -((ev.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(mouse, cam);
      const hit = ray.intersectObjects(meshes)[0];
      const n = hit?.object.userData as Ring["nodes"][number] | undefined;
      onHover(n ? `Card holder ${n.id}: ${n.tx} transactions, ${usd(n.amount)} spent, ${n.fraud} confirmed fraud, ${n.network} card, ${n.email}` : null);
    };
    renderer.domElement.addEventListener("pointermove", move);
    let raf = 0;
    const tick = () => { controls.update(); renderer.render(scene, cam); raf = requestAnimationFrame(tick); };
    tick();
    return () => {
      cancelAnimationFrame(raf); renderer.domElement.removeEventListener("pointermove", move);
      controls.dispose(); renderer.dispose(); el.removeChild(renderer.domElement);
    };
  }, [ring, onHover]);
  return <div ref={host} style={{ width: "100%", height: 460 }} aria-label="3D view of linked card holders" role="img" />;
}

export function Rings() {
  const [data, setData] = useState<{ available: boolean; items: Ring[]; note?: string } | null>(null);
  const [sel, setSel] = useState(0);
  const [hover, setHover] = useState<string | null>(null);
  useEffect(() => { real.rings().then(setData).catch(() => setData({ available: false, items: [] })); }, []);
  if (!data) return <p className="empty">Loading linked groups…</p>;
  const ring = data.items[sel];
  return (
    <>
      <h1>Rings: card holders tied together</h1>
      <p className="lede">Real card holders from the IEEE-CIS transactions, joined when they share a device fingerprint
        (violet lines) or an email domain with the same billing zip and distance (green lines). Amber spheres have
        confirmed fraud. Drag to turn, scroll to zoom.</p>
      {!data.available && <p className="small">{data.note}</p>}
      {ring && (
        <div style={{ display: "grid", gridTemplateColumns: "260px 1fr", gap: 18 }}>
          <div className="panel" style={{ padding: 0, maxHeight: 520, overflowY: "auto" }}>
            {data.items.map((r, i) => (
              <button key={r.id} onClick={() => setSel(i)} aria-pressed={i === sel}
                      style={{ display: "block", width: "100%", textAlign: "left", background: i === sel ? "var(--panel-2)" : "none",
                               border: 0, borderBottom: "1px solid var(--line)", padding: "10px 14px" }}>
                <div>{r.holders} card holders</div>
                <div className="small">{r.fraud_transactions > 0 ? <span className="warn">{r.fraud_transactions} fraud</span> : "no fraud"} in {r.transactions} transactions</div>
              </button>
            ))}
          </div>
          <div className="panel" style={{ padding: 8 }}>
            <Scene ring={ring} onHover={setHover} />
            <p className="small" style={{ minHeight: 22, padding: "0 8px" }}>{hover ?? "Point at a sphere for its details."}</p>
          </div>
        </div>
      )}
    </>
  );
}
