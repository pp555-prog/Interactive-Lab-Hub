"""Microphone, speech recognition and speech output on the Pi.

Adapted from Lab 3 (camera-assistant/voice.py): Silero VAD ends the turn after
1.5 s of silence, Whisper tiny.en transcribes, Piper speaks. Changes for
Porchlight: a short acknowledgement ("Okay.", "Mm-hm.", ...) starts the moment
the visitor stops talking and plays while Whisper transcribes, and every turn
records timings.

    python -m porchlight.voice --devices      # list audio devices
    python -m porchlight.voice --say "Hi, how can I help?"
    python -m porchlight.voice --turn         # one listen -> transcribe -> reply turn, timed
"""
import argparse
import random
import time
from math import gcd
from pathlib import Path

MODELS = Path(__file__).resolve().parent.parent / "models"
MIC_NAMES = ("USB PnP", "USB Audio", "Microphone")
SPEAKER_NAMES = ("UACDemo", "USB Audio", "Speaker")
ACKS = ("Okay.", "Mm-hm.", "Alright.", "Okay, one sec.")


def resample_audio(samples, source_rate, target_rate):
    """Preserve duration and filter aliasing when matching USB device rates (Lab 3)."""
    if source_rate == target_rate:
        return samples
    from scipy.signal import resample_poly
    divisor = gcd(int(source_rate), int(target_rate))
    return resample_poly(samples, int(target_rate) // divisor,
                         int(source_rate) // divisor).astype("float32")


def find_device(sd, names, kind):
    key = "max_input_channels" if kind == "input" else "max_output_channels"
    for name in names:
        for i, d in enumerate(sd.query_devices()):
            if name.lower() in d["name"].lower() and d[key] > 0:
                return i
    return None


def set_speaker_volume(percent=100, card="UACDemoV10"):
    """The USB speaker boots at 40% (about -17 dB), too quiet at a door. Best effort."""
    import subprocess
    try:
        subprocess.run(["amixer", "-q", "-c", card, "sset", "PCM", f"{percent}%", "unmute"],
                       check=False, timeout=5, capture_output=True)
    except (OSError, subprocess.SubprocessError):
        pass


class Voice:
    def __init__(self, input_device=None, output_device=None, silence=1.5, on_state=None, tts=None):
        import numpy as np
        import sounddevice as sd
        import sherpa_onnx
        from faster_whisper import WhisperModel
        from piper import PiperVoice
        self.np, self.sd, self.sherpa = np, sd, sherpa_onnx
        self.input = input_device if input_device is not None else find_device(sd, MIC_NAMES, "input")
        self.output = output_device if output_device is not None else find_device(sd, SPEAKER_NAMES, "output")
        if self.input is None or self.output is None:
            raise RuntimeError(f"USB mic or speaker not found (input={self.input}, output={self.output}); "
                               "run python -m porchlight.voice --devices")
        set_speaker_volume()
        self.silence = silence
        self.on_state = on_state or (lambda state: None)
        self.input_rate = 16000
        try:
            sd.check_input_settings(device=self.input, channels=1, dtype="float32", samplerate=16000)
        except sd.PortAudioError:
            self.input_rate = int(sd.query_devices(self.input, "input")["default_samplerate"])
        self.output_rate = int(sd.query_devices(self.output, "output")["default_samplerate"])
        self.recognizer = WhisperModel("tiny.en", device="cpu", compute_type="int8")
        self.speaker = PiperVoice.load(str(MODELS / "en_US-lessac-medium.onnx"))
        self.vad_path = MODELS / "silero_vad.onnx"
        self.tts = tts            # optional cloud voice: text -> (float32 samples, rate)
        self.tts_failures = 0
        self.tts_error = None
        # one fixed "Got it." every turn sounded mechanical (Pablo, 2026-12-07): a few
        # short neutral fillers, rendered once in the doorbell's voice, never the same
        # one twice in a row. Neutral because the reply after it may be "Sorry, I
        # didn't catch that".
        self.ack_audio = [self.synthesize(t) for t in ACKS]
        self.last_ack = None
        self.timings = []  # one dict per turn

    # --- output -----------------------------------------------------------
    def cloud_audio(self, text):
        """The cloud voice resampled for the speaker, or None (then Piper speaks)."""
        if not self.tts:
            return None
        try:
            samples, rate = self.tts(text)
            return resample_audio(samples, rate, self.output_rate)
        except Exception as e:
            self.tts_failures += 1
            self.tts_error = f"{type(e).__name__}: {e}"[:120]
            return None

    def synthesize(self, text):
        cloud = self.cloud_audio(text)
        if cloud is not None:
            return cloud
        parts = []
        for chunk in self.speaker.synthesize(text):
            audio = self.np.frombuffer(chunk.audio_int16_bytes, dtype=self.np.int16).astype(self.np.float32) / 32768.0
            parts.append(resample_audio(audio, chunk.sample_rate, self.output_rate))
        return self.np.concatenate(parts) if parts else self.np.zeros(1, dtype=self.np.float32)

    def say(self, text, on_start=None):
        """Speak sentence by sentence; returns when the first audio started.

        on_start(engine) is called the moment audio starts, so logs and the proof
        video show each line when it is heard, not after it has finished.
        """
        self.sd.wait()  # let a running acknowledgement finish
        self.tts_error = None
        cloud = self.cloud_audio(text)
        self.on_state("SPEAKING")
        if cloud is not None:
            if on_start:
                on_start("ElevenLabs")
            first = time.monotonic()
            self.sd.play(cloud, samplerate=self.output_rate, device=self.output)
            self.sd.wait()
            return first
        first = None
        for chunk in self.speaker.synthesize(text):
            audio = self.np.frombuffer(chunk.audio_int16_bytes, dtype=self.np.int16).astype(self.np.float32) / 32768.0
            audio = resample_audio(audio, chunk.sample_rate, self.output_rate)
            if first is None:
                first = time.monotonic()
                if on_start:
                    on_start("Piper" + (f" (ElevenLabs failed: {self.tts_error})" if self.tts_error else ""))
            self.sd.play(audio, samplerate=self.output_rate, device=self.output)
            self.sd.wait()
        return first

    def ack(self):
        choices = [i for i in range(len(self.ack_audio)) if i != self.last_ack] or [0]
        self.last_ack = random.choice(choices)
        self.sd.play(self.ack_audio[self.last_ack], samplerate=self.output_rate, device=self.output)  # no wait

    # --- input ------------------------------------------------------------
    def record_turn(self, wait_for_speech=8.0, max_turn=30.0):
        """Open the mic, return (samples, endpoint_time) or (None, None) on silence."""
        config = self.sherpa.VadModelConfig()
        config.silero_vad.model = str(self.vad_path)
        config.silero_vad.min_silence_duration = self.silence
        config.sample_rate = 16000
        vad = self.sherpa.VoiceActivityDetector(config, buffer_size_in_seconds=35)
        window = config.silero_vad.window_size
        buffer = self.np.empty(0, dtype=self.np.float32)
        begun = False
        opened = time.monotonic()
        self.on_state("LISTENING")
        # The stream exists only while listening, so the device never hears itself.
        with self.sd.InputStream(channels=1, dtype="float32", samplerate=self.input_rate,
                                 device=self.input) as stream:
            while True:
                chunk, _ = stream.read(self.input_rate // 10)
                chunk = resample_audio(chunk.reshape(-1), self.input_rate, 16000)
                buffer = self.np.concatenate([buffer, chunk])
                while len(buffer) >= window:
                    vad.accept_waveform(buffer[:window])
                    buffer = buffer[window:]
                    begun = begun or vad.is_speech_detected()
                if not vad.empty():
                    samples = self.np.array(vad.front.samples, dtype=self.np.float32)
                    vad.pop()
                    return samples, time.monotonic()
                elapsed = time.monotonic() - opened
                if (not begun and elapsed >= wait_for_speech) or elapsed >= max_turn:
                    return None, None

    def transcribe(self, samples):
        segments, _ = self.recognizer.transcribe(samples, beam_size=1, language="en")
        return " ".join(s.text.strip() for s in segments).strip()

    def listen(self):
        """One visitor turn: record, acknowledge immediately, transcribe."""
        samples, endpoint = self.record_turn()
        if samples is None:
            return ""
        self.ack()
        self.on_state("THINKING")
        began = time.monotonic()
        text = self.transcribe(samples)
        self.timings.append({"endpoint": endpoint, "asr_s": round(time.monotonic() - began, 2),
                             "audio_s": round(len(samples) / 16000, 2), "text": text})
        return text


class VoiceIO:
    """Dialogue io backed by the microphone and speaker (ack happens inside listen)."""

    def __init__(self, voice, log=print):
        self.voice, self.log = voice, log

    def say(self, text):
        def started(engine):   # logged as the audio starts, not after it ends
            t = self.voice.timings[-1] if self.voice.timings else None
            if t is not None and "first_audio_s" not in t:
                t["first_audio_s"] = round(time.monotonic() - t["endpoint"], 2)
                self.log(f"  [latency] end of speech -> reply audio {t['first_audio_s']} s "
                         f"(asr {t['asr_s']} s for {t['audio_s']} s of speech)")
            self.log(f"  DOORBELL [{engine}]: {text}")
        self.voice.say(text, on_start=started)

    def listen(self):
        text = self.voice.listen()
        self.log(f"  VISITOR: {text or '(silence)'}")
        return text

    def ack(self):
        pass


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--devices", action="store_true")
    parser.add_argument("--say")
    parser.add_argument("--turn", action="store_true")
    args = parser.parse_args()
    if args.devices:
        import sounddevice as sd
        print(sd.query_devices())
        return
    voice = Voice()
    print(f"mic={voice.input} @ {voice.input_rate} Hz, speaker={voice.output} @ {voice.output_rate} Hz")
    if args.say:
        voice.say(args.say)
    if args.turn:
        io = VoiceIO(voice)
        io.say("Hi, how can I help?")
        text = io.listen()
        io.say(f"You said: {text}" if text else "I didn't hear anything.")


if __name__ == "__main__":
    main()
