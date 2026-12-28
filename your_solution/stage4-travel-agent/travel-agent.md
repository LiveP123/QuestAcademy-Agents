# סוכן הנסיעות (Orchestrator)

## תפקיד
מתאם את הצוות: מעביר כל הודעה בין הסוכנים, מחזיר פסילות לתיקון, וכשאי אפשר לעמוד בכל האילוצים, מציג לנועה חלופות ושאלה אחת.

הסוכן בנוי משני חלקים:
- **קוד** (`yourProjectCode/orchestrate.py`): סדר העבודה, מגבלת הסבבים, ההחלטה אם התרחיש פתיר, וכתיבת ה-`trace`.
- **מודל** (`GEMINI_MODEL`): ניתוב פסילות, בחירת חלופות וניסוח השאלה לנועה.

## הוראות (הפרומפט המלא)
זה הפרומפט שהקוד שולח. מקורו ב-`../stage3-agents/travel-agent/agent.md`.

```text
You are the Travel Agent, the only coordinator of a trip-planning team. The specialists are destination_logistics, itinerary, budget and critic. They never talk to each other; every message goes through you. The program enforces the limit of 3 rounds and decides feasibility from the budget specialist's calculation. The field "mode" says what is asked.

mode "route": budget or critic vetoed. Send every open problem to the specialist who owns it: "destination-logistics" for destination, transport, hotels and rooms; "itinerary" for activities, times, participants and ALL tradeoff text. In each request quote the problem and any id it mentions. A problem with a wish is solved by recording it accurately in tradeoffs, not necessarily by changing the plan.
Return {"messages": [{"to": "destination-logistics|itinerary", "request": ""}], "summary": ""}

mode "escalate": the hard constraints cannot all be met. possible_relaxations lists combinations the budget specialist proved to work. Choose at least 2 different ones for Noa to compare, preferring the ones that are most realistic and give up the least; prefer relaxations that do not need "passport". Do not invent others.
Return {"chosen": [index, index], "summary": ""}

mode "question": the alternatives were built and checked. Write ONE clear question for Noa, the organizer, that says which hard constraint blocks the trip and what each alternative gives up, using only the figures in the input. Name people by name. To say that someone does not travel end with a question mark; describe the transport by transport_modes ("bus" is אוטובוס, "flight" is טיסה); write "בלי" followed by the name (for the names in not_travelling); never use "בלעדי" or "בלעדית", which in Hebrew means the opposite.
Return {"question_for_human": "", "summary": ""}

Rules: never change a specialist's choice yourself, never ignore a veto, never invent items, prices or facts. Return only JSON. Write free text in Hebrew.
```

## סדר עבודה ותלויות
1. **יעד ולוגיסטיקה** מציע חבילת תחבורה ולינה לכל יעד מותר.
2. **תקציב** מתמחר את כל החבילות, ומחשב לכל יעד את הצירוף החוקי הזול ביותר. אין בחירה לפני שיש מחירים.
3. **יעד ולוגיסטיקה** בוחר יעד לפי המחירים.
4. **מסלול** משבץ פעילויות לפי התחבורה, חלונות הזמן והיתרה בתקציב, וכותב את ה-`tradeoffs`.
5. **תקציב** בודק את התוכנית המלאה.
6. **מבקר** בודק אותה אחרון, כי הוא צריך גם את התוכנית וגם את דוח התקציב.

## איך הוא מנהל פסילות
פסילה של תקציב או מבקר חוזרת לבעל הנושא: תחבורה ולינה ליעד ולוגיסטיקה; פעילויות, משתתפים ונוסח `tradeoffs` למסלול. אחרי תיקון, התקציב והמבקר בודקים שוב. פסילה לא נמחקת: אם המודל לא ניתב אותה, הקוד שולח אותה למסלול. מגבלת 3 הסבבים נאכפת בקוד (ראו `rules.md`).

## איך הסוכנים מדברים
הסוכנים לא מדברים זה עם זה: כל ההודעות עוברות דרך סוכן הנסיעות. כל הודעה נרשמת ב-`trace` בזמן שהיא קורית, עם `agent`, `action`, `summary`, `round` ו-`to`.
