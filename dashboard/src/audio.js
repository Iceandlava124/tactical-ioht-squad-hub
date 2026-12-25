// ---------------------------------------------------------------------------
// WebAudio alert tones — no external assets. Requires a user gesture first
// (browser autoplay policy); we resume on the first click anywhere.
// ---------------------------------------------------------------------------

let ctx = null;

function getCtx() {
  if (!ctx) {
    const AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return null;
    ctx = new AC();
  }
  if (ctx.state === 'suspended') ctx.resume().catch(() => {});
  return ctx;
}

export function armAudio() {
  getCtx();
}

function beep(freq, start, duration, type = 'square', gain = 0.07) {
  const ac = getCtx();
  if (!ac) return;
  const osc = ac.createOscillator();
  const g = ac.createGain();
  osc.type = type;
  osc.frequency.value = freq;
  g.gain.setValueAtTime(0.0001, ac.currentTime + start);
  g.gain.exponentialRampToValueAtTime(gain, ac.currentTime + start + 0.01);
  g.gain.exponentialRampToValueAtTime(0.0001, ac.currentTime + start + duration);
  osc.connect(g).connect(ac.destination);
  osc.start(ac.currentTime + start);
  osc.stop(ac.currentTime + start + duration + 0.02);
}

export function playAlertTone(severity) {
  if (severity === 'CRITICAL') {
    // Triple attention tone — urgent.
    beep(880, 0, 0.12);
    beep(880, 0.16, 0.12);
    beep(880, 0.32, 0.12);
  } else if (severity === 'WARNING') {
    // Double tone.
    beep(660, 0, 0.1);
    beep(660, 0.14, 0.1);
  } else {
    beep(520, 0, 0.07, 'sine', 0.04);
  }
}
