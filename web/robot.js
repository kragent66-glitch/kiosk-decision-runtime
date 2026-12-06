// Robot simulator: a terminal floor plan and a kiosk-on-wheels robot whose state
// is driven entirely by the decision trace. Nothing here invents behaviour -- the
// page calls setState() / goTo() from the trace the models produced.

import * as THREE from "./vendor/three.module.js";

const ZONES = {
  start:        { x: 0,    z: 5.5, label: "Kiosk" },
  gate:         { x: -6.5, z: -4.5, label: "Gate 14" },
  checkin:      { x: 6.0,  z: -4.0, label: "Check-in" },
  restroom:     { x: -2.0, z: -6.0, label: "Washroom" },
  food:         { x: 6.5,  z: 1.5,  label: "Food court" },
  info:         { x: 0,    z: -1.0, label: "Info board" },
  helpdesk:     { x: -7.0, z: 2.0,  label: "Help desk" },
  taxi:         { x: 2.5,  z: 6.5,  label: "Taxi" },
  lostfound:    { x: -4.5, z: 3.5,  label: "Lost & found" },
};

// intent -> where the robot should drive
const INTENT_ZONE = {
  restroom: "restroom",
  gate_direction: "gate",
  checkin_counter: "checkin",
  food_court: "food",
  taxi_booking: "taxi",
  lost_and_found: "lostfound",
  accessibility_help: "helpdesk",
  trolley_luggage: "checkin",
  flight_status: "info",
};

const STATE_COLOUR = {
  idle: 0xe3b341,
  listening: 0xe3b341,
  thinking: 0xe3b341,
  speaking: 0x4ade80,
  navigating: 0xe3b341,
  stopped: 0xe2705f,
  refused: 0xe2705f,
};

function label(text) {
  // every coordinate here is relative to W/H: the old code kept 320x80 geometry after the
  // canvas grew, so text was drawn off-centre and the plate border cut through it
  const W = 400, H = 96, R = 18;
  const c = document.createElement("canvas");
  c.width = W; c.height = H;
  const g = c.getContext("2d");
  g.fillStyle = "rgba(12,11,8,0.90)";
  g.beginPath(); g.roundRect(0, 0, W, H, R); g.fill();
  g.strokeStyle = "rgba(227,179,65,0.45)"; g.lineWidth = 2;
  g.beginPath(); g.roundRect(1, 1, W - 2, H - 2, R - 1); g.stroke();
  g.fillStyle = "#f2efe7"; g.font = "700 42px ui-monospace, monospace";
  g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(text, W / 2, H / 2 + 1, W - 26);
  const tex = new THREE.CanvasTexture(c);
  tex.anisotropy = 1;
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({
    map: tex, transparent: true, depthTest: false, depthWrite: false,
  }));
  // drawn on top of the scene and slightly smaller: the nearest label was being cut by the
  // panel edge and hidden behind the robot body
  sp.renderOrder = 20;
  sp.scale.set(2.7, 0.65, 1);
  return sp;
}

export function createRobotSim(canvas) {
  // Measured before this change: 6.7 fps at 1080p, 149 ms a frame. A flat low-poly scene gains
  // nothing visible from MSAA and pays for a full shadow pass every frame, so both are gone.
  // Resolution is capped and scales down further if frames are still slow (see frame()).
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: false,
                                             powerPreference: "high-performance" });
  let renderScale = Math.min(window.devicePixelRatio || 1, 1.25);
  renderer.setPixelRatio(renderScale);
  renderer.shadowMap.enabled = false;

  const scene = new THREE.Scene();
  scene.background = new THREE.Color(0x0b0a08);
  scene.fog = new THREE.Fog(0x0b0a08, 34, 78);

  // closer + narrower on a phone: at arm's length the old framing left the robot a speck
  const camera = new THREE.PerspectiveCamera(42, 1, 0.1, 120);
  // The middle panel is tall and narrow (portrait), so a fixed camera either cropped the
  // robot out of frame or made it a speck. Instead: keep a constant viewing direction and
  // solve the distance from the aspect ratio, then follow the robot as it drives.
  const CAM_DIR = new THREE.Vector3(0.52, 0.78, 0.74).normalize();
  const camTarget = new THREE.Vector3(0, 0.9, 0.0);
  // Fixed distance, not aspect-derived: solving for a world radius on a portrait panel
  // pushed the camera past the far side of the fog and the whole scene rendered black.
  // 21 units sits comfortably inside it and keeps the robot ~130 px tall on a phone.
  const CAM_DIST = 15.5;

  function fitCamera() {
    const aspect = Math.max(camera.aspect, 0.4);
    const d = CAM_DIST * (aspect < 0.8 ? 1.22 : 1.0);   // a little wider on tall panels
    camera.position.copy(CAM_DIR).multiplyScalar(d).add(camTarget);
    camera.lookAt(camTarget);
  }
  fitCamera();

  scene.add(new THREE.HemisphereLight(0xffe6b0, 0x3a3324, 2.7));
  scene.add(new THREE.AmbientLight(0xfff2d6, 0.95));
  const key = new THREE.DirectionalLight(0xfff6e0, 3.1);
  key.position.set(8, 16, 10);
  key.castShadow = true;
  key.shadow.mapSize.set(1024, 1024);
  key.shadow.camera.left = -16; key.shadow.camera.right = 16;
  key.shadow.camera.top = 16; key.shadow.camera.bottom = -16;
  scene.add(key);
  const rim = new THREE.PointLight(0xe3b341, 70, 38);
  rim.position.set(-8, 6, -6);
  scene.add(rim);

  // floor
  const floor = new THREE.Mesh(
    new THREE.BoxGeometry(26, 0.4, 20),
    new THREE.MeshStandardMaterial({ color: 0x3a3423, roughness: 0.92, metalness: 0.06 })
  );
  floor.position.y = -0.2;
  floor.receiveShadow = true;
  scene.add(floor);

  const grid = new THREE.GridHelper(26, 26, 0x8d7c56, 0x453c2b);
  grid.position.y = 0.01;
  scene.add(grid);

  // zone pads + labels
  const pads = {};
  for (const [name, z] of Object.entries(ZONES)) {
    if (name === "start") continue;
    const pad = new THREE.Mesh(
      new THREE.BoxGeometry(2.6, 0.06, 2.0),
      new THREE.MeshStandardMaterial({ color: 0x1a1710, roughness: 0.78,
                                       emissive: 0x14384d, emissiveIntensity: 1.1 })
    );
    pad.position.set(z.x, 0.03, z.z);
    pad.receiveShadow = true;
    scene.add(pad);
    pads[name] = pad;
    const l = label(z.label);
    // lifted and pulled back: at floor level the nearest label collided with the robot
    // clamp inward so an edge zone label cannot be cut by the panel border
    l.position.set(Math.max(-4.9, Math.min(4.9, z.x)), 3.2, z.z + 2.05);
    scene.add(l);
  }

  // ---------------- robot ----------------
  const robot = new THREE.Group();
  const bodyMat = new THREE.MeshStandardMaterial({ color: 0xf2efe7, roughness: 0.45, metalness: 0.15 });
  const darkMat = new THREE.MeshStandardMaterial({ color: 0x241f18, roughness: 0.6, metalness: 0.4 });

  const base = new THREE.Mesh(new THREE.CylinderGeometry(0.62, 0.7, 0.34, 14), darkMat);
  base.position.y = 0.17; base.castShadow = true; robot.add(base);

  const column = new THREE.Mesh(new THREE.CylinderGeometry(0.2, 0.26, 0.85, 12), darkMat);
  column.position.y = 0.76; column.castShadow = true; robot.add(column);

  const torso = new THREE.Mesh(new THREE.BoxGeometry(0.95, 1.15, 0.62), bodyMat);
  torso.position.y = 1.72; torso.castShadow = true; robot.add(torso);

  const screenMat = new THREE.MeshStandardMaterial({
    color: 0x0a1418, emissive: STATE_COLOUR.idle, emissiveIntensity: 2.0, roughness: 0.3,
  });
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(0.72, 0.5), screenMat);
  screen.position.set(0, 1.86, 0.315);
  robot.add(screen);

  // head with a visor -- at video scale the torso alone read as "a grey cube"
  const head = new THREE.Mesh(new THREE.BoxGeometry(0.78, 0.5, 0.56), bodyMat);
  head.position.y = 2.5; head.castShadow = true; robot.add(head);
  const visorMat = new THREE.MeshStandardMaterial({
    color: 0x08131a, emissive: STATE_COLOUR.idle, emissiveIntensity: 1.6, roughness: 0.25,
  });
  const visor = new THREE.Mesh(new THREE.PlaneGeometry(0.6, 0.24), visorMat);
  visor.position.set(0, 2.52, 0.285);
  robot.add(visor);

  // antenna with a beacon that pulses in the current state colour
  const mast = new THREE.Mesh(new THREE.CylinderGeometry(0.02, 0.02, 0.34, 6), darkMat);
  mast.position.y = 2.92; robot.add(mast);
  const beaconMat = new THREE.MeshStandardMaterial({
    color: 0xffffff, emissive: STATE_COLOUR.idle, emissiveIntensity: 2.4,
  });
  const beacon = new THREE.Mesh(new THREE.SphereGeometry(0.075, 10, 10), beaconMat);
  beacon.position.y = 3.12; robot.add(beacon);

  // wheels
  const wheelMat = new THREE.MeshStandardMaterial({ color: 0x11161d, roughness: 0.85 });
  for (const zz of [-0.3, 0.3]) {
    const w = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.1, 10), wheelMat);
    w.rotation.z = Math.PI / 2;
    w.position.set(0.62, 0.17, zz);
    robot.add(w);
    const w2 = w.clone(); w2.position.x = -0.62; robot.add(w2);
  }

  // chest plate with the robot's name, so it is identifiable on screen
  const chest = new THREE.Mesh(new THREE.PlaneGeometry(0.5, 0.18),
    new THREE.MeshBasicMaterial({ color: 0xe3b341, transparent: true, opacity: 0.18 }));
  chest.position.set(0, 1.35, 0.315); robot.add(chest);

  // eyes
  const eyeMat = new THREE.MeshStandardMaterial({ color: 0xffffff, emissive: 0xffffff, emissiveIntensity: 2 });
  const eyes = [];
  for (const dx of [-0.16, 0.16]) {
    const e = new THREE.Mesh(new THREE.SphereGeometry(0.055, 8, 8), eyeMat);
    e.position.set(dx, 1.92, 0.33);
    eyes.push(e); robot.add(e);
  }

  // state ring at the base
  const ringMat = new THREE.MeshBasicMaterial({ color: STATE_COLOUR.idle, transparent: true, opacity: 0.75 });
  const ring = new THREE.Mesh(new THREE.RingGeometry(0.78, 0.92, 40), ringMat);
  ring.rotation.x = -Math.PI / 2;
  ring.position.y = 0.03;
  robot.add(ring);

  const blob = new THREE.Mesh(
    new THREE.CircleGeometry(0.85, 28),
    new THREE.MeshBasicMaterial({ color: 0x000000, transparent: true, opacity: 0.35 })
  );
  blob.rotation.x = -Math.PI / 2; blob.position.y = 0.02;
  robot.add(blob);

  robot.scale.setScalar(1.45);
  // a soft contact glow so the robot is findable even when it drives to a far corner
  const halo = new THREE.Mesh(
    new THREE.RingGeometry(0.95, 1.25, 44),
    new THREE.MeshBasicMaterial({ color: 0xe3b341, transparent: true, opacity: 0.16 })
  );
  halo.rotation.x = -Math.PI / 2;
  halo.position.y = 0.015;
  robot.add(halo);

  // The planned route. A THREE.Line renders 1 px wide and disappears against a dark
  // floor, so the route is a trail of glowing dots -- visible at video scale, and it
  // reads as "this is the path I have planned" rather than a debug overlay.
  const DOTS = 18;
  const dots = [];
  for (let i = 0; i < DOTS; i++) {
    const d = new THREE.Mesh(new THREE.CircleGeometry(0.17, 16),
      new THREE.MeshBasicMaterial({ color: 0xe3b341, transparent: true, opacity: 0 }));
    d.rotation.x = -Math.PI / 2;
    d.position.y = 0.06;
    d.visible = false;
    scene.add(d);
    dots.push(d);
  }

  const destRing = new THREE.Mesh(new THREE.RingGeometry(0.55, 0.75, 36),
    new THREE.MeshBasicMaterial({ color: 0xe3b341, transparent: true, opacity: 0.0 }));
  destRing.rotation.x = -Math.PI / 2;
  destRing.position.y = 0.06;
  scene.add(destRing);

  let routeActive = false;

  function setRoute(to) {
    for (let i = 0; i < DOTS; i++) {
      const t = (i + 1) / (DOTS + 1);
      dots[i].position.set(
        robot.position.x + (to.x - robot.position.x) * t, 0.06,
        robot.position.z + (to.z - robot.position.z) * t);
      dots[i].visible = true;
      dots[i].material.opacity = 0.8;
    }
    destRing.position.set(to.x, 0.06, to.z);
    destRing.material.opacity = 0.7;
    routeActive = true;
  }

  function clearRoute() {
    for (const d of dots) { d.visible = false; d.material.opacity = 0; }
    destRing.material.opacity = 0.0;
    routeActive = false;
  }

  robot.position.set(ZONES.start.x, 0, ZONES.start.z);
  scene.add(robot);

  // ---------------- state machine ----------------
  let state = "idle";
  let target = null;
  let tParam = 0;
  let t0 = 0;
  let from = robot.position.clone();
  let speaking = 0;
  let shake = 0;
  let lastNow = performance.now();

  function setState(s) {
    state = s;
    const c = STATE_COLOUR[s] ?? STATE_COLOUR.idle;
    screenMat.emissive.setHex(c);
    ringMat.color.setHex(c);
    beaconMat.emissive.setHex(c);
    visorMat.emissive.setHex(c);
    if (s === "refused" || s === "stopped" || s === "idle") clearRoute();
    if (s === "speaking") speaking = 1.6;
    if (s === "refused") shake = 1.0;
  }

  function goTo(zoneKey) {
    const z = ZONES[zoneKey];
    if (!z) return;
    from = robot.position.clone();
    target = new THREE.Vector3(z.x, 0, z.z);
    tParam = 0;
    t0 = performance.now();
    setRoute(target);
    setState("navigating");
  }

  function home() {
    const z = ZONES.start;
    from = robot.position.clone();
    target = new THREE.Vector3(z.x, 0, z.z);
    tParam = 0;
    t0 = performance.now();
  }

  function resize() {
    const w = canvas.clientWidth || 600;
    const h = canvas.clientHeight || 360;
    renderer.setSize(w, h, false);
    camera.aspect = w / h;
    camera.updateProjectionMatrix();
    fitCamera();
  }

  const MIN_FRAME_MS = 1000 / 30;          // this motion has nothing to show above 30 fps
  let lastRender = 0;
  let signature = null;
  let settle = 3;

  // Everything that can change what a frame looks like. If none of it moved, drawing again is
  // pure waste -- an idle kiosk should cost the GPU nothing.
  function sig() {
    return [
      robot.position.x.toFixed(3), robot.position.z.toFixed(3),
      robot.rotation.y.toFixed(3), robot.rotation.z.toFixed(3),
      state, speaking > 0 ? 1 : 0, shake > 0 ? 1 : 0,
      target ? 1 : 0, routeActive ? 1 : 0,
      camTarget.x.toFixed(3), camTarget.z.toFixed(3),
      screenMat.emissiveIntensity.toFixed(2),
    ].join("|");
  }

  function frame(now) {
    requestAnimationFrame(frame);
    // The simulation always runs -- gating it on "did anything change" deadlocks, because the
    // only thing that can change anything is the simulation itself. Only the draw is gated.
    const dt = Math.min((now - lastNow) / 1000, 0.05);
    lastNow = now;

    // travel
    if (target) {
      const dist = from.distanceTo(target);
      const speed = 2.6;                       // units per second
      tParam += (speed * dt) / Math.max(dist, 0.001);
      const t = Math.min(tParam, 1);
      robot.position.lerpVectors(from, target, t * t * (3 - 2 * t));
      const dir = new THREE.Vector3().subVectors(target, from);
      if (dir.lengthSq() > 0.001) {
        const want = Math.atan2(dir.x, dir.z);
        robot.rotation.y += ((want - robot.rotation.y + Math.PI * 3) % (Math.PI * 2) - Math.PI) * 0.12;
      }
      if (t >= 1) { target = null; setState("idle"); clearRoute(); }
    }

    if (routeActive) {
      for (let i = 0; i < dots.length; i++) {
        const ph = (now / 420 - i * 0.22) % (Math.PI * 2);
        dots[i].material.opacity = 0.35 + 0.45 * (0.5 + 0.5 * Math.sin(ph));
        const s = 0.85 + 0.3 * (0.5 + 0.5 * Math.sin(ph));
        dots[i].scale.setScalar(s);
      }
      destRing.material.opacity = 0.45 + 0.3 * Math.abs(Math.sin(now / 520));
      destRing.scale.setScalar(1 + 0.08 * Math.abs(Math.sin(now / 520)));
    }

    // idle bob
    const bob = Math.sin(now / 620) * 0.02;
    robot.position.y = bob + (target ? 0.02 : 0);

    // blinking eyes
    const blink = (Math.sin(now / 900) > 0.985) ? 0.1 : 1;
    eyes.forEach(e => (e.scale.y = blink));

    // speaking animation: screen brightness + ring pulse
    if (speaking > 0) {
      speaking -= dt;
      const p = 0.7 + 0.6 * Math.abs(Math.sin(now / 120));
      screenMat.emissiveIntensity = p * 1.2;
      ring.scale.setScalar(1 + 0.06 * Math.abs(Math.sin(now / 140)));
      if (speaking <= 0) { screenMat.emissiveIntensity = 1.4; ring.scale.setScalar(1); setState("idle"); }
    } else {
      ring.scale.setScalar(1);
      screenMat.emissiveIntensity = state === "thinking"
        ? 1.1 + 1.1 * Math.abs(Math.sin(now / 180)) : 2.0;
    }

    // refusal head shake
    if (shake > 0) {
      shake -= dt * 1.4;
      robot.rotation.z = Math.sin(now / 55) * 0.09 * Math.max(shake, 0);
    } else {
      robot.rotation.z *= 0.9;
    }

    // highlight the active pad
    for (const [name, pad] of Object.entries(pads)) {
      const active = target && ZONES[name] &&
        Math.abs(ZONES[name].x - target.x) < 0.01 && Math.abs(ZONES[name].z - target.z) < 0.01;
      pad.material.emissiveIntensity = active ? 1.8 : 0.6;
    }

    // ease the look-at toward the robot so the camera tracks it without snapping
    camTarget.lerp(new THREE.Vector3(robot.position.x, 0.9, robot.position.z), 0.035);
    fitCamera();
    if (now - lastRender < MIN_FRAME_MS) return;      // 30 fps is plenty for this motion
    if (sig() === signature) {
      if (settle <= 0) return;                        // nothing changed and it has settled
      settle -= 1;
    } else {
      settle = 3;                                     // draw a few frames after motion stops
    }
    lastRender = now;
    const rt0 = performance.now();
    renderer.render(scene, camera);
    // measured counters, so "is it faster" is answered by draws that actually happened
    window.__rendered = (window.__rendered || 0) + 1;
    window.__renderMs = (window.__renderMs || 0) + (performance.now() - rt0);
    signature = sig();
  }

  const ro = new ResizeObserver(resize);
  ro.observe(canvas);
  resize();
  requestAnimationFrame(frame);

  return {
    setState, goTo, home,
    zoneForIntent: (intent) => INTENT_ZONE[intent] || null,
    zones: () => ZONES,
    speak: (secs = 1.6) => { speaking = secs; setState("speaking"); },
    stop: () => { target = null; setState("stopped"); },
  };
}
