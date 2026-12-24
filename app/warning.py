"""The spoken warning, made with Bulbul, plus a mock that needs no API key."""

from sarvamai import AsyncSarvamAI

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


class WarningService:
    def __init__(self, api_key: str, tts_model: str):
        self._client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)
        self._tts_model = tts_model

    async def speak(self, language: str) -> str | None:
        """Return the spoken warning as base64 WAV."""
        speaker, text = WARNINGS[language]
        result = await self._client.text_to_speech.convert(
            text=text, language_code=language, speaker=speaker, model=self._tts_model
        )
        return result.audios[0]


class MockWarningService:
    async def speak(self, language: str) -> str | None:
        return None
