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
    "ta-IN": (
        "gokul_ta_narration",
        "எச்சரிக்கை. இந்த அழைப்பு மோசடியாக இருக்கலாம். பணம் அனுப்பாதீர்கள், OTP "
        "சொல்லாதீர்கள். போனை வைத்துவிட்டு உங்கள் குடும்பத்தினரை அழையுங்கள்.",
    ),
    "bn-IN": (
        "roopa_bn_conversational",
        "সাবধান। এই কলটি প্রতারণা হতে পারে। টাকা পাঠাবেন না, OTP "
        "বলবেন না। ফোন রেখে দিন এবং আপনার পরিবারকে ফোন করুন।",
    ),
    "gu-IN": (
        "pooja_gu_customer",
        "સાવધાન. આ કોલ છેતરપિંડી હોઈ શકે છે. પૈસા મોકલશો નહીં અને "
        "OTP જણાવશો નહીં. ફોન મૂકી દો અને તમારા પરિવારને ફોન કરો.",
    ),
    "kn-IN": (
        "chaitra_kn_conversation",
        "ಎಚ್ಚರಿಕೆ. ಈ ಕರೆ ಮೋಸವಾಗಿರಬಹುದು. ಹಣ ಕಳುಹಿಸಬೇಡಿ, OTP ಹೇಳಬೇಡಿ. ಫೋನ್ ಇಟ್ಟು ನಿಮ್ಮ ಕುಟುಂಬದವರಿಗೆ ಕರೆ ಮಾಡಿ.",
    ),
    "mr-IN": (
        "ritu_mr_insurance",
        "सावधान. हा कॉल फसवणूक असू शकतो. पैसे पाठवू नका आणि OTP "
        "सांगू नका. फोन ठेवा आणि तुमच्या कुटुंबाला फोन करा.",
    ),
    "pa-IN": (
        "jaspal_pa_banking",
        "ਸਾਵਧਾਨ। ਇਹ ਕਾਲ ਧੋਖਾਧੜੀ ਹੋ ਸਕਦੀ ਹੈ। ਪੈਸੇ ਨਾ ਭੇਜੋ ਅਤੇ OTP ਨਾ ਦੱਸੋ। ਫ਼ੋਨ ਰੱਖ ਦਿਓ ਅਤੇ ਆਪਣੇ ਪਰਿਵਾਰ ਨੂੰ ਕਾਲ ਕਰੋ।",
    ),
    "ml-IN": (
        "ritu_hi_banking",
        "ജാഗ്രത. ഈ കോൾ തട്ടിപ്പായിരിക്കാം. പണം അയയ്ക്കരുത്, OTP പറയരുത്. ഫോൺ വെച്ചിട്ട് നിങ്ങളുടെ കുടുംബത്തെ വിളിക്കൂ.",
    ),
    "od-IN": (
        "ritu_hi_banking",
        "ସାବଧାନ। ଏହି କଲ୍ ଠକେଇ ହୋଇପାରେ। ଟଙ୍କା ପଠାନ୍ତୁ ନାହିଁ ଏବଂ OTP କୁହନ୍ତୁ "
        "ନାହିଁ। ଫୋନ୍ ରଖିଦିଅନ୍ତୁ ଏବଂ ଆପଣଙ୍କ ପରିବାରକୁ ଫୋନ୍ କରନ୍ତୁ।",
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
        self._spoken: dict[str, str] = {}

    async def speak(self, language: str) -> str | None:
        """Return the spoken warning as base64 WAV. Each language is made only once."""
        if language in self._spoken:
            return self._spoken[language]
        speaker, text = WARNINGS[language]
        result = await self._client.text_to_speech.convert(
            text=text, language_code=language, speaker=speaker, model=self._tts_model
        )
        self._spoken[language] = result.audios[0]
        return self._spoken[language]


class MockWarningService:
    async def speak(self, language: str) -> str | None:
        return None
