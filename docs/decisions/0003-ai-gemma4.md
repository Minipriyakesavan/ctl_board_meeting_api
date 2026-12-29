# Gemma 4 via an OpenAI-compatible endpoint

Status: accepted (November 2026)

CTL hosts Gemma 4. Recommended 26B A4B (fast, 256K context) or 31B Dense. All calls go through llm_client so the model can change without code changes. Develop locally with Ollama.
