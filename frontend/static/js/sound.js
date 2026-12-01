/**
 * Unified Web Audio API Sound Effects Engine (SoundFX)
 * Synthesizes tactile tabletop audio with zero external audio assets.
 */
(function (global) {
  'use strict';

  const STORAGE_KEY = 'gamehub_muted';

  let audioCtx = null;
  let noiseBuffer = null;
  let muted = localStorage.getItem(STORAGE_KEY) === 'true';
  const toggleBindings = [];

  function getAudioContext() {
    if (!audioCtx) {
      const AudioCtx = global.AudioContext || global.webkitAudioContext;
      if (!AudioCtx) return null;
      audioCtx = new AudioCtx();
    }
    if (audioCtx.state === 'suspended') {
      audioCtx.resume().catch(() => {});
    }
    return audioCtx;
  }

  function unlock() {
    const ctx = getAudioContext();
    if (ctx && ctx.state === 'suspended') {
      ctx.resume().catch(() => {});
    }
  }

  // Unlock AudioContext on first user interaction to comply with browser autoplay policies
  ['pointerdown', 'keydown', 'touchstart'].forEach((evtName) => {
    global.addEventListener(evtName, unlock, { once: true, passive: true });
  });

  function getNoiseBuffer(ctx) {
    if (noiseBuffer && noiseBuffer.sampleRate === ctx.sampleRate) {
      return noiseBuffer;
    }
    const length = Math.floor(ctx.sampleRate * 0.35);
    const buffer = ctx.createBuffer(1, length, ctx.sampleRate);
    const data = buffer.getChannelData(0);
    for (let i = 0; i < length; i++) {
      data[i] = Math.random() * 2 - 1;
    }
    noiseBuffer = buffer;
    return buffer;
  }

  function playTone({
    freqStart,
    freqEnd,
    duration,
    type = 'triangle',
    gainPeak = 0.14,
    delay = 0,
    filterFreq = null,
  }) {
    if (muted) return;
    const ctx = getAudioContext();
    if (!ctx) return;

    const start = ctx.currentTime + delay;
    const osc = ctx.createOscillator();
    const gain = ctx.createGain();

    osc.type = type;
    osc.frequency.setValueAtTime(freqStart, start);
    if (freqEnd && freqEnd !== freqStart) {
      osc.frequency.exponentialRampToValueAtTime(
        Math.max(20, freqEnd),
        start + duration
      );
    }

    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(gainPeak, start + 0.005);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);

    if (filterFreq) {
      const filter = ctx.createBiquadFilter();
      filter.type = 'lowpass';
      filter.frequency.setValueAtTime(filterFreq, start);
      osc.connect(filter);
      filter.connect(gain);
    } else {
      osc.connect(gain);
    }

    gain.connect(ctx.destination);
    osc.start(start);
    osc.stop(start + duration + 0.015);
  }

  function playNoise({
    duration,
    filterType = 'bandpass',
    freqStart = 1200,
    freqEnd = 600,
    q = 1.4,
    gainPeak = 0.08,
    delay = 0,
  }) {
    if (muted) return;
    const ctx = getAudioContext();
    if (!ctx) return;

    const start = ctx.currentTime + delay;
    const src = ctx.createBufferSource();
    src.buffer = getNoiseBuffer(ctx);

    const filter = ctx.createBiquadFilter();
    filter.type = filterType;
    filter.Q.setValueAtTime(q, start);
    filter.frequency.setValueAtTime(freqStart, start);
    if (freqEnd && freqEnd !== freqStart) {
      filter.frequency.exponentialRampToValueAtTime(
        Math.max(40, freqEnd),
        start + duration
      );
    }

    const gain = ctx.createGain();
    gain.gain.setValueAtTime(0.0001, start);
    gain.gain.linearRampToValueAtTime(gainPeak, start + 0.006);
    gain.gain.exponentialRampToValueAtTime(0.0001, start + duration);

    src.connect(filter);
    filter.connect(gain);
    gain.connect(ctx.destination);

    src.start(start);
    src.stop(start + duration + 0.02);
  }

  function syncBindings() {
    toggleBindings.forEach(({ iconOnId, iconOffId, labelId, buttonId }) => {
      const iconOn = iconOnId ? document.getElementById(iconOnId) : null;
      const iconOff = iconOffId ? document.getElementById(iconOffId) : null;
      const label = labelId ? document.getElementById(labelId) : null;
      const btn = buttonId ? document.getElementById(buttonId) : null;

      if (iconOn) iconOn.classList.toggle('hidden', muted);
      if (iconOff) iconOff.classList.toggle('hidden', !muted);
      if (label) label.textContent = muted ? 'Muted' : 'Sound On';
      if (btn) btn.setAttribute('aria-pressed', String(muted));
    });
  }

  const SoundFX = {
    unlock,

    isMuted() {
      return muted;
    },

    setMuted(nextMuted) {
      muted = Boolean(nextMuted);
      localStorage.setItem(STORAGE_KEY, String(muted));
      syncBindings();
    },

    toggleMute() {
      this.setMuted(!muted);
      if (!muted) {
        this.playSelect();
      }
      return muted;
    },

    bindToggleButton({ buttonId, iconOnId, iconOffId, labelId }) {
      toggleBindings.push({ buttonId, iconOnId, iconOffId, labelId });
      const btn = document.getElementById(buttonId);
      if (btn) {
        btn.addEventListener('click', () => this.toggleMute());
      }
      syncBindings();
    },

    // Subtle UI/piece selection click
    playSelect() {
      playTone({
        freqStart: 480,
        freqEnd: 290,
        duration: 0.024,
        type: 'sine',
        gainPeak: 0.04,
      });
    },

    // Checkers & Chess: warm, tactile wooden piece placement thud
    playMove() {
      playTone({
        freqStart: 195,
        freqEnd: 78,
        duration: 0.068,
        type: 'triangle',
        gainPeak: 0.17,
        filterFreq: 650,
      });
      playNoise({
        duration: 0.022,
        filterType: 'lowpass',
        freqStart: 950,
        freqEnd: 350,
        q: 0.9,
        gainPeak: 0.07,
      });
    },

    // Checkers & Chess: sharper double-snap percussive click
    playCapture() {
      playTone({
        freqStart: 300,
        freqEnd: 105,
        duration: 0.052,
        type: 'triangle',
        gainPeak: 0.18,
        filterFreq: 1200,
      });
      playNoise({
        duration: 0.025,
        filterType: 'bandpass',
        freqStart: 1900,
        freqEnd: 800,
        q: 1.5,
        gainPeak: 0.09,
      });
      playTone({
        freqStart: 380,
        freqEnd: 135,
        duration: 0.055,
        type: 'triangle',
        gainPeak: 0.14,
        delay: 0.042,
        filterFreq: 1400,
      });
    },

    // Chess: two staggered wooden placements for castling
    playCastle() {
      this.playMove();
      playTone({
        freqStart: 225,
        freqEnd: 88,
        duration: 0.062,
        type: 'triangle',
        gainPeak: 0.15,
        delay: 0.085,
        filterFreq: 700,
      });
    },

    // Chess: crisp, subtle two-note warning chime
    playCheck() {
      playTone({
        freqStart: 659.25,
        freqEnd: 659.25,
        duration: 0.09,
        type: 'sine',
        gainPeak: 0.09,
        delay: 0,
      });
      playTone({
        freqStart: 554.37,
        freqEnd: 554.37,
        duration: 0.14,
        type: 'sine',
        gainPeak: 0.10,
        delay: 0.075,
      });
    },

    // Poker: crisp filtered white-noise swish for dealing cards
    playCardDeal(count = 1) {
      const n = Math.max(1, Math.min(3, count));
      for (let i = 0; i < n; i++) {
        playNoise({
          duration: 0.075,
          filterType: 'bandpass',
          freqStart: 2200,
          freqEnd: 900,
          q: 1.2,
          gainPeak: 0.085,
          delay: i * 0.065,
        });
      }
    },

    // Poker: high-frequency metallic/ceramic clink for Bets, Calls, and Raises
    playChip() {
      const partials = [
        { freq: 2450, gain: 0.055, delay: 0 },
        { freq: 3720, gain: 0.042, delay: 0 },
        { freq: 5100, gain: 0.025, delay: 0 },
        { freq: 2780, gain: 0.05, delay: 0.042 },
        { freq: 4180, gain: 0.036, delay: 0.042 },
      ];
      partials.forEach((p) => {
        playTone({
          freqStart: p.freq,
          freqEnd: p.freq * 0.96,
          duration: 0.048,
          type: 'sine',
          gainPeak: p.gain,
          delay: p.delay,
        });
      });
    },

    // Poker: two quick, low resonant wood knocks when checking
    playKnock() {
      [0, 0.11].forEach((delay) => {
        playTone({
          freqStart: 160,
          freqEnd: 92,
          duration: 0.06,
          type: 'triangle',
          gainPeak: 0.16,
          delay,
          filterFreq: 520,
        });
        playNoise({
          duration: 0.018,
          filterType: 'lowpass',
          freqStart: 700,
          freqEnd: 280,
          q: 1.0,
          gainPeak: 0.055,
          delay,
        });
      });
    },

    // Poker: soft downward slide sound on Fold
    playFold() {
      playTone({
        freqStart: 250,
        freqEnd: 110,
        duration: 0.12,
        type: 'sine',
        gainPeak: 0.075,
      });
      playNoise({
        duration: 0.10,
        filterType: 'lowpass',
        freqStart: 1200,
        freqEnd: 320,
        q: 0.8,
        gainPeak: 0.05,
      });
    },

    // Shared: ascending major chord arpeggio on win
    playWin() {
      const notes = [523.25, 659.25, 783.99, 1046.5];
      notes.forEach((freq, idx) => {
        playTone({
          freqStart: freq,
          freqEnd: freq,
          duration: idx === notes.length - 1 ? 0.34 : 0.18,
          type: 'sine',
          gainPeak: 0.095,
          delay: idx * 0.075,
        });
      });
    },

    // Shared: subtle low two-tone cadence on loss
    playLose() {
      playTone({
        freqStart: 220.0,
        freqEnd: 212.0,
        duration: 0.18,
        type: 'sine',
        gainPeak: 0.09,
        delay: 0,
      });
      playTone({
        freqStart: 164.81,
        freqEnd: 155.0,
        duration: 0.32,
        type: 'sine',
        gainPeak: 0.095,
        delay: 0.14,
      });
    },

    // Shared: calm neutral two-tone on draw
    playDraw() {
      playTone({
        freqStart: 329.63,
        freqEnd: 329.63,
        duration: 0.16,
        type: 'sine',
        gainPeak: 0.08,
        delay: 0,
      });
      playTone({
        freqStart: 392.0,
        freqEnd: 392.0,
        duration: 0.24,
        type: 'sine',
        gainPeak: 0.08,
        delay: 0.11,
      });
    },
  };

  global.SoundFX = SoundFX;
})(window);
