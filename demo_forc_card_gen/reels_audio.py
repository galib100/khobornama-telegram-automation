"""
Score and sound design for the Khobornama Reels, synthesized from scratch (no samples, no licences).

The tempo is derived from the slide length, so every story lands exactly on a downbeat. Each
visual transition has its own sound, panned in the direction the picture moves, and all tonal
effects are tuned to the chord that is playing underneath them.
"""
import wave
from pathlib import Path

import numpy as np

SR = 48000
# Dm - Bb - F - C, one chord per story (MIDI notes: bass, then pad/arpeggio voicing)
CHORDS = [(38, (62, 65, 69, 74)), (34, (62, 65, 70, 74)), (41, (60, 65, 69, 72)), (36, (60, 64, 67, 72))]


def _hz(midi):
    return 440.0 * 2 ** ((midi - 69) / 12)


def _t(dur):
    return np.arange(int(dur * SR)) / SR


def _band(x, lo, hi):
    """Zero-phase band-pass with soft edges."""
    f = np.fft.rfftfreq(len(x), 1 / SR)
    gain = 1 / (1 + (lo / np.maximum(f, 1e-3)) ** 4) / (1 + (f / hi) ** 4)
    return np.fft.irfft(np.fft.rfft(x) * gain, len(x))


def _phone_eq(x):
    """Trim the lows and lift the mids: most viewers listen on a phone speaker."""
    f = np.maximum(np.fft.rfftfreq(len(x), 1 / SR), 1)
    db = -6 / (1 + (f / 170) ** 3) + 5 / (1 + (650 / f) ** 2)
    return np.fft.irfft(np.fft.rfft(x) * 10 ** (db / 20), len(x))


class Mixer:
    def __init__(self, duration, seed=7):
        self.n = int(duration * SR)
        self.rng = np.random.default_rng(seed)
        self.music = np.zeros((self.n, 2))
        self.sfx = np.zeros((self.n, 2))
        self.send = np.zeros((self.n, 2))  # reverb send
        self.duck = np.ones(self.n)

    def add(self, bus, at, x, gain=1.0, pan=0.0, send=0.0):
        """pan: -1..1, or an array the length of x for moving sounds."""
        i = int(round(at * SR))
        if i < 0:
            x, pan = x[-i:], (pan[-i:] if isinstance(pan, np.ndarray) else pan)
            i = 0
        m = min(len(x), self.n - i)
        if m <= 0:
            return
        p = (np.clip(pan, -1, 1) + 1) * np.pi / 4
        p = p[:m] if isinstance(p, np.ndarray) else p
        st = np.stack([x[:m] * np.cos(p), x[:m] * np.sin(p)], axis=1) * gain * 1.2
        getattr(self, bus)[i:i + m] += st
        if send:
            self.send[i:i + m] += st * send

    def pump(self, at, depth=0.45, release=0.24):
        i = int(at * SR)
        m = min(int(release * SR), self.n - i)
        if m > 0 and i >= 0:
            self.duck[i:i + m] = np.minimum(self.duck[i:i + m], 1 - depth * (1 - np.arange(m) / (release * SR)) ** 1.6)

    def noise(self, dur):
        return self.rng.standard_normal(int(dur * SR))

    # ---- instruments ----
    def kick(self, at, g=0.8):
        t = _t(0.30)
        phase = 2 * np.pi * (47 * t + 105 / 34 * (1 - np.exp(-34 * t)))
        self.add("music", at, np.sin(phase) * np.exp(-11 * t) * np.minimum(1, t / 0.0015), g)
        self.pump(at)

    def clap(self, at, g=0.22):
        t = _t(0.20)
        env = sum(np.exp(-90 * np.maximum(0, t - d)) * (t >= d) for d in (0, .011, .021)) * .4 + np.exp(-24 * t) * .5
        self.add("music", at, _band(self.noise(0.20), 900, 6500) * env, g, 0.06, 0.35)

    def hat(self, at, g=0.06, pan=0.25, length=0.04):
        t = _t(length * 3)
        self.add("music", at, _band(self.noise(length * 3), 7500, 16000) * np.exp(-t / length * 2.2), g, pan)

    def bass(self, at, midi, dur, g=0.30):
        t = _t(dur)
        f = _hz(midi)
        x = sum(np.sin(2 * np.pi * f * k * t) / k ** 1.25 * np.exp(-(k - 1) * 5 * t) for k in range(1, 7))
        self.add("music", at, np.tanh(x * 1.2) * np.minimum(1, t / .004) * np.minimum(1, (dur - t) / .02), g)

    def pluck(self, at, midi, g=0.10, pan=0.0):
        t = _t(0.55)
        f = _hz(midi)
        x = np.sin(2 * np.pi * f * t + 1.6 * np.exp(-16 * t) * np.sin(4 * np.pi * f * t)) * np.exp(-8.5 * t)
        self.add("music", at, x * np.minimum(1, t / .002), g, pan, 0.45)

    def pad(self, at, notes, dur, g=0.035):
        t = _t(dur + 0.5)
        env = np.minimum(1, t / .30) * np.minimum(1, (dur + .5 - t) / .5)
        for k, m in enumerate(notes):
            for det, side in ((-0.06, -0.8), (0.06, 0.8)):
                f = _hz(m + det)
                x = sum(np.sin(2 * np.pi * f * h * t + k + h) / h ** 1.7 for h in range(1, 6))
                self.add("music", at, x * env, g, side, 0.3)

    # ---- effects ----
    def whoosh(self, land, before, after, pan_from, pan_to, lo=280, hi=5200, g=0.34):
        """Air movement that peaks just before the landing point, like a real pass-by."""
        dur = before + after
        t = _t(dur)
        up = np.clip(t / before, 0, 1) ** 2.6
        env = np.where(t < before, up, np.exp(-(t - before) * 13)) * np.minimum(1, (dur - t) / .03)
        raw = self.noise(dur)
        # Crossfading dark to bright bands gives a sweeping filter without zipper noise
        bright = np.clip(t / before, 0, 1) ** 2 * np.where(t < before, 1, np.exp(-(t - before) * 9))
        x = _band(raw, lo, lo * 4) * (1 - .55 * bright) * 2.0 + _band(raw, lo * 4, hi * 1.8) * bright * 1.15
        self.add("sfx", land - before, x * env, g, np.linspace(pan_from, pan_to, len(t)), 0.35)

    def impact(self, at, g=0.55):
        t = _t(0.55)
        body = np.sin(2 * np.pi * (40 * t + 60 / 22 * (1 - np.exp(-22 * t)))) * np.exp(-7.5 * t)
        knock = _band(self.noise(0.55), 120, 1500) * np.exp(-48 * t) * .5
        self.add("sfx", at, (body + knock) * np.minimum(1, t / .001), g, 0, 0.12)

    def glass(self, at, midi, g=0.10, pan=0.0):
        """Struck-glass ting: inharmonic partials over a chord tone."""
        t = _t(1.1)
        f = _hz(midi)
        x = sum(a * np.sin(2 * np.pi * f * r * t) * np.exp(-d * t)
                for r, a, d in ((1, 1, 6), (2.76, .5, 10), (5.40, .22, 17), (8.93, .09, 28)))
        self.add("sfx", at, x * np.minimum(1, t / .001), g, pan, 0.7)

    def tick(self, at, g=0.07, pan=0.0, f=2600):
        t = _t(0.03)
        x = np.sin(2 * np.pi * f * t) * np.exp(-210 * t) + _band(self.noise(0.03), 3500, 12000) * np.exp(-380 * t) * .5
        self.add("sfx", at, x, g, pan, 0.12)

    def bubble(self, at, g=0.16, f0=320, f1=880, pan=0.0):
        t = _t(0.13)
        f = f0 + (f1 - f0) * (t / .13) ** .7
        self.add("sfx", at, np.sin(2 * np.pi * np.cumsum(f) / SR) * np.sin(np.pi * t / .13) ** .8, g, pan, 0.3)

    def riser(self, end, dur, g=0.16):
        t = _t(dur)
        p = t / dur
        tone = np.sin(2 * np.pi * np.cumsum(220 * 2 ** (2 * p)) / SR) * .22
        x = (_band(self.noise(dur), 1200, 9000) * p + tone) * p ** 2 * np.minimum(1, (dur - t) / .012)
        self.add("sfx", end - dur, x, g, np.sin(p * 14) * p * .6, 0.4)

    def suck(self, end, dur=0.42, g=0.22):
        """Reversed swell that stops dead on the beat, for zoom-throughs."""
        t = _t(dur)
        p = t / dur
        x = _band(self.noise(dur), 200, 3200) * p ** 3 + .35 * np.sin(2 * np.pi * np.cumsum(90 + 260 * p ** 2) / SR) * p ** 2
        self.add("sfx", end - dur, x * np.minimum(1, (dur - t) / .006), g, 0, 0.15)

    def master(self):
        t = _t(1.5)
        ir = np.stack([_band(self.noise(1.5), 350, 7000) * np.exp(-4.6 * t) for _ in range(2)], axis=1)
        ir /= np.sqrt((ir ** 2).sum(axis=0))
        size = 2 ** int(np.ceil(np.log2(self.n + len(ir))))
        wet = np.stack([np.fft.irfft(np.fft.rfft(self.send[:, c], size) * np.fft.rfft(ir[:, c], size), size)[:self.n]
                        for c in range(2)], axis=1)
        return wet


def _load_music(path, n):
    """Decode a user-supplied music file through ffmpeg and loop it to length."""
    import subprocess
    raw = subprocess.run(
        ["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
        capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2).astype(float)
    if not len(x):
        raise RuntimeError(f"No audio decoded from {path}")
    x = np.tile(x, (n // len(x) + 1, 1))[:n]
    return x * 0.13 / (np.sqrt((x ** 2).mean()) + 1e-9)


def _score(m, count, intro, slide, outro_at, duration, beat, beats):
    m.pad(0, CHORDS[0][1], intro)
    for s in range(int(round(intro / beat * 2))):
        if s % 2 == 0:
            m.kick(s * beat / 2, 0.45 + 0.35 * s * beat / 2 / intro)
        m.pluck(s * beat / 2, CHORDS[0][1][s % 4] + 12, 0.05 + 0.05 * s * beat / 2 / intro, (-1) ** s * .5)

    for i in range(count):
        t0 = intro + i * slide
        root, notes = CHORDS[i % 4]
        level = min(3, i * 4 // max(count, 1))      # the arrangement grows as the countdown runs
        breakdown = count >= 12 and i == count // 2   # half-way breather, then everything returns
        m.pad(t0, notes, slide, 0.036)
        for b in range(beats):
            tb = t0 + b * beat
            if not breakdown:
                m.kick(tb, 0.74 if b % 2 == 0 else 0.6)
                if b % 2 == 1:
                    m.clap(tb, 0.17 + .03 * level)
            for h in range(2):
                if not breakdown or h == 0:
                    m.bass(tb + h * beat / 2, root + (12 if h and b % 2 else 0), beat * .42, 0.24)
            for q in range(4):
                tq = tb + q * beat / 4
                if level >= 1 and not breakdown:
                    m.hat(tq, 0.07 if q == 2 else 0.032, .3 if q % 2 else -.2, .06 if q == 2 else .03)
                step = b * 4 + q
                if step % 3 == 0 or (level >= 2 and step % 2 == 0):
                    m.pluck(tq, notes[(step * 3 + i) % 4] + (12 if level >= 2 and step % 4 else 0), 0.085, .55 * (-1) ** step)
        if (i + 1) % 5 == 0:                          # a fill into every fifth story
            for q in range(4):
                m.clap(t0 + slide - beat + q * beat / 4, 0.07 + .04 * q)

    root, notes = CHORDS[0]
    m.kick(outro_at, 0.9)
    m.pad(outro_at, notes, duration - outro_at, 0.055)
    m.bass(outro_at, root, min(1.6, duration - outro_at), 0.30)
    for k in range(10):
        m.pluck(outro_at + k * beat / 2, notes[k % 4] + 12, 0.10 * .86 ** k, .6 * (-1) ** k)


def _effects(m, kinds, intro, slide, outro_at, outro_tap, lead):
    # Intro: logo drop, then a tick as each line of the title card settles
    m.impact(0.03, 0.5)
    m.glass(0.06, 86, 0.10)
    for k in range(4):
        m.tick(0.10 + k * .13, 0.06, -.3 + k * .2, 2200 + 300 * k)
    m.riser(intro, min(1.1, intro * .6), 0.20)

    for i, kind in enumerate(kinds):
        at = intro + i * slide
        tones = CHORDS[i % 4][1]
        start = at - lead
        if kind == "push":
            m.whoosh(at - .06, .36, .28, .95, -.45)
        elif kind == "pull":
            m.whoosh(at - .06, .36, .28, -.95, .45)
        elif kind == "lift":
            m.whoosh(at - .05, .34, .24, -.1, .1, 160, 3000, .38)
            m.bubble(at - .02, .11, 240, 620)
        elif kind == "zoom":
            m.suck(at, .42, .48)
        elif kind == "wipe":
            m.whoosh(at + .06, .40, .34, .9, -.9, 900, 8500, .20)
            for k in range(6):                        # glass shimmer following the bar across
                m.glass(start + .10 + k * .085, tones[k % 4] + 24, .026, .9 - k * .36)
        m.impact(at, 0.46 if i % 5 else 0.62)
        m.glass(at + .03, tones[(i * 3) % 4] + 24, 0.050, -.5)     # rank badge rolls over
        for k in range(4):                                         # headline words settling
            m.tick(at + .09 + k * .075, 0.024, -.3 + k * .2, 3000 + 220 * k)

    m.riser(outro_at, 1.2, 0.20)
    m.suck(outro_at, .40, .26)
    m.impact(outro_at, 0.75)
    for k, note in enumerate(CHORDS[0][1]):
        m.glass(outro_at + .10 + k * .10, note + 24, 0.07, -.5 + k * .33)
    tap = outro_at + outro_tap                                     # follow button: click, then a happy pop
    m.tick(tap - .02, 0.24, 0, 1500)
    m.bubble(tap + .05, 0.24, 420, 1250)
    m.glass(tap + .13, 86, 0.10, .25)
    m.glass(tap + .21, 93, 0.09, -.25)


def build_soundtrack(path, kinds, intro, slide, outro, outro_tap, lead, music_path=None):
    """Write a stereo WAV matching the reel. Returns the path."""
    outro_at = intro + len(kinds) * slide
    duration = outro_at + outro
    beats = max(1, round(slide * 104 / 60))
    beat = slide / beats
    m = Mixer(duration)
    if music_path:
        m.music += _load_music(music_path, m.n)
    else:
        _score(m, len(kinds), intro, slide, outro_at, duration, beat, beats)
        m.music = np.stack([_phone_eq(m.music[:, c]) for c in range(2)], axis=1)
    _effects(m, kinds, intro, slide, outro_at, outro_tap, lead)

    # Impacts briefly push the music down so effects stay clear without being loud
    for i in range(len(kinds) + 1):
        m.pump(intro + i * slide, 0.55, 0.30)
    sm = np.ones(97) / 97
    duck = np.convolve(np.pad(m.duck, 48, mode="edge"), sm, "valid")[:, None]
    mix = m.music * duck + m.sfx * 1.35 + m.master() * (.35 + .65 * duck) * .5
    mix *= np.minimum(1, np.arange(m.n)[::-1] / (0.7 * SR))[:, None]
    mix = np.tanh(mix / np.percentile(np.abs(mix), 99.7) * 0.85)
    mix *= 0.89 / np.abs(mix).max()

    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(2)
        wf.setsampwidth(2)
        wf.setframerate(SR)
        wf.writeframes((mix * 32767).astype("<i2").tobytes())
    return Path(path)
