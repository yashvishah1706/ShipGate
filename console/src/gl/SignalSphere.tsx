import * as THREE from "three";
import { SIMPLEX } from "./noise";
import { useThree } from "./useThree";

/**
 * The hero: a sphere of ~60,000 points breathing with 3D noise, like a signal
 * field around one subscriber. Every few seconds a point flares amber and
 * falls inward: an action that was held. Moves with the pointer.
 */
export function SignalSphere({ className }: { className?: string }) {
  const ref = useThree(({ scene, camera, pointer }) => {
    const N = 60000;
    const pos = new Float32Array(N * 3), seed = new Float32Array(N);
    const golden = Math.PI * (3 - Math.sqrt(5));
    for (let i = 0; i < N; i++) {
      const y = 1 - (i / (N - 1)) * 2, r = Math.sqrt(1 - y * y), th = golden * i;
      pos.set([Math.cos(th) * r, y, Math.sin(th) * r], i * 3);
      seed[i] = Math.random();
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(pos, 3));
    g.setAttribute("seed", new THREE.BufferAttribute(seed, 1));
    const mat = new THREE.ShaderMaterial({
      transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
      uniforms: { uTime: { value: 0 }, uPix: { value: Math.min(window.devicePixelRatio, 1.75) } },
      vertexShader: /* glsl */ `
        uniform float uTime; uniform float uPix;
        attribute float seed;
        varying vec3 vCol; varying float vA;
        ${SIMPLEX}
        void main(){
          vec3 p = position;
          float n = snoise(p * 1.6 + vec3(0.0, uTime * 0.18, uTime * 0.07));
          float n2 = snoise(p * 4.0 - uTime * 0.25) * 0.35;
          // a held action: a rare point flares and sinks toward the core
          float cycle = fract(uTime * 0.11 + seed * 37.0);
          float flare = step(0.9965, seed) * smoothstep(0.0, 0.08, cycle) * (1.0 - smoothstep(0.08, 0.6, cycle));
          float r = 1.6 + (n + n2) * 0.22 - flare * 0.5;
          p *= r;
          vec3 cool = mix(vec3(0.33, 0.36, 0.95), vec3(0.62, 0.42, 1.0), smoothstep(-0.6, 0.8, position.y + n));
          vec3 warm = vec3(1.0, 0.68, 0.22);
          vCol = mix(cool, warm, clamp(flare * 1.5 + smoothstep(0.55, 0.9, n) * 0.55, 0.0, 1.0));
          vec4 mv = modelViewMatrix * vec4(p, 1.0);
          gl_Position = projectionMatrix * mv;
          float size = (1.2 + seed * 1.6 + flare * 9.0) * uPix;
          gl_PointSize = size * (6.0 / -mv.z);
          vA = 0.35 + 0.65 * smoothstep(-0.4, 1.0, n) + flare;
        }`,
      fragmentShader: /* glsl */ `
        varying vec3 vCol; varying float vA;
        void main(){
          float d = length(gl_PointCoord - 0.5);
          float a = smoothstep(0.5, 0.0, d);
          gl_FragColor = vec4(vCol, a * vA * 0.38);
        }`,
    });
    const pts = new THREE.Points(g, mat);
    scene.add(pts);
    // faint core glow
    const core = new THREE.Mesh(new THREE.SphereGeometry(0.55, 48, 48),
      new THREE.MeshBasicMaterial({ color: new THREE.Color(0.9, 0.55, 0.15), transparent: true, opacity: 0.05 }));
    scene.add(core);
    return (t) => {
      mat.uniforms.uTime!.value = t;
      pts.rotation.y = t * 0.06 + pointer.x * 0.35;
      pts.rotation.x = -0.25 + pointer.y * 0.2;
      camera.position.x = pointer.x * 0.25;
      camera.lookAt(0, 0, 0);
      core.scale.setScalar(1 + Math.sin(t * 1.3) * 0.05);
    };
  }, { bloom: 0.85, z: 6.4 });
  return <div ref={ref} className={className} style={{ position: "absolute", inset: 0 }} aria-hidden />;
}
