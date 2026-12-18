// Board sounds are chess.com's own recordings (web/sounds); the feedback chimes, and any sound
// whose file cannot play, are made on the spot with Web Audio.
import { CHESSCOM_ART } from "./edition.js";

let audio = null;
let on = true;
let noise = null;

export function setSound(enabled) {
  on = enabled !== false;
}

function context() {
  if (!audio) {
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return null;
    audio = new Context();
    noise = audio.createBuffer(1, Math.floor(audio.sampleRate * 0.12), audio.sampleRate);
    const data = noise.getChannelData(0);
    for (let i = 0; i < data.length; i++) data[i] = Math.random() * 2 - 1;
  }
  if (audio.state === "suspended") audio.resume();
  return audio;
}

function envelope(a, at, level, length) {
  const gain = a.createGain();
  gain.gain.setValueAtTime(0.0001, at);
  gain.gain.exponentialRampToValueAtTime(level, at + 0.004);
  gain.gain.exponentialRampToValueAtTime(0.0001, at + length);
  gain.connect(a.destination);
  return gain;
}

// A wooden knock: filtered noise for the contact and a short low tone for the body.
function knock(a, at, pitch, level) {
  const source = a.createBufferSource();
  source.buffer = noise;
  const filter = a.createBiquadFilter();
  filter.type = "bandpass";
  filter.frequency.value = pitch;
  filter.Q.value = 1.1;
  source.connect(filter);
  filter.connect(envelope(a, at, level, 0.07));
  source.start(at);
  source.stop(at + 0.1);
  tone(a, at, pitch / 5, level * 0.55, 0.06, "sine");
  // A thin click at the very start, as wood meets wood.
  const click = a.createBufferSource();
  const edge = a.createBiquadFilter();
  click.buffer = noise;
  edge.type = "highpass";
  edge.frequency.value = 2400;
  click.connect(edge);
  edge.connect(envelope(a, at, level * 0.7, 0.015));
  click.start(at);
  click.stop(at + 0.02);
}

function tone(a, at, frequency, level, length, type = "sine") {
  const osc = a.createOscillator();
  osc.type = type;
  osc.frequency.value = frequency;
  osc.connect(envelope(a, at, level, length));
  osc.start(at);
  osc.stop(at + length + 0.02);
}

const SOUNDS = {
  move: (a, t) => knock(a, t, 1100, 0.32),
  capture: (a, t) => { knock(a, t, 800, 0.45); knock(a, t + 0.045, 1500, 0.28); },
  castle: (a, t) => { knock(a, t, 1100, 0.3); knock(a, t + 0.1, 950, 0.3); },
  promote: (a, t) => { knock(a, t, 1100, 0.32); tone(a, t + 0.03, 1320, 0.06, 0.14, "triangle"); },
  check: (a, t) => { knock(a, t, 1100, 0.35); tone(a, t + 0.02, 880, 0.07, 0.16, "triangle"); },
  right: (a, t) => { tone(a, t, 660, 0.09, 0.12, "triangle"); tone(a, t + 0.09, 990, 0.09, 0.2, "triangle"); },
  wrong: (a, t) => { tone(a, t, 220, 0.07, 0.14, "square"); tone(a, t + 0.11, 165, 0.07, 0.22, "square"); },
  // A bright three-note chime for a brilliant move, on top of the move sound.
  brilliant: (a, t) => { tone(a, t, 1046, 0.09, 0.16, "triangle"); tone(a, t + 0.08, 1318, 0.09, 0.16, "triangle"); tone(a, t + 0.16, 1568, 0.11, 0.3, "triangle"); },
};

const FILES = { move: "move-self", capture: "capture", castle: "castle", check: "move-check", promote: "promote",
  illegal: "illegal", notify: "notify", start: "game-start", end: "game-end" };
const loaded = {};
const broken = new Set();

function synth(name) {
  const a = context();
  if (a) (SOUNDS[name] || SOUNDS.move)(a, a.currentTime + 0.005);
}

export function sound(name) {
  if (!on) return;
  try {
    const file = FILES[name];
    if (!CHESSCOM_ART || !file || broken.has(file)) return synth(name);
    loaded[file] ||= new Audio(`sounds/${file}.mp3`);
    // A fresh copy each time, so quick moves can overlap.
    const clip = loaded[file].cloneNode();
    clip.volume = 0.8;
    clip.play().catch(() => { broken.add(file); synth(name); });
  } catch {
    // sound is a nicety; never let it break the board
  }
}
