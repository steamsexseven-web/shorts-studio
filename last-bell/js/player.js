// First-person controller: inertia, run/stamina, crouch, head bob, flashlight with battery, held-item view model.
import * as THREE from 'three';
import { EYE, EYE_CROUCH, INV_SIZE } from './config.js';
import { c2w } from './world.js';

const WALK = 2.3, RUN = 4.3, CROUCH = 1.25, RADIUS = 0.3;
const STRIDE = { walk: 1.35, run: 1.9, crouch: 1.0 };
const NOISE = { walk: 3.5, run: 11, crouch: 0 };

export class Player {
  constructor(game, spawn) {
    this.game = game; this.world = game.world; this.camera = game.camera;
    this.pos = new THREE.Vector3(c2w(spawn[0]), 0, c2w(spawn[1]));
    this.vel = new THREE.Vector3(); this.yaw = Math.PI; this.pitch = 0;
    this.crouch = false; this.eye = EYE; this.runToggle = false; this.running = false;
    this.stamina = 1; this.battery = 1; this.hasFlashlight = false; this.flashlightOn = false;
    this.inv = new Array(INV_SIZE).fill(null); this.sel = 0;
    this.hidden = null; this.bob = 0; this.stepAcc = 0; this.moving = false;
    this.buildFlashlight();
  }
  buildFlashlight() {
    const g = this.game.gfx;
    this.spot = new THREE.SpotLight(0xfff1d6, 0, 24, 0.52, 0.55, 1.4);
    this.spot.castShadow = g.shadows;
    if (g.shadows) { this.spot.shadow.mapSize.set(512, 512); this.spot.shadow.bias = -0.0004; this.spot.shadow.camera.near = 0.2; }
    this.spot.position.set(0.18, -0.15, 0.1);
    this.spot.target.position.set(0.1, -0.2, -5);
    this.camera.add(this.spot); this.camera.add(this.spot.target);
    // tiny fill light so the player's immediate surroundings are never pitch black
    this.fill = new THREE.PointLight(0x9fb0d0, 1.6, 6, 1.6); this.camera.add(this.fill);
    // view-model: hand + flashlight
    const vm = new THREE.Group();
    const skin = new THREE.MeshStandardMaterial({ color: 0x9c7a62, roughness: 0.8 });
    const sleeve = new THREE.MeshStandardMaterial({ color: 0x23262b, roughness: 0.9 });
    const body = new THREE.MeshStandardMaterial({ color: 0x1d2023, roughness: 0.35, metalness: 0.7 });
    const arm = new THREE.Mesh(new THREE.CapsuleGeometry(0.045, 0.28, 4, 8), sleeve); arm.rotation.x = Math.PI / 2; arm.position.set(0, -0.03, 0.2); vm.add(arm);
    const hand = new THREE.Mesh(new THREE.SphereGeometry(0.05, 10, 8), skin); hand.scale.set(1, 0.8, 1.3); vm.add(hand);
    const tube = new THREE.Mesh(new THREE.CylinderGeometry(0.022, 0.022, 0.2, 12), body); tube.rotation.x = Math.PI / 2; tube.position.set(0, 0.03, -0.05); vm.add(tube);
    const head = new THREE.Mesh(new THREE.CylinderGeometry(0.036, 0.026, 0.06, 12), body); head.rotation.x = Math.PI / 2; head.position.set(0, 0.03, -0.17); vm.add(head);
    this.lens = new THREE.Mesh(new THREE.CircleGeometry(0.031, 12), new THREE.MeshBasicMaterial({ color: 0x222222 }));
    this.lens.position.set(0, 0.03, -0.201); vm.add(this.lens);
    vm.position.set(0.2, -0.22, -0.38); vm.visible = false;
    this.camera.add(vm); this.viewModel = vm;
  }
  // ---------- inventory ----------
  count(type) { return this.inv.filter((t) => t === type).length; }
  has(type) { return this.inv.includes(type); }
  freeSlots() { return this.inv.filter((t) => !t).length; }
  addItem(type) {
    if (type === 'flashlight') { this.hasFlashlight = true; this.flashlightOn = true; return true; }
    const i = this.inv.indexOf(null); if (i < 0) return false; this.inv[i] = type; return true;
  }
  removeItem(type, n = 1) { for (let k = 0; k < n; k++) { const i = this.inv.indexOf(type); if (i >= 0) this.inv[i] = null; } }
  selected() { return this.inv[this.sel]; }

  get lit() { return (this.flashlightOn && this.battery > 0) || this.world.power; }
  get noiseMode() { return this.crouch ? 'crouch' : (this.running ? 'run' : 'walk'); }

  update(dt, input, settings) {
    const touch = input.touch;
    const look = input.takeLook();
    const sens = settings.sens * (touch ? 0.0048 : 0.0022);
    this.yaw -= look.x * sens;
    this.pitch -= look.y * sens * (settings.invert ? -1 : 1);
    this.pitch = Math.max(-1.45, Math.min(1.45, this.pitch));

    if (this.hidden !== null) {
      const L = this.world.lockers[this.hidden], base = Math.atan2(-L.nx, -L.nz);
      let d = this.yaw - base; d = Math.atan2(Math.sin(d), Math.cos(d)); d = Math.max(-0.7, Math.min(0.7, d));
      this.yaw = base + d; this.pitch = Math.max(-0.4, Math.min(0.4, this.pitch));
      this.vel.set(0, 0, 0); this.running = false; this.moving = false;
      this.stamina = Math.min(1, this.stamina + dt / 5);
    } else {
      const mv = input.moveVec(), mag = Math.hypot(mv.x, mv.y);
      this.moving = mag > 0.05;
      if (!this.moving) this.runToggle = false;
      let run = (this.runToggle || input.runHeld) && this.moving && !this.crouch && this.stamina > 0.02;
      if (this.stamina <= 0.02) this.runToggle = false;
      this.running = run;
      const speed = this.crouch ? CROUCH : (run ? RUN : WALK);
      const sy = Math.sin(this.yaw), cy = Math.cos(this.yaw);
      // camera looks down -z at yaw 0 : forward = (-sin, -cos), right = (cos, -sin)
      const wx = cy * mv.x + (-sy) * (-mv.y), wz = (-sy) * mv.x + (-cy) * (-mv.y);
      const tx = wx * speed, tz = wz * speed, acc = this.moving ? 10 : 12;
      this.vel.x += (tx - this.vel.x) * Math.min(1, acc * dt);
      this.vel.z += (tz - this.vel.z) * Math.min(1, acc * dt);
      this.pos.x += this.vel.x * dt; this.pos.z += this.vel.z * dt;
      this.world.collide(this.pos, RADIUS);
      const hs = Math.hypot(this.vel.x, this.vel.z);
      if (run) this.stamina = Math.max(0, this.stamina - dt / 5.5);
      else this.stamina = Math.min(1, this.stamina + dt / (this.crouch ? 5 : 7));
      // footsteps
      this.stepAcc += hs * dt;
      const mode = this.noiseMode, stride = STRIDE[mode];
      if (this.stepAcc >= stride) {
        this.stepAcc = 0;
        const surf = this.world.regionAt(this.pos.x, this.pos.z);
        this.game.audio.footstep(surf, mode === 'run' ? 1 : mode === 'crouch' ? 0.25 : 0.55);
        if (NOISE[mode] > 0) this.game.makeNoise(this.pos.x, this.pos.z, NOISE[mode]);
      }
      this.bob += hs * dt * (run ? 1.5 : 1.25);
    }
    const targetEye = this.crouch ? EYE_CROUCH : EYE;
    this.eye += (targetEye - this.eye) * Math.min(1, dt * 8);

    // flashlight battery
    if (this.flashlightOn && this.hasFlashlight) {
      this.battery = Math.max(0, this.battery - dt / 260);
      if (this.battery <= 0) { this.flashlightOn = false; this.game.ui.toast('Фонарик сел. Найдите батарейку.'); }
    }
    const on = this.hasFlashlight && this.flashlightOn && this.battery > 0;
    let inten = on ? 34 : 0;
    if (on && this.battery < 0.15) inten *= (Math.sin(performance.now() * 0.03) > -0.3 ? 1 : 0.15) * (0.5 + this.battery * 3);
    this.spot.intensity = inten;
    this.lens.material.color.setHex(on ? 0xfff6d8 : 0x222222);
    this.viewModel.visible = this.hasFlashlight && this.hidden === null;

    // camera
    const bobY = this.hidden === null ? Math.sin(this.bob * 2 * Math.PI / 1.4) * 0.025 : 0;
    const bobX = this.hidden === null ? Math.cos(this.bob * Math.PI / 1.4) * 0.015 : 0;
    this.camera.position.set(this.pos.x, this.eye + bobY, this.pos.z);
    this.camera.rotation.set(this.pitch, this.yaw, 0, 'YXZ');
    this.camera.translateX(bobX);
    this.viewModel.position.set(0.2 + bobX * 0.6, -0.22 + bobY * 0.5, -0.38);
  }
}
