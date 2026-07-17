import * as React from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import type { PathPoint } from "../types/analysis";

interface MotionScene3DProps {
  subjectPath: PathPoint[];
  cameraPath: PathPoint[];
  title?: string;
  hint?: string;
  subjectLabel?: string;
  cameraLabel?: string;
}

type Speed = 0.5 | 1 | 2;

function toVector(point: PathPoint) {
  return new THREE.Vector3(point.x - 2, point.y, point.z - 1.5);
}

function makeLine(path: PathPoint[], color: number) {
  const geometry = new THREE.BufferGeometry().setFromPoints(path.map(toVector));
  const material = new THREE.LineBasicMaterial({ color, linewidth: 3 });
  return new THREE.Line(geometry, material);
}

function makeArrow(path: PathPoint[], color: number) {
  const from = toVector(path[path.length - 2]);
  const to = toVector(path[path.length - 1]);
  const direction = to.clone().sub(from);
  if (direction.lengthSq() < 1e-12) return new THREE.Group();
  direction.normalize();
  return new THREE.ArrowHelper(direction, from, 0.75, color, 0.24, 0.14);
}

function samplePath(path: PathPoint[], elapsed: number) {
  if (path.length === 0) return new THREE.Vector3();
  if (path.length === 1) return toVector(path[0]);

  const duration = path[path.length - 1].t;
  const t = duration > 0 ? elapsed % duration : 0;

  for (let index = 0; index < path.length - 1; index += 1) {
    const current = path[index];
    const next = path[index + 1];
    if (t >= current.t && t <= next.t) {
      const span = next.t - current.t || 1;
      const ratio = (t - current.t) / span;
      return toVector(current).lerp(toVector(next), ratio);
    }
  }

  return toVector(path[path.length - 1]);
}

export function MotionScene3D({
  subjectPath,
  cameraPath,
  title = "三维路线演示",
  hint = "拖动场景可旋转查看，路线来自 Mock 数据文件。",
  subjectLabel = "人物路线",
  cameraLabel = "摄影机路线",
}: MotionScene3DProps) {
  const mountRef = React.useRef<HTMLDivElement | null>(null);
  const subjectMeshRef = React.useRef<THREE.Mesh | null>(null);
  const cameraRigRef = React.useRef<THREE.Group | null>(null);
  const clockRef = React.useRef(new THREE.Clock(false));
  const elapsedRef = React.useRef(0);
  const animationRef = React.useRef<number | null>(null);
  const speedRef = React.useRef<Speed>(1);
  const [playing, setPlaying] = React.useState(false);
  const [speed, setSpeed] = React.useState<Speed>(1);

  React.useEffect(() => {
    const mount = mountRef.current;
    if (!mount) return undefined;

    const scene = new THREE.Scene();
    scene.background = new THREE.Color(0xf7f9fb);

    const width = mount.clientWidth;
    const height = mount.clientHeight;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setSize(width, height);
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
    mount.appendChild(renderer.domElement);

    const perspectiveCamera = new THREE.PerspectiveCamera(45, width / height, 0.1, 100);
    perspectiveCamera.position.set(3.5, 5, 7);

    const controls = new OrbitControls(perspectiveCamera, renderer.domElement);
    controls.enableDamping = true;
    controls.target.set(0, 0.6, 1);

    const light = new THREE.DirectionalLight(0xffffff, 2.2);
    light.position.set(4, 6, 5);
    scene.add(light);
    scene.add(new THREE.AmbientLight(0xffffff, 1.2));

    const grid = new THREE.GridHelper(8, 8, 0xc8d2dc, 0xe1e7ee);
    scene.add(grid);

    scene.add(makeLine(subjectPath, 0x1f7a5a));
    scene.add(makeLine(cameraPath, 0x1f4f9a));
    scene.add(makeArrow(subjectPath, 0x1f7a5a));
    scene.add(makeArrow(cameraPath, 0x1f4f9a));

    const subjectGeometry = new THREE.CapsuleGeometry(0.18, 0.72, 8, 16);
    const subjectMaterial = new THREE.MeshStandardMaterial({ color: 0x1f7a5a });
    const subjectMesh = new THREE.Mesh(subjectGeometry, subjectMaterial);
    subjectMesh.position.copy(toVector(subjectPath[0]));
    subjectMesh.position.y += 0.52;
    subjectMeshRef.current = subjectMesh;
    scene.add(subjectMesh);

    const rig = new THREE.Group();
    const body = new THREE.Mesh(
      new THREE.BoxGeometry(0.48, 0.3, 0.22),
      new THREE.MeshStandardMaterial({ color: 0x1f4f9a })
    );
    const lens = new THREE.Mesh(
      new THREE.CylinderGeometry(0.08, 0.08, 0.18, 18),
      new THREE.MeshStandardMaterial({ color: 0x17212b })
    );
    lens.rotation.x = Math.PI / 2;
    lens.position.z = -0.18;
    rig.add(body);
    rig.add(lens);
    rig.position.copy(toVector(cameraPath[0]));
    cameraRigRef.current = rig;
    scene.add(rig);

    function animate() {
      const delta = clockRef.current.getDelta();
      if (clockRef.current.running) elapsedRef.current += delta * speedRef.current;

      const subjectPosition = samplePath(subjectPath, elapsedRef.current);
      subjectPosition.y += 0.52;
      subjectMeshRef.current?.position.copy(subjectPosition);
      cameraRigRef.current?.position.copy(samplePath(cameraPath, elapsedRef.current));

      controls.update();
      renderer.render(scene, perspectiveCamera);
      animationRef.current = requestAnimationFrame(animate);
    }
    animate();

    function handleResize() {
      if (!mount) return;
      const nextWidth = mount.clientWidth;
      const nextHeight = mount.clientHeight;
      renderer.setSize(nextWidth, nextHeight);
      perspectiveCamera.aspect = nextWidth / nextHeight;
      perspectiveCamera.updateProjectionMatrix();
    }

    window.addEventListener("resize", handleResize);

    return () => {
      window.removeEventListener("resize", handleResize);
      controls.dispose();
      renderer.dispose();
      renderer.domElement.remove();
      if (animationRef.current) cancelAnimationFrame(animationRef.current);
    };
  }, [subjectPath, cameraPath]);

  function play() {
    clockRef.current.start();
    setPlaying(true);
  }

  function pause() {
    clockRef.current.stop();
    setPlaying(false);
  }

  function replay() {
    elapsedRef.current = 0;
    clockRef.current.start();
    setPlaying(true);
  }

  function changeSpeed(nextSpeed: Speed) {
    speedRef.current = nextSpeed;
    setSpeed(nextSpeed);
  }

  return (
    <div className="panel scene-panel">
      <div className="scene-header">
        <div>
          <div className="section-title">{title}</div>
          <p className="hint">{hint}</p>
        </div>
        <div className="scene-controls">
          <button type="button" className="secondary-button" onClick={playing ? pause : play}>
            {playing ? "暂停" : "播放"}
          </button>
          <button type="button" className="secondary-button" onClick={replay}>
            重新播放
          </button>
          {[0.5, 1, 2].map((item) => (
            <button
              type="button"
              key={item}
              className={speed === item ? "speed-button active" : "speed-button"}
              onClick={() => changeSpeed(item as Speed)}
            >
              {item}x
            </button>
          ))}
        </div>
      </div>
      <div ref={mountRef} className="scene-canvas" />
      <div className="legend">
        <span><i className="legend-subject" />{subjectLabel}</span>
        <span><i className="legend-camera" />{cameraLabel}</span>
      </div>
    </div>
  );
}
