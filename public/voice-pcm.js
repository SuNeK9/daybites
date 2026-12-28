// Batch render quanta so the UI receives roughly 25 amplitude updates per second.
class VoicePCM extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(Math.round(sampleRate / 25));
    this.used = 0;
    this.port.onmessage = ({ data }) => {
      if (data !== "flush") return;
      if (this.used) this.port.postMessage(this.block.slice(0, this.used));
      this.used = 0;
      this.port.postMessage("done");
    };
  }
  process(inputs) {
    const samples = inputs[0]?.[0];
    if (!samples) return true;
    for (const sample of samples) {
      this.block[this.used++] = sample;
      if (this.used === this.block.length) {
        this.port.postMessage(this.block);
        this.used = 0;
      }
    }
    return true;
  }
}
registerProcessor("voice-pcm", VoicePCM);
