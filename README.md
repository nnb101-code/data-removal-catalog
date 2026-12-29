# Data Removal — source catalog · קטלוג מקורות

**English** · [עברית](#עברית)

The list of people-search sites and data brokers, and the law profiles, used by the Data Removal Android app. It holds no personal data. The app downloads `catalog.json` and `catalog.json.sig` from this public repository, checks the ECDSA P-256 signature against a public key built into the app, and keeps the last good copy. A forged or broken file is ignored.

| File | What it is |
| --- | --- |
| `sources/curated.json` | Priority sites prepared by hand: channel, opt-out URL, fields each site needs, verification, notes |
| `sources/laws.json` | Law profiles (New Jersey, Generic) with request, follow-up and complaint templates |
| `sources/ca-registry.json` | Brokers registered with California (CalPrivacy registry, public data): name, website, contact email. Each one the other lists lack gets the app's deletion email |
| `tools/import_ca_registry.py` | Turns the registry download (registry.csv) into the file above; refreshed weekly |
| `sources/state-registries.json` | Brokers registered in Texas, Vermont or Oregon (merged by Privacy Rights Clearinghouse, public data): name, website, contact email, states. Each one no other list has gets the deletion email |
| `tools/import_state_registries.py` | Turns that merged file (xlsx) into the file above; refreshed weekly |
| `tools/build_catalog.py` | Builds `catalog.json` from the two files above plus the Optery directory and DuckDuckGo's broker definitions |
| `tools/sign_catalog.py` | Signs `catalog.json` with the `CATALOG_SIGNING_KEY` secret; `--verify` checks the published signature without any secret |
| `tools/requirements-build.txt`, `tools/requirements-sign.txt` | Exact Python package versions with file hashes for the two jobs below |
| `tests/` | Checks for the build rules (for example the PeopleConnect rule below); run with `python3 -m unittest discover -s tests` |
| `.github/workflows/publish.yml` | Rebuilds and signs on every change and weekly, and again when the signature is missing or broken. A build job reads the outside data with no secrets; a separate sign job gets the key in one step only. On a pull request it only builds |

**PeopleConnect rule.** Intelius, TruthFinder, Instant Checkmate, US Search, ZabaSearch and their front-end sites hide a person only through the PeopleConnect Suppression Center. PeopleConnect says that deleting your user data also deletes your suppression. So the build removes every PeopleConnect email address from these sources (no deletion email is ever sent there) and points them to the Suppression Center, which a person finishes from Needs you.

Confidence levels: `tested` (flow checked against the live site, with date) · `untested` (prepared by hand, not yet checked live) · `listed` (imported, nothing is sent automatically) · `defunct`.

**Licence.** Built on the [Optery Data Brokers Directory](https://github.com/optery/optery-data-brokers-directory) and [BADBOOL](https://github.com/yaelwrites/Big-Ass-Data-Broker-Opt-Out-List), both CC BY-NC-SA, and on the [Privacy Rights Clearinghouse registry data](https://privacyrights.org/data-brokers) (CC BY-NC-SA 4.0). This catalog is shared under the same licence, for non-commercial use. Search addresses, opt-out pages and form fields also come from [DuckDuckGo's Personal Information Removal broker definitions](https://github.com/duckduckgo/Android/tree/develop/pir/pir-impl/src/main/assets/brokers) (Apache License 2.0), adapted.

---

## עברית

רשימת אתרי חיפוש האנשים וברוקרי המידע, ופרופילי החוק, שאפליקציית הסרת המידע משתמשת בהם. אין בה שום מידע אישי. האפליקציה מורידה מהמאגר הציבורי הזה את `catalog.json` ו־`catalog.json.sig`, בודקת חתימת ECDSA P-256 מול מפתח ציבורי שמובנה באפליקציה, ושומרת את העותק התקין האחרון. קובץ מזויף או פגום נדחה.

| קובץ | מה הוא |
| --- | --- |
| `sources/curated.json` | אתרים בעדיפות שהוכנו ידנית: ערוץ, קישור הסרה, השדות שכל אתר צריך, אימות, הערות |
| `sources/laws.json` | פרופילי חוק (ניו ג'רזי, כללי) עם תבניות בקשה, תזכורת ותלונה |
| `sources/ca-registry.json` | ברוקרים הרשומים בקליפורניה (מרשם CalPrivacy, מידע ציבורי): שם, אתר, אימייל ליצירת קשר. כל אחד שאין ברשימות האחרות מקבל את אימייל המחיקה של האפליקציה |
| `tools/import_ca_registry.py` | ממיר את קובץ המרשם (registry.csv) לקובץ למעלה; מתעדכן כל שבוע |
| `sources/state-registries.json` | ברוקרים הרשומים בטקסס, ורמונט או אורגון (מאוחד על ידי Privacy Rights Clearinghouse, מידע ציבורי): שם, אתר, אימייל ליצירת קשר, מדינות. כל אחד שאין ברשימה אחרת מקבל את אימייל המחיקה |
| `tools/import_state_registries.py` | ממיר את הקובץ המאוחד (xlsx) לקובץ למעלה; מתעדכן כל שבוע |
| `tools/build_catalog.py` | בונה את `catalog.json` משני הקבצים למעלה מהמאגר של Optery ומהגדרות הברוקרים של DuckDuckGo |
| `tools/sign_catalog.py` | חותם על `catalog.json` עם הסוד `CATALOG_SIGNING_KEY`; `--verify` בודק את החתימה המפורסמת בלי שום סוד |
| `tools/requirements-build.txt`, `tools/requirements-sign.txt` | גרסאות מדויקות של חבילות Python עם בדיקת קבצים, לשתי העבודות שלמטה |
| `tests/` | בדיקות לכללי הבנייה (למשל כלל PeopleConnect שלמטה); מריצים עם `python3 -m unittest discover -s tests` |
| `.github/workflows/publish.yml` | בונה וחותם מחדש בכל שינוי ופעם בשבוע, וגם כשהחתימה חסרה או פגומה. עבודת בנייה קוראת את המידע מבחוץ בלי סודות; עבודת חתימה נפרדת מקבלת את המפתח רק בשלב אחד. ב־PR היא רק בונה |

**כלל PeopleConnect.** ‏Intelius, ‏TruthFinder, ‏Instant Checkmate, ‏US Search, ‏ZabaSearch והאתרים שלהם מסתירים אדם רק דרך מרכז ההסתרה (Suppression Center) של PeopleConnect. לפי PeopleConnect, מחיקת נתוני המשתמש מוחקת גם את ההסתרה. לכן הבנייה מוחקת מהמקורות האלה כל כתובת מייל של PeopleConnect (אף פעם לא נשלח לשם מייל מחיקה), ומפנה אותם למרכז ההסתרה, שאדם משלים מ"נדרש ממך".

רמות ביטחון: `tested` (התהליך נבדק מול האתר החי, עם תאריך) · `untested` (הוכן ידנית, עוד לא נבדק חי) · `listed` (יובא, שום דבר לא נשלח אוטומטית) · `defunct` (לא פעיל).

**רישיון.** מבוסס על [המאגר של Optery](https://github.com/optery/optery-data-brokers-directory) ועל [BADBOOL](https://github.com/yaelwrites/Big-Ass-Data-Broker-Opt-Out-List), שניהם CC BY-NC-SA, ועל [נתוני המרשמים של Privacy Rights Clearinghouse](https://privacyrights.org/data-brokers) (CC BY-NC-SA 4.0). הקטלוג משותף באותו רישיון, לשימוש לא מסחרי. כתובות חיפוש, דפי הסרה ושדות טפסים מגיעים גם מ[הגדרות הברוקרים של DuckDuckGo](https://github.com/duckduckgo/Android/tree/develop/pir/pir-impl/src/main/assets/brokers) (רישיון Apache 2.0), בעיבוד.
