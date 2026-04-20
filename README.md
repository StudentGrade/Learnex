# Learnex Pro

AI-first finals-prep platform for any class.

## Highlights
- account creation + email verification flow
- class management
- materials with AI summary (Groq)
- mastery tracking with AI coaching tips
- tutoring scheduling with AI lesson plans
- quizzes/practice/exams with brand-new AI-generated questions each attempt
- saved assessment history with AI feedback
- polished professional dark-mode UI

## Setup

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
export GROQ_API_KEY="your_groq_key_here"
python app.py
```

Open http://localhost:5000

## Notes
- If `GROQ_API_KEY` is missing, AI endpoints gracefully return a fallback message.
- Email verification link is printed in server logs and returned as `debug_verify_link` for local development.
- Uses SQLite database at `learnex.db`.
