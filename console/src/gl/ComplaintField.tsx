import { useEffect, useState } from "react";
import * as THREE from "three";
import { geoPath } from "d3-geo";
import { feature } from "topojson-client";
import type { FeatureCollection, Geometry } from "geojson";
import type { Topology } from "topojson-specification";
import { FIPS, POP_K } from "@/lib/fips";
import { useThree } from "./useThree";

interface Sample { x: number; y: number; st: string }

// Rasterise the states once: every 5 px inside a state becomes a particle.
function sample(topo: Topology): Sample[] {
  const fc = feature(topo, topo.objects.states!) as unknown as FeatureCollection<Geometry>;
  const W = 975, H = 610, cv = document.createElement("canvas");
  cv.width = W; cv.height = H;
  const ctx = cv.getContext("2d", { willReadFrequently: true })!;
  const path = geoPath(null, ctx);
  const ids: string[] = [];
  fc.features.forEach((f, i) => {
    ids.push(FIPS[String(f.id).padStart(2, "0")] ?? "");
    ctx.fillStyle = `rgb(${i + 1},0,0)`;
    ctx.beginPath(); path(f); ctx.fill();
  });
  const data = ctx.getImageData(0, 0, W, H).data, out: Sample[] = [];
  for (let y = 0; y < H; y += 5) for (let x = 0; x < W; x += 5) {
    const k = data[(y * W + x) * 4]!;
    if (k > 0 && ids[k - 1]) out.push({ x, y, st: ids[k - 1]! });
  }
  return out;
}

function Field({ pts, rate }: { pts: Sample[]; rate: Record<string, number> }) {
  const ref = useThree(({ scene, camera, pointer }) => {
    const max = Math.max(...Object.values(rate));
    const N = pts.length, pos = new Float32Array(N * 3), lvl = new Float32Array(N);
    pts.forEach((p, i) => {
      pos.set([(p.x - 487) / 100, -(p.y - 305) / 100, 0], i * 3);
      lvl[i] = Math.sqrt((rate[p.st] ?? 0) / max);
    });
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("lvl", new THREE.BufferAttribute(lvl, 1));
    const mat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uPix: { value: Math.min(window.devicePixelRatio, 1.75) } },
      vertexShader: /* glsl */ `
        uniform float uTime; uniform float uPix; attribute float lvl; varying float vL; varying float vW;
        void main(){
          vec3 p = position;
          float wave = sin(p.x * 1.4 - uTime * 1.6) * 0.5 + 0.5;
          float rise = smoothstep(0.0, 2.2, uTime);            // the map grows in on load
          p.z = lvl * 1.6 * rise * (0.75 + 0.25 * wave);
          vL = lvl; vW = wave;
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          gl_Position = projectionMatrix * mv;
          gl_PointSize = (1.1 + lvl * 1.6) * uPix * (9.0 / -mv.z);
        }`,
      fragmentShader: /* glsl */ `
        varying float vL; varying float vW;
        void main(){
          float d = length(gl_PointCoord - 0.5);
          vec3 low = vec3(0.30, 0.36, 0.85), high = vec3(1.0, 0.66, 0.2);
          vec3 c = mix(low, high, smoothstep(0.45, 0.95, vL));
          gl_FragColor = vec4(c, smoothstep(0.5, 0.05, d) * (0.12 + 0.6 * vL * vL) * (0.6 + 0.4 * vW));
        }`,
    });
    const field = new THREE.Points(g, mat);
    field.rotation.x = -0.85;
    scene.add(field);
    return (t) => {
      mat.uniforms.uTime!.value = t;
      field.rotation.z = pointer.x * 0.25 + Math.sin(t * 0.15) * 0.05;
      field.rotation.x = -0.85 + pointer.y * 0.12;
      camera.position.y = -0.6;
      camera.lookAt(0, 0, 0);
    };
  }, { bloom: 0.55, z: 11.5, fov: 42 });
  return <div ref={ref} className="relative h-full w-full" aria-hidden />;
}

/** Real FCC number-portability complaints per resident, as a field of light. */
export function ComplaintField({ counts, issue = "Number portability" }: { counts: Record<string, Record<string, number>>; issue?: string }) {
  const [pts, setPts] = useState<Sample[] | null>(null);
  useEffect(() => { import("us-atlas/states-albers-10m.json").then((m) => setPts(sample(m.default as unknown as Topology))); }, []);
  const rate: Record<string, number> = {};
  for (const [st, v] of Object.entries(counts)) if (POP_K[st]) rate[st] = (v[issue] ?? 0) / POP_K[st]!;
  if (!pts) return null;
  return <Field pts={pts} rate={rate} />;
}
