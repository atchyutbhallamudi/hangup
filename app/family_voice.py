"""The spoken warning in a guardian's own voice.

Frightened people listen to their family. So a guardian can read a few sentences aloud, in which
they agree to this, and Sarvam's voice cloning turns them into one warning in the language of the
person they guard.

A copied voice can also do harm, so three rules are built in. The words must say that the speaker
agrees. The voice only ever says MESSAGES, never a text that someone typed. And we keep the finished
warning, not the recording and not a voice that could say anything else.
"""

import io
import wave
from base64 import b64encode

from sarvamai import AsyncSarvamAI
from sarvamai.core.api_error import ApiError

from app.warning import WARNINGS

# The usual warning, but it ends with "call me". It never says a name, because people type those.
CALL_ME = {
    "hi-IN": ("अपने परिवार को कॉल करें।", "मुझे कॉल करें।"),
    "te-IN": ("మీ కుటుంబానికి కాల్ చేయండి.", "నాకు కాల్ చేయండి."),
    "ta-IN": ("உங்கள் குடும்பத்தினரை அழையுங்கள்.", "என்னை அழையுங்கள்."),
    "bn-IN": ("আপনার পরিবারকে ফোন করুন।", "আমাকে ফোন করুন।"),
    "gu-IN": ("તમારા પરિવારને ફોન કરો.", "મને ફોન કરો."),
    "kn-IN": ("ನಿಮ್ಮ ಕುಟುಂಬದವರಿಗೆ ಕರೆ ಮಾಡಿ.", "ನನಗೆ ಕರೆ ಮಾಡಿ."),
    "mr-IN": ("तुमच्या कुटुंबाला फोन करा.", "मला फोन करा."),
    "pa-IN": ("ਆਪਣੇ ਪਰਿਵਾਰ ਨੂੰ ਕਾਲ ਕਰੋ।", "ਮੈਨੂੰ ਕਾਲ ਕਰੋ।"),
    "ml-IN": ("നിങ്ങളുടെ കുടുംബത്തെ വിളിക്കൂ.", "എന്നെ വിളിക്കൂ."),
    "od-IN": ("ଆପଣଙ୍କ ପରିବାରକୁ ଫୋନ୍ କରନ୍ତୁ।", "ମୋତେ ଫୋନ୍ କରନ୍ତୁ।"),
    "en-IN": ("call your family.", "call me."),
}
MESSAGES = {language: text.replace(*CALL_ME[language]) for language, (_, text) in WARNINGS.items()}

SHORTEST_SECONDS = 5  # cloning needs this much
LONGEST_SECONDS = 30  # Saaras takes no more
CLONED_SECONDS = 15  # cloning takes no more, so it only gets the beginning
RATES = range(16_000, 48_001)
MAX_CLIP_BYTES = LONGEST_SECONDS * RATES[-1] * 2 + 1024
SPOKEN_RATE = 16_000

# Saaras can write "hang up" for the name of this app, so the question also names what it is for.
AGREES = (
    "Answer only from words that are in this recording. Does the speaker say in words that they "
    "agree, consent or give permission for HangUp to use this voice, which is their own, to warn "
    "their family? Answer no if no such sentence is there, even if the speaker says that it is "
    "their own voice, says what HangUp does, or asks to be called. Answer no if they refuse, or "
    "speak about the voice of another person."
)
# Computer voices that read the page's text in 11 languages got 0.90 or more. Eight other
# recordings, such as the text without the sentence "I agree", got 0.18 or less.
# Read at 0.6 of the usual speed and cut after 15 seconds, the text still got 0.71 or more.
AGREED = 0.6


class Unusable(Exception):
    """This recording cannot become a warning. The message is a key in the page's strings.json."""


def cut(clip: bytes) -> bytes:
    """Check the recording, and return the part that is used for the voice."""
    try:
        with wave.open(io.BytesIO(clip)) as sound:
            kind = (sound.getnchannels(), sound.getsampwidth())
            rate = sound.getframerate()
            if kind != (1, 2) or rate not in RATES:
                raise Unusable("voiceShort")
            words = sound.readframes(sound.getnframes())  # not what the header claims
    except (wave.Error, EOFError) as error:
        raise Unusable("voiceShort") from error
    if not SHORTEST_SECONDS <= len(words) / 2 / rate <= LONGEST_SECONDS:
        raise Unusable("voiceShort")
    return as_wav(words[: CLONED_SECONDS * rate * 2], rate)


def as_wav(sound: bytes, rate: int) -> bytes:
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(sound)
    return file.getvalue()


class FamilyVoiceService:
    def __init__(self, api_key: str):
        self._client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)

    async def agrees(self, clip: bytes) -> float:
        """How sure Prism is that the speaker agreed, from 0 to 1. Saaras writes down the words."""
        heard = await self._client.speech_to_text.transcribe(
            file=("voice.wav", clip, "audio/wav"),
            model="saaras:v4",
            mode="translate",
            language_code="unknown",
        )
        if not heard.transcript.strip():
            return 0.0
        result = await self._client.decisions.create(
            model="sarvam-prism",
            state={"recording": heard.transcript},
            questions={"agrees": {"type": "noul", "instructions": AGREES}},
        )
        return result.answers["agrees"].noul

    async def speak(self, clip: bytes, language: str, codec: str = "wav") -> str:
        """The warning in this voice, as base64. The clip is only sent along, and not saved."""
        result = await self._client.voice_cloning.convert(
            ref_audio=("voice.wav", clip, "audio/wav"),
            text=MESSAGES[language],
            language_code=language,
            output_audio_codec=codec,
            speech_sample_rate=SPOKEN_RATE,
            remove_background_noise=True,
            enable_qc=True,  # Sarvam listens to the result, and checks the words
        )
        return result.audio_b64 or result.audio


class MockFamilyVoiceService:
    """Gives the recording back, so that the page can be tried without a key."""

    async def agrees(self, clip: bytes) -> float:
        return 1.0

    async def speak(self, clip: bytes, language: str, codec: str = "wav") -> str:
        return b64encode(clip).decode()


async def make_warning(service, clip: bytes, language: str) -> str:
    """From a recording to the finished warning, or Unusable with the reason."""
    voice = cut(clip)
    # Only this part counts, or someone could play another person's voice and then agree themselves.
    if await service.agrees(voice) < AGREED:
        raise Unusable("voiceDisagree")
    try:
        return await service.speak(voice, language)
    except ApiError as error:
        if error.status_code in (400, 422):  # too noisy, or more than one person
            raise Unusable("voiceShort") from error
        raise
