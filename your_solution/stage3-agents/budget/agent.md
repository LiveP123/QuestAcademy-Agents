# תקציב

## תפקיד
מחשב את העלות הקבוצתית והאישית, את היתרה של כל מטייל עם תקרה, ואילו תוספות נכנסות בתקציב. **קוד Python בלבד, בלי מודל** (`yourProjectCode/budget.py`).

## קלט
`scenario_id`, `plan` (יעד, `transport`, `lodging`, `days`, `documents`), ו-`options` (לא חובה): `[{ "traveler_id", "activity_id" }]` לבדיקת תוספות. כל אפשרות נבדקת לבדה.

## פלט (מובנה)
`action` (`approve` או `veto`), `total`, `by_category`, `travelers` (עלות, תקרה, יתרה), `options` (`fits`), `violations`.

## כלים ונתונים שמותר לו להשתמש בהם
`compute` מתוך `validate.py`, על `transport.json`, `hotels.json`, `activities.json`, `rules.json`.

## מה אסור לו (גבולות - Guardrails)
לא בוחר ולא מחליף פריטים, לא מעריך. מזהה לא מוכר עוצר את הריצה ולא נספר כאפס.

## האם הוא רשאי לפסול (וטו)?
כן: חריגה מהתקציב הקבוצתי או מתקרה אישית.

## הוראות לסוכן (הפרומפט)
לסוכן הזה אין פרומפט, כי הוא לא פונה למודל. ההתנהגות שלו מוגדרת כולה בקוד `budget.py`.
