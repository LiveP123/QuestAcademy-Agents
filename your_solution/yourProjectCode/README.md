# הפרויקט

## איך מריצים
נכתב ב-Python עם Gemini API. מתקינים `py -m pip install google-genai`, מעתיקים `.env.example` ל-`.env` וממלאים `GEMINI_API_KEY` ו-`GEMINI_MODEL`.
מתיקיית השורש: שלב 1: `py your_solution/yourProjectCode/run_stage1.py s2`. שלב 3, סוכן בודד: `py your_solution/yourProjectCode/run_agent.py critic` (קורא `test_input.json` וכותב `test_output.json`).
ב-Linux/Mac מחליפים את `py` ב-`python3`. הקובץ `.env` לא מועלה לגיט. סוכן התקציב (`budget.py`) רץ בלי מודל ובלי מפתח.

## על אילו מודלים הורץ
- **שלב 1:** `gemini-helium`.
- **שלבים 3 ו-4:** `gemini-3.5-flash-lite` (סוכן התקציב הוא קוד, בלי מודל).
- **למה עברנו מודל:** ב-`gemini-helium` המכסה היא 20 קריאות ביום, והיא נגמרה באמצע s2. ב-`gemini-3.5-flash-lite` יש 500 קריאות ביום.

## שלב 4: הצוות המלא
`py your_solution/yourProjectCode/orchestrate.py s2` כותב תוכנית ויומן ל-`your_solution/outputs/`. תשובות המודל נשמרות ב-`cache/`, והרצה חוזרת משתמשת בהן. כדי להריץ מחדש מאפס מוחקים את `cache/<תרחיש>/`.

## מגבלות ידועות
`validate.py` עובר על ארבעת התרחישים, אבל הוא לא בודק את נכונות הנימוקים והניסוח. בתוצרים הנוכחיים:
- **s1:** כתוב שאין מלון שקט לנועה בתקציב, וזה לא נכון: היא יכולה לישון לבדה ב-`H-LON-2`.
- **s4, חלופת אילת:** הנימוק לבחירת המלון לדנה מנוסח באופן לא ברור, והוויתור על יעד בחו"ל מופיע רק ב-`relaxes` ובשאלה, לא ב-`tradeoffs`.
- **טסט שלב 3 של סוכן המסלול:** ב-`test_output.json` כתוב שנועה לא משתתפת בפעילויות רועשות, אבל היא משובצת ל-`A-ETH-06` (מסעדה, `quiet: false`), וזה לא נרשם כרצון שלא נענה.
- **המטמון של סוכן הנסיעות:** התוצרים נוצרו כשבפרומפט שלו היה גם מצב לניסוח השאלה. היום הקוד מנסח אותה והמצב הוסר, ולכן הרצה חוזרת של `orchestrate.py` תקרא למודל מחדש לסוכן הנסיעות, והתוצאה עשויה להיות שונה.

## איזה מודל הריץ כל תרחיש וסוכן (התוצרים ב-`outputs/`)
| סוכן | s1 | s2 | s3 | s4 |
|---|---|---|---|---|
| סוכן הנסיעות | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite |
| יעד ולוגיסטיקה | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite |
| מסלול | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite | 3.5-flash-lite |
| תקציב | קוד Python | קוד Python | קוד Python | קוד Python |
| מבקר | 3.5-flash-lite + קוד | 3.5-flash-lite + קוד | 3.5-flash-lite + קוד | 3.5-flash-lite + קוד |

ניסינו גם את `gemini-3.8-flash` לסוכן המסלול ולסוכן הנסיעות ב-s1. ההרצה לא הושלמה בגלל שגיאות 503 (עומס), ולכן אף תוצר לא נוצר בו. s4 לא נוסה.
