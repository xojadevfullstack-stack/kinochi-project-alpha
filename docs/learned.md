## Real Entity Join vs Unjoined Lookup Table (Ambiguity Self-Collision)
- `series_sources` (`SourceModel`) kabi umumiy jadvalga kino topiclari ham yozilganda, `movies/by-source` faqat `SourceModel` ni tekshirsa kino o'z-o'zi bilan to'qnashib `409 ambiguous_topic` qaytaradi; to'qnashuvni faqat haqiqiy bog'langan `SeriesModel` bilan `JOIN` qilib tekshirish kerak.
- Analogy: Qabulxonadagi umumiy kalitlar daftarida xona raqami borligiga qarab "bu xona serialniki" demaslik, balki kalit rostdan ham biror serialga (`SeriesModel`) berilganini tekshirish kerak.

## Incomplete vs Missing Duplicate Signal (Ongoing Series Guard)
- Dublikat tekshiruvchida `is_duplicate=False` + `is_incomplete=True` holati "bazada yo'q" degani emas, balki "bazada bor, lekin davom etayotgan/to'liq emas" degani; bu holatni o'tkazib yuborish yangi dublikat serial yaratadi va DB `max(episode_number)` chegarasi keyingi qismni bloklaydi.
- Analogy: Qurilayotgan uyni "bitmagan ekan, demak uy yo'q" deb tushunib, yonidan ikkinchi bir xil uy qurish kabi — mavjud poydevorni tanib, qolgan qavatlarni shunga qo'shish kerak.

## Pointer-Draggable Desktop Pop-up vs Touch-Dismiss Mobile Sheet
- Bitta modal komponentida (`DraggableModal`) desktopda (`md+`) sarlavha panelidan `pointer` eventlari bilan erkin sudrab siljitish, mobilda (`<md`) esa faqat tepa tutqich (pill) ga bog'langan pastga surib yopish (`touch` `>= 80px`) ichki skroll bilan to'qnashmasdan qulay UX beradi.
- Analogy: Kompyuter stolida qog'ozni chetga surib qo'yish va telefonda esa pardani tepasidan ushlab pastga tushirib yopish kabi — har bir qurilma o'z tabiiy harakati bilan ishlaydi.

## Backend-Frontend Enum Synchronization (Canonical Normalization)
- Admin panel, backend API va veb-sayt bitta maydondan (`category_type`) foydalanganda nomlar (`thematic` vs `theme`) farq qilsa, ma'lumotlar saytdagi filtrda ko'rinmay qoladi; kirish va o'qish nuqtasida yagona normalizatsiya funksiyasi (`normalize_collection_category`) eski yozuvlarni ham yo'qotmasdan hammasini bitta qolipga keltiradi.
- Analogy: Omborchi qutiga "Qish" deb yozib, do'konchi "Qishki" deb qidirsa mol topilmaydi — ikkalasi uchun umumiy bitta lug'at va eski yorliqlarni tarjima qiluvchi qabulxona kerak.

## MIME + Extension Fallback for Browser Video/Image Uploads
- Windows va mobil brauzerlar `.mkv` yoki `.webp` kabi fayllarni ko'pincha bo'sh yoki umumiy `application/octet-stream` MIME turi bilan yuboradi; serverda faqat `startswith("video/")` ga qarash haqiqiy video fayllarni rad etadi, shuning uchun `is_allowed_video_upload` kabi MIME + kengaytma tekshiruvi zarur.
- Analogy: Qutining ustidagi yorliq o'chib ketgan bo'lsa ham ichidagi mahsulot nomini muhridan (`.mkv`, `.mp4`) tanib qabul qilish kabi — ammo ruxsatsiz `.exe` kabi fayllar baribir eshikdan o'tkazilmaydi.

## Self-Reverting Smart Turbo Scheduling (Adaptive Workload Prioritization)
- Cheklangan RAM (`512 MB`) da katalog yuklashni tezlashtirish uchun og'ir fon vazifalarini (`FFmpeg` klip kesish va `AI` poster lokalizatsiya) butunlay o'chirish o'rniga tayyor navbat holatiga bog'langan avtomatik rejim (`auto` — tayyor navbat bo'lganda `Turbo`, tugaganda yoki flood ga kirganda darhol normal SMM + backfill ga qaytish) inson esdan chiqarish xatarini yo'q qiladi va xotira to'qnashuvini oldini oladi.
- Analogy: Yuk mashinasi shaharga kirayotganda vaqtincha barcha yon ko'chalar yopilib faqat asosiy yo'lga yashil chiroq yoqilishi kabi — yuk mashinasi o'tib ketishi bilan svetofor yana odatiy tartibga o'zi qaytadi.

## SQLite `create_all` vs Live Postgres Alembic Schema Drift
- Testlarda SQLAlchemy `Base.metadata.create_all` barcha ORM ustunlarini avtomatik yaratib yuborgani uchun Alembic migratsiyasida yo'q ortiqcha ustun (`EpisodeTranslationModel.part_number`) faqat jonli Postgres da `ProgrammingError` berib yiqiladi.
- Analogy: Uyning chizmasiga bitta qo'shimcha eshik chizib qo'yib, qog'oz maketda sinash kabi — haqiqiy qurilgan devorga borgandagina u yerda eshik teshigi yo'qligi ma'lum bo'ladi.

## Layered Toggleable Minimalism (Non-Destructive CSS Class Override)
- Dizayndagi vizual shovqinni kamaytirishda HTML elementlarini o'chirib tashlash o'rniga `body.<variant>` klassi orqali ustma-ust CSS qatlamini (`#apple-pure-minimal`) ulash orqaga qaytishni (rollback) va A/B taqqoslashni 1 klikda xavfsiz bajarish imkonini beradi.
- Analogy: Xonadagi ortiqcha buyumlarni sindirib tashlamasdan alohida parda ortiga yashirish kabi — yoqmasa bir soniyada pardani ochib avvalgi holatga qaytarish mumkin.

## Seamless Layer Hierarchy & Scrim-Protected Light Mode Imagery
- Hero va sahnadagi fon rasmlari yorug' rejimda mutlaqo o'chirilmasdan (`display: none` o'rniga), yengil oq/kulrang scrim (`linear-gradient`) bilan himoyalangan holda 38% shaffoflikda ko'rsatilishi kerak; subheader va breadcrumbs kabi oraliq qatlamlar esa sahifa foni bilan bir xil (`bg-transparent border-none`) bo'lib, gorizontal chiziqli chalg'itishlarni yo'qotishi shart.
- Analogy: Vitrina oynasi ortidagi eksponat ustiga tushayotgan quyosh nurini yengil pardoz bilan yumshatish kabi; eksponatni yashirib qo'yish shart emas, yorug'likni to'g'ri sindirish kifoya.

## DOMContentLoaded Immediate Init vs Blocking Window Onload
- Veb-ilovalarda ma'lumotlar ro'yxatini chizish (render) va mavzuni boshlashni `window.onload` ga bog'lab qo'yish tashqi rasm yoki shriftlar kechikkanida butun sahifani bo'sh (blank) qoldiradi; bu amallar `DOMContentLoaded` va xavfsiz darhol chaqiruv bilan amalga oshirilishi shart.
- Analogy: Restoranga kirgan mehmon stoliga taomlar menyusini darhol taqdim etish kabi; restoranning tashqi devoridagi barcha lampochkalar to'liq yonib bo'lishini kutib mehmonni och qoldirmaslik kerak.

## Footer Action Pill Contrast & Cinematic Red Hover Consistency
- Sayt footeridagi ijtimoiy va tashqi havola tugmalari (Telegram Bot, Kanal) yorug' rejimda oq fon ustida erib ketmasligi uchun standart slate fon (`#F1F5F9`) va chegara (`#CBD5E1`) berilishi, hover paytida esa yagona Primary Red (`#E50914`) rangiga o'tishi shart.
- Analogy: Oq dasturxon ustiga qo'yilgan kumushrang qoshiq va sanchqilarning chetlari va shakli yaqqol ajralib turishi kabi; oq qog'ozga oq plastmassa qo'yilsa ko'z ilg'amaydi.

## HTML5 Head Integrity & Mobile Touch Hover Immunity
- HTML5 da `<head>` ichiga `<div>` tegi tushib qolsa brauzer avtomatik `<head>` ni yopib <body> ochadi va barcha uslublarni buzadi; shuningdek, mobilda `:hover` stillari bosilgach qotib qolmasligi uchun `@media (hover: hover)` bilan o'rash shart.
- Analogy: Uyning fundamenti ustiga xato qilib xona mebelini joylashtirib qo'yilsa uyning barcha devorlari egri qurilishi kabi; xona mebellari faqat fundament to'liq tugab xona (body) ochilgandagina joylashtirilishi shart.

## Universal Icon System Parity & Contrast Immunity
- Standart header va navigatsiya elementlari (orqaga, bildirishnoma, rejim, qidiruv) bir xil oyna effekti va border parametrlariga ega bo'lishi hamda to'q fonli bannerlar ichidagi tugmalarning rejim almashganda qorayib ketmasligi uchun "contrast immunity" qoidasi zarur.
- Analogy: Mashinaning barcha asboblari va tugmalari bitta estetikada tayyorlangani kabi; bitta tugma boshqacha rangli qora plastmassadan bo'lsa darhol ko'zga xunuk tashlanadi.


## Per-Platform Publisher Isolation (Adapter Pattern)
- Barcha ijtimoiy tarmoqlar (`Telegram`, `Instagram`, `Facebook`, `YouTube`, `TikTok`) bitta `BaseSocialPublisher` shartnomasini (`PublishResult`) bajaradi; bir tarmoq tokeni tugasa yoki xato bersa, qolgan tarmoqlarga post yuborish to'xtamaydi.
- Analogy: 5 ta turli pochta xizmatiga bitta standart konvert shaklida jo'natma berish — agar bitta pochta bo'limi yopiq bo'lsa ham, qolgan 4 tasi xatlarni manzilga yetkazaveradi.

## Concurrent Dispatch with Per-Platform Error Containment
- `asyncio.gather(..., return_exceptions=True)` yordamida bir videoni 5 ta tashqi API ga parallel yuborish umumiy kutish vaqtini qisqartiradi va bitta tarmoqning exception/timeout xatosini boshqalarga tarqatmaydi.
- Analogy: 5 ta turli aviakompaniyaga bir vaqtda chipta so'rovi yuborish — bitta aviakompaniya sayti ishlamay tursa ham qolgan 4 tasi javob qaytaradi.

## Portable JSON Column & Singleton Settings Pattern
- ORM modellarida Postgres-specific `JSONB` o'rniga SQLAlchemy `JSON` turidan foydalanish va Alembic migratsiyasida `JSONB` saqlab qolish bir vaqtda ham `SQLite` tezkor testlarida, ham `PostgreSQL` production'da xatosiz ishlashni ta'minlaydi.
- Analogy: Uy ichidagi rozetkalarni universal standartda yasash — elektr stansiyasi generator bo'ladimi yoki quyosh batareyasi bo'ladimi, barcha jihozlar ulanaveradi.

## Dual-Mode Control Surface (Autonomous vs Human-in-the-Loop)
- Bitta UI boshqaruv panelida `SEMI_AUTO` (tasdiqlash va qayta kesish) va `FULL_AUTO` (jadval bo'yicha avtonom chiqarish) rejimlarini yagona state-machine ustida almashtirish operatori xatosiz nazoratni saqlagan holda avtomatlashtirish darajasini bosqichma-bosqich oshirish imkonini beradi.
- Analogy: Samolyotda uchishda "qo'lda boshqaruv" va "avtopilot" tugmasi bo'lishi — ob-havo murakkab bo'lganda uchuvchi ruxsat beradi, yo'l ochiq bo'lganda avtopilot o'zi uchiraveradi.

## Slot-Based Idempotent Scheduling (Daily Quota + Hour Deduplication)
- `FULL_AUTO` jadvalida kunlik limitni sanash va har bir soat slotida (`HH:00`) oxirgi post vaqtini solishtirish bitta soat ichida tasodifan ikki marta dublikat post chiqib ketishini (duplicate dispatch) oldini oladi.
- Analogy: Dori ichish jadvalida "soat 12:00 dozasi ichilgan" belgisini qo'yib qo'yish — soat 12:05 da hamshira kelib qayta dori berib yubormaydi.


## Savepoint Isolation & API Capability Fallback
- Asosiy Cycle 1 kino tranzaksiyasini buzmaslik uchun Cycle 2 navbatga qo'shish `db.begin_nested()` (savepoint) va feature-flag (`SMM_AUTOPILOT_ENABLED`) bilan izolyatsiyalanadi; TikTok Direct Post audit (`App Review`) o'tmagan holatda esa `inbox/video/init/` fallback orqali akkauntni Public qoldirib yuklash saqlanadi.
- Analogy: Asosiy poezd vagoniga qo'shimcha pochta vagonini xavfsiz qulf bilan ulash — agar pochta vagonida muammo chiqsa, asosiy yo'lovchi poezdi to'xtab qolmaydi; asosiy darvoza yopiq bo'lsa, pochta xizmat eshigidan qabul qilinadi.


## FFmpeg Downscaled Blur & Single-Thread Event-Loop Isolation
- 1080x1920 fonda to'liq o'lchamli `boxblur` (`732.4 MB` RAM) o'rniga fonni `270x480` da xiralashtirib `720x1280` ga cho'zish, `-threads 1` berish va `asyncio.to_thread` da yurgizish RAM sarfini 5 barobar kamaytiradi (`142.6 MB`) va FastAPI/Bot event loop'ini bloklamaydi.
- Analogy: Katta devoriy rasmning orqa fonini alohida kichik varaqda bo'yab kattalashtirib osish — ko'zga bir xil chiroyli ko'rinadi, lekin ustaxonaning butun joyini band qilib qo'ymaydi.

## Dual-Code Aliasing (Backward-Compatible Short Numeric Code)
- Eski harf-raqamli kodlarni (`PT3BQB`) o'zgartirmasdan alohida `short_code` (`1001+`) alias ustuni qo'shish va qidiruvda `code`/`short_code` ni raqamli `id` fallback'idan ustun qo'yish eski havolalarni sindirmasdan ijtimoiy tarmoq konversiyasini oshiradi.
- Analogy: Ko'chaga yangi qisqa pochta indeksi berilganda eski manzil xatlarini ham bir vaqtda qabul qilishni davom ettirish — eski xatlar yo'qolmaydi, yangilari esa 2 barobar tez yetib boradi.


## Self-Exclusion Duplicate Filtering & Non-Destructive Edit Merge
- Tahrirlash rejimida tashqi manbadan (TMDb) ma'lumot tortilganda dublikat tekshiruvi tahrirlanayotgan yozuvning o'zini (`editingId`) filtrlab tashlashi, shuningdek `fillEmptyOnly` opsiyasi bilan avval qo'lda kiritilgan maydonlarni tasodifan ustidan yozib yubormaslik kerak.
- Analogy: Uy hujjatini yangilayotganda arxiv xodimi "bu manzilda allaqachon uy bor ekan" deb o'zingizning uyingizni o'zingizga raqobatchi qilib ko'rsatmasligi, va ustidan bo'yoq tortganda yangi devor bo'lsa eskisi saqlanib qolishi kabi.


## Route-Keyed Context Override (Zero-Fetch Server-to-Layout Title Propagation)
- Next.js App Router'da `layout.tsx` ichida turgan umumiy client UI (`Breadcrumb`) dinamik Server Component sahifalardan (`movie/[code]`, `series/[id]`) ma'lumot olishi uchun qayta `fetch()` qilish o'rniga `pathname` ga bog'langan Context va unmount da tozalanadigan `<BreadcrumbTitle />` ishlatish tarmoq yukini nolga tushiradi va eski nom qolib ketishini (stale label) oldini oladi.
- Analogy: Binoning qabulxona taxtachasi (layout) har bir xona eshigidan kelgan tayyor ism yozilgan qog'ozchani ko'rsatib turishi — qabulxonachi har safar arxivga qaytib so'rov yubormaydi, mehmon xonadan chiqqanda esa yozuv darhol yig'ishtiriladi.


## Script-Aware Translation Fallback (Never Transliterate Source Prose)
- Tarjima API lari (`Gemini`, `Google Translate`) vaqtincha ishlamay qolganda ruscha ta'rifni `cyrillic_to_latin` bilan harfma-harf lotinga o'girib `is_translated=True` qaytarish o'qib bo'lmaydigan matn (`V budushem...`) yaratadi va mavjud yaxshi matnni buzadi; faqat o'zbek kirill harflari (`ў, қ, ғ, ҳ`) bor matn transliteratsiya qilinishi, aks holda esa `(original, False)` qaytarilib UI da mavjud matn himoyalanishi kerak.
- Analogy: Tarjimon kelmay qolganda ruscha kitobni o'zbek alifbosidagi harflar bilan ko'chirib "tarjima tayyor" deb bermaslik — buning o'rniga zaxira tarjimonni chaqirish yoki asl matn hali tarjima qilinmaganini ochiq aytish.

- Concept: **MP4 `stco/co64` Index-Bounded Sparse Windowing** — Katta videodan kichik qism kesishda `moov` mundarijasidan klipning ham bosh, ham oxirgi sekundlari joylashgan bayt chegarasini hisoblab oqimli yuklash (RAM tejash va VBR sahna uzilib qolmasligi uchun).
- Analogy: Qalin kitobdan bitta sahna olishda taxminan 25 varaq sanab kesmasdan, mundarijadan bobning aniq boshlanish va tugash betini ko'rib o'sha oraliqni to'liq olish.

## Idempotent Per-Platform Retry & In-Process Immediate Dispatch
- Concept: **Idempotent Retry + BackgroundTasks Fallback** — Qayta urinishda avval muvaffaqiyatli chiqqan (`published`) tarmoqlarni o'tkazib yuborish dublikat postlarni oldini oladi; `publish_now` bosilganda esa fon worker kutmasdan `BackgroundTasks` orqali darhol ishga tushirish tez reaksiya beradi.
- Analogy: 5 ta do'konga posilka yuborganda 2 tasi allaqachon qabul qilgan bo'lsa, qayta jo'natishda faqat yetib bormagan 3 tasiga yuborish va kuryerni kechki mashinani kutmasdan hoziroq yo'lga chiqarish.

## Poison-Pill Retry Bounds & Sequential S1:E1 Continuity
- Concept: **Bounded Attempt Stamping (`[1/2]`->`failed`) + Fail-Fast Sequential Series Lock** — Konteyner xotiradan yiqilganda (`OOM`) muammoli SMM klip (`poison pill`) cheksiz qayta ishga tushib jadvalni to'xtatmasligi uchun urinish soni stage ichida belgilanadi va 2-marta ham yiqilsa `failed` ga o'tkaziladi; serialda esa `1-qism` yoki ketma-ket navbatdagi qism o'tmasa, keyingi qismlarga sakramay jarayon to'xtatiladi.
- Analogy: Yuk mashinasi bitta og'ir toshdan ikki marta sinsa, uchinchi marta o'sha toshni yana yuklab yo'lni to'sib qo'ymasdan uni chetga olib qolgan yuklarni yetkazish; serial kitobining 1-bobini bosmasdan 2-3-boblarini sotuvga chiqarmaslik.

## Stateless HMAC Signed Stream Token
- Concept: **Stateless HMAC-SHA256 Token** — Render backend video baytlarini tashimasdan va VPS'ga Supabase bazasini ochmasdan, faqat `chat_id`, `message_id` va `exp` ni umumiy maxfiy kalit bilan imzolab beradi; stream server esa `hmac.compare_digest` bilan imzoni tekshirib to'g'ridan-to'g'ri MTProto'dan uzatadi.
- Analogy: Kassada maxsus muhr bosilgan va vaqti yozilgan kino chiptasi — eshikdagi nazoratchi markaziy bazaga qo'ng'iroq qilib tekshirmasdan, faqat muhr haqiqiyligi va chipta muddatini ko'rib zalga kiritadi.

## 1 MiB MTProto Chunk Slicing & Multi-Bot Failover
- Concept: **Chunk-to-Byte Range Mapping + Round-Robin Pool** — Pyrogram `stream_media` faqat 1 MiB bo'laklarda (`offset`/`limit`) o'qiydi, shuning uchun HTTP `Range: bytes=start-end` so'rovi kerakli 1 MiB bloklarga tarjima qilinib aniq baytgacha qirqiladi va `FloodWait` olgan bot vaqtincha chetlatilib keyingi botga uzatiladi.
- Analogy: Ombordan mahsulot faqat 1 tonnalik konteynerda kelsa ham xaridorga aniq 600 gramm tortib berish, bitta yuk tashuvchi navbatda ushlanib qolsa darhol keyingi bo'sh tashuvchini ishga solish.

## On-Demand Stream Signing + Codec Fallback
- Concept: **Client-Side Token Fetch (`no-store`) + HTML5 `<video>` `onError` Fallback** — ISR keshlangan Next.js sahifasi ichiga eskiradigan stream tokenni yozmasdan, tugma bosilganda yangi imzolangan URL olish va brauzer kodekni (`MKV`/`HEVC`) ocholmaganda Telegram bot havolasini ko'rsatish.
- Analogy: Mehmonxonada kalit kartani 1 kun oldin emas, mehmon eshik oldiga kelgan zahoti faollashtirib berish — agar eshik qulfi ishlamasa darhol qo'riqchi zaxira eshikni ochib beradi.

## Zero-Buffer Reverse Proxy Streaming
- Concept: **Unbuffered Reverse Proxy (`flush_interval -1`)** — Caddy/Nginx video baytlarini buferda ushlab qolmasdan har bir MTProto bo'lagini (`206 Partial Content`) darhol mijozga uzatishi shart, aks holda seeking kechikadi va proxy RAMi to'ladi.
- Analogy: Suvni avval katta hovuzga yig'ib keyin ochmasdan, nasosdan kelgan oqimni to'g'ridan-to'g'ri shlang orqali uzatish — jo'mrakni ochgan zahoti suv keladi.

## Dual-Bot Strangler Redirect (Deep-Link Payload Preservation)
- Concept: **Dual-Bot Strangler Pattern (`LEGACY_BOT_TOKEN` + `BOT_TOKEN`)** — Bot username almashtirilganda eski botni darhol o'chirish o'rniga alohida engil dispatcherda `?start=<payload>` ni saqlab yangi botga inline tugma bilan yo'naltirish eski SMM va veb havolalarning yo'qolishini oldini oladi.
- Analogy: Eski do'kon eshigini yopib tashlamasdan, kirgan xaridorni aynan qo'lidagi buyurtma cheki bilan yonidagi yangi do'kon peshtaxtasiga olib o'tadigan ko'rsatkich qo'yish.

## Hybrid View Tracking (Event Log + Materialized Counter + TTL Dedup)
- Concept: **Append-Only Event Log (`media_view_events`) + Counter (`view_count`) + Redis Dedup** — Ko'rishlarni vaqt kesimida ("Bugun/7 kun/30 kun") tahlil qilish uchun har bir hodisani manbasi (`bot`/`web`/`stream`) bilan alohida jadvalga yozib, tezkor saralash uchun umumiy hisoblagichni (`view_count`) oshirish va sahifa qayta yuklanishini (`F5`) Redis TTL kaliti bilan filtrlash.
- Analogy: Do'kon eshigidagi hisoblagich (jami kirganlar soni) bilan birga daftarga har bir mehmon qaysi soatda va qaysi eshikdan (Telegram yoki Sayt) kirganini yozib borish — bitta odam eshikni 5 marta ochib yopsa ham bir soat ichida 1 marta sanaladi.

## Zero-Query Discovery & Click-Through Search Attribution
- Concept: **Zero-Query Popular Feed + Click-Through Counter (`search_count`)** — Debounced autocomplete da har bir yozilayotgan chala harfni emas, faqat foydalanuvchi tanlab bosgan natijani 1 soatlik dedup bilan sanab, qidiruv bariga fokus bo'lishi bilanoq (`query=""`) eng ko'p qidirilganlarni chiqarish.
- Analogy: Kutubxonada odamlar hali kitob nomini aytib ulgurmasidan peshtaxta ustida eng ko'p so'ralayotgan 8 ta kitobni ko'zga ko'rinarli qilib qo'yish va faqat chindan olib o'qilgan kitoblarnigina hisobga yozish.

## Webhook Adapter Fallback for OAuth-Gated Platforms
- Concept: **Webhook Bridge Pattern (`MAKE_WEBHOOK_URL`)** — Shaxsiy Meta App SMS/App Review blokiga tushganda to'g'ridan-to'g'ri Graph API o'rniga tasdiqlangan partner platforma webhook'iga ochiq `video_url` va `caption` JSON uzatish barcha platforma avtopost shartnomasini (`PublishResult`) saqlab qolgan holda ishlaydi.
- Analogy: Pochta bo'limi o'z mashinangizni darvozadan kiritmay qo'yganda, posilkani akkreditatsiyadan o'tgan kuryer shoxobchasi orqali manzilga yetkazib berish.

## Runtime Public-Config Social Aggregation
- Concept: **Single-Source Public Config (`GET /api/v1/auth/public-config` + `buildSocialItems`)** — Barcha ijtimoiy tarmoq linklarini frontendda tarqoq qattiq yozish o'rniga backend `/public-config` va yagona sanitizatsiya funksiyasi orqali berib, faqat `https://` tasdiqlangan va bo'sh bo'lmagan tugmalarni render qilish 404/soxta linklarni oldini oladi.
- Analogy: Barcha filiallardagi e'lon taxtalariga manzillarni qo'lda yopishtirmasdan, bosh ofisdagi bitta rasmiy ro'yxatdan olib faqat ochiq turgan filiallarni ko'rsatish.

## Textless-First Poster Localization & Telegram File-ID Proxy
- Concept: **Textless-First + Vision/Inpaint Fallback + Immutable `file_id` Proxy (`/api/v1/posters/tg/{file_id}`)** — Tijoriy Image-to-Image AI lar mashhur aktyorlar yuzi/mualliflik huquqi sababli posterlarni bloklaganda, TMDb matnsiz posterini olib (yoki `cv2.inpaint` bilan tozalab) Pillow/TTF orqali o'zbekcha shrift chizish hamda Telegram'dagi eskiradigan `getFile` linki o'rniga proksi endpointdan doimiy URL berish.
- Analogy: Mehmonxonada 1 soatda yaroqsiz bo'ladigan vaqtinchalik qog'oz ruxsatnoma tarqatmasdan, qabulxonada doimiy raqam bo'yicha arxivdan rasmni olib beradigan darcha ochish.

## Single-Decode Low-RAM Rendering & CPU Priority Yield (`nice`)
- Concept: **Single-Pass `split=2` + `os.nice(15)` + Subprocess Timeout + Startup Grace Delay** — Bitta 512MB/0.1-vCPU konteynerda Uvicorn/Bot bilan yonma-yon FFmpeg yurganda `[0:v]` ni 2 marta ochish va cheksiz `subprocess.run` qo'yish serverni qotirib qo'yadi; 1 marta decode+downscale qilib bo'lish va Linux `nice(15)` bilan veb-serverga CPU ustuvorligini qoldirish konteynerni tirik saqlaydi.
- Analogy: Kichkina do'konda bitta sotuvchi ham kassa qilsa, ham omborda yuk tashisa — og'ir yuk ko'targanda kassadagi mijozlar kutib qolmasligi uchun yukni kichik qutilarga bo'lib, mijoz kelgan zahoti kassaga navbat berish.

## Private-Only Bot Dispatch (`F.chat.type == "private"`)
- Concept: **Chat-Scope Filter Isolation** — Yo'naltiruvchi bot barcha xabarlarni filtrsiz ushlasa, o'zi a'zo bo'lgan Storage superguruhidagi har bir mavzu/video ostiga ham javob yuborib axlatga to'ldiradi; faqat shaxsiy chat (`private`) bilan cheklash superguruhlarni toza saqlaydi.
- Analogy: Mehmonxonaning kirish eshigida turadigan yo'lko'rsatuvchini xodimlar ishlaydigan omborxona ichiga qo'yib qo'ysangiz, har safar quti olib kirilganda "Yangi manzilga ko'chdik!" deb xalaqit beraveradi.

## Style-Preserving Poster Edit + Vision OCR Gate
- Concept: **Exact Source First (`manual_poster_url`) + Cloudflare `flux-2-klein` (`4b`/`9b`) + OCR Verification & Pillow Fallback** — `4b` model (~`26–43` neyron/rasm) birinchi bo'lib kunlik 10,000 bepul neyron ichida ~`150–230` tagacha posterni o'giradi, faqat OCR imlo xatosida `9b` (~`1,545` neyron) ga chiqadi.
- Analogy: Kundalik muqovalarni arzon va tez bosadigan stanokda chiqarib, lupa (`OCR`) xato topsagina qimmat stanokka uzatish.

## Anti-Calque Title Translation & Clean Fallback Cache
- Concept: **Natural Cinema Prompt + Non-Poisoning Machine Fallback (`is_translated=False`)** — Tarjima modeliga inglizcha `en_title` va kalka taqiqini berish hamda Google Translate zaxira javobini `is_translated=False` deb belgilab `30` kunlik keshga yozmaslik `"Qochgan Yer"` kabi robot tarjimalarning donor o'zbekcha nomlarni buzishini to'xtatadi.
- Analogy: Vaqtincha tilmoch adashib so'zma-so'z tarjima qilsa, uni lug'atga 1 oyga muhrlab qo'ymaslik — aksincha, kutubxonadagi tayyor to'g'ri o'zbekcha nomni asrab qolish.

## Batched Channel Digest & Lazy Storage Metadata Hydration
- Concept: **Threshold/Age Batcher + Adaptive Columns + On-Demand Storage Metadata (`file_size_bytes`, `quality`)** — Kanalni har bir yuklamada spam qilmasdan `12 ta` media yoki `4 soat` (hamda kun oxiri `22:00` UTC+5) sharti bilan paketlab, `4096` belgi / `100` tugma chegarasiga qarab qismlarga bo'lish va `Bot API forwardMessage -> deleteMessage` orqali yetishmayotgan fayl hajmi/sifatini o'qib DB ga saqlash.
- Analogy: Do'konga kelgan har bitta mahsulot uchun alohida e'lon varaqasi osmasdan, har 4 soatda yoki 12 ta yangi tovar yig'ilganda bitta tartibli katalog varaqasi chiqarish — har bir tovar yonida narxi/og'irligi va to'g'ridan-to'g'ri bo'limga olib boradigan tugmasi bilan.

## Audited Partner Bridge for TikTok Direct Post (`Zernio`)
- Concept: **Presigned CDN Upload + Account/Profile Auto-Resolution (`/v1/accounts`)** — Auditdan o'tmagan TikTok ilovasi videoni `inbox` ga tashlasa, auditdan o'tgan partner API (`Zernio`) ga `/v1/media/presign` bilan `.mp4` yuklab, foydalanuvchi `profileId` bergan bo'lsa ham `platform == "tiktok"` ning haqiqiy `_id` sini topib `Direct Post` yuborish qo'lda tasdiqlashni yo'qotadi.
- Analogy: Yangi kuryer ombor darvozasidan kiritilmaganda, akkreditatsiyadan o'tgan bosh kuryer xizmatiga posilkani topshirib, uning bo'lim ID sini ro'yxatdan o'zi topib oladigan qilib qo'yish.

## Quota-Safe FULL_AUTO Catalog Auto-Pick (`UTC+5`)
- Concept: **Buffered Single-Clip Queue + Daily/Monthly Free-Tier Ceiling (`TASHKENT_TZ`)** — `auto_pick_from_catalog` bilan SMM navbati bo'shaganda faqat `1` ta klip kesib tayyorlab qo'yish hamda jadval soatlarini `UTC+5` da kuniga `3` ta / oyiga `90` ta (`SMM_MONTHLY_LIMIT`) ga cheklash `512MB` RAM crashini va `Make.com 1,000 op/oy` limiti oshib ketishini to'xtatadi.
- Analogy: Oshxonada `1,000` ta likopcha bo'lsa, kuniga `3` porsiyadan ortiq pishirmaslik va bitta porsiya stolga chiqmaguncha ikkinchisini qozonga solmaslik.

## Hybrid Forward-Only Worker (`copy_only=True`)
- Concept: **Server-Side Forward Capability Splitting** — Render'ning `512 MB` RAM konteynerida faqat `send_file` orqali ko'chiriladigan manbalarni (`uzmovi`, `asilmedia`) `copy_only=True` va kunlik limit (`4/kun`) bilan yurgizib, `fast_download` talab qiladigan `kinochilar` manbasini lokal kompyuterga qoldirish serverni RAM portlashidan saqlaydi.
- Analogy: Do'kondagi kichik kuryer faqat tayyor pochta qutilarini manzilga uzatib turadi, og'ir yuk mashinasini esa faqat ombor (noutbuk) yoqilganda ishlatiladi.

## Python 3.12 Eager Annotations vs Python 3.14 PEP 649
- Concept: **Pre-Push Undefined Name Audit (`ruff --select F821` + `get_type_hints`)** — Lokal `Python 3.14` (`PEP 649`) da kechiktirilgan tip annotatsiyalari (`-> Tuple[...]`) import paytida xato bermasa ham, Docker `Python 3.12` konteynerida darhol `NameError` chiqaradi; har bir push oldidan `F821` tekshiruvi buni oldindan tutadi.
- Analogy: Yangi mashina dvigateli bo'sh qo'yilgan murvatni sezmay haydab ketaverishi, eski dvigatel esa kalit burilishi bilanoq o'chib qolishi kabi — yo'lga chiqmasdan barcha murvatlarni asbob (`ruff F821`) bilan tekshirish shart.

## Supabase Session Pooler Ceiling (`<= 15` Clients During Rolling Deploy)
- Concept: **Rolling-Overlap Connection Budgeting (`pool_size<=5`) + Shared Session Factory** — Supabase Session Pooler ko'pi bilan `15` ta ulanish ko'taradi; Render yangilanayotganda eski va yangi konteyner bir necha soniya parallel turganda `pool_size=10` + alohida `NullPool` worker `EMAXCONNSESSION` beradi — `pool_size/max_overflow <= 5` va umumiy `async_session_factory` ni qayta ishlatish buni yo'qotadi.
- Analogy: `15` o'rinli avtobusga bir bekatda ham eski, ham yangi guruh kirganda janjal chiqmasligi uchun har bir guruhga ko'pi bilan `5` tadan joy ajratib berish.

## Bot-Scoped `file_id` Legacy Proxy Fallback
- Concept: **Token-Tagged Cache Key + Multi-Bot `getFile` Fallback** — Telegram `file_id` har bir bot tokeniga bog'langan bo'ladi; yangi `BOT_TOKEN` ga ko'chganda eski `LEGACY_BOT_TOKEN` yuklagan `/posters/tg/{file_id}` rasmlari `404` qaytarmasligi uchun kesh kalitini token xeshi bilan ajratib `LEGACY_BOT_TOKEN` zaxirasini ulash shart.
- Analogy: Eski ombor kaliti (`LEGACY_BOT_TOKEN`) bilan qulflangan hujjatlarni yangi omborxona mudiri ocha olmaganda, zaxira eski kalitni ham bog'lamda saqlab qo'yish.

## Motif-Preserving Structured Poster Prompting
- Concept: **Semantic Style & Motif Decomposition (`title_motifs`, `line_layout`, `badges_to_remove`)** — Arzon image-edit modellariga (`flux-2-klein-4b`) umumiy `"barcha eski sarlavhani o'chir"` buyrug'i o'rniga Vision tahlili orqali dekorativ emblema (`O` ichidagi qilich, tarozi, tally chiziqchalar), qator bo'linishi va ortiqcha reyting/kanal badjlarini alohida uzatish minimal token bilan logotip stilini saqlashni oshiradi.
- Analogy: Rassomga *"eski afishani butunlay o'chirib qayta yoz"* deyish o'rniga, *"tarozi rasmi va shrift rangini o'z holicha qoldirib, faqat harflarni o'zbekchasiga almashtir, burchakdagi muhrni esa olib tashla"* deb aniq reja berish.

## SRT-Guided Viral Scene Discovery & Non-Short-Circuiting Vision Ranking
- Concept: **Open-Source Subtitle Timecode Lookup (`0 MB` Video) + Targeted Sparse Windowing** — Butun filmni yoki tasodifiy `35%` nuqtasini ko'chirish o'rniga TMDb `imdb_id` orqali Stremio OpenSubtitles `.srt` (`~60 KB` matn) ni yuklab, Gemini Flash-Lite dan eng kuchli kulminatsiya/burilish taymkodi (`peak_sec`, `visual_cue`) ni olish, faqat o'sha nuqtadan `~35 MB` sparse bo'lak tushirib Vision'da barcha nomzodlarni `excitement_score` va `cue_match` bo'yicha o'zaro solishtirish Render `512MB` RAM ni saqlab qiziq sahnalarni aniq kesadi.
- Analogy: Qalin kitobning o'rtasidan tasodifan bitta sahifa yirtib o'qish o'rniga, avval mundarija va qisqa iqtiboslar ro'yxatidan eng keskin burilish bobini topib, faqat o'sha bobni ochib o'qish.

## Per-File Async Lock & `HEAD` Support for Webhook Media Proxies
- Concept: **Request Coalescing Lock + `uuid4` Temp Atomic Swap (`GET`/`HEAD`)** — Bir nechta tashqi webhook (`Instagram` va `Facebook` Make.com ssenariylari) bitta efemer media endpointini bir soniyada chaqirganda `os.getpid()` bir xil temp faylga yozib poyga (`race condition`) va `HEAD 405` yaratmasligi uchun har bir fayl yo'li bo'yicha `asyncio.Lock`, `uuid4` vaqtinchalik fayl va `HEAD 200` sarlavhasi majburiydir.
- Analogy: Ikki kuryer bir vaqtda ombordan bitta posilkani so'raganda ikkisi ham bitta qutini tortishib yirtib qo'ymasligi uchun avval birinchisi olib chiqib qo'yishi, ikkinchisi esa tayyor turganini 0 soniyada olishi kabi.

## Donor Bot Flood-Safe Requeue & Failure-Streak Backoff
- Concept: **Semantic Flood Recovery + Exponential/Streak Backoff** — Donor Telegram boti (`@asilmediabot`, `@UzmovieTV_Bot`) `BotFloodWaitError` berib `30 daqiqa` kutishni talab qilganda har `60s` da keyingi navbatni olib hammasini `failed` qilib tashlash o'rniga, itemni `queued` ga qaytarish va aynan kutish vaqtigacha (`1800s+`) uyquga ketish navbatni saqlab qoladi.
- Analogy: Do'kon eshigida "30 daqiqa tanaffus" yozuvi turganda har 1 daqiqada navbatdagi yuk mashinasini haydab kelib qaytarib yuborish o'rniga, tanaffus tugashini kutib birinchi mashinani o'zini olib kirish.

## Waveform Pause Alignment & Segmental Low-RAM Montage
- Concept: **RMS Silence Gap Alignment + Sequential Segment Concat** — Yagona TTS audiodagi real pauzalarni `20ms` RMS energiya bo'yicha topib gaplarni sinxronlash (`0` qo'shimcha ASR model) va video kesimlarni bitta og'ir `xfade` grafi o'rniga alohida qisqa `.mp4` bo'laklarda `concat demuxer` bilan birlashtirish `512 MB` RAM serverlarda OOM xavfisiz tezkor montaj beradi.
- Analogy: Butun poyezd vagonlarini bir kichik ustaxonada birga bo'yash o'rniga, har bir vagonni alohida-alohida tayyorlab chiqarib, oxirida ularni bitta temiryo'lda ulab qo'yish.

## Full MP4 `moov` Atom Header Parsing & Multi-Track `stco` Alignment
- Concept: **Dynamic `moov` Size Discovery (`parse_mp4_moov_end`) + Audio/Video `stco` Bounding** — Uzun filmlarda MP4 `moov` indeksi `4 MB` dan katta (`5.5–8 MB`) bo'lishi mumkin; boshidan qat'iy `4 MB` yuklash Video `stco` ni saqlab **2-trek (`Audio stco`)** ni nollab qo'yadi va `ffmpeg -map 0:a?` ovozsiz klip chiqaradi — shuning uchun `moov` o'lchamini o'qib oxirigacha yuklash va barcha asosiy treklarning `stco` chegarasini qamrash shart.
- Analogy: Kitobning mundarijasi 6 bet bo'lsa-yu, siz faqat birinchi 4 betini nusxalab olib ketsangiz — oxirgi ikki betdagi audio bobi ko'rinmay qolib, film jim-jit chiqadi.

## Cross-Candidate Corner Watermark Consensus & Reason Recovery
- Concept: **4-Corner Vision Prompt + Prose Recovery (`_infer_corner_watermark_boxes`) + Candidate Aggregation** — Yengil Vision modellari qorong'i kadrlarda burchak logotipini (`Kinochilar`) `reason` matnida yozib turib `blur_boxes: []` qoldirishi yoki nomzodlar orasida faqat bittasida topishi mumkin; matndan burchakni tiklash, ichkariga kengaytirish (`>= 0.75`) va barcha toza nomzodlar qutilarini jamlash watermark o'tib ketishini to'xtatadi.
- Analogy: Uchta kamera bitta binoni kuzatganda bittasi qo'riqchi o'ng burchakda begona belgini ko'rsa, qolgan kameralar qorong'ida payqamagan bo'lsa ham darhol o'sha burchakni yopib qo'yish.

## Single-Pass Frame-0 Branded Poster Cover & Gem-Priority Scoring
- Concept: **`overlay=eof_action=repeat:enable='lt(t,0.35)'` + Multi-Factor Gem Queue (`IMDb + Year + Views`)** — Alohida `concat` qilib audio desinxron chiqarish o'rniga `0.35s` poster muqovani bitta FFmpeg `overlay` o'tishida `0.0s` ga yopishtirish barcha `5` tarmoq panjarasiga professional ablojka beradi; avto-tanlovni esa `id.desc()` o'rniga reyting/yangilik balliga ko'chirish zerikarli mediaga kvota kuydirishni to'xtatadi.
- Analogy: Kitobning birinchi betiga chiroyli rangli muqova yopishtirib darhol asosiy voqeadan boshlash va vitrinaga omborga oxirgi kirgan eski kitobni emas, eng mashhur bestsellerlarni terish.

## End-Credits Anchor Cap (`<= 0.84`) & `is_credits` Midpoint Recovery
- Concept: **Pre-Credits Sparse Anchoring (`srt_end - 45s`, `ratio <= 0.84`) + Midpoint Retry** — Subtitr oxirgi qatorida (`srt_end`) titrlar bo'lmagani uchun `target_ratio = 0.95` to'g'ridan-to'g'ri titrlar ichiga tushib ketadi; `anchor = peak - 120s` ni `0.84` bilan cheklash va `is_credits=True` qaytganda `0.50` o'rta nuqtaga sakrash qora titr kesishni to'xtatadi.
- Analogy: Qissa kitobining mundarijasida oxirgi sahifa ko'rsatilgan bo'lsa ham orqasidagi 5 bet minnatdorchilik ro'yxatiga o'tib ketmaslik uchun doim kamida 2 bet oldindan ochish.





## Spoiler-Free Time-Windowed Hook & Sparse-Bounded Montage
- Concept: **Time-Windowed Hook Overlay (`between(t,0.35,5.50)`) + Sparse Window Bounding** — Birinchi 2–3 soniyada tomoshabin swipe qilishini to‘xtatish uchun `0.35s` poster muqovadan darhol keyin film nomini ochmaydigan (`sanitize_hook_text`) 1 qatorli intriga-hook matn ko‘rsatiladi; ko‘p kadrli `Bilasizmi?` montajida esa `moov` to‘liq davomiyligi emas, balki faqat sparse yuklangan haqiqiy bayt oralig‘i (`window_start..window_end`) kesiladi.
- Analogy: Gazeta sarlavhasida voqeaning oxirini yozib qo‘ymasdan qiziq savol qo‘yib o‘quvchini to‘xtatish va videomontajda faqat qo‘lda mavjud bo‘lgan kassetaning aniq daqiqalaridan kadr olish kabi.

## Title-Crop Typography Evaluation & Hue-Preserving Metallic Bevel
- Concept: **Hue-Preserving Specular Shading (`grad * contrast + hi^p`) + Title-Crop Evaluation** — Butun poster bo'ylab piksel taqqoslash 85% fon bir xilligi sababli shrift/rang xatolarini (`95%` deb) yashirib qo'yadi, qora-oq `+145` bevel esa to'q binafsha/oltin ranglarni oqartirib yuboradi; faqat sarlavha qismini qirqib baholash va yorug'likni asosiy rang nisbatida kuchaytirish haqiqiy sifatni beradi.
- Analogy: Faqat mashinaning diskini bo'yab turib, butun kuzovi yangi ko'rinadi deb o'zini aldamaslik — baho faqat bo'yalgan diskning o'ziga va uning haqiqiy chuqur rangiga qarab berilishi kerak.

## Morphological Stroke Inpainting & Residual Textless Audit
- Concept: **Stroke-Level Inpainting (`Top-Hat/Black-Hat + Canny`) + Residual Text Check (`_detect_residual_text_boxes`)** — Katta matn blokini to'liq bo'yash (`TELEA`) `X` shaklidagi xiralashuv beradi; faqat harf konturlarini o'chirish fonni (`45%+`) saqlaydi, residual tekshiruv esa TMDb "textless" deb aldaganda ham yozuvlarni tozalaydi.
- Analogy: Devordagi eski e'lonni bo'yashda butun xona devorini chaplab tashlamasdan, faqat harflarning o'zini mayda cho'tka bilan tekislash va boshqa usta bo'yab ketgan joyda hali yozuv qolmaganini alohida chiroq bilan tekshirish.

## Aspect-Aware Vertical Title Routing & Procedural Periodic Motif
- Concept: **Orientation Guard (`_is_vertical_title_box`) + Parametric Icon Motif (`_render_periodic_tile_poster`)** — Baland va ensiz quti (`height >= width * 1.4`) katta multfilm markaziy logotipi (`is_giant_logo`) emas, balki chap chetdagi `90°` vertikal sarlavhadir; aks holda fallback boshqa tekstsiz rasmga almashib qoladi. *Breaking Bad* kabi maxsus kimyoviy kataklar esa umumiy shriftni cho'zish o'rniga harf kengligiga mos dinamik kvadrat (`_calc_tile_size`) sifatida procedural chiziladi.
- Analogy: Uzun bo'yli bannerni "katta kvadrat reklama" deb o'ylab devordan yulib tashlamaslik, va maxsus kimyoviy emblemali peshtaxtani oddiy tekis yozuv bilan almashtirmasdan o'z ramkali qutisi bilan qayta yasash.

## Organic Brush Distortion & Fail-Closed Vision Quality Gate
- Concept: **Morphological Dilation + Displacement Warp (`_build_spray_stencil_mask`) + Fail-Closed Judge (`_verify_rendered_poster_quality`)** — Tayyor `.ttf` harflarini `cv2.dilate` bilan semirtirib `cv2.remap` va tumanli Gaussian buluti bilan cho'tka/sprey uslubiga yaqinlashtirish hamda har bir avtomatik renderni saqlashdan oldin Vision hakamidan (`score >= 7`) o'tkazish sifatsiz poster bazaga tushishini to'xtatadi.
- Analogy: Bosmaxonadan chiqqan harflarni trafaret bo'yoq bilan qo'lda yumshatib sepish va qadoqlashdan oldin nazoratchi ko'rigidan (`score >= 7`) o'tkazib, yaroqsizini peshtaxtaga chiqarmaslik.

## Subject-Flanking Split Layout & Bright-Emblem Interior Cleanup
- Concept: **`split_around_center` (Central `20%` Gap) + `_clean_bright_emblem_interior` (Saturation-Guarded Ellipse Fill)** — Markazdagi qahramonni yopmaslik uchun so'zlarni ikki yon qanotga (`0.03..0.39` va `0.61..0.97`) ajratish hamda doira/emblema ichidagi qora yozuvni OpenCV blur bilan qizil chegarani chaplamasdan, faqat past-to'yingan ichki ellips ichida tozalash badiiy muvozanatni saqlaydi; shuningdek deterministik Pillow matni uchun LLM imlo taxminini o'chirish yolg'on rad etishlarni to'xtatadi.
- Analogy: Sahna o'rtasida bosh qahramon turganda e'lon taxtasini uning ko'kragiga osmasdan ikki yoniga bo'lib yopishtirish, va muhr ichidagi yozuvni o'zgartirganda qizil muhr chizig'iga bo'yoq tekkizmasdan faqat oq o'rtasini tozalash.

## Peak-Centered Sparse Climax Windowing
- Concept: **Peak-Centered Sliding Window (`anchor = peak - 35s`, `ratio <= 0.91`)** — Agar `anchor = peak - 120s` olinib skan oynasi `63s` bilan cheklansa, `scan_end` kulminatsiya boshlanishidan `60s` oldin tugaydi (`0x00` emas, lekin bo'sh dialog!); oynani `peak - 35s .. peak + 30s` atrofida markazlash va `0.91` gacha ruxsat berish kechki kulminatsiyalarni to'g'ri ushlaydi.
- Analogy: Darvoza to'pini suratga olishda videoni goldan 2 daqiqa oldin yoqib, 1 daqiqa ichida o'chirib qo'ymaslik — kamerani zarbadan atigi 20–30 soniya oldin yoqib golning o'zini o'rtaga olish.

## Idle Quality-Gated Poster Backfill & Cooldown Loop Protection
- Concept: **Single-Per-Idle-Tick Backfill + 7-Day Rejection Cooldown (`poster:v10:skip`)** — Yuklangan yuzlab eski medialarni bir vaqtda chizish Render `512MB` RAM va Gemini limitini portlatmasligi hamda sifat hakamidan o'tolmagan (`score < 7`) bitta film cheksiz qayta urinilib kvotani yeb qo'ymasligi uchun faqat bo'sh tickda `1` ta media olinib, rad etilgani Redis'da 7 kunga muzlatiladi.
- Analogy: Ustaxona bo'sh qolganda eski arxivdan bittadan kitob olib muqovalash, sifat nazoratidan o'tmagan murakkab kitobni esa har daqiqa qayta-qayta stolga qo'ymay 1 haftalik javonga chetlatib turish.

## Sequential Low-RAM Concat & Subject Focus Reframing
- Concept: **Per-Shot Isolated Cut + `concat -c copy` + Subject Centering (`compute_subject_focus_x`)** — 512MB Render tugunida 12 ta kirishni birdan `xfade` qilish OOM beradi; har kadrni alohida `-threads 1` bilan kesishdan oldin yuz/kontrast markazini (`0.25..0.75`) aniqlab, so'ngra qayta kodlamasdan ulash (`-c copy`) xotirani keskin kamaytiradi va bosh/yuz chetidan kesilishini yo'qotadi.
- Analogy: 12 ta og'ir stendni bitta tor stolga birdan qo'yib stoli sindirmasdan, har birini alohida suratini to'g'rilab tayyorlab, oxirida bitta yengil albomga ketma-ket tikib qo'yish.

## Lab Multi-Channel Thick-Stem Inpainting + Reverse-Parenthetical Uzbek Selection
- Concept: **3-Channel LAB TopHat/BlackHat + Contour Hole Fill (`RETR_CCOMP`) & Score-Driven Parenthetical Choice (`_clean_poster_display_title`)** — `21px` kulrang morfologiya rangli/qalin (`>21px`) harf ichini teshik qoldiradi; `43px` LAB kanalida kontur teshiklarini to'ldirish qalin harflarni toza tozalaydi, va ikki tilli qavsli sarlavhalarda tashqi matnni so'zsiz olish o'rniga o'zbekcha belgilarga ko'ra baholash inglizcha qismini chiqarib yuborishni to'xtatadi.
- Analogy: Qalin rangli shtrixni o'chirganda faqat chetini emas, o'rtasidagi bo'yoqni ham birga artish va `"A Silent Voice (Ovoz shakli)"` yorlig'idan qaysi tarafda o'zbekcha so'z turganini o'lchab to'g'ri tomonni tanlash.

## Eyebrow-Above-Hero Hierarchy & Military Stencil vs Spray Separation
- Concept: **`eyebrow_plus_hero` Hierarchy Inversion Fix (`_split_title_with_hierarchy`) + Stencil/Spray Split (`_is_military_stencil_style`)** — Ikki nuqtali nomda (`Franshiza: Asosiy Nom`) doim birinchi bo'lakni ulkan, ikkinchisini esa mayda qilib chizish *Rings of Power* yoki *Dark Wolf* kabi posterlarda ko'lamni teskari ag'daradi; kichik franshiza qatorini tepada qoldirib asosiy nomni pastdagi katta qutiga moslab chizish, shuningdek harbiy `stencil` teksturasini tomizilgan `spray` grafitidan ajratish asl dizayn va o'qishga qulaylikni qaytaradi.
- Analogy: Kitob muqovasidagi kichik turkum nomini sahifa o'rtasiga ulkan qilib yozib, asosiy roman nomini mayda izohga tushirib qo'ymaslik — hamda harbiy shtamp harflarga Halloween bo'yoq tomchilari chizmaslik.

## Fail-Closed Platform Policy Gate (Pre-Publish Sanitization + Threshold Guard)
- Concept: **Defense-in-Depth Policy Gate (`is_media_smm_eligible` -> `scene_rejected` -> `check_publish_gate`)** — Har bir tarmoqning rasmiy cheklovlari (`YouTube <= 59.5s` global Content ID blokidan qochish, `TikTok/IG/FB` da bosilmaydigan URL va HTML teglarni tozalash, `18+` va NSFW/qimor bannerini fail-closed to'xtatish) bitta yopiq darvozada tekshiriladi, shunda bitta tarmoq qoidasini buzish butun akkauntga strike/shadowban olib kelmaydi.
- Analogy: Xalqaro aeroportdagi uch bosqichli bojxona nazorati — taqiqlangan yuk (`18+`) ombordan chiqmaydi, rentgen (`Vision`) shubhali buyumni ushlab qoladi, darvoza nazoratchisi (`check_publish_gate`) esa har bir mamlakatning alohida chekloviga (`YT <= 59.5s`) mos kelmaydigan yukni o'sha reysdan tushirib qoldiradi.

## Alternation & Prime-Slot Preemption (Series Hook + Evening Rubric Priority)
- Concept: **Queue Preemption + Format Alternation (`_pick_top_series_episode` + `need_prime_rubric`)** — Navbatda kunduzgi oddiy sahna (`scene`) kliplari kutib turgan (`buffered > 0`) bo'lsa ham kechki `19:00+` prime vaqtida 4-Rubrika (`Tavsiya`/`Bilasizmi`/`Yangiliklar`/`Kadr ortida`) ni ustuvor generatsiya qilib chiqarish va oddiy slotlarda Kinolar hamda TOP Serial (`S01E01`) qismlarini navbatma-navbat almashtirish bir xil format charchashini to'xtatadi.
- Analogy: Telekanal dasturlari jadvali — kunduzi oddiy kinolar qo'yilgan bo'lsa ham, kechki soat 21:00 prime-time da har doim maxsus mualliflik ko'rsatuvi birinchi o'ringa chiqadi, kunduzlari esa badiiy film va serial navbatma-navbat beriladi.

## Curiosity-Gap CTA Rotation & Soft Cross-Funnel
- Concept: **Deterministic Comment-Trigger Rotation + Soft Bot->Channel Funnel** — Har postda bir xil `"Siz bu kinoni ko'rganmisiz?"` yozuvi o'rniga film/serial kodiga bog'langan turlicha izohga undovchi savollar (`2-qism`, `1 so'z bilan baholang`, `siz nima qilardingiz`) berish hamda bot `/start` da `@MediaPlusOfficial` kanalini yumshoq tavsiya qilish algoritmik izohlar va doimiy obunachilarni oshiradi.
- Analogy: Do'kon peshtaxtasida har kuni bir xil "Kiravering" degan yozuv o'rniga har bir tovar ostida mijozni suhbatga tortadigan qiziq savol qo'yish va kassada xaridorlarga chegirmalar klubini (kanalni) tavsiya qilish.

## Dialogue-Dense Silence Snapping & Zoom-Framed ASS Subtitles
- Concept: **Silence-Penalized Scene Scoring + `silence_end` Snapping + Audio-Synced Uzbek ASS (`0.12s` Frame-0 Cover)** — Faqat `volumedetect` o'rtacha ovoziga qarash uzun jim yurish sahnalarini o'tkazib yuboradi va gapni o'rtasidan kesadi; `silencedetect` bilan jimjitlik ulushini jarimalash, boshlanishni `silence_end` ga surish, kadrni vertikal `1.22:1` zoom-crop qilish, `0.12s` (3 kadr) muqova va pastki qismga ovozga mos o'zbekcha ASS subtitr chiqarish 0-soniyadan tomoshabinni ushlab qoladi.
- Analogy: Podkast yoki film parchasini qirqqanda jim pauza yoki so'z o'rtasidan boshlamasdan, aynan gap boshlangan soniyadan zoom bilan yaqinlashtirib tagiga sinxron yozuv tushirish.

## Fail-Open Forum Thread Mirroring
- Concept: **Bot API `message_thread_id` Topic Routing + Fail-Open Guard (`send_smm_topic_clip`)** — Forum superguruh ichidagi aniq mavzuga (`smm cliplar`, `topic_id=10000`) klipni asosiy SMM userbot sessiyasiga tayanmasdan `BOT_TOKEN` orqali yuborish va istisnolarni alohida ushlash asosiy nashr navbati to'xtab qolishining oldini oladi.
- Analogy: Gazeta nashriyotidan tayyor son chiqishi bilan nusxasini maxsus arxiv javoniga alohida kuryer orqali yuborish — agar javon qulf bo'lib qolsa ham, asosiy gazeta sotuvi to'xtab qolmaydi.

## Daily Creation Cap Guard & Heuristic SRT Peak Fallback
- Concept: **Pre-Generation Created-Today Quota (`day_created_cnt < daily_limit`) + Punctuation-Density SRT Peak (`find_heuristic_srt_peak`)** — Fallback holatni (`rubric -> scene`) hisobga olmaydigan `need_prime_rubric` tekshiruvi kuniga 30+ klip chiqarib AI kvotani kuydirib yuboradi; yaratilgan-bugun hisoblagichi va `daily_limit` buferi halqani to'xtatadi, `.srt` ichidagi undov/so'roq/zich dialog cho'qqisi esa LLM `429` berganida ham ko'r `35%` kesishdan saqlaydi.
- Analogy: Oshxonada har buyurtma bekor bo'lganda hisobga kiritmay yana qayta taom pishiravermasdan, kunlik qozon sonini qat'iy hisoblash va elektr o'chib qolganda ham taomni retsept kitobidagi eng qaynoq daqiqadan topib tayyorlash.

## 3-Way Poster Fan-Out & Background Luminance Contrast Guard
- Concept: **Unified Upload Hub (`upload_poster_to_telegram` -> Channel + Media Topic + `9998` Archive) & Pixel Luminance Guard (`_ensure_readable_contrast`)** — Poster yaratilganda yagona markazdan ham privat kanalga, ham medianing o'z topikiga, ham umumiy `posterlar` (`9998`) topikiga tarqatish yangi va backfill yuklashlarda xatoni yo'qotadi; matnni joylashda esa chiziladigan hudud piksellari o'rtacha yorug'ligi (`bg_lum < 95`) tekshirilib qora siyoh qorong'u okean/kosmosga qo'shilib yo'qolib ketishidan himoya qilinadi.
- Analogy: Chop etilgan afishani bir yo'la omborga, film zalining eshigiga va bosh ko'rgazma stendiga ilish — va qora devorga afisha yopishtirayotganda qora qalam o'rniga oq bo'yoq ishlatish.

## Platform-Scoped Recommendation Tiering (`ig_recommendable` + `skipped` Status)
- Concept: **Two-Tier Compliance (`Community Standards` vs Stricter `Recommendation Eligibility`) + Non-Alerting Platform Skip (`skipped`)** — Telegram va YouTube qoidalaridan o'tgan oddiy jang/otishma yoki ovozsiz `scene` klipi Instagram'ning *"Tavsiyalarga chiqish qoidalari"* (Engagement bait taqiqi, real qiymat qo'shish, zo'ravonlik/alkogol/tamaki cheklovi) dan yiqilib butun profil reachini yopib qo'ymasligi uchun aynan IG eshigida `skipped` holatiga olinadi.
- Analogy: Umumiy bozorga (`Telegram`) kirishi mumkin bo'lgan mahsulotni qat'iy ko'rgazma vitrinasi (`Instagram Explore/Reels`) ga qo'ymaslik — lekin buning uchun do'kon egasiga har soatda soxta avariya signali chalmaslik.

## Fail-Closed Vision Style/Quality Gates & Median-Border Inpainting
- Concept: **Strict Vision Availability Sentinel (`_vision_ok=False` -> `None`) + Median-Border Morphology Padding (`copyMakeBorder`)** — Kvotasi (`429`) tugagan Vision tahlilida sukut saqlab standart shablondan (`_DEFAULT_STYLE`) foydalanish va hakamni `True` qaytarish asl matn ustidan ustma-ust yozuv bosib chiqaradi; Vision javob bermaganda fail-closed to'xtatish (`None`/`False`) va morfologik tozalashda rasm chetini ROI median foni bilan o'rash chekka teguvchi harflarni xavfsiz tozalaydi.
- Analogy: Rassom chiroq o'chib qolganida taxminan ko'r-ko'rona bo'yoq surmasdan ishni to'xtatib turishi, hamda devor burchagini tozalaganda devordan tashqarini oq emas, devor rangi bilan bir xil deb olish kabi.

## Surrogate Primary Key vs Display Sequence (`job.id` vs `clip_number`)
- Concept: **Decoupled Display Counter (`clip_number`) vs Immutable Internal PK (`id`)** — PostgreSQL `SERIAL` ustuni muvaffaqiyatsiz/o'chirilgan yozuvlar uchun bo'shliq qoldiradi; fayl nomlari va Telegram callback (`smm_approve:{job_id}`) uchun `id` ni saqlab qolib, foydalanuvchi ko'radigan tartib uchun alohida `clip_number` (`COALESCE(MAX(clip_number), 0) + 1`) ishlatish tartib sakrashini yo'qotadi.
- Analogy: Kasalxonada arxiv kartochka raqami (`id`) o'chirilgan fayllar sabab #123 ga yetsa ham, qabulxonadagi haqiqiy navbat tabloda (#42) alohida sanalishi kabi.

## On-Demand Metrics Sync with Honest Unconnected States
- Concept: **Read-Through DB Snapshot + Cooldown On-Demand Sync (`GET /smm/stats` + `POST /smm/stats/sync`)** — Har sahifa ochilishida 5 ta tashqi API ga so'rov yubormasdan oxirgi sinxronlangan metrikalarni JSONB ichida keshlash, tokeni yo'q tarmoqlarda esa soxta `0` o'rniga aniq `"Ulanmagan"` sababini ko'rsatish ishonchlilik va tezlikni saqlaydi.
- Analogy: Do'kon kassasida har soniyada barcha filiallarga qo'ng'iroq qilmasdan, so'nggi hisob varaqasini ko'rib turish va kerak bo'lganda bitta "Yangilash" tugmasi bilan aloqa bor filiallardan raqam olish, yopiq filialni esa "yopiq" deb yozish kabi.


## Dual-Use Webhook Router & Code-Based Metric Attribution
- Concept: **In-Place Webhook Branching (`action == "stats"`) + Caption Code Regex Reconciliation** — Bepul avtomatlashtirish limitini (`2 ta senariy`) saqlab qolish uchun mavjud yuklash webhookiga `Router` qo'shish va javobdan `#movie_code` orqali eski `"Accepted"` postlarni haqiqiy ID hamda metrikalarga bog'lash yangi integratsiyani nol xarajatda ulaydi.
- Analogy: Bitta kuryer liniyasidan ham posilka jo'natish, ham `"hisobot"` buyrug'i kelganda javonlardagi qoldiqni sanab qaytarish — yangi ofis ochish shart emas.

## Free-Tier Quota Budgeter & Render Media Mutex
- Bepul tariflarda (Gemini, Cloudflare Workers AI, Render 512MB/0.1 vCPU) kunlik Redis byudjet (`quota_budget.py`) va `get_render_media_lock()` orqali FFmpeg hamda OpenCV ni navbat bilan o'tkazish `429`/`503`/OOM to'xtashlarini oldini oladi.
- Analogy: Tor ko'prikda ikki yuk mashinasini birga kirgazmasdan svetofor (`Lock`) va kunlik suv hisoblagichi (`Budget`) qo'yish kabi — hamma narsa belgilangan muddatgacha uzluksiz yetib boradi.


## Non-Secret Token Expiry Introspection
- Concept: **Read-Only Token Introspection (`GET /smm/tokens-status`)** — Tashqi API tokenlarini (`Meta /debug_token`, `YouTube OAuth`, `Zernio`, `Telegram getMe`) server ichida tekshirib frontendga faqat `valid`, `status`, `expires_at` va `days_left` qaytarish hech qachon maxfiy kalitni brauzerga chiqarmasdan muddat tugashini oldindan ko'rish imkonini beradi.
- Analogy: Passportni begonalarga qo'liga bermasdan faqat uning "haqiqiy, amal qilish muddati 60 kun qoldi" degan ma'lumotnomasini ko'rsatish kabi.

## Regex Word-Boundary (`\b`) & Zero-Quota Metadata Audit
- Concept: **Explicit Underscore Boundary (`(?:^|[\W_])`) & Metadata-First Audit** — Regex'da `_` belgisi `\w` (so'z harfi) hisoblanadi, shuning uchun `Yigitlar_1_2_1080` yoki `_S2_12_1920x1080` nomlarida `\b` ishlamaydi; katalog auditida esa avval Telegram Storage metama'lumoti (0 AI kvota) bilan barcha anomaliyalarni ajratib, so'ng Vision ni faqat noaniq raqamli fayllarga qaratish bepul limitni tejaydi.
- Analogy: Pasportlardagi ism-familiyani o'qishda tire va pastki chiziqni ajratuvchi deb belgilamaslik harflarni birlashtirib yuborganidek; arxivni tekshirishda esa avval jild muqovasidagi yozuvlarni ko'rib chiqib, faqat muqovasi raqamli jildlargagina lupa bilan qarash kabi.

## Forward-Only Zero-Download Gate
- Concept: **Forward-Only Zero-Download Media Filter (`_is_forwardable_video_msg` + `needs_review`)** — 512MB RAMli serverda katta MP4 fayllarni sayt pleeridan tortib qayta yuklamasdan faqat Telegram botdan forward qilganda, inline natijalarda rasm/link kartalarini videoga adashtirmaslik va donor botda yo'q kinoni `failed` sikliga tiqmay `needs_review` ga ajratish barqarorlikni saqlaydi.
- Analogy: Pochta saralash punkti og'ir yukni ko'tarmasdan faqat tayyor ombor (`@UzmovieTV_Bot`) manzilidan uzatadi; agar yuk omborda umuman bo'lmasa va rasm-otkritkani yuk deb qabul qilmasa, navbat tiqilib qolmaydi.

## Multi-Frame Intro Bypass & Promo Disambiguation
- Concept: **Deep-Seek Sampling (`95s+`) + Promo-UI Guard (`is_promo_ui`)** — Reklama intro'si uzun anime videolarda `15MB` o'rniga `20MB` dan chuqurroq (`95s, 75s, 65s`) kadr olish va AI javobida umumiy sayt/ilova reklama bannerini (`promotional interface`, `streaming application`) butunlay boshqa serialdan ajratish yolg'on Vision rad etishlarini yo'qotadi.
- Analogy: Film boshidagi 1 daqiqalik reklama roligidan keyingi sahnaga o'tib tekshirish va reklama afishasidagi boshqa kinolar suratini filmning o'zi bilan adashtirmaslik.


## `defaultdict` Autovivification Order Bug & Uniform SQL Safety Filter
- Concept: **`defaultdict` Autovivification Guard + Uniform Query Predicate (`exclude_adult_media`)** — `d[k]["completed"] += 1` birinchi chaqirilganda `k` kalitini avtomatik yaratadi (`autovivification`), shuning uchun keyingi `if k not in d:` sharti `False` qaytarib obyektni saqlamay qoldiradi; shu bilan birga xavfsizlik filtrlari (`exclude_adult_media`) ham asosiy, ham fallback so'rovlarga bir xilda qo'llanishi shart.
- Analogy: Mehmonxonada xonaga avval chamadonni kiritib, keyin "agar ro'yxatda bu xona bo'sh bo'lsa, mehmon ismini yozaman" deyishga o'xshaydi — chamadon kiritilgandayoq xona band bo'lib, mehmon ismi yozilmay qoladi; xavfsizlik eshigi esa ham asosiy zalga, ham zaxira yo'lakka qo'yilishi kerak.

## Dual-Format SMM Pacing & Whisper-to-LLM Subtitling
- Concept: **Loudnorm-Normalized Whisper ASR + Dual HUD Isolation** — O'zbekcha dublyajni oldin `highpass + loudnorm` bilan tekislab `@cf/openai/whisper-large-v3-turbo` ga berish va natijani LLM da tozalash `Gemini` audio kvotasi tugaganda ham aniq subtitr chiqaradi; Scene va Rubrika esa mustaqil HUD (`Image-2` 2 qatorli ilgak vs `Image-1` markaziy `MEDIA PLUS + badge`) bilan ajratiladi.
- Analogy: Shovqinli xonadagi ovozni mikrofon kuchaytirgichi orqali stenografga uzatib, so'ng muharrirga imlosini tekshirtirish kabi; gazeta sarlavhasi bilan kino afishasini esa bitta qolipga tiqmasdan har birini o'z vazifasiga mos bezash.


## UTF-8 Byte-Bounded Callback Truncation & URL Query Escaping
- Concept: **UTF-8 Byte-Budgeted Slicing (`encode("utf-8")[:budget].decode("utf-8", "ignore")`) + `quote_plus`** — Telegram `callback_data` 64 belgi emas, 64 bayt bilan cheklangan; kirill/emoji matnlarni Python string indeksida (`[:20]`) kesish 2-4 baytli belgilar sabab 64 baytdan oshirib yuboradi, bayt darajasida kesib `errors="ignore"` bilan dekodlash esa har doim haqiqiy UTF-8 chegarasida to'xtaydi.
- Analogy: Yuk samolyotiga chiptada "20 ta quti" deb emas, qolgan "64 kg yuk vazni"ga qarab qutilarni ortishga o'xshaydi — temir quti (kirill harfi) qog'oz qutidan (lotin harfidan) 2 barobar og'ir; shuningdek manzilga yuboriladigan xatdagi maxsus belgilarni (`&`, `#`, bo'sh joy) `quote_plus` bilan konvertlash manzil buzilishini oldini oladi.


## Denormalized Multilingual Search Aliases & Thought-Part Filtering
- Concept: **Denormalized Multilingual Search Columns (`title_ru`, `title_en`, `original_title`, `search_aliases`) + `extract_gemini_text`** — TMDb dan tayyor keladigan `ru`/`en`/`orig` nomlarni va ularning kirill-lotin translit/apostrofsiz shakllarini bitta jadvalda saqlash `JOIN` siz barcha tildagi qidiruvlarni ta'minlaydi; Gemma 4 javoblarida esa `thought: True` qismini tashlab oxirgi matnni olish tarjima kesilishining oldini oladi.
- Analogy: Kutubxona kartotekasida har bir kitobning o'zbekcha, ruscha, inglizcha va asl nomlarini bitta varaqning o'ziga yozib qo'yishga o'xshaydi — kitobxon qaysi tilda so'rasa ham darhol topiladi; muharrirning qoralama fikrlarini (`thought`) esa yakuniy sarlavha bilan aralashtirmasdan ajratib tashlash kerak.

## Orthogonal Query Predicates & Pagination State Parity
- Concept: **Unconditional SQL Exclusion Predicate + Pagination Query Parity** — `if exclude_paged and not genre and not search:` ko'rinishidagi shartli cheklash foydalanuvchi istalgan filtrni bosganda bo'lim devorini yiqitib yuboradi; xuddi shuningdek client-side `"Yana yuklash"` (`CatalogGrid`) server SSR yuborgan `exclude_anime`/`exclude_paged`/`category_id` parametrlarini to'liq takrorlamasa 2-sahifadan boshlab begona kontent kirib keladi.
- Analogy: Muzeyning "Kinolar" zali eshigidagi qorovul faqat "hamma uchun" kirganda tekshirib, "2024-yil" yoki "Jangari" chiptasi borlarni tekshirmay o'tkazib yuborishiga o'xshaydi — qorovul ham kirishda, ham keyingi zallarga o'tishda (`Load More`) bir xilda tekshirishi shart.


## Gap-Aware Set Subtraction vs Episode Count & Mutable Retry Window
- Concept: **Set-Difference Completeness (`range(1, N+1) - existing_set`) + `updated_at` Retry Window** — Serialda `len(episodes) >= ep_count` bilan tekshirish `18`-qism tushib qolgan `65` qismli (`1..66`) faslni "to'liq" deb adashib tashlab ketadi; haqiqiy to'liqlik to'plamlar ayirmasi (`target_episodes` yoki `1..ep_count` dan `existing` ni ayirish) bilan o'lchanadi, shuningdek qayta urinish navbatlarida (`_pick_partial_failed_retry_job`) faqat `created_at` emas, `updated_at` ni ham tekshirish kechikib tuzatilgan tokenlarga ishni davom ettirish imkonini beradi.
- Analogy: 25 tomlik ensiklopediyada 65 ta jurnal turgani bilan 18-tom yo'qligini faqat ro'yxat raqamlarini bittalab solishtirib topish mumkin; shuningdek, kecha yozilgan, lekin bugun qayta ko'rib chiqilgan arizani arxivda qoldirmaslik uchun "so'nggi o'zgartirilgan sana" bo'yicha ham qidirish kerak.


## Source-Locked Forum Topics & Chronological Topic Rebuilding
- Concept: **Cross-Source Isolation (`sources_conflict`) + Topic Pre-Scan (`scan_topic_existing_episodes`) + Verify-Before-Rebuild** — Har xil manbalar (`uzmovi`, `asilmedia`, `anitoob`, `animeelar`) bir `tmdb_id` ostida bitta Telegram topikiga video tashlasa dublyaj aralashib ketadi; Telegram topiklari esa faqat pastga qarab o'sgani (`append-only`) uchun orqadagi qism keyin qo'shilganda eski topikni saqlab bo'lmaydi — avval Storage kanaldagi barcha qismlar borligini tasdiqlab, so'ng yangi topikda `1..N` tartibida qayta yig'ib `topic_id` ni almashtirish xavfsiz yechim beradi.
- Analogy: Gazeta arxiv jildining eski sonlari ichiga keyinchalik o'rtadagi sahifani yopishtirib bo'lmaydi; bitta jildga ikkita boshqa nashriyotning varaqlarini aralashtirmaslik va tartib buzilganda barcha asl nusxalar omborda borligini tekshirib yangi jildga 1-sahifadan boshlab tikish shart.


## Debounced Episode Batching & Premiere/Ongoing Gate
- Concept: **Debounced Outbox (`channel_announcements`) + Gap-Aware TMDb Premiere Gate** — Yangi qismlarni `15` daqiqalik kechiktirilgan oyna bilan bitta jadvalga jamlab (`[1, 2, 3]` -> `"1–3-qismlar"`) yuborish Telegram kanalni spamlamaydi; `SeriesModel.status` o'rniga TMDb `tmdb_status` + `last_air_date` + `release_year` + `episode >= max_existing` tekshiruvi esa eski arxiv seriallar va `gap-fill` qismlar kanalga chiqib ketishini to'sadi.
- Analogy: Pochta bo'limiga bir kun ichida bitta serialdan 10 ta xat kelsa, har birini alohida jo'natib oluvchini bezovta qilmasdan, 15 daqiqa kutib bitta umumiy konvertda yuborish va konvertga faqat joriy yilgi yangi sonlarni solishga o'xshaydi.

## Apostrophe-Safe Lexical OCR Guard & Cooldown-Aware Backfill Pacing
- Concept: **Apostrophe Word Boundaries (`(?<![\w'])...(?![\w'])`) + Textless-First Token Economy + Transient-Cooldown Guard** — `\b` chegarasi `bo'l`, `ko'z`, `to` kabi o'zbekcha bo'g'inlarni inglizcha so'z (`to`, `is`, `in`) deb adashtiradi; apostrofni so'z tarkibiga kiritish hamda backfill rejimida TMDb textless + Pillow (`0` Cloudflare neuron) ni birinchi qo'yib, `429` cooldown paytida nomzodni 7 kunga qoraro'yxatga (`skip`) tiqmaslik API kvotani tejaydi.
- Analogy: Qorovulga `"chet el raqami kirmasin"` deganda tutuq belgisi (`'`) bor o'zbek ismlarini chet el so'ziga adashtirib eshikdan qaytarmaslik, va yo'l vaqtincha yopiq (`429`) bo'lganda mashinani bir haftaga jarima maydoniga qamamasdan shunchaki navbatdagi bo'sh daqiqaga qoldirishga o'xshaydi.



## English Possessive-Paren Penalty & Network-Transient Skip Guard
- Concept: **English Contraction Guard (`_EN_APOSTROPHE_RE`) + Monotonic Network Error Sequence (`_NETWORK_ERROR_SEQ`)** — `"Dunyo oxiridagi haram (World's End Harem)"` kabi qavsli nomlarda `'s` inglizcha qisqartma belgisiga o'zbekcha `o'/g'` bali berilsa, tizim o'zbekcha nomni tashlab inglizchasini tanlaydi; shuningdek, lokal TMDb tarmoq uzilishi paytida bo'sh kesh va 7 kunlik `skip` yozilmasligi uchun monotonik tarmoq-xato hisoblagichi bilan oddiy sifat radidan farqlash zarur.
- Analogy: Ikki tilli yorliqda "Ahmad's" so'zidagi apostrofni o'zbekcha tutuq belgisi deb o'ylamaslik, hamda pochta mashinasi internet/yo'l yopilgani sabab qaytsa yukni bir hafta omborga qamab qo'ymaslikka o'xshaydi.


## Pre-Subscription User Capture & Bot API Forum Topic Rebuild
- Concept: **Pre-Gate Registration (`_ensure_user_registered`) + Bot API `copyMessage` Topic Rebuild** — Majburiy kanal obunasi middleware'i `/start` handleridan oldin foydalanuvchini to'xtatsa, yangi kelganlar DB ga tushmay qoladi; `register_user` ni soatlik kesh bilan middleware boshida chaqirish haqiqiy oqimni yo'qotmaydi. Telegram forum topiklarini tartiblashda esa Bot API `copyMessage` (ombor kanalidan) Render'dagi faol Telethon `StringSession` ni uzmasdan (`AuthKeyDuplicatedError` siz) topiclarni `1..N` tartibda yig'ishga imkon beradi.
- Analogy: Do'konga kirgan mijoz eshikdagi talab tufayli chiqib ketgan taqdirda ham kirish hisoblagichiga yozilib qolishiga, hamda kutubxona javonini boshqa xodimning kalitiga tegmasdan zaxira nusxa xizmatchisi orqali 1-jilddan tartiblab chiqishga o'xshaydi.


## Cloudflare Quality Gate & Adult-Safe Textless Selection
- Concept: **Unified Post-Render Quality & NSFW Gate + `is_adult` Twin Constraint** — Cloudflare Flux natijasi faqat OCR (`"ASKAR"`) o'qilishi bilan cheklanib qolsa, tagidagi eski `"SAINIK"` yozuvi tozalanmasdan o'tib ketadi; shuningdek `18+` animelar uchun random `reference_bytes=None` matnsiz fan-art rasm tanlash Blu-ray NSFW illyustratsiyasini chiqarib qo'yadi. Barcha render shoxlarini bitta `_verify_rendered_poster_quality` (`broken_text` + `nsfw`) darvozasidan o'tkazish va `is_adult=True` da begona swap'ni yopish bu ikkala xavfni yo'qotadi.
- Analogy: Bosmaxonada faqat "yangi sarlavha ko'rinyaptimi" deb emas, balki "ostidagi eski harflar ham o'chirilganmi va muqova odobli (SFW) rasmdami" deb oxirgi nazoratdan o'tkazib keyin vitrinaga chiqarishga o'xshaydi.


## Negation-Aware Badge Guard Against Style Hallucinations
- Concept: **Explicit Enum Short-Circuit + Positive Motif Verification (`_has_positive_periodic_motif`)** — Vision JSON `badge_motif: "none"` qaytarganda ham `style_brief` matnida *"no periodic chemical boxes"* so'zi bo'lsa, oddiy substring tekshiruvi Breaking Bad yashil kvadratlarini chizib qo'yadi; shuning uchun `"none"` qiymati qat'iy darhol `False` qaytarishi va tasdiqlanmagan `periodic_tile` inkor iboralarisiz ijobiy tasvir bilan tekshirilishi kerak.
- Analogy: Buyurtma varaqasida "ziravorlar: YO'Q" va izohda "achchiq qalampir solinmasin" deb yozilganida, "qalampir" so'zini ko'riboq ovqatga qalampir solib yubormaslikka o'xshaydi.


## FFmpeg Audible Audio Verification (`volumedetect` Fail-Closed Guard)
- Concept: **Post-Render `Output #0` Stream Check + `volumedetect` (`max_volume > -65 dB`)** — `-map 0:a?` bayroqchasi audio oqimi yo'q videodan xatosiz ovozsiz MP4 yasab beradi, shuningdek raqamli jim (`anullsrc`) trek esa `"Audio:"` bo'lsa ham ovozsiz bo'ladi; yakuniy faylda ham `Audio:` oqimi, ham `-65 dB` dan baland ovoz darajasini tekshirish jim kliplar ijtimoiy tarmoqqa chiqishini to'sadi.
- Analogy: Jo'natilayotgan ovozli xat konvertida "audio kassetasi bor" degan yozuv bilangina qoniqmasdan, ichidagi yozuvda haqiqiy tovush bor-yo'qligini qisqa eshitib tekshirib keyin pochtaga topshirishga o'xshaydi.

## X264 Lookahead & Demuxer Probe Buffering (`low_ram` Bounding)
- Render `512 MB` kabi cheklangan konteynerda FFmpeg sukut bo'yicha `5 MB` probe va `libx264` ning 40+ kadrli lookahead buferini RAMda ochadi; `-probesize 500000 -analyzeduration 500000 -x264-params rc-lookahead=4:sync-lookahead=0:ref=1:bframes=0 -max_muxing_queue_size 128` esa kadr buferlarini keskin qisqartiradi.
- Analogy: Kichkina oshxonaga 40 ta qozonni bir vaqtda qo'ymasdan faqat navbatdagi 4 ta idishni qo'lda ushlab pishirish kabi — ish unumi saqlanadi, lekin joy to'lib qolmaydi.

## 2-Pass Sequential FFmpeg & glibc `malloc_trim(0)` (Zero-Feature-Loss OOM Isolation)
- Bir FFmpeg buyrug'ida 1080p video dekoderi, `boxblur`, `HUD` overlay, `libass` shrift skani, `-loop 1` cover va `loudnorm` ni birga ochish o'rniga 2 ta ketma-ket bosqichga bo'lish hamda OpenCV chiqishida `MALLOC_ARENA_MAX=2` + `malloc_trim(0)` chaqirish natijani 100% bir xil saqlagan holda cho'qqi RAMni keskin tushiradi.
- Analogy: Og'ir yukni ikki marta kichik aravada tashish — manzilga bir xil yuk yetib boradi, lekin ko'prik singanidan saqlab qoladi.

## Disk-Streamed Deep Seek & Thumbnail Episode OCR (`video_verifier.py` + `autopilot_vision_gate.py`)
- Concept: **Direct-to-Disk Chunk Streaming (`22 MB`, `0` RAM `bytearray`) + Post-Opening Seek (`175s, 145s, 120s`) + Optional Cover Thumbnail (`<300 KB`) + `35s` Cascade Deadline** — `chunk_size_mb=15` va `candidate_seconds=[95, 75, 65]` anime openingini (`~90–120s`) oshib o'tolmasdi, `22 MB` ni diskka to'g'ridan-to'g'ri yozish esa RAMni saqlab `175s` gacha kadr oladi; Telegram video thumbnailini (`thumb=-1`) xavfsiz qo'shish ekrandagi `"6 qism"` yozuvlarini o'qiydi, `35s` umumiy deadline esa `503` zanjirida osilib qolishni to'xtatadi.
- Analogy: Og'ir qutini qo'lda ko'tarib yurmasdan (`RAM`) darhol stol ustiga (`disk`) qo'yib `3`-daqiqa sahifasidan ochish, hamda kitob muqovasidagi ("6-qism") yorliqni ham alohida tekshirib ko'rishga o'xshaydi.

## Deficit-Driven Catalog Auto-Balancing
- Concept: **Relative Deficit Priority (`1 - actual_share / target_share`) + Non-Anime Queue Refresh Gate** — Katalog avtopiloti manbalarni ko'r-ko'rona navbatma-navbat (`1/3`) aylantirsa, tez to'ladigan manba (`anitoob`) bazani egallab oladi; jonli bazadagi `published` sonlarga qarab maqsadli ulush (`35% movie / 25% series / 15% dorama / 15% multfilm / 10% anime`) bo'yicha eng katta nisbiy kamomadli toifani birinchi claim qilish va non-anime kategoriya sahifalarini refresh qilish balansni saqlaydi.
- Analogy: Do'kon javoniga mol olib kelganda kuryerni navbatma-navbat emas, avval bo'shab qolgan non va sut rastalarini to'ldirib, faqat ular topilmaganda allaqachon to'lib turgan shirinlik rastasiga qo'shimcha yuk tushirishga o'xshaydi.


## Role-Based Process Isolation & Minimal Worker Health Probe (`run.py`)
- Concept: **Service Role Presets (`SERVICE_ROLE=api_bot|catalog|smm`) + DB-Free Asyncio Health Server** — Bitta Docker konteyner kodini 3 ta mustaqil Render servisiga bo'lganda har bir servis faqat o'z vazifasini import qiladi (RAM va DB pool tejash), `RUN_API=false` bo'lgan Free Web Service lar esa `0.0.0.0:$PORT` da DB-siz `200 OK /health` berib Render port tekshiruvidan o'tadi.
- Analogy: Bitta oshxonada oshpaz, ofitsiant va kuryer bir-biriga urilib yurish o'rniga uchta alohida xonaga o'tishi, va har bir xona eshigida "ichkarida ish ketyapti" degan yengil yashil chiroq (`/health`) yonib turishiga o'xshaydi.

## API Base URL Normalization & Migration Drift Guard (`website` + `admin-panel`)
- Concept: **Single-Source `normalizeApiUrl` (`/api/v1` suffix guard) without stale domain rewrite** — Oldingi migratsiyadan `resolveApiUrl()` ichida qolib ketgan `replace(newUrl, oldUrl)` yangi serverga o'tilganda trafikni o'lik serverga qaytarib yuboradi; `/api/v1` qo'shimchasini kod ichida normallashtirish esa Vercel Env da trailing slash yoki `/api/v1` tushib qolsa ham API chaqiruvlarini himoyalaydi.
- Analogy: Uy ko'chganda pochta bo'limidagi "yangi manzilga kelgan xatni baribir eski uyga burib yubor" degan eski qog'ozni yirtib tashlab, konvertga "ko'cha nomi bo'lsa ham uy raqamini avtomatik qo'sh" qoidasini yozishga o'xshaydi.

## Telegram Bot-Scoped `file_id` Migration & Transient `getFile` Retry (`telegram_client.py`)
- Concept: **Cross-Bot Storage Re-Upload + Stale `file_path` Cache Refresh** — Telegram `file_id` faqat uni yuklagan bot tokeniga bog'langan (`LEGACY_BOT_TOKEN` o'chirilsa eski `file_id` lar `404` beradi); shuning uchun videoni/rasmni yangi `BOT_TOKEN` orqali `STORAGE_CHANNEL_ID` ga qayta yuklab `file_id` larni ko'chirish abadiy yechim beradi, `download_file_bytes` da transient `429`/`5xx` va eskirgan `file_path` keshini avtomatik yangilab qayta urinish esa parallel yuklashdagi tasodifiy `404` ni to'sadi.
- Analogy: Eski kalitga bog'langan pochta qutisidagi barcha suratlarni yangi kalitli qutiga ko'chirib qo'yish va kalit eskirsa avtomatik yangisini olib qayta ochishga o'xshaydi.

## Cgroup Memory Watermark & Byte-Capped LRU Proxy Guard (`quota_budget.py` + `telegram_client.py`)
- Concept: **Container-Aware Memory Admission (`cgroup v2 + /proc/meminfo`) + Byte-Capped LRU & Concurrency Semaphore** — 512 MB konteynerda og'ir FFmpeg/VisionGate boshlashdan oldin `min_free_mb=110` bo'lmasa `malloc_trim` bilan tozalab, yetmasa vazifani OOM crashsiz keyingi tickga surish (`graceful shedding`) hamda poster proksisida `6` ta parallel yuklash chegarasi va `24 MB` LRU kesh saqlash CPU/RAM/API portlashini to'xtatadi.
- Analogy: Yuk mashinasiga yangi tovar ortishdan oldin kuzovda kamida 110 kg bo'sh joy borligini tortib ko'rib, joy yetmasa mashina o'qi sinishidan saqlash uchun keyingi reysga qoldirishga o'xshaydi.

## Bot-First Year Cascade & Deep Rolling Page Cursor (`catalog_worker.py`)
- Concept: **Bot-First Year Cascade (`2026->2023`) + Rolling Page Cursor (`1..25`) + Per-Source Failure Soft-Cooldown (`900s`)** — Mismatched site IDs (`uzmovi.net`) fail silently in `@UzmovieTV_Bot`; querying bots directly by year (`inline_query`) with `DuplicateChecker.refresh_cache()` and genre classification (`_detect_inline_media_type`), rolling past exhausted `1..5` site pages on `asilmedia`, and cooling down any source after `4` consecutive misses prevents starvation and idle failure loops.
- Analogy: Qulfi mos kelmaydigan eski ombor eshigini qayta-qayta taqillatish o'rniga bevosita katalog sotuvchisidan "2026-yilgi yangiliklar bormi?" deb so'rab, boshqa omborning esa birinchi 5 ta emas, 6–25-javonlarini ham ochib ko'rishga o'xshaydi.

## Bot-API Self-Forward Clip Restore Across Split Render Services (`smm.py`)
- Concept: **Stateless `forwardMessage -> getFile -> deleteMessage` Restore without Shared Telethon Session** — When Render B renders clips and stores `clip_storage_message_id` while Render A (`SERVICE_ROLE=api_bot`) serves `/api/v1/smm/jobs/{id}/video` without `SMM_TELEGRAM_STRING_SESSION`, self-forwarding the message inside `STORAGE_CHANNEL_ID` via `BOT_TOKEN` yields `video.file_id` for `<=20 MB` HTTP download and immediately cleans up the temporary copy.
- Analogy: Ikki bo'lim bitta kalitni talashib qolmasligi uchun arxiv xonasidagi hujjatni boshqaruvchi bot o'z nusxa ruxsatnomasi bilan bir soniyaga ko'chirib olib, darhol o'sha vaqtinchalik nusxani yo'q qilishiga o'xshaydi.


## Thread-Offloaded Video Decoding & Duplicate-Extraction Elimination (`video_verifier.py` + `autopilot_vision_gate.py`)
- Concept: **Bounded Thread-Pool Media Decode + Result Reuse & Timeout Cleanup** — Asynchronous `asyncio` loop ichida to'g'ridan-to'g'ri `cv2.VideoCapture` ochish va bir xil fayl uchun `1-QADAM` hamda `3-QADAM` da ikki marta partial stream tortish 20 daqiqalik `TimeoutError` va `in_progress` osilib qolishiga olib keladi; yuklab olishni vaqt chegarasi (`45s`) bilan cheklash, `cv2` ni `asyncio.to_thread` da `25s` timeout bilan bajarish, `1-QADAM` kadrlarini Vision Gate da qayta ishlatish va `TimeoutError` da item statusini `queued` ga qaytarish quvurni qotishdan saqlaydi.
- Analogy: Yuk mashinasi omborga kirishda hujjatlarni bir marta tekshirib o'tgandan keyin, ichki eshikda yana 20 daqiqa boshqatdan tushirib sanamaslik va darvoza yopilib qolsa yukni yo'l o'rtasida tashlab ketmay navbatga qaytarishga o'xshaydi.

## Task-Reentrant Async Media Lock & 512KB-Aligned `moov` Tail (`quota_budget.py` + `video_verifier.py`)
- Concept: **Task-Reentrant Async Lock (`_ReentrantAsyncLock`) + Telethon Chunk Alignment (`// 524288`)** — `catalog_worker` tashqarisida olingan oddiy `asyncio.Lock` ichida `verify_autopilot_media_vision` yana shu qulfni chaqirsa, bitta `asyncio.Task` o'z-o'zini bloklab deadlock bo'ladi; joriy task egasi va kirish chuqurligini (`_owner`, `_depth`) kuzatuvchi reentrant qulf faqat boshqa tasklarni (`smm_worker`) kutdirib, ichki Vision chaqiruvini o'tkazadi, `8 MB` tail offsetini `524288` ga tekislash esa Telethon'dan `moov` atomni buzmay oladi.
- Analogy: Xona kalitini cho'ntagida olib kirgan usta xona ichidagi shkafni ochish uchun tashqaridagi eshik qulfini qayta kutib turmasligi — kalit faqat boshqa ustalar uchun yopiq, bir ustaning o'zi ichkarida ham bemalol ishlayverishi kerak.

## Null-Safe `release_year DESC` Ordering & Single-Source Sorting (`query_filters.py` + `catalogIsolationHelpers.mjs`)
- Concept: **Null-Safe Release-Year Default Ordering (`COALESCE(NULLIF(release_year, 0), 0) DESC`) without Duplicated Sorters** — PostgreSQL da oddiy `release_year DESC` `NULL` qiymatlarni eng tepaga chiqarib yuboradi va har bir repo/sahifada alohida `.sort(...)` yozish sahifalararo tartibni buzadi; `query_filters.py:build_catalog_order_by` va `catalogIsolationHelpers.mjs:sortCombinedCatalogItems` yagona qoida bilan yangi yilni eng yuqoriga, `0`/`NULL` yillarni pastga qo'yadi.
- Analogy: Kutubxona javonida kitoblarni oxirgi kelgan kuni bo'yicha emas, nashr yili bo'yicha (2026 -> 2025 -> 2024) terib chiqish, yili yozilmagan kitoblarni esa birinchi qatorga emas, oxirgi tokchaga qo'yishga o'xshaydi.

## Bounded Prefix Frame Extraction & Attempts-Fair Queue Claim (`video_verifier.py` + `ingest_service.py`)
- Concept: **Prefix-Bounded Seek Selection (`_select_candidate_seconds`) + Progressive `24 MB` Extension + `attempts ASC` Queue Fairness** — Partial MP4 fayllarda yuklangan `12 MB` dan tashqaridagi (`175s..65s`) sekundlarga seek qilish FFmpeg da 25s timeout keltiradi; yuklangan qamrov ichida boshlash, `0` kadr bo'lsa `written_bytes` dan `24 MB` gacha davom ettirish va `claim_next` da `(priority DESC, attempts ASC, id ASC)` ishlatish bitta qiyin fayl butun navbatni och qoldirishining oldini oladi.
- Analogy: 120 betlik kitobning faqat dastlabki 10 betini ochib o'tirib "110-betni ko'rsat" deb vaqtni yo'qotish o'rniga avval o'sha 10 betdan rasm qidirish, topilmasa yana 10 bet varaqlash va navbatdagi boshqa kitoblarni ham kutib turgan odamlarga berib turishga o'xshaydi.

## Capped Quality Ladder, DB-Persistent Flood Cooldown & Anime Over-Cap Guard (`telethon_moderator_pipeline.py` + `catalog_worker.py`)
- Concept: **Pre-Click Size Filtering (`_parse_button_size_mb`) + `prefer_max_rank=720` + DB Cooldown Hydration (`_hydrate_source_cooldowns_from_db`)** — `@asilmediabot` da avval `1080p` bosib `>1980 MB` bo'lgach `720p` ga tushish 1 ta kinoga 2 ta kunlik kvota yeydi, RAM ichidagi cooldown esa Render restartida o'chib bir xil elementni (`Dovud`) 9 marta qayta uradi; `720p -> 480p -> 360p` tartibi, tugma hajmini bosishdan oldin tekshirish, DB `reason + updated_at` dan cooldown tiklash va `anime > 1.5x` targetda `anitoob` fallbackini yopish har bir manbani muvozanatli ushlab turadi.
- Analogy: Kuniga 30 ta non beradigan novvoyxonada har safar avval katta patirdan olib "xaltaga sig'mas ekan" deb keyin o'rtachasini olish (2 ta hisoblanadi!) o'rniga darhol o'rtacha nonni olish va novvoyxona yopilgan bo'lsa eshik yozuvini daftarga yozib qo'yib elektr o'chib yonsa ham qayta taqillatmaslikka o'xshaydi.


## SMM Unposted Catalog Backfill (`smm_worker.py` + `smm.py`)
- Concept: **Idempotent Bulk Queue Backfill (`enqueue_unposted_catalog_jobs`) Decoupled from `daily_limit` Buffer** — `run_smm_worker_tick` dagi `auto_pick_catalog_movie` faqat `buffered < daily_limit` (`3`) gacha ishlaydi, shuning uchun `6` ta `scheduled` klip turganda qolgan `43` kino va `121` serial navbatga kirmay qoladi; alohida backfill funksiyasi mavjud `movie_code`/`media_id` larni chetlab chiqmagan barcha nashr qilingan media va `paused` ishlarni `status='generating'` qilib navbatga qo'yadi.
- Analogy: Do'kon kuniga faqat 3 ta buyurtma yetkazib bersa ham, omborda tayyor turgan barcha 164 ta mahsulotni "yetkazish ro'yxatiga" yozib qo'yib qadoqlayverish (kutib o'tirmaslik) ga o'xshaydi.


## Unbound Helper Scope in Inline Fallback & Pre-Topic Vision Gate (`telethon_moderator_pipeline.py`)
- Concept: **Pre-Topic Fail-Closed Vision Verification & Unconditional Reply Predicate Scope** — Predicate (`has_uzmovie_reply`) `if clean_code.isdigit():` ichida aniqlansa nom/inline fallback `UnboundLocalError` bilan qulaydi; `run_anitoob_anime` da Vision Gate ni Topic ochib video yuklagandan keyin emas, balki `AUTO_TOPIC_CHAT_ID` dan oldin ishlatish noto'g'ri kontent (`Saitama` vs `JJK 0`) guruhni ifloslashining oldini oladi.
- Analogy: Xatni konvertga solib, marka yopishtirib, pochta qutisiga tashlagandan keyin "ichida boshqa hujjat ekan" deb tekshirish o'rniga pochtaga tashlamasdan oldin konvert og'zida tekshirib ko'rishga o'xshaydi.

## Fail-Closed Vision Ad Screening & PTS-Scaled Audio-First Subtitles (`smm_scene_scorer.py` + `smm_pipeline.py` + `smm_clipper.py`)
- Concept: **Fail-Closed Safety Screening + Audio-First PTS-Aligned Subtitling** — Vision API `ReadTimeout` paytida `is_clean=True` qaytarish yoki burchak `blur_boxes` borligi sabab `has_ad_banner=True` ni o'tkazib yuborish qimor bannerli (#75) kliplarni chiqarib yuboradi, OpenSubtitles (`effective_dur / srt_end_sec`) ni dublyaj audiosidan oldin qo'yish va `.ass` vaqtini `setpts=0.98*(PTS-STARTPTS)` ga ko'paytirmaslik esa subtitrlarni siljitadi.
- Analogy: Qorovul uxlab qolsa darvozani ochiq qoldirmasdan yopiq saqlash (fail-closed) va qo'shiqchi ovozini begona tarjima qog'ozidan emas, to'g'ridan-to'g'ri studiya mikrofonidan tezlik sozlagichi (`0.98x`) bilan baravar yozib olishga o'xshaydi.

## Clean Auto-AI Recut & Telegram Callback Parity (`smm.py` + `smm_admin.py` + `admin-panel/app/smm/page.tsx`)
- Concept: **Shared State-Reset Recut Helper (`_apply_recut`) + Multi-Channel Parity (Admin UI & Telegram)** — Qayta kesishda faqat `status='generating'` emas, balki `start_sec=0.0`, `clip_path=None`, `clip_storage_message_id=None`, `scheduled_at=None` tozalanmasa worker yana eski kadr/video bilan ishlaydi; umumiy helper admin JWT va Telegram Bot endpointlarida bir xil xavfsiz resetni ta'minlaydi.
- Analogy: Gazeta sahifasida rasm xato chiqsa ustiga "qayta bos" yorlig'i yopishtirish bilan cheklanmay, eski qolip va taymerni ham olib tashlab fotografa "boshqa toza joydan qaytadan surat ol" deb buyruq berishga o'xshaydi.

## Canonical Section Routing & Shared Carousel Controls (`catalogIsolationHelpers.mjs` + `HomeCarouselRow.tsx`)
- Concept: **Canonical Section Resolver (`resolveDynamicPageHref`) & Redirect Parity** — Bosh sahifa karuseli va `CatalogTypeNav` `/p/anime` kabi eski dinamik slugga link berib tursa, foydalanuvchi headerdagi `/anime`, `/doramas`, `/cartoons` sahifalaridan farqli eski UI ga tushib qoladi; yagona resolver + `/p/[slug]` redirecti barcha kirish nuqtalarini birlashtiradi.
- Analogy: Yangi ochilgan asosiy zalga boshqa eshiklardan to'g'ri yo'l qo'yilib, foyedagi ko'rsatkich eski ombor eshigiga qarab qolsa, barcha yo'l belgilarini yangi zal eshigiga burib qo'yishga o'xshaydi.

## ITV Bento Marquee Restoration (`MediaMarqueeSection.tsx` + `globals.css`)
- Concept: **Explicit Grid Track Bento Modules & CSS Suppression Hygiene** — `globals.css` dagi `body.pure-minimal section:has(.animate-marquee-left) { display: none !important; }` qoidasi komponentni DOM dan yashirib qo'ygan edi; `grid-rows-3` bilan qator balandliklarini aniq berish `row-span-2 col-span-2` bento kataklarining bo'yi `0` bo'lib qolishini oldini oladi.
- Analogy: Do'kon vitrinasi tayyor bo'lsa ham oldiga qora parda (`display: none`) tortib qo'yilganiga o'xshaydi — pardani olib, javonlarni katta-kichik shisha tokchalarga aniq o'lcham bilan terish kerak.

## Full-Screen Gambling Ad Self-Critic & Vision List Aggregation (`smm_scene_scorer.py` + `smm_pipeline.py`)
- Concept: **Fail-Closed Post-Render Critic + Multi-Frame JSON Array Aggregation** — Vision modeli barcha kadrlar bo'yicha ro'yxat (`[f0, f1, ...]`) qaytarganda faqat `[0]` kadrni olish birinchi 5 soniyasi toza, qolgani Mostbet bo'lgan klipni o'tkazib yuboradi; Self-Critic (`evaluate_rendered_clip_quality`) `unsafe` qaytarganda qayta urinish muvaffaqiyatsiz bo'lsa ham eski MP4 ni o'chirmaslik esa xavfli videoni chiqarib yuboradi.
- Analogy: Ovqat tayyor bo'lgandan keyin laboratoriya zahar topsa va boshqa qozondan toza porsiya chiqmasa, "mayli, birinchi zaharli ovqatni tarqataveramiz" deb yubormasdan o'sha zahotiyoq to'kib tashlashga o'xshaydi.

## Rubric Priority Over Queued Scene Generation (`smm_worker.py`)
- Concept: **Prime-Slot Priority Preemption Within Daily Budget** — `buffered >= daily_limit` (107 ta eski `scene`) va `generating` dagi katalog `scene` navbati `if not gen_job` sharti bilan kunlik ovozli rubrikalar (`tavsiya`, `bilasizmi`, `yangiliklar`, `kadr_ortida`) ni och qoldirib, faqat rubrika qabul qiladigan Instagram kanalini to'xtatib qo'yadi.
- Analogy: Oshxonada kechagi `107` ta oddiy non qotib turgani va pechda yana `4` ta oddiy non navbatda turgani uchun bugungi buyurtma qilingan maxsus issiq somsa (`rubrika`) ni umuman pishirmay qo'yishga o'xshaydi.

## Rubric Candidate Pool Two-Tier Exclusion (`smm_rubric_planner.py`)
- Concept: **Mode-Scoped History Exclusion (`clip_mode != 'scene'`) vs Global Exclusion** — Katalogdagi barcha SFW filmlar avval `scene` rolikiga navbatga qo'yilganda, `pick_rubric_media` umuman `smm_clip_jobs` ga kirmagan filmlarni qidirsa `0` ta nomzod qoladi va ovozli rubrika chiqishi abadiy to'xtaydi; Tier 2 da faqat avval rubrika qilinmagan (`clip_mode != 'scene'`) va hozir faol navbatda turmagan filmlarni ochish barcha xavfsiz yuqori reytingli filmlarni rubrika uchun qayta ochadi.
- Analogy: Gazeta uchun maxsus tahliliy maqola yozadigan muallifga "avval qisqa treyleri chiqqan hech bir film haqida maqola yozma" deyilsa, barcha yangi filmlarning treyleri chiqib bo'lgani uchun gazeta bo'sh qolishiga o'xshaydi.

## Selective GZip, Concurrent Bot Checks & Cached Home Bundle (`main.py` + `subscription_check.py` + `pages.py`)
- Concept: **BFF Home Bundle + Selective Compression + Async Fan-Out Parallelization** — Sahifa SSR dagi `20–30` ta alohida API chaqiruvini bitta keshlangan `/pages/home-bundle` ga birlashtirish, JSON ni `GZip` bilan siqib (`jpeg/mp4` binary marshrutlarini chetlab) uzatish hamda botda majburiy kanallarni `asyncio.gather` bilan parallel tekshirish tarmoq kutish vaqtini ko'p karra qisqartiradi.
- Analogy: Do'konga `25` marta bittadan non olib kelishga qatnash o'rniga hammasini bitta qutiga solib siqib olib kelish va uchta eshik qulfini ketma-ket emas, bir vaqtda tekshirishga o'xshaydi.

## Single-Flight Stale-While-Revalidate & Negative Lookup Caching (`pages.py` + `collections.py` + `movies.py`)
- Concept: **Single-Flight Coalescing + Stale-While-Revalidate (SWR) + Negative Caching** — Kesh muddati tugaganda foydalanuvchini `23s` kutdirmaslik uchun eski nusxani darhol qaytarib fonda 1 ta `asyncio.Lock` bilan yangilash (cache stampede himoyasi) hamda topilmagan franshiza (`404`) javoblarini ham qisqa TTL bilan keshlash DB yukini keskin kamaytiradi.
- Analogy: Gazeta do'konida yangi son chop etilayotganda xaridorni eshikda 20 daqiqa kutdirmasdan kechagi sonni berib yuborib orqa xonada bitta nusxani yangilab qo'yishga va "bu jurnal yo'q" degan javobni eslab qolib har safar omborga yugurmaslikka o'xshaydi.

## Startup Cache Pre-Warm & Client Prop Projection (`main.py` + `pages.py` + `page.tsx`)
- Concept: **Background Lifespan Pre-Warming + RSC Prop Projection** — Konteyner uyg'onganida fonda `home-bundle` ni oldindan isitib qo'yish va Next.js Server Component dan Client Component larga faqat o'sha komponent o'qiydigan minimal maydonlarni uzatish birinchi foydalanuvchi kutishini va RSC HTML hajmini keskin qisqartiradi.
- Analogy: Restoran eshik ochilishidan oldin oshxonada asosiy sho'rvani pishirib tayyorlab qo'yish va har bir mehmon stoliga butun omborni emas, faqat buyurtma qilingan taomni olib chiqishga o'xshaydi.

## Lightweight Middleware Projection & Non-Blocking Side Effects (`users.py` + `browsing.py` + `movie_sender.py`)
- Concept: **Query Projection (`/ban-status`) + Immediate Callback Ack + Async Side-Effect Offload** — Har so'rovda ishlaydigan middleware ga 8 ta jadvaldan profil yig'adigan `/summary` o'rniga bitta boolean ustun qaytaruvchi `/ban-status` berish va video yuborilgandan keyingi watch-history yozishni fonga chiqarish bot kutishini yo'qotadi.
- Analogy: Do'kon qo'riqchisidan "bu kishiga kirish mumkinmi?" deb so'raganda mijozning 5 yillik barcha xarid cheklarini arxivdan ko'tarib kelmasdan faqat qora ro'yxat varag'iga qarab qo'yish va hisobchi daftarini xaridor eshikdan chiqqandan keyin to'ldirishga o'xshaydi.

## Single-Instance In-Memory Throttling & Dead SSR Fetch Pruning (`throttling.py` + `layout.tsx`)
- Concept: **Single-Process In-Memory Rate Limiting + Dead Prop/Fetch Pruning** — `BotInstanceLock` faqat bitta bot jarayonini kafolatlaganda har bir tugma bosishda tashqi Redis ga chiqish o'rniga local xotirada cheklash `0.01ms` da ishlaydi; `RootLayout` dan ishlatilmagan `fetchApi("/pages")` ni olib tashlash esa butun sayt bo'ylab bitta ortiqcha server so'rovini yo'qotadi.
- Analogy: Bitta eshikli xonada kirgan odamlarni sanash uchun har safar uzoqdagi markaziy arxivga qo'ng'iroq qilmasdan eshik yonidagi daftariga belgi qo'yib qo'yish va keraksiz pochta qutisini olib tashlashga o'xshaydi.

## Hybrid Catalog Cleanup, Cross-Source Unblocking & Bot API 48h Ceiling
- Concept: **Cascade Purge (`DB + Topic + SMM + Cache`) + `cross_source_conflict` Re-Queueing & Telegram Bot 48h `deleteMessage` Limit** — Eski `uzmovi` stublarini bazadan va `deleteForumTopic` orqali Telegramdan ildizi bilan o'chirmasdan yangi `anitoob`/`asilmedia` elementlarini qayta navbatga qo'yish `cross_source_conflict` qulfini yechmaydi; shuningdek Bot API `deleteForumTopic` barcha yoshdagi topikni o'chira olsa-da, `deleteMessage` 48 soatdan eski Storage xabarlarida `HTTP 400` qaytaradi (ular uchun alohida Userbot oynasi kerak).
- Analogy: Eski buzilgan do'kon javonini (`topic`) butunlay ko'chirib tashlab yangi ta'minotchiga (`anitoob`) eshik ochishga o'xshaydi — lekin arxiv omboridagi 2 kundan eski qutilarni qo'riqchi (`Bot API`) emas, faqat ombor egasi (`Userbot`) olib chiqa oladi.

## Bidirectional Genre Guard (`dorama != Animation`) & `tmdb_genre_ids` Wiring
- Concept: **Symmetric Media-Type Rejection (`dorama` vs `16:Animation`) + Language-Aware Cartoon/Anime Split** — `score_tmdb_candidate` faqat anime uchun live-action ni rad etib, dorama uchun `Animation (16)` ni bloklamasa *Orol* (`asilmedia`) kabi koreys doramasi yapon *ISLAND* animesiga bog'lanib qoladi; shuningdek `smart_enricher.py` dan `tmdb_genre_ids` va `original_language` ni uzatish `Anime (2)` bilan `Animatsiya (22)` ning qayta aralashishini to'sadi.
- Analogy: Dorixonada bolalar siropini kattalar dorisidan ajratishda faqat bir tarafga qulf qo'ymay, ikkala javonni ham ikki tomonlama kalit bilan ajratib qo'yishga o'xshaydi.


## Deterministic SSR-Safe CSS Atmosphere & Hardware-Gated Motion
- Faslona/bayramona effektlarda `Math.random()` o'rniga deterministik konfiguratsiya va faqat GPU `transform`/`opacity` animatsiyalaridan foydalanib, `html.low-end-device` va `prefers-reduced-motion` da ularni o'chirish SSR hydration xatosi hamda kuchsiz telefonlardagi qotishni oldini oladi.
- Analogy: Yangi yil chiroqlarini uy devorini buzmasdan rozetkaga ulash va elektr quvvati pasayganda avtomatik o'chadigan saqlagich qo'yish — chiroyli ko'rinadi, lekin uy tizimini hech qachon ishdan chiqarmaydi.

## Markdown-Safe Code Extraction & In-Place Card Resolution (`telethon_moderator_pipeline.py`)
- Concept: **Raw-Text/Markdown Code Parsing & In-Place Edit Re-Fetch** — Telethon sukut bo'yicha `parse_mode=markdown` da `<code>460</code>` ni `` `460` `` qilib beradi va oddiy `kodi:\s*(\d+)` regexini sindiradi; shuningdek `[Ko'rish]` tugmasi bosilganda yangi xabar o'rniga eski xabar *in-place edit* (`get_messages(ids=card.id)`) bo'lgani uchun ham `poll_new_messages`, ham `get_messages` birgalikda tekshirilishi hamda topilgan `bot_code` serial handoffi uchun `item.payload` ga yozilishi shart.
- Analogy: Kitob raqami qo'shtirnoqqa olingani uchun kuryer raqamni ko'rmay qolishi va do'kon peshtaxtasi yangi oyna ochmasdan o'zini o'zgartirganida faqat bo'sh joyga qarab turib mijozga "bu yerda hech narsa yo'q" deyishiga o'xshaydi.

## Non-Numeric Inline Routing & Alias Ordering (`franchise_canon.py`, `ingest_items`)
- Concept: **Semantic Non-Digit ID (`uzmovi_inline_curated_<id>`) & Specific-First Alias Ordering** — Sayt ID'sini (`6122`) to'g'ridan-to'g'ri raqam sifatida Telegram botga yuborish botdagi boshqa film kodi bilan to'qnashishi mumkin; `tg_inline://` uchun harfsiz `source_id` ishlatilganda bot faqat nom bilan qidiradi. Shuningdek `find_canon_match` da substring tekshiruv sabab `Muzyurak 1` kabi qisqa aliaslar `"Muzyurak 2"` ni yutib yubormasligi shart.
- Analogy: Omborda mahsulot kodi boshqa bo'lim raqami bilan adashmasligi uchun qog'ozga raqam emas, aniq nomli buyurtma yozib yuborishga va javonda "1-qism" yorlig'ini "2-qism" dan keyin tekshirishga o'xshaydi.

## Zero-Lock Multi-Part Movie Translations (`movie_translations.part_number` + TMDb TV Guard)
- Concept: **Nullable Part Extension & Donor-TMDb Cross-Check** — Bitta katta kinoning `1-qism / 2-qism` bo'laklarini alohida jadvalsiz mavjud `movie_translations` (`part_number INTEGER NULL`) ustuni orqali saqlash eski serverlar bilan 100% mos keladi; ammo `run_single_movie` tugmalar soni (`2..6`) dan keyin TMDb turini (`tv` vs `movie`) tekshirmasa, qisqa mini-seriallar ham noto'g'ri kino bo'lib ketishi mumkin.
- Analogy: Kitobning 1-jild va 2-jildini bitta javon kartochkasi ostiga raqamlab qo'yishga o'xshaydi — yangi javon qurmasdan mavjud katalog ichida har ikki qism tartib bilan chiqadi.

## Widget Origin Allowlist & Env Secret Isolation
- Tashqi vidjet (`iframe`) manzillarini qat'iy domen ro'yxati (`isSafeTapsWidgetUrl`) bilan tekshirish begona skriptlar qo'shilishini bloklaydi, `?token=` kabi kalitlarni esa git kodida emas, faqat `.env.local` yoki Admin Panelda saqlash xavfsizlikni ta'minlaydi.
- Analogy: Do'konga faqat bankning muhrlangan rasmiy kassa terminalini qo'yish va terminal kalitini peshtaxtaga yozib qo'ymasdan seyfdan berish kabi — xaridor bemalol to'lov qiladi, lekin begona qurilma ulana olmaydi.


## Bot API Forward-to-Copy File-ID Extraction
- Concept: **Server-Side Forward+Copy Bridge (`BOT_TOKEN`)** — Bot API da `copyMessage` faqat `message_id` qaytarib `file_id` bermaydi, Userbot esa `2 GB` dan katta (`2.7 GB`) faylni yuklay olmaydi; vaqtincha `forwardMessage` bilan `BOT_TOKEN` ga yaroqli `file_id` ni olib, darhol toza `copyMessage` yuborish va vaqtinchalik forwardni o'chirish har qanday hajmdagi tayyor Telegram videosini zero-upload indekslaydi.
- Analogy: Omborchi yuk mashinasidagi tayyor qutini qayta qadoqlab tushirmasdan, shtrix-kod skaneriga bir soniya tutib kodni yozib olgach, toza yorliq bilan javonga qo'yishi.


## Topic-Scoped Notification Bus (`message_thread_id` Routing)
- Concept: **Topic-Scoped Alert & Preview Bus** — Worker/SMM/shikoyat xabarlari hamda `SEMI_AUTO` tasdiq kliplarini admin shaxsiy DM'iga (`ADMIN_TELEGRAM_ID`) emas, yagona superguruh (`AUTO_TOPIC_CHAT_ID`) ichidagi alohida `message_thread_id` topiklariga (`smm cliplar=10000`, `Botdagi Hatolar=13514`, `posterlar=9998`) yo'naltirish shaxsiy chatni shovqindan tozalaydi va har bir jarayonni o'z mavzusida saqlaydi.
- Analogy: Barcha xodimlar hisobot va nosozlik xatlarini boshliqning shaxsiy SMS raqamiga emas, ofisdagi maxsus "SMM bo'limi" va "Texnik xatolar" qutilariga tashlashi.


## Pre-Flight Quota Gate & Reverse-Year Drain (`2026 -> 2025`)
- Concept: **Pre-Flight Quota Gate + Single-Video Active-Year Claiming** — Kunlik `30` video limitli `@asilmediabot` da sifat tugmasini bosishdan *oldin* `card_msg` + `enrich_movie_smart` + `dup_checker` orqali TMDb/dublikat/axlat (`CAMRip`/`Treyler`) ni to‘sish hamda `get_highest_queued_year` (`2026 -> 2025`) ichida yakka filmlarni seriallardan oldin olish limit isrofini nolga tushiradi.
- Analogy: Kuniga atigi `30` ta chipta beriladigan poezdga avval hujjati aniq va manzili to‘g‘ri eng yangi (`2026`) yo‘lovchilarni chiqarish — chiptani manzilsiz yo‘lovchiga berib kuydirmaslik.


## Supergroup Middleware Isolation & Bogus Future-Year Clamp
- Concept: **Private-Only Subscription Gate & Calendar Year Bound (`year <= current + 1`)** — Majburiy kanal obunasi (`SubscriptionMiddleware`) faqat shaxsiy (`private`) bot chatiga qo‘llanilishi kerak, aks holda superguruh topikidagi anonim admin videolari `auto_index` ga yetmaydi; kaskadli yil tanlashda esa `"2046"` kabi film nomidan xato ajralgan yilni `current_year + 1` bilan cheklamaslik barcha `2026` navbatini to‘xtatib qo‘yadi.
- Analogy: Do‘kon kirishidagi chipta nazoratchisini orqa yuk eshigiga qo‘ymaslik (yuk mashinalarini ushlab qolmasligi uchun) va omborda "2046" deb nomlangan eski kitobni "2046-yilgi yangi kitob" deb eng tepaga chiqarib qo‘ymaslik.


## Entity-Safe 1024-Char Media Caption Truncation (`format_movie_video_caption`)
- Concept: **Pre-Escape Budgeted Caption Truncation (`<= 1000` chars)** — `info_sender.py` rasm captionini `1000` belgida cheklasa ham, `movie_sender.py` va `translation_callback.py` video yuborishda uzun (`1120+` belgi) tavsifni cheklamagani uchun `send_video` ham, `copy_message` ham Telegram'ning `1024` belgilik limitidan yiqiladi; raw matnni `html.escape` byudjeti bilan kesish hech qachon `<b>` yoki `&amp;` tegini bo‘lib qo‘ymaydi.
- Analogy: Posilka qutisiga sig‘adigan qilib etiketkani matn bo‘yicha oldindan qisqartirib yopishtirish — aks holda posilka ichidagi mahsulot (`3.3 GB` video) butunlay jo‘natilmay qaytib keladi.


## Sentinel Default Elimination & Post-Commit Reply Isolation
- Concept: **Nullable Form Defaults & Post-Commit Reply Isolation** — Qo‘lda qo‘shilgan media formasida noma’lum davomiylikka `120` kabi soxta default bermasdan `null` saqlash hamda bazaga muvaffaqiyatli yozilgandan keyingi Telegram javob xatini (`_send_indexed_reply`) bog‘lash xato tutqichidan ajratish yolg‘on rad etish va yolg‘on xatolik xabarlarining oldini oladi.
- Analogy: Shifokor bo‘yi o‘lchanmagan bemor varaqasiga sukut bo‘yicha `175 sm` yozib qo‘ymaydi, kassa cheki muvaffaqiyatli kesilgandan keyin printer qog‘ozi tiqilib qolsa esa "to‘lov bekor qilindi" deb xato chiqarmaydi.


## Asyncpg Naive/Aware Datetime Parity & Bounded Hydration Budget
- Concept: **Column-Matched UTC Naive Bound & Flush-Scoped Probe Budget** — PostgreSQL'da `TIMESTAMP WITHOUT TIME ZONE` (`movies.updated_at`, `series.updated_at`) ustunlariga `tzinfo=timezone.utc` li `datetime` yuborilganda `asyncpg` mijoz tomonida `DataError` (`can't subtract offset-naive and offset-aware datetimes`) chiqaradi (SQLite testlari esa buni o'tkazib yuboradi); shuningdek paketli dayjest flushida Storage tekshiruvini (`CHANNEL_DIGEST_HYDRATE_LIMIT`) byudjetlash yuzlab eski qismlar birdan Telegram API (`429`) limitini urishini to'xtatadi.
- Analogy: Devordagi oddiy soat (tzsiz) bilan GMT soatni to'g'ridan-to'g'ri ayirib bo'lmagani kabi, PostgreSQL ustuniga mos soat formati (`replace(tzinfo=None)`) beriladi va ombor ro'yxatini chiqarishda bir yurishda hamma `300` ta qutini emas, faqat byudjetdagi `10` tasini ochib ko'riladi.


## Double SWR Cache Staleness & Cursor-Based Channel Parsing
- Concept: **Zero-Stale Frontend Fetch (`cache: "no-store"`) + Cascaded `cache:pages:*` Invalidation + Dual-Cursor Telethon Channel Scanner** — Next.js `fetchApi` dagi `next: { revalidate: 60 }` va backend `/pages/home-bundle` ichida `cache:pages:*` ning mutatsiyalarda tozalanmasligi foydalanuvchini yangiliklarni ko‘rish uchun sahifani `1` marta yangilashga majbur qiladi; Telegram kanallaridan universal parse qilishda esa `newest_message_id` (yangi postlar) va `oldest_message_id` (arxiv) kursorlari hamda `noforwards` tekshiruvi yuklab olmasdan xavfsiz forward olishni ta'minlaydi.
- Analogy: Do‘kon oynasidagi "Bugungi yangi mollar" taxtasini kechagi suratda qoldirib, faqat ikkinchi marta kirgan xaridorga yangisini ko‘rsatish o‘rniga, omborga har yangi tovar tushganda oynadagi taxtani darhol yangilab qo‘yish.


## Presentation-Layer Decoupling (Public UI vs Internal Metadata)
- Concept: **Presentation-Layer Decoupling** — Ma'lumotlar bazasi va scraper izolyatsiyasida zarur bo'lgan texnik maydonlarni (`source_type`, `custom_source_name`) o'chirmasdan, faqat foydalanuvchi ko'radigan taqdimot qatlamidan (Bot caption va Vebsayt UI badge) olib tashlash tashqi brending sizishini to'xtatib, admin/moder boshqaruvini saqlab qoladi.
- Analogy: Restoran oshxonasida mahsulot qutisida qaysi yetkazib beruvchidan kelgani yozib qo'yiladi, lekin mijoz dasturxoniga qo'yiladigan taomdan begona ombor yorlig'i olib tashlanadi.



## Batch-Flushed DB Reservation & Pre-Storage Gate
- Concept: **Single-Flush Batching + Non-Mutating Dry Pre-Check (`check_only=true`)** — Loop ichida har bir qator uchun alohida `flush()` qilish o'rniga barcha yangi qismlarni bitta `flush()` da yuborish tarmoq kechikishini `N` barobar kamaytiradi; videoni Storage kanalga ko'chirishdan oldin `check_only=true` bilan davomiylikni tekshirish esa rad etiladigan yetim fayllarni oldindan to'xtatadi.
- Analogy: Kassaga 10 ta mahsulotni bittadan olib borib alohida chek urdirish (`10` marta navbat) o'rniga bitta savatda bir martada o'tkazish va posilkani omborga joylashdan oldin og'irligi qoidaga mosligini eshik oldidayoq o'lchab ko'rish.

## HTTP Byte-Range Passthrough Streaming
- Concept: **HTTP Byte-Range (`206 Partial Content`) Passthrough** — Videoni VPS diskiga saqlamasdan, Telegramdagi fayldan faqat tomoshabin so'ragan `1 MiB` bo'laklarni RAM orqali brauzerga uzatish usuli (katta disk o'rniga asosan tarmoq trafigi sarflanadi).
- Analogy: Butun kitobni nusxa ko'chirib javonda saqlamasdan, o'quvchi aynan ochib o'qiyotgan sahifasini ombordan shu zahoti uzatib berishga o'xshaydi.


## Decoupled Discovery Timer & Idempotent Multi-Feed Upsert
- Concept: **Decoupled Discovery Timer + Idempotent Feed Upsert** — `catalog_worker.py` ichida `next_discovery_at` taymerini `next_catalog_at` (flood cooldown) dan ajratib qo'yish bir manbadagi pauza butun kashfiyotni to'xtatmasligini ta'minlaydi; `harvest_tmdb_feeds()` esa mavjud `seed_candidates.status` ni buzmasdan `discovery_meta["feeds"]` ro'yxatini to'ldiradi.
- Analogy: Yuk mashinasi tirbandlikda turgan paytda ham buyurtmalar bo'limi yangi talablar ro'yxatini tuzishda davom etishi va allaqachon navbatda turgan buyurtmani boshqatdan bekor qilib yozmasligi.


## Two-Tier Runtime Gate (Manual 25% vs Scraper 10–30% Vision Fallback)
- Concept: **Context-Aware Runtime Tolerance + Strict Vision Fallback** — Qo‘lda topicga yuklanadigan kinolarda 25fps/TV dublyajlar uchun `25%` tolerantlik (`<45m` treyler himoyasi bilan), avtomat manbalarda esa `10%–30%` (`>=50m`, `>=65%` runtime) oralig‘ini Vision `strict_identity=True` tasdig‘idan o‘tkazib qabul qilish kesilgan dublyajlarni o‘tkazib, noto‘g‘ri TMDb (`5–14m`) xatolarini bloklab qoladi.
- Analogy: Qo‘lda keltirilgan yuk qutisida kichik og‘irlik farqiga (15–20%) ruxsat beriladi, avtomatik lentadagi shubhali qutini esa chiqindiga otmay, skanerdan (`Vision`) o‘tkazib ichida haqiqatan o‘sha tovar borligi tasdiqlansagina qabul qilinadi.

## Spoken-Weighted Alignment & Multimodal Audio-First ASR
- Subtitr vaqtini ekrandagi qisqa yozuv (`"Kod: 53 06."`) emas, aynan aytilgan uzun jumla (`"To'liq film botimizda. Kod: ellik uch, nol olti."`) bo'yicha hisoblash va o'zbekcha dublyajni vositachi Whisper'siz to'g'ridan-to'g'ri audio tushunuvchi modelga (`gemini-flash-lite-latest`) berish gallyutsinatsiya va siljishni yo'qotadi.
- Analogy: Qo'shiq matnini qisqartirilgan sarlavha uzunligiga qarab emas, xonanda aynan kuylagan barcha so'zlarga qarab taqsimlash va xorijlik tarjimonga emas, o'zbek tilini biladigan tinglovchiga eshittirish.


## EOF `moov` Thumbnail Fallback & Trusted-Topic Fail-Open
- Concept: **Thumbnail-Assisted Vision Fallback + Trusted-Topic Fail-Open** — Katta MP4 fayl boshida `moov` mundarijasi bo'lmaganda (`frames=[]`) Telegram video muqovasi (`thumb_b64`) orqali Vision tekshiruvi o'tkazish va tasdiqlangan serial forum topic'ini tiklashda (`_restore_one_topic_episode`) faqat texnik `vision_unavailable:` da davom etib, haqiqiy `Vision Mismatch` ni baribir bloklash.
- Analogy: Qalin kitobning sahifalari yopiq bo'lsa, muqovadagi rasmga qarab tekshirish; allaqachon saralangan maxsus tokchadan kitob ko'chirayotganda esa skaner qotib qolsa texnik sababdan ishni to'xtatmasdan, faqat boshqa muallif kitobi chiqsa qaytarish.

## Channel Context Injection & Deadlock-Free Peek Cursor
- Concept: **Prompt Context Injection + Zero-Forward Cursor Advance** — Telegram donor postlari ichida davlat/tur yozilmaganda `Kanal: <donor.title>` prefiksini Gemini'ga uzatish original nom aniqligini keskin oshiradi; `peeked` backfill `0` yuklab xatosiz tugasa `oldest_message_id` ni siljitish cheksiz qayta skan siklini yo'qotadi.
- Analogy: Kitob sahifasida qaysi mamlakat asari ekani yozilmaganda javon yorlig'iga ("Turk seriallari") qarab izlash va bitta yaroqsiz quti ustida soatlab to'xtab qolmasdan keyingi qutiga o'tish.

## Cross-Endpoint Numeric ID Type Guard
- Tashqi qidiruv API (`tmdb_client.search`) raqamli ID bo'yicha ikkala endpointni (`movie` va `tv`) qaytarganda, modal o'z `expectedType` iga mos kelmaydigan yozuvni `/details/<wrong_type>/<id>` ga yubormasdan `checkTmdbTypeMismatch` bilan to'xtatib, foydalanuvchini to'g'ri bo'limga yo'naltirishi kerak.
- Analogy: Kinozal eshigida chiptaning turini tekshirib, teatr chiptasi bilan kelgan odamga "404 tizim ishlamayapti" demasdan "Bu teatr chiptasi, qo'shni zalga kiring" deb aniq aytish.

- Concept: **Redis `SCAN` & PostgreSQL `pg_trgm` GIN Index** — `SCAN` iteratsiya orqali Redis'ni qulflamasdan bo'laklab (`count=100`) tozalaydi (`KEYS` butun serverni bloklaydi); `pg_trgm` esa matnni 3-harfli bo'laklarga ajratib GIN indeks quradi va `ILIKE '%soz%'` qidiruvini butun jadvalni o'qishdan qutqaradi.

## Boundary URL Sanitization / Fail-Fast Webhook Guard
- Concept: **Boundary URL Sanitization + Fail-Fast Guard (`resolve_smm_public_api_base` + `_is_valid_public_video_url`)** — Tashqi webhook (`Make.com`) ga uzatiladigan `video_url` ni ham yaratishda normallashtirish, ham `POST` dan oldin placeholder/`<`/`>` belgilariga tekshirish bitta noto'g'ri env qiymatining butun tashqi scenario'ni `OFF` qilib yuborishini oldini oladi.
- Analogy: Pochtaga jo'natishdan oldin konvertdagi manzilni tekshirib, "`<SHAHAR NOMI>`" kabi placeholder qolgan bo'lsa rasmiy manzil bilan almashtirish — xato manzilni kuryerga umuman bermaslik.
- Concept: **Hybrid Storage (Cloudflare R2 + Telegram)** — Premyera va ko'p ko'riladigan kinolar tez va `$0` trafik bilan ochiladigan Cloudflare R2 da turadi (mehmonxonadagi tayyor TV), qolgan yuzlab eski kinolar esa bepul va limitsiz Telegram Storage arxivida saqlanadi (ombordagi arxiv).
