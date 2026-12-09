# Changelog

جميع التغييرات البارزة في **Multilang** موثّقة في هذا الملف.

---

## [1.2.0] - 2026-12-09

### العربية

#### التحسينات والإصلاحات الرئيسية
- **التعرف على الكلمات الأقل شيوعاً وحماية الحرفين**:
  - اعتماد حدود ثقة متكيّفة مع طول الكلمة في [recognizer.py](recognizer.py) لالتقاط الكلمات الإنجليزية والعربية الأقل تكراراً (ترتيب 8,000–20,000 في `wordfreq`، مثل `progression` و`rejection` و`المتصفح` و`تلقائيا` و`اختصارات` و`الاخطاء` و`الواجهات` و`يبدل`) عند عدم وجود مقابل حقيقي في اللغة الأخرى، مع تشديد حد الحرفين لتفادي تبديل الاختصارات والأوامر والكلمات القصيرة الصحيحة (`gh` و`td` و`فخ` و`هب`).
  - إضافة تطبيع إملائي للهمزات والألف المقصورة والتاء المربوطة وسوابق التعريف/العطف العربية، مع الحفاظ على همزة `Shift` المقصودة (`Hkh` ← `أنا`).
  - تحسين معالجة الترقيم الختامي في الكلمات العربية المكتوبة على التخطيط الإنجليزي (`pg,` ← `حلو` و`p/;` ← `حظك` و`sl;` ← `سمك` و`pt/` ← `حفظ`)، ودعم الكلمات الإنجليزية من حرفين متبوعة بفاصلة أو نقطة على التخطيط العربي (`ىخز` ← `no.`).
- **منع الاستبدال الجزئي (تغيير حرفين) وفصل منتصف الكلمة**:
  - في إضافة Wayland ([multilang.cpp](wayland/fcitx5/src/multilang.cpp) و[logic.hpp](wayland/fcitx5/src/logic.hpp)): تتبع حالة `skipUntilBoundary` لمنع التقاط منتصف الكلمات بعد الأرقام (`test123ab`) أو موصلات المعرّفات (`_`, `@`) أو `BackSpace` أو جاهزية الخدمة المتأخرة، ودعم رموز `Shift` الإنجليزية وسط الكلمة (`OK` و`iOS` و`HELLO`) مع إرسال تلميح اللغة المصدر (`WORD\t...\t<lang>`).
  - في خطافات Windows وX11 ([native/src/state.rs](native/src/state.rs) و[native/src/windows.rs](native/src/windows.rs) و[windows_backend.py](windows_backend.py) و[main.py](main.py)): حفظ عدد مسافات الرجوع الفعلي للرموز العربية المضاعفة (`Shift+G/T/B` ← مسافتَي رجوع)، منع إطلاق التصحيح عند كتابة رقم، إبقاء التشكيل العربي داخل الكلمة، وتسريع تصفير حالة المفاتيح العالقة (`GetAsyncKeyState` فورياً في Python).
- **إصلاح زر تبديل اللغة على KDE Wayland وX11**:
  - فك اختطاف اختصار `Alt+Shift` من `KDE Keyboard Layout Switcher` (`kglobalshortcutsrc` و`org.kde.kglobalaccel`) وتنظيف جميع خيارات `grp:*` من `kxkbrc`.
  - إضافة `Shift+Meta_L`/`Shift+Meta_R` وتعيين `ModifierOnlyKeyTimeout=-1` في إعداد Fcitx5، وتوسيع مطابقة التخطيطات (`en`/`ar`/`ie`/`ara+digits`) ودعم الفحص التلقائي لـFcitx5 في [layout_switcher.py](layout_switcher.py).

---

### English

#### Major Fixes & Improvements
- **Rare Word Recognition & 2-Letter Collision Safety**:
  - Replaced the flat `4.0` Zipf threshold in [recognizer.py](recognizer.py) with length-adaptive confidence tiers: recovers rare English and Arabic words (top 8k–20k ranks, >98% EN and >95% AR recall) while tightening 2-letter requirements so abbreviations, shell commands, and short native words stay untouched (`0` false positives across 10k EN/AR and 3k × 5 punctuation benchmarks).
  - Added Arabic orthographic and proclitic fallbacks while preserving explicit Shift-hamza typing (`Hkh` → `أنا`), improved multi-symbol/2-char stem trailing punctuation disambiguation (`pg,` → `حلو`, `p/;` → `حظك`), and supported 2-letter EN tokens with trailing `,`/`.` (`ىخز` → `no.`).
- **Mid-Word Partial Replacement Prevention**:
  - Wayland Fcitx5 module ([multilang.cpp](wayland/fcitx5/src/multilang.cpp), [logic.hpp](wayland/fcitx5/src/logic.hpp)): added `skipUntilBoundary` across digits, identifier connectors, empty-preedit `BackSpace`, and mid-word IPC wakeups; enabled mid-word shifted English symbols (`OK`, `iOS`, `HELLO`) with `source_layout` hint in [wayland_backend.py](wayland_backend.py).
  - Windows Rust/Python & X11 ([state.rs](native/src/state.rs), [windows.rs](native/src/windows.rs), [windows_backend.py](windows_backend.py), [main.py](main.py)): tracked exact 2-backspace counts for shifted Arabic ligatures (`Shift+G/T/B`), excluded digits from completing words, retained Arabic diacritics inside words, and reconciled modifier state immediately via `GetAsyncKeyState`.
- **Reliable Language-Switch Hotkeys & Layout Discovery**:
  - Unbound KDE Plasma's conflicting `Alt+Shift` global shortcut (`kglobalshortcutsrc` + `org.kde.kglobalaccel`) and stripped all `grp:*` options from `kxkbrc` in [install-wayland-ime.sh](scripts/install-wayland-ime.sh).
  - Added `Shift+Meta_L`/`Shift+Meta_R` and `ModifierOnlyKeyTimeout=-1` to Fcitx5 config, added `en`/`ar`/`ara+digits` support, and enabled automatic Fcitx5 switching in [layout_switcher.py](layout_switcher.py).

---

## [1.1.0] - 2026-11-26

### العربية

#### التحسينات والميزات الجديدة
- **دعم `gh` المرتبط بمفتاح «لا»**: التعرف على الكلمات الإنجليزية التي تحتوي `gh` عند كتابتها على التخطيط العربي (`قهلاف` ← `right`، `ىهلاف` ← `night`، `ةهلاف` ← `might`، `مهلاف` ← `light`، `فاخعلاف` ← `thought`، `فاقخعلا` ← `through`) ودعم أشكال العرض العربية (`\ufefbخخن` ← `book`).
- **دعم الهمزات مع `Shift` و`CapsLock`**: استعادة الكلمات العربية المبدوءة بالهمزة على التخطيط الإنجليزي (`Hkh` ← `أنا`، `Ygn` ← `إلى`، `hgNk` ← `الآن`، `Hpl]` ← `أحمد`، `SGHL` ← `سلام`) دون المساس بالكلمات العربية الصحيحة على Windows.
- **حماية علامات الترقيم والرموز البرمجية**: منع إفساد الكلمات الإنجليزية المتبوعة بفاصلة أو نقطة أو فاصلة منقوطة أو فاصلة عليا أو `/` (مثل `of.` و`p/` و`a,`) وأسماء الملفات والروابط (`main.py` و`google.com`) مع استعادة الترقيم العربي إلى الإنجليزي للكلمات الواضحة.
- **حزم وتجربة موحّدة على Linux وWindows**:
  - حزمة إصدار Linux جاهزة للتنزيل (`Multilang-Linux-x64.tar.gz`) مع سكربت تثبيت متكامل (`scripts/install-linux.sh`) يدعم Arch/EndeavourOS وDebian/Ubuntu وFedora ويُنشئ أيقونة القائمة والتشغيل التلقائي.
  - إضافة ملفات التحقق `SHA256SUMS.txt` لكل إصدار رسمي على GitHub Releases.
  - إضافة خيارات سطر الأوامر: `--start-in-background` و`--debug` و`--self-test` و`--version` مع منع تشغيل أكثر من نسخة.

#### إصلاحات KDE Plasma Wayland (Fcitx5)
- **لغتان فقط دون لغة ثالثة**: تحويل إضافة Fcitx5 إلى وحدة خلفية (`Category=Module`) تعمل فوق `keyboard-us` و`keyboard-ara` فقط دون إضافة لغة ثالثة («مزدوج / Multilang»).
- **إصلاح التبديل بالاختصارات**: حل تعارض `Alt+Shift` بين KWin وFcitx5 وإلغاء خطف ضغطات `Shift` المنفردة.
- **مؤشر الكتابة وتنسيق الأحرف**: حساب موضع المؤشر في `preedit` بالبايت بدلاً من عدد الأحرف، والحفاظ على `Shift` و`CapsLock` وعلامة الاستفهام `؟`.
- **استقرار الأداء والإدخال**: استبعاد الأرقام من `preedit`، منع تكرار النص عند النقر بالفأرة مع تطبيقات `ClientUnfocusCommit`، تسريع اتصال Unix socket، وإصلاح تحليل مخرجات GVariant (`true`/`false`) في `gdbus`.

#### إصلاحات Windows
- نقل تبديل التخطيط في مراقب Rust وPython إلى خيط خلفي غير معيق لتجنّب مهلة Windows `LowLevelHooksTimeout`.
- دعم تخطيطات العربية والإنجليزية الإقليمية عبر `PRIMARYLANGID` و`GetKeyboardLayoutList` و`GetGUIThreadInfo`.
- احتساب الحذف بالحرف الكامل لـ«لا» (مسافتَي رجوع)، وإعادة تعيين المخزن المؤقت عند النقر بالفأرة أو تغيير النافذة أو بعد مهلة خمول، وحماية الفهرسة والحدود الآمنة في FFI.
- إصلاح تغليف PyInstaller (`pynput.mouse._win32` ومعالجة غياب `stdout`/`stderr` في وضع النافذة دون طرفية).

---

### English

#### New Features & Improvements
- **Branching candidate scoring for Arabic `لا` (`b` / `gh`) & presentation forms**: Recovers English `gh` words typed on an Arabic layout (`قهلاف` → `right`, `ىهلاف` → `night`, `فاخعلاف` → `thought`, `\ufefbخخن` → `book`) alongside boosted Arabic frequency recall.
- **Shifted hamza & CapsLock recovery**: Accurately restores Arabic words starting with `H`/`Y`/`N`/`G`/`T`/`B` (`Hkh` → `أنا`, `Ygn` → `إلى`, `SGHL` → `سلام`) while preventing false rewrites of real Arabic words under Windows Shift hooks.
- **Punctuation & code-token safety**: Protects English tokens ending in punctuation (`of.`, `p/`, `a,`, `uk;`) and code/URLs (`main.py`, `google.com`) with zero false positives across top 5k EN/AR benchmarks.
- **Community Release Packaging for Linux & Windows**:
  - New Linux release archive (`Multilang-Linux-x64.tar.gz`) with installer (`scripts/install-linux.sh`) and uninstaller (`scripts/uninstall-linux.sh`) supporting Arch/EndeavourOS, Debian/Ubuntu, and Fedora.
  - Automated `SHA256SUMS.txt` checksums alongside `Multilang-Setup.exe`, `Multilang-Windows-x64.zip`, and `Multilang-Linux-x64.tar.gz`.
  - Added single-instance protection and CLI flags: `--start-in-background`, `--debug`, `--self-test`, `--version`.

#### KDE Plasma Wayland (Fcitx5) Fixes
- Converted Fcitx5 integration into a silent background `Module` operating strictly across two layouts (`keyboard-us` and `keyboard-ara`) with no third input method.
- Resolved `Alt+Shift` conflicts and single-Shift misfires; enabled reliable instant switching via Fcitx5.
- Fixed UTF-8 byte-offset preedit cursor placement, preserved `Shift`/`CapsLock`/`؟`, excluded digits from preedit, prevented click-induced duplicate text with `ClientUnfocusCommit`, and fixed GVariant lowercase boolean parsing (`true`/`false`) for `gdbus`.

#### Windows Fixes
- Moved layout switching off low-level keyboard hook callbacks onto a background worker thread (`MultilangLayoutSwitcher` / Python worker).
- Preserved regional Arabic and English layouts via `PRIMARYLANGID`, `GetKeyboardLayoutList`, and `GetGUIThreadInfo`.
- Fixed 2-backspace counting for `لا`, mouse-click/window-change buffer clearing, bounds-checked VK state lookups, FFI `catch_unwind`, and console-less PyInstaller CLI handling.

---

## [1.0.0] - 2026-11-09

- Initial public release with Arabic/English word correction, native Rust Windows hook (`Multilang-Setup.exe`, `Multilang-Windows-x64.zip`), X11 support, and initial KDE Wayland Fcitx5 add-on.
