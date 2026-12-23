# ICICI BANK — Branch Operations Management Demo

**यह ICICI BANK branding वाला independent runnable local demo website है। यह official ICICI Bank website या software नहीं है, ICICI Bank से affiliated नहीं है और किसी Core Banking System (CBS) से connect नहीं होता।** इसमें केवल synthetic SAMPLE DATA है। वास्तविक customer details, account numbers, PIN, OTP, UPI PIN, CVV या internet banking password कभी दर्ज न करें।

## 1. वेबसाइट कैसे चलाएँ (Windows)

1. ZIP फाइल को Extract करें।
2. `ICICI_BANK_Demo_Website` folder खोलें।
3. `RUN_APP.bat` पर double-click करें।
4. एक Command Prompt window खुलेगी। उसे बंद न करें; वही server चलाती है।
5. Google Chrome में `http://127.0.0.1:8765` खुलेगा।
6. काम पूरा होने पर server वाली Command Prompt window में `Ctrl + C` दबाएँ।

### Python जरूरी है
Python 3.10 या नया version आवश्यक है। कोई अलग Python library या `pip install` की जरूरत नहीं है; app Python standard library और SQLite का उपयोग करता है।

अगर `py` command नहीं मिले तो Python install करके `Add Python to PATH` चुनें, फिर `RUN_APP.bat` दोबारा चलाएँ।

## 2. Local sample login accounts (preview only)

Login page पर पहले role चुनें। नीचे दिए email/password से उसी role में login करें:

| Role | Email | Sample password |
|---|---|---|
| Super Administrator | admin@icici.local | Admin@12345 |
| Bank Management | management@icici.local | Manage@12345 |
| Branch Manager | manager@icici.local | Manager@12345 |
| Operations Staff | staff@icici.local | Staff@12345 |
| Cashier / Teller | cashier@icici.local | Cashier@12345 |
| Loan Department Staff | loan@icici.local | Loan@12345 |
| Customer | customer@icici.local | Customer@12345 |
| Auditor / Compliance | auditor@icici.local | Audit@12345 |

ये sample credentials केवल local preview के लिए हैं। इस prototype को सार्वजनिक internet पर expose न करें।

## 3. क्या काम करता है

- Public Home Page: portal introduction, configurable branch profile, public branch notices और RBI public press-release RSS feed.
- Role login: 8 अलग-अलग role choices; role-specific navigation और server-side access checks.
- Management dashboard: SQLite records से calculated summary cards, date filter, deposit/withdrawal chart और operational status charts.
- Banking workflow modules: Customers, Deposits, Withdrawals, Cash, Loans, EMI, FD/RD, Customer Services, Tasks, Appointments, Notices, Staff और Attendance.
- CRUD: role-permitted forms द्वारा records save करना; management editing; archived records; search.
- Maker-checker: management approval/rejection; creator अपना record approve नहीं कर सकता.
- EMI calculator: indicative estimate only.
- Theme Studio: 20 named color themes; selected theme browser में save होता है; reduced motion toggle.
- Audit log: login, failed login, create/update, approvals, settings, user actions.
- User Management: Super Administrator accounts बना/disable कर सकता है. हर role अपने Account & Security tab से password बदल सकता है.
- Version history: management/auditor पुराने record versions देख सकते हैं.
- Backup Center: SQLite backup बनाता है और `PRAGMA integrity_check` से verify करने के बाद ही success बताता है; verified backup download उपलब्ध है.
- CSV report export और browser print.
- Responsive layout; CSS 3D-style bank building, animated rupee coins, floating stickers and icons.

## 4. Database कहाँ है

पहली बार run होने पर database अपने-आप बनेगा:

`data/bank_management.db`

Backup files यहाँ मिलेंगी:

`data/backups/`

अपने project folder की पूरी copy नियमित रूप से सुरक्षित रखें। Backup download करके किसी secure, institution-approved location में रखें। यह prototype अभी automated scheduled backup या tested restore workflow नहीं देता।

## 5. Branch details बदलना

1. Bank Management या Branch Manager account से login करें।
2. Sidebar में `Branch Settings` खोलें।
3. Branch name, public address, public phone/email, public IFSC और working hours भरें।
4. Save करें।
5. Home Page पर public details दिखाई देंगी। केवल publicly share करने योग्य information भरें। Customer account numbers/financial balances वहाँ न डालें।

## 6. News feed

Home Page पर RBI Press Releases RSS feed server-side fetch की जाती है। Feed temporarily unavailable होने पर website नकली headline बनाने के बजाय official RBI Press Releases page का link दिखाती है। यह feed RBI public updates है; ICICI Bank की internal circulars नहीं।

Official source: https://www.rbi.org.in/scripts/BS_PressReleaseDisplay.aspx
RSS source: https://rbi.org.in/pressreleases_rss.xml

## 7. महत्वपूर्ण सीमाएँ — अभी production banking software नहीं

इस build में यह शामिल नहीं है:

- ICICI Bank CBS, Finacle, UPI, NEFT, RTGS, IMPS या real customer account integration.
- Real deposit/withdrawal/transfer execution या balance verification.
- Institutional SSO, bank-approved MFA provider, HSM/KMS, central SIEM, formal compliance certification.
- Automated backup schedule और one-click disaster recovery restore.
- Secure real-customer document management / KYC processing.
- Multi-branch centralized production hosting and production-grade deployment architecture.
- Native Three.js/WebGL 3D engine; current bank illustration is a CSS 3D-style animated model.

**यह ICICI Bank का अधिकृत deployment नहीं है। इस prototype को ICICI Bank के नाम पर official service की तरह प्रस्तुत न करें और actual ICICI Bank customer/financial data के साथ deploy न करें। किसी वास्तविक संस्थागत उपयोग के लिए संबंधित बैंक की लिखित अनुमति, approved infrastructure, security review, IT/CBS integration, audit, risk तथा legal/compliance approval आवश्यक होंगे।**

## 8. Technical structure

```text
ICICI_BANK_Demo_Website/
  app.py                 # Python standard-library backend + API
  RUN_APP.bat            # Windows startup launcher
  README_HINDI.md        # This guide
  static/
    index.html           # Public site, login centre, app shell
    styles.css           # Responsive design, themes and 3D-style effects
    app.js               # Role UI, API calls, charts, modules
  data/
    bank_management.db   # Created automatically on first run
    backups/             # Verified SQLite backups
```

## 9. Basic troubleshooting

- Website नहीं खुले: Command Prompt में server running है या नहीं देखें।
- Port busy error आए: दूसरे app को बंद करें या `BANK_APP_PORT` environment variable set कर अलग port use करें।
- Sample records गायब हों: `data/bank_management.db` मौजूद है या नहीं देखें। यह file delete करने पर database फिर से sample data से create होगा; पुराना data वापस नहीं आएगा।
- Login नहीं हो: role और उसी role का sample email/password मिलाएँ।
- RBI headlines नहीं दिखें: internet connection जाँचें या official RBI Press Releases page खोलें।

---

**Version:** 1.0 ICICI BANK-themed independent local demo  
**Mode:** Synthetic sample data only — independent ICICI BANK-themed local preview  
**Default address:** http://127.0.0.1:8765
