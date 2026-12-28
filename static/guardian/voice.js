// Records the guardian reading a text aloud, as a WAV file that every server understands.
const RATE = 24000;
const LONGEST_MS = 28_000; // the server takes 30 seconds

/** Starts at once. "ended" is called if the recording stops by itself. */
export async function record(ended) {
  const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
  const recorder = new MediaRecorder(stream);
  const parts = [];
  recorder.ondataavailable = ({ data }) => parts.push(data);
  const stopped = new Promise((done) => (recorder.onstop = done));
  const stop = () => {
    clearTimeout(timer);
    if (recorder.state !== "inactive") recorder.stop();
    stream.getTracks().forEach((track) => track.stop());
  };
  const timer = setTimeout(ended, LONGEST_MS);
  stream.getAudioTracks()[0].onended = ended; // the microphone was unplugged
  recorder.start();
  return {
    cancel: stop,
    async finish() {
      stop();
      await stopped;
      return toWav(new Blob(parts, { type: recorder.mimeType }));
    },
  };
}

/** Browsers record in different formats, and voice cloning does not take all of them. */
async function toWav(blob) {
  const reader = new OfflineAudioContext(1, 1, RATE); // it also changes the sound to this rate
  const sound = await reader.decodeAudioData(await blob.arrayBuffer());
  const sides = Array.from({ length: sound.numberOfChannels }, (_, side) => sound.getChannelData(side));
  const file = new DataView(new ArrayBuffer(44 + sound.length * 2));
  const write = (place, text) => [...text].forEach((letter, i) => file.setUint8(place + i, letter.charCodeAt(0)));
  write(0, "RIFF");
  file.setUint32(4, 36 + sound.length * 2, true);
  write(8, "WAVEfmt ");
  file.setUint32(16, 16, true);
  file.setUint16(20, 1, true); // plain samples
  file.setUint16(22, 1, true); // one channel
  file.setUint32(24, RATE, true);
  file.setUint32(28, RATE * 2, true);
  file.setUint16(32, 2, true);
  file.setUint16(34, 16, true);
  write(36, "data");
  file.setUint32(40, sound.length * 2, true);
  for (let i = 0; i < sound.length; i++) {
    const loud = sides.reduce((sum, side) => sum + side[i], 0) / sides.length;
    file.setInt16(44 + i * 2, Math.max(-1, Math.min(1, loud)) * 0x7fff, true);
  }
  return new Blob([file.buffer], { type: "audio/wav" });
}
