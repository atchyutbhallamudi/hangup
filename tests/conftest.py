import os

# Tests must never spend credits, even if a real .env exists.
os.environ["MOCK_SARVAM"] = "true"
os.environ["SARVAM_API_KEY"] = ""
