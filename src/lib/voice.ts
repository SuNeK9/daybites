// The browser and the server share one canonical PCM layout. No codecs on the host.
export const rate = 16000;
export const seconds = 60;
export const maxBytes = 44 + rate * seconds * 2;

export function wav(samples: Float32Array, sourceRate: number) {
  const frames = Math.min(
    rate * seconds,
    Math.floor((samples.length * rate) / sourceRate),
  );
  const bytes = new ArrayBuffer(44 + frames * 2);
  const view = new DataView(bytes);
  function tag(offset: number, text: string) {
    for (let i = 0; i < text.length; i++)
      view.setUint8(offset + i, text.charCodeAt(i));
  }
  tag(0, "RIFF");
  view.setUint32(4, bytes.byteLength - 8, true);
  tag(8, "WAVEfmt ");
  view.setUint32(16, 16, true);
  view.setUint16(20, 1, true);
  view.setUint16(22, 1, true);
  view.setUint32(24, rate, true);
  view.setUint32(28, rate * 2, true);
  view.setUint16(32, 2, true);
  view.setUint16(34, 16, true);
  tag(36, "data");
  view.setUint32(40, frames * 2, true);
  // Average the input covered by each output sample, including fractional edges.
  const step = sourceRate / rate;
  for (let i = 0; i < frames; i++) {
    const start = i * step,
      end = (i + 1) * step;
    let sum = 0;
    for (let j = Math.floor(start); j < end; j++)
      sum += (samples[j] ?? 0) * (Math.min(end, j + 1) - Math.max(start, j));
    view.setInt16(
      44 + i * 2,
      Math.round(Math.max(-1, Math.min(1, sum / step)) * 32767),
      true,
    );
  }
  return bytes;
}

export function audioIssue(bytes: ArrayBuffer) {
  const length = bytes.byteLength;
  if (length < 44 || length > maxBytes || length % 2)
    return "录音格式或长度不正确";
  const v = new DataView(bytes);
  if (
    v.getUint32(0) !== 0x52494646 ||
    v.getUint32(4, true) !== length - 8 ||
    v.getUint32(8) !== 0x57415645 ||
    v.getUint32(12) !== 0x666d7420 ||
    v.getUint32(16, true) !== 16 ||
    v.getUint16(20, true) !== 1 ||
    v.getUint16(22, true) !== 1 ||
    v.getUint32(24, true) !== rate ||
    v.getUint32(28, true) !== rate * 2 ||
    v.getUint16(32, true) !== 2 ||
    v.getUint16(34, true) !== 16 ||
    v.getUint32(36) !== 0x64617461 ||
    v.getUint32(40, true) !== length - 44
  )
    return "录音格式不正确";
  if (length < 44 + rate) return "录音太短，请至少说半秒";
  let loud = 0;
  for (let i = 44; i < length; i += 2)
    if (Math.abs(v.getInt16(i, true)) > 100 && ++loud >= 160) return;
  return "没有听清，请靠近麦克风再试";
}
