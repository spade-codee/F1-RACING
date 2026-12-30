"use client";

import * as React from "react";
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";
import type { CircuitDetail } from "@/lib/types";
import { sampleTrack } from "@/lib/trackReplay";
import { speedColour } from "@/lib/format";
import type { MapDriver } from "./CircuitMap";

/** Heights are drawn larger than life, or a hill of 70 m over 7 km looks flat. */
export const HEIGHT_SCALE = 3;

export type SceneMode = "SPEED" | "BRAKING" | "SECTOR";
export interface SceneProps {
  circuit: CircuitDetail;
  drivers: MapDriver[];
  mode: SceneMode;
  cursorDistance: number | null;
  camera: { view: "overview" | "top" | "driver"; revision: number };
  onSelect: (id: string) => void;
  onInspect: (distance: number) => void;
  onUnavailable: () => void;
}

export default function CircuitScene(props: SceneProps) {
  const host = React.useRef<HTMLDivElement>(null);
  const latest = React.useRef(props);
  React.useLayoutEffect(() => { latest.current = props; });

  React.useEffect(() => {
    const container = host.current;
    if (!container) return;
    let renderer: THREE.WebGLRenderer;
    try {
      renderer = new THREE.WebGLRenderer({ antialias: true, alpha: false, powerPreference: "low-power" });
    } catch {
      latest.current.onUnavailable();
      return;
    }
    const circuit = latest.current.circuit;
    const { track } = circuit;
    const xs = track.map(p => p.x), ys = track.map(p => p.y);
    const cx = (Math.min(...xs) + Math.max(...xs)) / 2;
    const cy = (Math.min(...ys) + Math.max(...ys)) / 2;
    const span = Math.max(Math.max(...xs) - Math.min(...xs), Math.max(...ys) - Math.min(...ys));
    const scale = 100 / Math.max(1, span);
    const minElevation = Math.min(...track.map(p => p.elevation));
    const pointAt = (d: number) => {
      const p = sampleTrack(track, circuit.length_m, d);
      return new THREE.Vector3((p.x - cx) * scale, (p.elevation - minElevation) * scale * HEIGHT_SCALE + 1, -(p.y - cy) * scale);
    };
    const scene = new THREE.Scene();
    scene.background = new THREE.Color("#090e13");
    scene.fog = new THREE.Fog("#090e13", 170, 360);
    const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 600);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    controls.minDistance = 7;
    controls.maxDistance = 240;
    controls.maxPolarAngle = Math.PI * 0.48;
    controls.minPolarAngle = 0.015;
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 1.75));
    renderer.domElement.style.touchAction = "none";
    renderer.domElement.setAttribute("aria-label", "Interactive 3D circuit. Drag to orbit, scroll to zoom; use the camera buttons for keyboard controls.");
    container.appendChild(renderer.domElement);
    scene.add(new THREE.HemisphereLight("#c1dfff", "#203128", 2.5));
    const light = new THREE.DirectionalLight("#ffffff", 2);
    light.position.set(30, 80, 20);
    scene.add(light);
    const grid = new THREE.GridHelper(200, 40, "#263d44", "#15222b");
    scene.add(grid);

    // The display width is illustrative; the API supplies a centreline, not road edges.
    const halfWidth = 0.48;
    const positions: number[] = [];
    const colours: number[] = [];
    const indices: number[] = [];
    for (let i = 0; i <= track.length; i++) {
      const p = pointAt(i === track.length ? 0 : track[i].d);
      const d = i === track.length ? 0 : track[i].d;
      const tangent = pointAt(d + 3).sub(pointAt(d - 3)).normalize();
      const normal = new THREE.Vector3(-tangent.z, 0, tangent.x).normalize();
      for (const side of [-1, 1]) {
        const v = p.clone().addScaledVector(normal, side * halfWidth);
        positions.push(v.x, v.y, v.z);
        colours.push(1, 1, 1);
      }
      if (i < track.length) {
        const j = i * 2;
        indices.push(j, j + 1, j + 2, j + 1, j + 3, j + 2);
      }
    }
    const roadGeometry = new THREE.BufferGeometry();
    roadGeometry.setAttribute("position", new THREE.Float32BufferAttribute(positions, 3));
    roadGeometry.setAttribute("color", new THREE.Float32BufferAttribute(colours, 3));
    roadGeometry.setIndex(indices);
    roadGeometry.computeVertexNormals();
    const road = new THREE.Mesh(roadGeometry, new THREE.MeshStandardMaterial({ vertexColors: true, side: THREE.DoubleSide, roughness: 0.8 }));
    scene.add(road);
    // Walls down to the ground, so climbs and drops read at a glance.
    const wallPositions: number[] = [];
    const wallIndices: number[] = [];
    for (let i = 0; i <= track.length; i++) {
      for (const side of [0, 1]) {
        const o = (i * 2 + side) * 3;
        wallPositions.push(positions[o], positions[o + 1] - 0.03, positions[o + 2], positions[o], 0, positions[o + 2]);
        if (i < track.length) {
          const j = (i * 2 + side) * 2;
          wallIndices.push(j, j + 1, j + 4, j + 1, j + 5, j + 4);
        }
      }
    }
    const wallGeometry = new THREE.BufferGeometry();
    wallGeometry.setAttribute("position", new THREE.Float32BufferAttribute(wallPositions, 3));
    wallGeometry.setIndex(wallIndices);
    scene.add(new THREE.Mesh(wallGeometry, new THREE.MeshBasicMaterial({ color: "#2c4652", transparent: true, opacity: 0.35, side: THREE.DoubleSide, depthWrite: false })));
    // Slim edges make the track legible even where the braking overlay is dark.
    for (let side = 0; side < 2; side++) {
      const edge = new THREE.BufferGeometry().setFromPoints(Array.from({ length: track.length + 1 }, (_, i) => new THREE.Vector3(...positions.slice((i * 2 + side) * 3, (i * 2 + side) * 3 + 3) as [number, number, number])));
      scene.add(new THREE.Line(edge, new THREE.LineBasicMaterial({ color: "#667c88", transparent: true, opacity: 0.65 })));
    }
    const start = new THREE.Mesh(new THREE.BoxGeometry(1.4, 0.12, 0.28), new THREE.MeshBasicMaterial({ color: "#ffffff" }));
    start.position.copy(pointAt(0)).y += 0.08;
    const heading = pointAt(4).sub(pointAt(0));
    start.rotation.y = Math.atan2(heading.x, heading.z);
    scene.add(start);
    const cursor = new THREE.Mesh(new THREE.TorusGeometry(0.9, 0.07, 6, 32), new THREE.MeshBasicMaterial({ color: "#D9FF47", depthTest: false }));
    cursor.rotation.x = Math.PI / 2;
    cursor.renderOrder = 5;
    scene.add(cursor);
    const carGeometry = new THREE.ConeGeometry(0.48, 1.45, 4);
    carGeometry.rotateX(Math.PI / 2);
    const cars = new Map<string, THREE.Mesh<THREE.BufferGeometry, THREE.MeshStandardMaterial>>();
    const raycaster = new THREE.Raycaster();
    let down = { x: 0, y: 0 };
    const pointerDown = (e: PointerEvent) => { down = { x: e.clientX, y: e.clientY }; };
    const pointerUp = (e: PointerEvent) => {
      if (Math.hypot(e.clientX - down.x, e.clientY - down.y) > 5) return;
      const rect = renderer.domElement.getBoundingClientRect();
      raycaster.setFromCamera(new THREE.Vector2((e.clientX - rect.left) / rect.width * 2 - 1, -(e.clientY - rect.top) / rect.height * 2 + 1), camera);
      const hits = raycaster.intersectObjects([...Array.from(cars.values()).filter(car => car.visible), road]);
      const hit = hits[0];
      if (hit?.object.userData.driverId) latest.current.onSelect(hit.object.userData.driverId);
      else if (hit?.object === road && hit.faceIndex != null) latest.current.onInspect(track[Math.min(track.length - 1, Math.floor(hit.faceIndex / 2))].d);
    };
    const contextLost = (event: Event) => { event.preventDefault(); latest.current.onUnavailable(); };
    renderer.domElement.addEventListener("pointerdown", pointerDown);
    renderer.domElement.addEventListener("pointerup", pointerUp);
    renderer.domElement.addEventListener("webglcontextlost", contextLost);
    let aspect = 1;
    let lastCamera = -1;
    const resize = new ResizeObserver(() => {
      const { width, height } = container.getBoundingClientRect();
      aspect = Math.max(0.2, width / Math.max(1, height));
      camera.aspect = aspect;
      camera.updateProjectionMatrix();
      renderer.setSize(width, height);
      lastCamera = -1;
    });
    resize.observe(container);
    let lastMode: SceneMode | null = null;
    let lastFocus = "";
    let animation = 0;
    let visible = true;
    const observer = new IntersectionObserver(entries => { visible = entries[0]?.isIntersecting ?? true; });
    observer.observe(container);
    const render = () => {
      animation = requestAnimationFrame(render);
      if (!visible || document.hidden) return;
      const current = latest.current;
      if (lastMode !== current.mode) {
        const attribute = roadGeometry.getAttribute("color");
        for (let i = 0; i <= track.length; i++) {
          const p = track[i % track.length];
          const colour = new THREE.Color(current.mode === "SPEED" ? speedColour(p.speed, circuit.min_speed_kph, circuit.top_speed_kph) : current.mode === "SECTOR" ? ["#B36BFF", "#3DD68C", "#FFD23F"][p.sector - 1] : p.brake > 2 ? new THREE.Color("#64343b").lerp(new THREE.Color("#ff544d"), p.brake / 100) : "#253743");
          attribute.setXYZ(i * 2, colour.r, colour.g, colour.b);
          attribute.setXYZ(i * 2 + 1, colour.r, colour.g, colour.b);
        }
        attribute.needsUpdate = true;
        lastMode = current.mode;
      }
      cars.forEach(car => { car.visible = false; });
      for (const driver of current.drivers) {
        let car = cars.get(driver.id);
        if (!car) {
          car = new THREE.Mesh(carGeometry, new THREE.MeshStandardMaterial({ color: driver.colour, emissive: driver.colour, emissiveIntensity: 0.35 }));
          car.userData.driverId = driver.id;
          cars.set(driver.id, car);
          scene.add(car);
        }
        car.visible = true;
        car.position.copy(pointAt(driver.distance_m)).y += 0.6;
        const direction = pointAt(driver.distance_m + 4).sub(pointAt(driver.distance_m));
        car.rotation.y = Math.atan2(direction.x, direction.z);
        car.scale.setScalar(driver.isPrimary ? 1.65 : 1);
        car.material.emissiveIntensity = driver.isPrimary ? 1 : 0.25;
      }
      cursor.visible = current.cursorDistance != null;
      if (current.cursorDistance != null) cursor.position.copy(pointAt(current.cursorDistance)).y += 0.25;
      const primary = current.drivers.find(driver => driver.isPrimary);
      const focusId = current.camera.view === "driver" ? primary?.id ?? "" : "";
      if (lastCamera !== current.camera.revision || focusId !== lastFocus) {
        const distance = 150 / Math.min(1, aspect);
        controls.target.set(0, 0, 0);
        camera.position.set(distance * 0.5, distance * 0.8, distance * 0.75);
        if (current.camera.view === "top") camera.position.set(0, distance, 0.1);
        if (current.camera.view === "driver" && primary) {
          controls.target.copy(pointAt(primary.distance_m));
          camera.position.copy(controls.target).add(new THREE.Vector3(14, 20, 20));
        }
        lastCamera = current.camera.revision;
        lastFocus = focusId;
      } else if (current.camera.view === "driver" && primary) {
        const target = pointAt(primary.distance_m);
        const delta = target.clone().sub(controls.target);
        controls.target.copy(target);
        camera.position.add(delta);
      }
      controls.update();
      renderer.render(scene, camera);
    };
    render();
    return () => {
      cancelAnimationFrame(animation);
      resize.disconnect(); observer.disconnect(); controls.dispose();
      renderer.domElement.removeEventListener("pointerdown", pointerDown);
      renderer.domElement.removeEventListener("pointerup", pointerUp);
      renderer.domElement.removeEventListener("webglcontextlost", contextLost);
      const geometries = new Set<THREE.BufferGeometry>();
      const materials = new Set<THREE.Material>();
      scene.traverse(object => {
        if (object instanceof THREE.Mesh || object instanceof THREE.Line) {
          geometries.add(object.geometry);
          (Array.isArray(object.material) ? object.material : [object.material]).forEach(m => materials.add(m));
        }
      });
      geometries.add(carGeometry);
      geometries.forEach(g => g.dispose()); materials.forEach(m => m.dispose());
      renderer.dispose();
      renderer.forceContextLoss();
      renderer.domElement.remove();
    };
  }, [props.circuit]);

  return <div ref={host} className="absolute inset-0" />;
}
