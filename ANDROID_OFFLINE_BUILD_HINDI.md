# ICICI BANK-themed Demo — Offline Android APK project

यह Android wrapper original Python + SQLite demo को फोन पर ही चलाने के लिए बनाया गया है:
- Python backend और SQLite database Android app के private storage में चलते हैं।
- HTML/CSS/JavaScript UI app के अंदर bundled है।
- Website server केवल `127.0.0.1:8765` पर local phone में चलता है।
- Internet जरूरी नहीं है core modules, login, records और local database के लिए। RBI RSS headlines केवल internet उपलब्ध होने पर मिलेंगी।
- Database app के private storage में है; app uninstall करने पर Android उसे हटा सकता है। महत्वपूर्ण demo data का export/backup सुरक्षित रखें।

## APK build (GitHub Actions)
1. इस folder के contents को GitHub repository की `main` branch में upload करें.
2. GitHub → Actions → **Build Offline Android APK** → Run workflow.
3. Build सफल होने पर workflow run के नीचे **ICICI-Demo-Offline-APK** artifact download करें.
4. ZIP extract करके `app-debug.apk` Android phone में install करें. Android में “Install unknown apps” अनुमति देनी पड़ सकती है.

## Local build requirements
- JDK 17
- Android SDK platform 35 + build tools 35.0.0
- Gradle 8.11.1
- Android Gradle Plugin 8.9.1
- Chaquopy 16.1.0 (Python 3.11 runtime)

## Demo-only / safety
यह independent demo है, ICICI Bank का official app नहीं है, किसी CBS/UPI/NEFT/RTGS/IMPS से connect नहीं है और real transactions नहीं करता. केवल synthetic sample data इस्तेमाल करें. Real customer details, account numbers, PIN, OTP, UPI PIN, CVV या internet banking passwords दर्ज न करें. इसे ICICI Bank की official service के रूप में publish या represent न करें.

## Project contents
- `app.py`, `static/`: original Python/SQLite website source, bundled unchanged.
- `android-app/`: Android WebView + embedded Chaquopy Python runtime project.
- `.github/workflows/build-android-apk.yml`: cloud APK build workflow.
