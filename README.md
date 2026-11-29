# CareerPath AI

AI-powered career development platform for students: register, list skills, take an assessment, get AI career recommendations, see skill gaps, receive a personalised roadmap, and track progress.

**Demo video:** <[(https://drive.google.com/file/d/1jKuozVB44RiCGwUbCU_Ji0fjFCjl8WS-/view?)]>

## Flow
Register → Profile and skills → Skill quiz → AI career recommendations → Skill gap analysis → AI roadmap → Task tracking (roadmap adapts to completed tasks) → Project ideas and interview prep.

## Extra features
- **Daily briefing:** each day pulls fresh AI/tech headlines (Hacker News, Hugging Face blog), and the AI picks what matters for the student's role and gives one action for today. Cached per user per day.
- **Voice mentor:** speak or type (English, Hindi, Kannada) and hear replies using the browser Speech API (Chrome or Edge).

## Tech
FastAPI, SQLite, vanilla JS front end. AI: Google Gemini API (`gemini-2.0-flash`) for quiz questions, career recommendations, gap summaries, roadmaps, projects and interview questions. Without an API key the app falls back to built-in rule-based logic so it still runs.

## Setup
```bash
pip install -r requirements.txt
# put your key in a file named .env :  GEMINI_API_KEY=your_key   (see .env.example)
uvicorn main:app --reload
```
Open http://127.0.0.1:8000

## Notes
Personalisation uses the student's profile, quiz scores and completed tasks. Regenerating the roadmap keeps finished tasks and re-plans the rest.
