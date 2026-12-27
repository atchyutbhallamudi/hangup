"""Check how well the app judges the test letters. It uses a few Sarvam credits.

.venv\\Scripts\\python -m tests.letter_accuracy
"""

import asyncio
from pathlib import Path

from app.config import load_settings
from app.letter import LetterService, score_letter

FOLDER = Path(__file__).parent / "letters"


async def main() -> None:
    service = LetterService(load_settings().api_key)
    files = sorted(FOLDER.glob("*.txt"))
    signs = await asyncio.gather(*(service.find_signs(f.read_text("utf-8")) for f in files))
    levels = {"scam": [], "genuine": []}
    for file, found in zip(files, signs, strict=True):
        risk = score_letter(found)
        levels[file.stem.split("-")[0]].append(risk["level"])
        print(
            f"{file.stem:<12} {risk['level']:<7} {risk['score']:.3f}  {', '.join(risk['reasons'])}"
        )
    print(f"\nScams that turned red: {levels['scam'].count('high')} of {len(levels['scam'])}")
    calm = levels["genuine"].count("low")
    print(f"Genuine letters without a warning: {calm} of {len(levels['genuine'])}")


if __name__ == "__main__":
    asyncio.run(main())
