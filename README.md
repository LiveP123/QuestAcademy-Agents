# The Trip Quest: צוות סוכנים לתכנון טיול

בנינו צוות של 5 סוכנים שמתכנן טיול של 5 ימים לחמישה מטיילים: סוכן נסיעות (מתאם), יעד ולוגיסטיקה, מסלול, תקציב ומבקר. הסוכנים מדברים רק דרך סוכן הנסיעות, עד 3 סבבים. התקציב ובדיקות האילוצים מחושבים בקוד Python.

**כלי ומודל:** הקוד נבנה בעזרת Claude Code, ב-Python עם Gemini API. שלב 1 הורץ על `gemini-helium`, ושלבים 3 ו-4 על `gemini-3.5-flash-lite` (פירוט לפי תרחיש וסוכן ב-[yourProjectCode/README.md](your_solution/yourProjectCode/README.md)).

## איך מריצים
1. `py -m pip install google-genai`
2. מעתיקים את `your_solution/yourProjectCode/.env.example` ל-`.env` וממלאים `GEMINI_API_KEY` ו-`GEMINI_MODEL`.
3. `py your_solution/yourProjectCode/orchestrate.py s2` (ב-Linux/Mac: `python3`).
4. `py instructions_and_data/selfValidationTool/validate.py`

## מה איפה
| תיקייה | תוכן |
|---|---|
| [stage1-single-agent/](your_solution/stage1-single-agent/) | הסוכן היחיד ויומן הכשלים |
| [stage2-team-design/](your_solution/stage2-team-design/) | תפקידים ודיאגרמה |
| [stage3-agents/](your_solution/stage3-agents/) | הגדרה ובדיקה לכל סוכן |
| [stage4-travel-agent/](your_solution/stage4-travel-agent/) | סוכן הנסיעות, תרשים וכללים |
| [outputs/](your_solution/outputs/) | תוכנית ויומן ריצה לכל תרחיש |
| [yourProjectCode/](your_solution/yourProjectCode/) | הקוד, ומגבלות ידועות |

---

חומרי האתגר (`instructions_and_data/`) הם קניינה של **Place IL**. © Place IL
