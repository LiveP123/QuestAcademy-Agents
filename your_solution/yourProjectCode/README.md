# הפרויקט

## איך מריצים
נכתב ב-Python עם Gemini API. מתקינים `py -m pip install google-genai`, מעתיקים `.env.example` ל-`.env` וממלאים `GEMINI_API_KEY` ו-`GEMINI_MODEL`.
מתיקיית השורש: שלב 1: `py your_solution/yourProjectCode/run_stage1.py s2`. שלב 3, סוכן בודד: `py your_solution/yourProjectCode/run_agent.py critic` (קורא `test_input.json` וכותב `test_output.json`).
ב-Linux/Mac מחליפים את `py` ב-`python3`. הקובץ `.env` לא מועלה לגיט. סוכן התקציב (`budget.py`) רץ בלי מודל ובלי מפתח.
