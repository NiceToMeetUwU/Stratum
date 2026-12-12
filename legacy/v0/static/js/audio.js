/**
 * Stratum Audio Synthesizer & Pronunciation Engine
 * Uses Web Audio API for zero-asset sound effects and Web Speech API for Japanese pronunciation
 */
const StratumAudio = {
  ctx: null,
  isMuted: true,
  ambientNode: null,
  ambientGain: null,

  initAudioContext() {
    if (!this.ctx) {
      const AudioCtx = window.AudioContext || window.webkitAudioContext;
      if (AudioCtx) {
        this.ctx = new AudioCtx();
      }
    }
    if (this.ctx && this.ctx.state === "suspended") {
      this.ctx.resume();
    }
  },

  // Play crystalline unlock chime when user steps inside 40m proximity
  playUnlockChime() {
    if (this.isMuted) return;
    this.initAudioContext();
    if (!this.ctx) return;

    const freqs = [659.25, 830.61, 987.77, 1318.51]; // E5, G#5, B5, E6
    freqs.forEach((freq, i) => {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();

      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, this.ctx.currentTime + i * 0.09);

      gain.gain.setValueAtTime(0, this.ctx.currentTime + i * 0.09);
      gain.gain.linearRampToValueAtTime(0.18, this.ctx.currentTime + i * 0.09 + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.001, this.ctx.currentTime + i * 0.09 + 0.6);

      osc.connect(gain);
      gain.connect(this.ctx.destination);

      osc.start(this.ctx.currentTime + i * 0.09);
      osc.stop(this.ctx.currentTime + i * 0.09 + 0.65);
    });
  },

  // Tactile cyber chirp for interactions and resonance
  playChirp() {
    if (this.isMuted) return;
    this.initAudioContext();
    if (!this.ctx) return;

    const osc = this.ctx.createOscillator();
    const gain = this.ctx.createGain();

    osc.type = "triangle";
    osc.frequency.setValueAtTime(880, this.ctx.currentTime);
    osc.frequency.exponentialRampToValueAtTime(1760, this.ctx.currentTime + 0.08);

    gain.gain.setValueAtTime(0.12, this.ctx.currentTime);
    gain.gain.exponentialRampToValueAtTime(0.001, this.ctx.currentTime + 0.08);

    osc.connect(gain);
    gain.connect(this.ctx.destination);

    osc.start();
    osc.stop(this.ctx.currentTime + 0.09);
  },

  // Generates Tokyo rain & vinyl warmth ambient soundscape
  startAmbient() {
    this.initAudioContext();
    if (!this.ctx || this.ambientNode) return;

    const bufferSize = this.ctx.sampleRate * 2;
    const buffer = this.ctx.createBuffer(1, bufferSize, this.ctx.sampleRate);
    const data = buffer.getChannelData(0);

    // Generate soft pink noise (rain simulator)
    let b0 = 0, b1 = 0, b2 = 0, b3 = 0, b4 = 0, b5 = 0, b6 = 0;
    for (let i = 0; i < bufferSize; i++) {
      const white = Math.random() * 2 - 1;
      b0 = 0.99886 * b0 + white * 0.0555179;
      b1 = 0.99332 * b1 + white * 0.0750759;
      b2 = 0.96900 * b2 + white * 0.1538520;
      b3 = 0.86650 * b3 + white * 0.3104856;
      b4 = 0.55000 * b4 + white * 0.5329522;
      b5 = -0.7616 * b5 - white * 0.0168980;
      data[i] = (b0 + b1 + b2 + b3 + b4 + b5 + b6 + white * 0.5362) * 0.015;
      b6 = white * 0.115926;
    }

    const noise = this.ctx.createBufferSource();
    noise.buffer = buffer;
    noise.loop = true;

    // Filter to sound like distant night rain on asphalt
    const filter = this.ctx.createBiquadFilter();
    filter.type = "lowpass";
    filter.frequency.setValueAtTime(800, this.ctx.currentTime);

    this.ambientGain = this.ctx.createGain();
    this.ambientGain.gain.setValueAtTime(0.08, this.ctx.currentTime);

    noise.connect(filter);
    filter.connect(this.ambientGain);
    this.ambientGain.connect(this.ctx.destination);

    noise.start();
    this.ambientNode = noise;
  },

  stopAmbient() {
    if (this.ambientNode) {
      try {
        this.ambientNode.stop();
        this.ambientNode.disconnect();
      } catch(e) {}
      this.ambientNode = null;
    }
  },

  toggleAudio() {
    this.isMuted = !this.isMuted;
    const btn = document.getElementById("btn-audio-toggle");

    if (!this.isMuted) {
      this.initAudioContext();
      this.startAmbient();
      this.playUnlockChime();
      if (btn) {
        btn.innerHTML = "🔊 Sound ON";
        btn.classList.add("active");
      }
      showToast("🎧 Tokyo Ambient Soundscape & Spatial Chimes activated");
    } else {
      this.stopAmbient();
      if (btn) {
        btn.innerHTML = "🔇 Sound OFF";
        btn.classList.remove("active");
      }
      showToast("Audio muted");
    }
  },

  // Japanese Pronunciation via Web Speech Synthesis API
  speakJapanese(text) {
    if (!("speechSynthesis" in window)) {
      showToast("Speech synthesis not supported in this browser.");
      return;
    }

    window.speechSynthesis.cancel();
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "ja-JP";
    utterance.rate = 0.9; // natural, slightly relaxed pacing for learners
    
    // Find Japanese voice if available
    const voices = window.speechSynthesis.getVoices();
    const jaVoice = voices.find(v => v.lang.includes("ja") || v.lang.includes("JP"));
    if (jaVoice) {
      utterance.voice = jaVoice;
    }

    window.speechSynthesis.speak(utterance);
    this.playChirp();
    showToast(`🗣️ Pronouncing: "${text}"`);
  }
};

window.StratumAudio = StratumAudio;
