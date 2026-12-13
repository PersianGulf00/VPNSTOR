'use client';

import { Canvas, useFrame } from '@react-three/fiber';
import { Stars } from '@react-three/drei';
import { AdditiveBlending, BackSide, CanvasTexture, Color, Group, Mesh, SRGBColorSpace } from 'three';
import { useEffect, useMemo, useRef } from 'react';

function makeEarthTexture() {
  const canvas = document.createElement('canvas');
  canvas.width = 1536; canvas.height = 768;
  const ctx = canvas.getContext('2d');
  if (!ctx) return new CanvasTexture(canvas);

  const ocean = ctx.createLinearGradient(0, 0, canvas.width, canvas.height);
  ocean.addColorStop(0, '#0b3766'); ocean.addColorStop(.48, '#061a35'); ocean.addColorStop(1, '#031124');
  ctx.fillStyle = ocean; ctx.fillRect(0, 0, canvas.width, canvas.height);
  const glow = ctx.createRadialGradient(canvas.width * .4, canvas.height * .38, 15, canvas.width * .45, canvas.height * .48, canvas.width * .58);
  glow.addColorStop(0, 'rgba(22,133,212,.32)'); glow.addColorStop(1, 'rgba(2,12,28,0)');
  ctx.fillStyle = glow; ctx.fillRect(0, 0, canvas.width, canvas.height);

  ctx.lineWidth = 1.4; ctx.strokeStyle = 'rgba(88,183,255,.23)';
  for (let i = 1; i < 12; i++) {
    const x = canvas.width * i / 12;
    ctx.beginPath(); ctx.ellipse(x, canvas.height / 2, canvas.width / 24, canvas.height / 2, 0, 0, Math.PI * 2); ctx.stroke();
  }
  for (let i = 1; i < 6; i++) {
    const y = canvas.height * i / 6;
    ctx.beginPath(); ctx.ellipse(canvas.width / 2, y, canvas.width / 2, canvas.height / 12, 0, 0, Math.PI * 2); ctx.stroke();
  }
  ctx.strokeStyle = 'rgba(79,163,224,.35)'; ctx.lineWidth = 2;
  ctx.beginPath(); ctx.moveTo(0, canvas.height / 2); ctx.lineTo(canvas.width, canvas.height / 2); ctx.stroke();

  const landmasses = [
    [[.08,.24],[.12,.17],[.18,.15],[.23,.19],[.27,.25],[.25,.31],[.21,.34],[.20,.40],[.16,.43],[.13,.38],[.10,.34]],
    [[.22,.43],[.25,.45],[.27,.51],[.26,.57],[.24,.63],[.23,.70],[.20,.75],[.18,.67],[.18,.59],[.19,.51]],
    [[.43,.27],[.46,.23],[.50,.24],[.52,.28],[.49,.32],[.45,.31]],
    [[.46,.32],[.49,.33],[.52,.39],[.51,.47],[.49,.55],[.47,.64],[.44,.60],[.43,.52],[.44,.44],[.42,.37]],
    [[.51,.27],[.55,.23],[.61,.22],[.66,.25],[.69,.28],[.75,.27],[.82,.31],[.86,.36],[.82,.41],[.76,.39],[.73,.44],[.68,.43],[.64,.39],[.61,.42],[.57,.38],[.54,.34]],
    [[.76,.51],[.80,.50],[.83,.54],[.82,.59],[.79,.61],[.76,.58]],
    [[.87,.60],[.91,.57],[.94,.60],[.94,.65],[.91,.68],[.88,.66]],
    [[.38,.22],[.40,.20],[.42,.21],[.42,.24],[.40,.26],[.38,.25]],
    [[.58,.16],[.61,.15],[.63,.17],[.62,.19],[.59,.19]],
    [[.30,.47],[.32,.46],[.34,.48],[.33,.50],[.31,.50]],
  ];
  const landGradient = ctx.createLinearGradient(0, 120, canvas.width, canvas.height * .8);
  landGradient.addColorStop(0, '#57d7df'); landGradient.addColorStop(.52, '#38a9cb'); landGradient.addColorStop(1, '#2877ad');
  for (const shape of landmasses) {
    const points = shape.map(([u,v]) => [u * canvas.width, v * canvas.height] as const);
    const midpoint = (a: readonly number[], b: readonly number[]) => [(a[0] + b[0]) / 2, (a[1] + b[1]) / 2];
    ctx.beginPath();
    const start = midpoint(points[points.length - 1], points[0]);
    ctx.moveTo(start[0], start[1]);
    points.forEach((point, i) => { const next = midpoint(point, points[(i + 1) % points.length]); ctx.quadraticCurveTo(point[0], point[1], next[0], next[1]); });
    ctx.closePath(); ctx.shadowColor = '#39c6ff'; ctx.shadowBlur = 20; ctx.fillStyle = landGradient; ctx.fill();
    ctx.shadowBlur = 5; ctx.strokeStyle = 'rgba(152,238,255,.8)'; ctx.lineWidth = 2; ctx.stroke();
  }
  ctx.shadowBlur = 0;
  const points = [[.16,.29],[.24,.53],[.48,.30],[.49,.43],[.61,.31],[.74,.35],[.79,.56],[.90,.63],[.55,.27],[.21,.61],[.45,.48],[.66,.37]];
  for (const [u, v] of points) {
    ctx.beginPath(); ctx.arc(u * canvas.width, v * canvas.height, 3.2, 0, Math.PI * 2);
    ctx.fillStyle = '#d5fbff'; ctx.shadowColor = '#5bd8ff'; ctx.shadowBlur = 15; ctx.fill();
  }
  ctx.shadowBlur = 0;
  const texture = new CanvasTexture(canvas); texture.colorSpace = SRGBColorSpace; texture.anisotropy = 8; texture.needsUpdate = true;
  return texture;
}

function Globe() {
  const globe = useRef<Group>(null);
  const texture = useMemo(makeEarthTexture, []);
  useFrame((state, delta) => {
    if (!globe.current) return;
    globe.current.rotation.y += delta * .075;
    globe.current.rotation.x += (state.pointer.y * .055 - globe.current.rotation.x) * delta * .8;
  });
  useEffect(() => () => texture.dispose(), [texture]);
  return <group ref={globe}>
    <mesh>
      <sphereGeometry args={[1.35, 72, 72]} />
      <meshPhysicalMaterial map={texture} color="#ccecff" roughness={.65} metalness={.12} clearcoat={.42} clearcoatRoughness={.32} emissive="#1267a5" emissiveIntensity={.25} />
    </mesh>
    <mesh scale={1.075}>
      <sphereGeometry args={[1.35, 56, 56]} />
      <shaderMaterial transparent depthWrite={false} side={BackSide} blending={AdditiveBlending}
        vertexShader={`varying vec3 vNormal; varying vec3 vViewPosition; void main(){ vec4 mvPosition=modelViewMatrix*vec4(position,1.0); vNormal=normalize(normalMatrix*normal); vViewPosition=normalize(-mvPosition.xyz); gl_Position=projectionMatrix*mvPosition; }`}
        fragmentShader={`varying vec3 vNormal; varying vec3 vViewPosition; void main(){ float facing=abs(dot(normalize(vNormal),normalize(vViewPosition))); float rim=pow(1.0-clamp(facing,0.0,1.0),2.6); gl_FragColor=vec4(0.10,0.55,1.0,rim*0.92); }`} />
    </mesh>
    <mesh rotation={[1.13, .08, -.22]} scale={[1.39,1,.67]}>
      <torusGeometry args={[1.53, .012, 8, 180]} />
      <meshBasicMaterial color="#b7eeff" transparent opacity={.9} />
    </mesh>
    <mesh rotation={[1.13, .08, -.22]} scale={[1.39,1,.67]}>
      <torusGeometry args={[1.57, .035, 8, 180]} />
      <meshBasicMaterial color="#258dff" transparent opacity={.20} />
    </mesh>
    <mesh rotation={[.88, -.25, .44]} scale={[1.17,1,.62]}>
      <torusGeometry args={[1.68, .006, 6, 160]} />
      <meshBasicMaterial color="#51bfff" transparent opacity={.43} />
    </mesh>
    <Satellite />
  </group>;
}

function Satellite() {
  const satellite = useRef<Mesh>(null);
  useFrame(({ clock }) => {
    if (!satellite.current) return;
    const t = clock.getElapsedTime() * .18;
    satellite.current.position.set(Math.cos(t) * 2.12, Math.sin(t) * .56, Math.sin(t) * .34);
  });
  return <mesh ref={satellite}>
    <sphereGeometry args={[.055, 16, 16]} />
    <meshBasicMaterial color="#e7fbff" />
  </mesh>;
}

function Scene() {
  return <>
    <ambientLight intensity={1.1} />
    <directionalLight position={[-3,2,4]} intensity={2.8} color="#96ddff" />
    <pointLight position={[2,-1,3]} intensity={12} distance={7} color="#168bff" />
    <Stars radius={9} depth={6} count={230} factor={2.6} saturation={.45} fade speed={.12} />
    <Globe />
  </>;
}

export default function GlobeScene() {
  return <Canvas camera={{ position: [0, 0, 5.35], fov: 39 }} dpr={[1,1.5]} gl={{ alpha: true, antialias: true, powerPreference: 'low-power' }}>
    <Scene />
  </Canvas>;
}
