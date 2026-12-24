"""All calls to Sarvam AI live here, plus a mock that needs no API key."""

from sarvamai import AsyncSarvamAI

from app.risk import SIGNALS

# Have a native speaker check each message before the demo.
WARNINGS = {
    "hi-IN": (
        "ritu_hi_banking",
        "सावधान। यह कॉल धोखाधड़ी हो सकती है। पैसे न भेजें और OTP न बताएं। फ़ोन रखें और अपने परिवार को कॉल करें।",
    ),
    "te-IN": (
        "kavitha_te_conversation",
        "జాగ్రత్త. ఈ కాల్ మోసం కావచ్చు. డబ్బు పంపవద్దు, OTP చెప్పవద్దు. ఫోన్ పెట్టేసి మీ కుటుంబానికి కాల్ చేయండి.",
    ),
    "en-IN": (
        "simran_en_customer",
        "Warning. This call may be a scam. Do not send money or share any OTP. "
        "Hang up and call your family.",
    ),
}


class SarvamService:
    def __init__(self, api_key: str, tts_model: str):
        self._client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)
        self._tts_model = tts_model

    async def transcribe(self, audio: bytes, content_type: str, history: str) -> tuple[str, str]:
        """Saaras: speech in any supported language to English text."""
        extension = content_type.split("/")[-1]
        result = await self._client.speech_to_text.transcribe(
            file=(f"clip.{extension}", audio, content_type),
            model="saaras:v4",
            mode="translate",
            language_code="unknown",
        )
        return result.transcript.strip(), result.language_code or "unknown"

    async def detect_signals(self, transcript: str) -> dict[str, float]:
        """Prism: a probability of "yes" for each scam sign."""
        result = await self._client.decisions.create(
            model="sarvam-prism",
            state={"phone_call_transcript": transcript},
            questions={
                name: {"type": "noul", "instructions": signal.question}
                for name, signal in SIGNALS.items()
            },
        )
        return {name: result.answers[name].noul for name in SIGNALS}

    async def speak_warning(self, language: str) -> str | None:
        """Bulbul: the spoken warning, as base64 WAV."""
        speaker, text = WARNINGS[language]
        result = await self._client.text_to_speech.convert(
            text=text, language_code=language, speaker=speaker, model=self._tts_model
        )
        return result.audios[0]


class MockSarvamService:
    """Plays out a scripted scam call so the app can be built without a key or credits."""

    LINES = [
        "Hello, am I speaking with the owner of this number?",
        "I am calling from the CBI office in Delhi. A parcel in your name contained drugs.",
        "You will be arrested today if you do not cooperate.",
        "Do not tell your family. Do not hang up this call.",
        "Transfer the money to this safe account for verification.",
    ]
    KEYWORDS = {
        "authority": ("cbi", "police", "customs", "court", "bank"),
        "threat": ("arrest", "legal action", "blocked"),
        "secrecy": ("do not tell", "do not hang up", "keep this secret"),
        "payment": ("transfer", "pay ", "send money"),
        "credentials": ("otp", "pin number", "password", "anydesk"),
    }

    async def transcribe(self, audio: bytes, content_type: str, history: str) -> tuple[str, str]:
        spoken = len(history.splitlines())
        return (self.LINES[spoken] if spoken < len(self.LINES) else ""), "hi-IN"

    async def detect_signals(self, transcript: str) -> dict[str, float]:
        text = transcript.lower()
        return {
            name: 0.95 if any(word in text for word in words) else 0.03
            for name, words in self.KEYWORDS.items()
        }

    async def speak_warning(self, language: str) -> str | None:
        return None
