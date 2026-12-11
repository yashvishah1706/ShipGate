import{r as h,_ as w,j as x}from"./index-Dk8Yvp0O.js";import{P as g,g as P,i as y,F as b}from"./fips-MmfnvaLP.js";import{u as _}from"./useThree-vv-q67cB.js";import{B as S,k as p,l as j,m as A,n as E}from"./three.module-CmITBzwM.js";function F(n){const l=P(n,n.objects.states),o=975,s=610,a=document.createElement("canvas");a.width=o,a.height=s;const t=a.getContext("2d",{willReadFrequently:!0}),f=y(null,t),u=[];l.features.forEach((e,i)=>{u.push(b[String(e.id).padStart(2,"0")]??""),t.fillStyle=`rgb(${i+1},0,0)`,t.beginPath(),f(e),t.fill()});const m=t.getImageData(0,0,o,s).data,c=[];for(let e=0;e<s;e+=5)for(let i=0;i<o;i+=5){const r=m[(e*o+i)*4];r>0&&u[r-1]&&c.push({x:i,y:e,st:u[r-1]})}return c}function L({pts:n,rate:l}){const o=_(({scene:s,camera:a,pointer:t})=>{const f=Math.max(...Object.values(l)),u=n.length,m=new Float32Array(u*3),c=new Float32Array(u);n.forEach((v,d)=>{m.set([(v.x-487)/100,-(v.y-305)/100,0],d*3),c[d]=Math.sqrt((l[v.st]??0)/f)});const e=new S;e.setAttribute("position",new p(m,3)),e.setAttribute("lvl",new p(c,1));const i=new j({transparent:!0,depthWrite:!1,blending:A,uniforms:{uTime:{value:0},uPix:{value:Math.min(window.devicePixelRatio,1.75)}},vertexShader:`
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
        }`,fragmentShader:`
        varying float vL; varying float vW;
        void main(){
          float d = length(gl_PointCoord - 0.5);
          vec3 low = vec3(0.30, 0.36, 0.85), high = vec3(1.0, 0.66, 0.2);
          vec3 c = mix(low, high, smoothstep(0.45, 0.95, vL));
          gl_FragColor = vec4(c, smoothstep(0.5, 0.05, d) * (0.12 + 0.6 * vL * vL) * (0.6 + 0.4 * vW));
        }`}),r=new E(e,i);return r.rotation.x=-.85,s.add(r),v=>{i.uniforms.uTime.value=v,r.rotation.z=t.x*.25+Math.sin(v*.15)*.05,r.rotation.x=-.85+t.y*.12,a.position.y=-.6,a.lookAt(0,0,0)}},{bloom:.55,z:11.5,fov:42});return x.jsx("div",{ref:o,className:"relative h-full w-full","aria-hidden":!0})}function B({counts:n,issue:l="Number portability"}){const[o,s]=h.useState(null);h.useEffect(()=>{w(()=>import("./states-albers-10m-ChHUvxFD.js"),[]).then(t=>s(F(t.default)))},[]);const a={};for(const[t,f]of Object.entries(n))g[t]&&(a[t]=(f[l]??0)/g[t]);return o?x.jsx(L,{pts:o,rate:a}):null}export{B as ComplaintField};
