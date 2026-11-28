# VENOM XNG 🕷️

**محرك بحث ميتا (Meta-Search) بثيم فينوم** — مبني على [SearXNG](https://github.com/searxng/searxng) مع:

- 🎨 **ثيم Venom كامل**: أسود سيمبيوت + أحمر دموي، توهج، خلفيات متدرجة، ثيم داكن دائم على كل صفحات البحث والنتائج والإعدادات.
- 🕷️ **أيقونات مولّدة بالكود**: شعار عنكبوت فينوم + فافيكون (SVG/PNG/ICO) + Apple Touch + PWA 192/512 — جاهزة ومضبوطة.
- 💬 **دردشة جماعية عامة وخاصة**: غرف عامة ينضم لها أي مسجل، وغرف خاصة برابط دعوة، لحظية عبر SSE (رسائل، مؤشر كتابة، قائمة المتواجدين، حذف رسالة، طرد عضو، حذف غرفة).
- 🔐 **تسجيل دخول بالبريد وكود حقيقي**: حساب بـ email + كود تفعيل حقيقي يُرسل عبر SMTP، وكذلك دخول بدون كلمة مرور بكود OTP للبريد.
- 📱 **مخصصة للهاتف**: واجهة موبايل أولاً RTL، شريط جانبي منسحب، دعم Safe Area، لوحة دردشة منزلقة فوق نتائج البحث.
- ⚡ **محركات قوية**: Google, Bing, DuckDuckGo, Brave, Startpage, Qwant, Mojeek, Wikipedia, GitHub, GitLab, StackOverflow, YouTube, أخبار وصور وفيديوهات، OpenStreetMap، MDN… + مُكمّل بحث Google + أيقونات المواقع بجانب النتائج + واجهة JSON API.
- 🚂 **جاهز لـ Railway**: ملف `railway.json` + Dockerfile بمرحلتين — تشغيل بخدمة واحدة (بحث + دردشة) وبورت عام واحد.

---

## 🚀 النشر على Railway (خطوة بخطوة)

### 1) ارفع المشروع على GitHub

```bash
# داخل مجلد المشروع venom-xng
git remote add origin https://github.com/<username>/venom-xng.git
git push -u origin main
```

### 2) أنشئ المشروع في Railway

1. افتح [railway.app](https://railway.app) → **New Project** → **Deploy from GitHub repo** → اختر `venom-xng`.
2. Railway سيكتشف `railway.json` ويبني من `container/Dockerfile` تلقائياً.

### 3) أضف Volume للبيانات (مهم جداً)

في الخدمة → **Variables** لا يكفي وحده؛ ادخل **Service → Settings → Volumes → Add Volume**:

- Mount path: `/data`
- هذا يحفظ قاعدة بيانات المستخدمين والغرف والرسائل حتى بعد إعادة النشر.

### 4) أضف متغيرات البيئة

في **Variables** أضف (جدول كامل بالأسفل):

```env
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_USER=yourgmail@gmail.com
SMTP_PASS=xxxxxxxxxxxxxxxx      # App Password وليس كلمة المرور العادية!
SMTP_FROM=yourgmail@gmail.com
SMTP_TLS=starttls
VENOM_SITE_NAME=Venom XNG
SEARXNG_BASE_URL=https://<دومين-railway-الخاص-بك>   # اختياري لكن مستحسن
```

> ⚠️ **بدون إعدادات SMTP** يعمل النظام بوضع تجريبي: الكود يظهر على الشاشة مباشرة وفي سجل الخادم (`Deployments → Logs`). بضبط SMTP يصل الكود فعلياً للبريد — هذا هو "الكود الحقيقي".

**Gmail تحديداً:** فعّل التحقق بخطوتين ثم أنشئ **App Password** من [myaccount.google.com/apppasswords](https://myaccount.google.com/apppasswords) واستخدمه في `SMTP_PASS`.

### 5) شغّل وافتح الدومين

- Railway سيعيد النشر تلقائياً بعد إضافة المتغيرات.
- Healthcheck جاهز على `/health` (يفحص قاعدة البيانات + محرك البحث معاً).
- افتح دومين Railway → صفحة Venom الرئيسية → ابحث / سجّل / افتح زر الدردشة العائم 🕷️.

---

## 🔧 متغيرات البيئة (المرجع الكامل)

| المتغير | افتراضي | الوصف |
| --- | --- | --- |
| `SMTP_HOST` | فارغ | سيرفر البريد. فارغ = وضع تجريبي (الكود على الشاشة) |
| `SMTP_PORT` | `587` | منفذ SMTP |
| `SMTP_USER` | فارغ | اسم المستخدم للبريد |
| `SMTP_PASS` | فارغ | كلمة مرور / App Password |
| `SMTP_FROM` | `SMTP_USER` | المرسل الظاهر |
| `SMTP_TLS` | `starttls` | `starttls` أو `ssl` أو `none` |
| `VENOM_DEV_MODE` | فارغ | `1` = إجبار الوضع التجريبي حتى مع وجود SMTP |
| `VENOM_SITE_NAME` | `Venom XNG` | اسم الموقع (يظهر في العنوان والرسائل) |
| `SEARXNG_BASE_URL` | فارغ | دومينك الكامل — يجعل روابط RSS/Opensearch صحيحة |
| `VENOM_SECRET_KEY` | يُولَّد تلقائياً | مفتاح تشفير الجلسات (يُحفظ في قاعدة البيانات) |
| `VENOM_DATA_DIR` | `/data` | مجلد قاعدة بيانات الدردشة (Volume) |
| `PORT` | `8000` | البورت العام (Railway يضبطه تلقائياً) |

---

## 💻 تشغيل محلي (Docker)

```bash
docker compose -f container/docker-compose.yml up --build
# ثم افتح http://localhost:8000
```

ضع ملف `.env` بجانب `container/docker-compose.yml` (انسخ `.env.example`) قبل التشغيل لضبط البريد.

---

## 🗂️ بنية المشروع

```
venom-xng/
├── searx/                        ← كود SearXNG (fork من github.com/searxng/searxng)
│   ├── templates/venom/          ← ثيم Venom (قوالب Jinja2 كاملة مستقلة)
│   └── static/themes/venom/      ← CSS/JS/أيقونات الثيم
│       ├── css/venom.css         ← لوحة الألوان السيمبيوت فوق كل متغيرات simple
│       ├── js/venom.js           ← زر الدردشة العائم + اللوحة المنزلقة
│       └── img/                  ← فافيكون وشعارات العنكبوت (مولّدة)
├── chat/                         ← خدمة الدردشة والمصادقة (Flask)
│   ├── server.py                 ← API + SSE + المصادقة + البروكسي
│   ├── db.py                     ← SQLite (مستخدمون/جلسات/غرف/رسائل)
│   ├── mailer.py                 ← إرسال أكواد SMTP حقيقية
│   ├── proxy.py                  ← بروكسي عكسي لـ SearXNG (بورت عام واحد)
│   └── templates/, static/       ← واجهات الدردشة (RTL موبايل أولاً)
├── container/
│   ├── Dockerfile                ← بناء مرحلتين (بناء uv → صورة نهائية)
│   ├── venom-entrypoint.sh       ← يشغّل granian (بحث داخلي) + gunicorn (عام)
│   ├── settings.template.yml     ← إعدادات المحركات والثيم
│   └── docker-compose.yml        ← تشغيل محلي
├── railway.json                  ← إعدادات نشر Railway
├── requirements-venom.txt        ← اعتماديات إضافية (gunicorn, httpx)
└── README.md
```

**كيف يعمل ببورت واحد؟** خدمة الدردشة هي الواجهة العامة: تخدم `/chat`, `/login`, `/register`, `/api/*`, `/health` وتحوّل كل ما عداه بروكسي عكسي إلى SearXNG الداخلي (`127.0.0.1:9080` عبر granian).

---

## 💬 ميزات الدردشة

| الميزة | التفاصيل |
| --- | --- |
| غرف عامة | أي حساب مسجل يرى وينضم |
| غرف خاصة | دخول برابط `/chat?invite=CODE` فقط؛ المالك يمكنه توليد رابط جديد (يلغي القديم) |
| لحظية | SSE: رسائل فورية، مؤشر كتابة "✍ فلان يكتب…"، قائمة المتواجدين |
| إدارة | المالك: حذف الغرفة، طرد عضو، حذف أي رسالة؛ الأعضاء: مغادرة، حذف رسائلهم |
| حدود | رسالة ≤ 2000 حرف، 30 رسالة/دقيقة، اسم غرفة 3-40 حرفاً، تقييد إنشاء الغرف |
| الأمان | كلمات مرور PBKDF2 (200k دورة)، جلسات HttpOnly، الكود مخزّن hashed، XSS آمن (كل النصوص تُهرَّب)، الحساب محمي بمحاولات محدودة |
| زر عائم | على كل صفحات البحث: زر العنكبوت يفتح لوحة دردشة منزلقة (iframe) |

---

## 🕷️ تظبيط الأيقونة والشعار

كل الأيقونات مولّدة من سكربت واحد — لتغييرها لديك خياران:

**أ) استبدال سريع (بدون كود):**
عدّل الملفات مباشرة في `searx/static/themes/venom/img/`:

| الملف | الاستخدام |
| --- | --- |
| `favicon.svg` | أيقونة المتصفح الحديثة |
| `favicon.png` (128px) | فافيكون كلاسيكي + `/favicon.ico` |
| `favicon.ico` | المتصفحات القديمة |
| `apple-touch-icon.png` (180px) | iOS |
| `192.png`, `512.png` | تثبيت PWA على الهاتف |
| `searxng.png` | شعار صفحة النتائج والتفضيلات |
| `spider.svg`, `spider.png` | شفاف — يظهر في الهيرو وزر الدردشة |

وكذلك `chat/static/icons/` (نفس المجموعة لواجهة الدردشة) و`searx/templates/venom/searxng-wordmark.min.svg` (شعار هيدر البحث).

**ب) توليد جديد بالكود:** عدّل هندسة العنكبوت/الألوان في أعلى السكربت ثم شغّله:

```bash
python scripts/make_icons.py   # يعيد توليد كل المقاسات للثيم والشات دفعة واحدة
```

---

## 🧪 ما تم اختباره

- ✅ تدفق كامل محلياً: تسجيل → كود → تفعيل → جلسة → غرفة عامة → رسالة → SSE (hello/presence/new/typing) → غرفة خاصة → انضمام برابط دعوة → رفض كود خاطئ → بروكسي البحث والستاتيك.
- ✅ التحقق من صيغة كل ملفات Python/JS/YAML.
- ✅ لقطات مرئية للثيم على الشاشة (ديسكتوب + موبايل 375px).
- ✅ بنية Dockerfile مطابقة لآلية البناء الرسمية لـ SearXNG (مرحلة uv + صورة `searxng/base`).

> ملاحظة صريحة: لم يُبنَ صورة Docker فعلياً داخل بيئة التطوير هذه (لا يوجد Docker فيها) — البناء يجري على Railway عند أول Deploy. إن ظهرت مشكلة بناء (نادر، الاعتماديات مثبتة بنسخ مطابقة للرسمي) جرب حذف سطر `uv cache prune --ci` من Dockerfile.

---

## 🔒 ملاحظات أمنية

- `server.limiter` معطّل (يتطلب Redis) — لا تفتح المثال للعامة بنطاق كبير دون إضافة Redis + limiter.
- واجهة `JSON` مفعّلة — أوقفها من `container/settings.template.yml` إن لم تريدها.
- اضبط `public_instance: false` كما هو، وحصّص الدومين للاستخدام الشخصي/المجموعة.
- كل الجلسات مخزنة خادمياً في SQLite ويمكن إبطالها بحذف قاعدة البيانات.

---

## License

AGPL-3.0-or-later — مطابق لرخصة SearXNG الأصلية. التغييرات: ثيم Venom، خدمة الدردشة/المصادقة، ملفات النشر.
