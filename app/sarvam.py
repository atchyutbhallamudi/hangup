"""Detection: Saaras and Prism calls, plus a mock that needs no API key."""

from sarvamai import AsyncSarvamAI

from app.radar import PICK, pattern_questions, pick_question
from app.risk import ASKS, ASKS_QUESTION, SIGNALS
from app.trap import trap_questions


class DetectionService:
    def __init__(self, api_key: str):
        self._client = AsyncSarvamAI(api_subscription_key=api_key, timeout=30)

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
        """Prism: a probability of "yes" for each scam sign, reported scam and dodge."""
        questions = {name: signal.question for name, signal in SIGNALS.items()}
        questions |= pattern_questions() | trap_questions() | {ASKS: ASKS_QUESTION}
        result = await self._client.decisions.create(
            model="sarvam-prism",
            state={"phone_call_transcript": transcript},
            questions={
                name: {"type": "noul", "instructions": question}
                for name, question in questions.items()
            }
            | {"pick": pick_question()},
        )
        picked = result.answers["pick"].probabilities
        return {name: result.answers[name].noul for name in questions} | {
            PICK + name: chance for name, chance in picked.items()
        }


class MockDetectionService:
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
        "trick": ("safe account", "otp"),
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
