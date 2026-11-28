# HANDOFF — InteractiveTwitchChat Studio

Bu dosya, projeye yeni başlayan bir geliştirici/AI ajanı için **tek kaynaklı devir
notudur**. Yeni bir oturumda önce yalnızca bu dosyayı oku; kodun tamamını yeniden
okumana gerek yok. Bir şeyi bitirdiğinde/plandan saptığında **bu dosyayı güncelle**.

Son güncelleme: 2026-11-28

---

## 1. Ürün hedefi

InteractiveTwitchChat, Twitch sohbetinden gelen mesajlarla yayın üzerinde
etkileşimli eylemler çalıştıran bir bottur (moderasyon, OBS sahne/kaynak kontrolü,
tarayıcı kaplaması, medya kuyruğu, çekiliş/anket, TTS).

Klasik kullanımda kullanıcı `rules.py` içine Python kodu yazar. Bu, kod bilmeyen
bir yayıncı için zordur. Bu yüzden proje **"Studio"** adlı görsel blok
programlama arayüzüne doğru genişletiliyor (Scratch benzeri):

* Bloklar sürükle-bırak ile kurallar oluşturur (`when … do …`).
* Kurallar mevcut Python kural motoruna derlenir; ayrı bir motor yoktur.
* Arayüz İngilizce **ve** Türkçe destekler.
* Bloklar kategorilere ayrılmıştır; uygulamada her şey (moderasyon, OBS, kaplama,
  medya, çekiliş/anket, değişkenler, HTTP, hatta Python kaçış kapısı) yapılabilir.
* Tasarım sade: koyu/açık tema, **neon/parlak efekt yok, emoji yok**; yerde
  gerektiğinde ince çizgi (stroke) SVG ikonlar kullanılır.
* İsteğe bağlı **Simple language** ("Code" sayfası): İngilizce bilen ama
  programlama bilmeyen birinin ~yarım saatte öğrenebileceği, girinti tabanlı
  İngilizce-benzeri dil. Bloklarla aynı derleyici çıktısını üretir.
* Dökümantasyon: Notepad yerine tarayıcıda okunan, TR/EN sekmeli, aramalı,
  koyu/açık temalı **çevrimdışı site** (`docs/`, `/docs/` rotası).
* Nihai çıktı Windows `.exe` (PyInstaller **onedir** klasör + zip, native
  pencere). Tek dosya (onefile) **kullanılmıyor**: kilitli makinelerde geçici
  klasör açamadığı için "cannot create temp files" hatası veriyordu.

---

## 2. Durum özeti (NE YAPILDI / NE KALDI)

### 2.1 Mevcut, çalışan çekirdek (ilk commit + CI)
* `itc/` Python paketi: `bot.py`, `rules.py`, `triggers.py`, `actions.py`,
  `chat.py`, `twitch_api.py`, `obs.py`, `overlay.py`, `media.py`, `games.py`,
  `tts.py`, `commands.py`, `config.py`, `events.py`, `simulate.py`,
  `logging_setup.py`, `utils.py`.
* CLI: `run.py` (canlı / `--simulate` / `--validate`), `rules.py` örneği,
  `examples/`, `tests/`, GitHub Actions (`.github/workflows/tests.yml`).
* Overlay: `overlay_assets/index.html` (SSE tabanlı, tarayıcı kaynağı).

### 2.2 Studio arka ucu — TAMAM (yarıda kalan oturumda yazıldı)
* `itc/studio/` paketi:
  * `compiler.py` — Blockly workspace JSON → `itc.rules.Rule` listesi. Tüm blok
    eşlemesi burada. Hatalar `Issue` listesi olarak döner (block id ile).
  * `dsl.py` — Simple language ayrıştırıcısı → aynı `Rule` listesi. Girinti
    tabanlı; `when …` + girintili eylemler, `repeat N times:`, `if …:`/`else:`,
    başlık niteleyicileri (`only once`, `at most once every N seconds`,
    `once per user every N seconds`). Hatalar satır numaralıdır (`line`).
    `compile_dsl(source, bot)` girişi; testler `tests/test_studio_dsl.py`.
  * `extras.py` — Editörün ihtiyaç duyduğu ek trigger/action'lar
    (`AlwaysTrigger`, `RoleTrigger`, `ChatCommandTrigger`, `FirstMessageTrigger`,
    `LengthTrigger`, `VariableCompareTrigger`, `ConditionalAction`,
    `RepeatAction`, `RandomBranchAction`, `SetVariableAction`,
    `ChangeVariableAction`, `HttpRequestAction`, `ObsRequestAction`,
    `PythonCodeAction`, çekiliş/anket/medya/kaplama eylemleri, `WaitAction`).
  * `runtime.py` — Uzun ömürlü servis: bot oturumu başlat/durdur, canlı log
    tamponu, olay akışı (feed), SSE aboneleri, program/config/ui kaydetme,
    medya listeleme/kaydetme/silme, tek mesaj testi.
  * `server.py` — aiohttp sunucusu (statik UI + JSON API + SSE).
  * `config_store.py` — `config.yaml`, `program.json`, `ui.json` okuma/yazma.
  * `defaults.py` — varsayılan config + ilk açılış örnek programı
    (`starter_workspace()`).
  * `paths.py` — veri klasörü (`%APPDATA%/InteractiveTwitchChat`), asset yolları,
    PyInstaller (`sys._MEIPASS`) desteği.
  * `media_store.py` — güvenli dosya adı/yükleme/silme.
  * `app.py` — masaüstü başlatıcı (pywebview native pencere; yoksa Edge/Chrome
    `--app` veya normal tarayıcı). **Bu oturumda eklendi.**
* Çekirdekte Studio için yapılan değişiklikler:
  * `itc/bot.py`: `self.vars: dict[str, Any]` (blok değişkenleri, `{ad}`
    yer tutucusuyla metinlere girer).
  * `itc/rules.py`: `RuleBook.replace(rules)` (çalışan bota atomik kural
    değişimi) ve `ActionContext.extra` içine `bot.vars` aktarımı.
* `studio.py` (kök) — `python studio.py` girişi. `run.py --studio` da çalışır.

### 2.3 Blockly vendor — TAMAM
* `studio_ui/vendor/blockly/` içinde `blockly_compressed.js`,
  `blocks_compressed.js`, `msg/en.js`, `msg/tr.js`, `media/`.
* Sürüm tam olarak tespit edilemedi (minify); `serialization.workspaces`,
  `Blockly.Theme.defineTheme`, `Blockly.Themes.Classic`, `zelos`, dinamik
  `FieldDropdown` fonksiyonu destekleniyor. Kod bu API'lere göre yazılmalı.

### 2.4 Arayüz — TAMAM
* ✅ `studio_ui/index.html` — tüm sayfa iskeleti, SVG ikon sprite'ı, modal,
  toast, sidebar, dashboard/editor/media/logs/settings/help bölümleri.
  Yardım aramasının placeholder'ı `data-i18n-placeholder="help.searchPlaceholder"`
  ile çevrilir.
* ✅ `studio_ui/favicon.svg`
* ✅ `studio_ui/css/app.css` — token tabanlı koyu/açık tema, sade tasarım, neon
  yok. `svg.blocklySvg` / `svg.blocklyBubbleCanvas` için genel ikon boyut kuralı
  sıfırlanır (`width/height:100%`), aksi hâlde blok tuvali 20 px'e küçülür.
  Ayrıca Code sayfası stilleri: `.chip-button`, `.select-inline`, `.code-wrap`,
  `.code-editor`, `.code-gutter`, `#code-editor`, `.code-foot`.
* ✅ `studio_ui/js/i18n.js` — EN/TR tüm UI + blok metinleri + blok kataloğu
  açıklamaları; `data-i18n`, `data-i18n-placeholder`. Code sayfası, mod çipi,
  Guide düğmesi ve `issue.dsl_*` hata kodları da çevrildi.
* ✅ `studio_ui/js/blocks.js` — §5 kataloğuna uyan tüm bloklar, `zelos` + iki
  Blockly teması (`ITC.themeFor`), `ITC.buildToolbox()`, `ITC.blockCatalog`,
  dinamik medya alanı, `defsError`/`missingBlocks` teşhisi.
* ✅ `studio_ui/js/app.js` — API istemcisi, SSE, hash yönlendirme, Blockly
  inject (`media: "vendor/blockly/media/"`), debounce'lu otomatik kaydetme,
  dashboard/media/logs/settings/help mantığı, TR/EN ve tema anahtarları.
  Blockly yalnızca `S.booted` olduktan sonra `requestAnimationFrame` içinde
  kurulur; workspace bu aşamada yüklenir. **Code sayfası**: `loadCode`,
  `saveCode`, `codeValidate`, satır numarası (`syncCodeGutter`), sorun paneli,
  örnek seçici, `Tab` = 4 boşluk, Ctrl+S/Ctrl+Enter, mod çipi
  (`blocks` ↔ `dsl`), Guide düğmesi. Test diyaloğu Code sayfasında `source`,
  Blok sayfasında `workspace` gönderir.
* ✅ `docs/index.html` + `docs/docs.css` + `docs/docs.js` — çevrimdışı, CDN'siz
  TR/EN dokümantasyon sitesi; arama (`Ctrl+K`), tema, sidebar, scroll-spy.
  `/docs/` rotasından servis edilir; "Guide" düğmesi ve `POST /api/open
  {target:"docs"}` açar. PyInstaller paketine `docs/` dahil.
* ✅ `assets/icon.ico` + `assets/icon.png` — `tools/make_icon.py` (yalnızca
  standart kütüphane) favicon.svg'yi 16–256 px olarak yeniden üretir.
* ✅ `InteractiveTwitchChat.spec` + `build_exe.bat` — **onedir** (COLLECT),
  native pencere; `studio_ui`/`overlay_assets`/`docs`/`assets`/`README.md`/
  `DOCUMENTATION.md` gömülü; `webview` ve `obsws_python` kuruluysa
  `collect_all` ile alınır. `build_exe.bat` ayrıca
  `dist\InteractiveTwitchChat.zip` üretir.
* ✅ `itc/studio/app.py` — pywebview profili `data_dir/webview` altında
  (`webview.start(storage_path=...)`); pencere açılamazsa
  `_browser_fallback` ile Edge/Chrome `--app` veya normal tarayıcıya düşer.
* ✅ README + DOCUMENTATION baştan yazıldı: **kodsuz öncelikli**, bloklar ve
  Simple language ana yol; Python API "gelişmiş/opsiyonel"; onedir klasör +
  zip anlatımı; `/docs/` rehberi; Code sayfası ve yeni API uçları.
* ✅ `tests/test_studio_compiler.py` — unittest stili (CI pytest kurmaz).
  Starter program, alan eşlemesi, blok id'li hatalar, uyarılar, ifade zinciri
  ve boş workspace'ler.
* ✅ `tests/test_studio_dsl.py` — DSL ayrıştırma/derleme testleri (komut,
  cooldown, nth, repeat, if/else, hata satırları). Toplam suite: **66 test**
  (blok kataloğu + preset testleri dahil; güncel sayı için §2.7).

### 2.5 Doğrulama durumu ve sıradaki iş
Yapıldı:
1. ✅ `.venv/Scripts/python -m unittest discover -s tests -q` → **57 test
   geçti** (compiler + DSL + blok kataloğu dahil).
2. ✅ `node --check` → `studio_ui/js/app.js`, `blocks.js`, `i18n.js`,
   `docs/docs.js` temiz.
3. ✅ Dokümandaki gerçek DSL örnekleri `compile_dsl` ile derlendi: 9/9 hatasız
   (2 blok yalnızca şema/çizim olduğu için atlandı). Bu sırada doğal yazım
   eksikleri bulundu ve DSL'e eklendi: `message is "..."` (tam eşleşme),
   `message says` / `chat says`, `message count is N` / `is every N`,
   `ban the author`, `timeout the author`.
4. ✅ `pyinstaller --noconfirm InteractiveTwitchChat.spec` → **onedir**
   `dist/InteractiveTwitchChat/InteractiveTwitchChat.exe` (~34 MB klasör) ve
   `dist/InteractiveTwitchChat.zip` (~17 MB). Eski tek dosyalık
   `dist/InteractiveTwitchChat.exe` silindi (kullanıcı yanlış dosyayı açmasın).
5. ✅ Frozen exe `--no-window --no-browser --port 8782` ile çalıştırıldı;
   `/health`, `/`, `/docs/`, `/docs/docs.css`, `/docs/docs.js`, `/api/state`
   200; `POST /api/code` ile "message is" / "message count is" / "ban the
   author" içeren program **2 kural, 0 hata** olarak derlendi ve uygulandı.
6. ✅ Önceki CDP görsel doğrulaması (EN/TR, koyu/açık, Dashboard, Settings,
   Media, Logs, Help) hâlâ geçerli; Code sayfası ve Guide düğmesi eklendi.
7. ✅ README + DOCUMENTATION kodsuz öncelikli olarak yeniden yazıldı; onedir
   klasör/zip, `/docs/` rehberi, Code sayfası ve Simple language anlatıldı.
8. ✅ Code sayfası CSS hatası (screenshot ile bulundu): `app.css` sonunda kalan
   eski `.code-editor { flex-direction: column; }` kuralı satır numaralarını
   üstte yığıyordu; kaldırıldı. Hem kaynak sunucuda hem yeni frozen build'de
   headless Edge screenshot ile doğrulandı: gutter metinle hizalı.
9. ✅ CSS düzeltmesi + DSL alias'ları sonrası onedir exe **yeniden derlendi**
   (`dist/InteractiveTwitchChat/`, ~34 MB; zip ~16.8 MB). Yeni frozen build
   port 8785'te smoke: `/health`, `/`, `/docs/`, `/css/app.css` 200;
   `POST /api/code` ile README/dokümandaki tam örnek (`message is`,
   `message count is`, `ban the author`, `at most once every 10 seconds`)
   → **3 kural, 0 hata, mode=dsl**.
10. ✅ test suite son hâli: **57 test geçti**.

Not (yalnızca bu geliştirme makinesi): harness, frozen exe'nin sistem geçici
klasöründe dizin oluşturmasını engelliyor (`PyInstaller: Could not create
temporary directory!`). Build/smoke test için
`TMPDIR/TEMP/TMP=<repo>\.tmp\build-temp` kullanıldı. **Normal kullanıcıda bu
kısıt yoktur** ve onedir build geçici klasöre hiç yazmaz.

Sıradaki (isteğe bağlı):
* Yeni blok/menü metinlerini eklerken `i18n.js` + `Help` kataloğunu birlikte
  güncelle; `ITC.missingBlocks` boş kalmalı.
* Kök dizindeki eski `cdp-profile-*` klasörleri yalnızca test artığıdır,
  silinebilir (git'e girmez).
* `assets/icon.ico` yeniden üretmek için `python tools/make_icon.py`, exe için
  `build_exe.bat`.
* Code sayfasında blok↔DSL birebir dönüşümü yok (ikisi de aynı `Rule`
  listesine derlenir, ama kaynak metinleri ayrı saklanır).

### 2.6 Bu tur — Code sayfası, light mode, flyout ve blok hataları (2026-11-27)

Kullanıcı isteği: Code sayfasında VS tarzı renklendirme + yazarken otomatik
tamamlama; light mode'da Editor'ün koyu kalmaması; soldaki kategoriye tıklayınca
blok paletinin açılması; tüm blokların hatasız çalışması.

Yapıldı:
1. ✅ **Sözdizimi renklendirme.** `#code-editor` şeffaf metinli bir
   `<textarea>`; altında `#code-highlight` (`<pre><code>`) katmanı var.
   `app.js`: `CODE_TOKEN_RE` + `highlightCodeHtml()` yorum, string (kapanmamış
   dahil), `{placeholder}`, sayı ve tanımlayıcıları `<span class="tok-*">` ile
   boyar. Renkler `app.css`'te tema değişkeni: koyu tema VS Code Dark
   (`--code-keyword:#c586c0`, `--code-string:#ce9178`, `--code-comment:#6a9955`,
   `--code-placeholder:#4ec9b0` …), açık tema VS Code Light
   (`#af00db`, `#a31515`, `#008000`, `#267f99` …). `syncCodeScroll()` hem
   `scrollTop` hem `scrollLeft` senkronlar; satır numarası gutter'ı aynı anda
   güncellenir. `Tab` hâlâ 4 boşluk.
2. ✅ **Otomatik tamamlama.** `CONDITION_SUGGESTIONS` / `ACTION_SUGGESTIONS`
   havuzları (satır girintisi koşul mu eylem mi olduğunu seçer) +
   `CODE_WORDS` tek kelime tamamlama (`cont` → `contains`). Popup
   `#code-suggest`: `↑/↓` gezinme, `Enter`/`Tab` kabul, `Esc` kapat,
   `Ctrl/Cmd+Space` zorla açma; fare ile tıklama da kabul eder. Tam cümle
   eşleşmesinde satır başından imlece kadar değiştirir; `""` içeren öneride
   imleç tırnakların **arasına** konur. `placeSuggestions()` imleç konumunu
   canvas `measureText` ile hesaplar, taşarsa yukarı çevirir. Kabulden sonra
   popup yeniden açılmaz (aksi hâlde Enter iki kez basınca metin bozuluyordu).
3. ✅ **Flyout görünmüyor hatası.** `app.css`'teki genel ikon kuralı
   `svg { width:20px; height:20px }` Blockly'nin flyout `<svg>`'sini de
   20 px'e sıkıştırıyordu; kategoriye tıklamak "hiçbir şey yapmıyor" gibi
   görünüyordu. Kural `svg:not(.blocklySvg):not(.blocklyFlyout):not(.blocklyBubbleCanvas)`
   olarak daraltıldı, Blockly SVG'leri kendi boyutlarını korur. (Canlı CDP:
   flyout 352×789 px, bloklar listeleniyor.)
4. ✅ **Light mode'da koyu bloklar.** Katalog blokları JSON içinde sabit koyu
   `colour` taşıyordu ve tema stilini eziyordu. `blocks.js` artık `def()` ile
   `style: "itc_<kategori>"` atar; iki tema `blockStyles` ile üretilir:
   koyu palet `C`, açık palet `C_LIGHT` (orta tonlar) + `shade()` ile
   secondary/tertiary. Blockly aynı blokta hem `colour` hem `style` kabul
   etmediği için ham renk kaldırıldı.
5. ✅ **Blok hataları.** İki gerçek hata bulundu ve düzeltildi:
   * `cond_cooldown`: `message1` metninde `%1` yoktu ama checkbox argümanı
     vardı → `Error: Message does not reference all 1 arg(s)`. EN/TR metinleri
     `"%1 separately for each viewer"` / `"%1 her izleyici için ayrı"` oldu.
   * `act_play_media`, `act_show_image`, `act_show_video`: özel
     `MediaField`, `FieldDropdown.fromJson`'ın beklediği `options` dizisi
     olmadan kurulunca patlıyordu. `static fromJson(options)` eklendi; alan
     bağlı `mediaOptions` üreticisini kullanır.
6. ✅ **Tüm blokların doğrulanması (tarayıcıda, gerçek Blockly).** CDP betiği
   (`.tmp/blockcheck.py`) 54 katalog bloğunun her birini gerçek workspace'te
   oluşturur (konteyner bloklara `cond_always` / `act_reply` çocuğu ekler),
   serileştirir ve `/api/program/validate`'e gönderir. Sonuç: **54/54 blok
   hatasız kuruluyor**; yalnızca beklenen doğrulama uyarıları kaldı —
   `itc_rule` tek başına (eylem yok) ve üç medya bloğu (henüz medya dosyası
   seçilmemiş, `missing_field`). Beklenmeyen blok hatası yok.
7. ✅ **Regresyon testleri.** `tests/test_studio_compiler.py` içine
   `BlockCatalogTest`: `blocks.js`'ten `def("kat", "tip"` ile tip listesini
   okur; (a) her tipin `compiler.py`'de `block_type == "..."` dalı olduğunu
   (`itc_rule` özel), (b) her tipin EN+TR `blk.<tip>.` ve `tip.<tip>`
   metinleri olduğunu doğrular. Palette eklenip derleyiciye/i18n'e eklenmeyen
   blok artık testte yakalanır. Suite: **57 test geçti**.
8. ✅ Görsel doğrulama (headless Edge + CDP, `.tmp/`): koyu/açık Code sayfası
   renkleri, açık temada öneri popup'ı, koyu temada Chat flyout'u ve açık
   temada Moderation flyout'u. Ekran görüntüleri:
   `.tmp/code-suggest.png`, `.tmp/code-suggest-dark.png`,
   `.tmp/flyout-dark.png`, `.tmp/flyout-light.png`.
9. ✅ **Onedir exe yeniden derlendi** (CSS/JS değişiklikleri pakete girdi):
   `dist/InteractiveTwitchChat/` + `dist/InteractiveTwitchChat.zip` (~17 MB).
   Frozen smoke (port 8787): `/health`, `/`, `/css/app.css`, `/js/app.js`,
   `/js/blocks.js` 200; servis edilen `app.js`'te `code-suggest`, CSS'te
   `tok-keyword` var; `POST /api/code` örnek programı **2 kural, 0 hata**,
   `mode=dsl` olarak derledi.

Not: deneme artıkları `.tmp/` altındadır (git'e girmez); kök dizindeki
`cdp-profile-*` klasörleri de yalnızca test profilidir.

### 2.7 Bu tur — Dict, presetler, dashboard kural kontrolü (2026-11-28)

Kullanıcı isteği: uygulama içi **dict** (kalıcı durum) desteği; bunun somut
"100 kelime bütçesi" senaryosu; hazır **Code/Visual preset** kataloğu; dashboard
üzerinden kuralları toplu aç/kapa ve kural bazında aç/kapa; GitHub profil
bağlantısı; QoL/performans/pazarlanabilirlik iyileştirmeleri.

Yapıldı:

1. ✅ **Kalıcı Dict altyapısı.** `itc/dicts.py` → `DictStore` (JSON dosyası,
   `data_dir/dicts.json`). API: `get/set/set_default/increment/delete/clear/
   names/entries/summary`; değerler `coerce_value` ile sayıya çevrilir,
   `{dict.ad.anahtar}` yer tutucusu `format_value` ile metne girer.
   - `StudioRuntime` tek bir paylaşılan `DictStore` oluşturur
     (`autosave=False`) ve `_new_bot()` ile **her bota aynı store'u** verir
     (`bot.dicts`); `state_loop` her 2 sn'de bir `flush()` eder. Böylece her
     sohbet mesajında disk yazımı yapılmaz.
   - `shutdown()` kapanışta `flush()`; bot yeniden başlasa da sayaçlar korunur.
   - Kelime bütçesi senaryosu: `when every message` → kullanıcı için
     `set default ... to 100` → `change ... by -{words}` → bütçe ≤ 0 ise uyarı
     ve 100'e sıfırlama; `!budget` kalanı söyler; `!resetbudget` (admin) tüm
     sözlüğü temizler.
2. ✅ **Preset kataloğu.** `itc/studio/presets.py` içinde **9 preset**, her biri
   hem `source` (Simple language) hem `workspace` (Blockly) olarak:
   `word_budget`, `loyalty_points`, `first_timer`, `hype_meter`, `spam_guard`,
   `command_pack`, `giveaway_poll`, `milestone`, `random_reward`.
   - İki biçim de **aynı sayıda kurala** derlenir; `tests/test_studio_presets.py`
     bunu ve blok id tekilliğini doğrular.
   - `dsl.py` sonunda preset kaynakları `EXAMPLES`'a eklenir → Code sayfasındaki
     "Examples" menüsünde otomatik görünür (`code.ex.<id>` çevirileri eklendi).
3. ✅ **Dashboard kural kontrolü.**
   - `state.rules`: `[{name, enabled, fires, id, line}]`; `state.rulesEnabled`
     global anahtar; `state.dicts`: `{ad: kayıt_sayısı}`.
   - Global anahtar `bot.rules_enabled`'a yazılır: **kural motoru durur**, sohbet
     bağlantısı, built-in komutlar ve overlay çalışmaya devam eder.
   - Kural bazlı anahtarlar `ui.json` içinde `disabledRules` olarak saklanır;
     program her kaydedildiğinde/yeniden derlendiğinde
     `_apply_rule_preferences()` ile yeniden uygulanır.
   - UI: "Apply rules" switch'i; kurallar listesi (etkin = beyaz/açık metin,
     pasif = gri), her satırda switch, kural adına tıklayınca editörde o kural
     bloğu ortalanır/seçilir. Global duraklatma listeyi soluklaştırır.
4. ✅ **Sözlük kartı.** Dashboard'da sözlük adı + kayıt sayısı; tıklayınca ilk 200
   kayıt modalda; satır bazında ve "Clear all" ile temizleme (onay diyaloglu).
5. ✅ **Preset UI.** Editör araç çubuğuna "Presets" düğmesi; modalda her preset
   için "Görsel editöre ekle" (mevcut workspace'e çakışmayan id'lerle ve
   y-offset ile ekler, otomatik kaydeder) ve "Kod editöründe kullan" (onaydan
   sonra DSL kaynağını değiştirir ve kaydeder).
6. ✅ **GitHub bağlantısı.** Sidebar'ın sol altındaki sürüm satırının sağında
   küçük GitHub ikonu (`https://github.com/cxoq`); `docs/` altbilgisine de aynı
   profil bağlantısı eklendi.
7. ✅ **Tetikleyici düzeltmesi.** `CooldownTrigger` / `IntervalTrigger` ilk
   kontrolü `0.0` yerine `float("-inf")` ile başlatır; Windows'ta
   `time.monotonic()` açılıştan beri geçen süre olduğu için ilk mesaj yanlışlıkla
   engelleniyordu.
8. ✅ **i18n + tasarım.** Tüm yeni metinler EN/TR; yeni CSS sade kurallara uygun
   (neon/glow/gradient/emoji yok), `.switch-row`, `.rules-list`, `.dict-*`,
   `.preset-*`, `.version-row`.

**Pazar/QoL gerekçesi (kısa):**
- *Boş sayfa korkusu*: presetler, kod bilmeyen yayıncının ilk 5 dakikada
  çalışan bir program görmesini sağlar; aynı preset iki editörde de mevcut.
- *Canlı yayın güvenliği*: global "Apply rules" anahtarı botu durdurmadan
  kuralları susturur; kural bazlı anahtarlar yanlış tetiklenen tek kuralı
  kapatmayı kolaylaştırır. Bu, yayıncı için geri dönüşü olan bir deneyim sunar.
- *Durum sürekliliği*: dict'ler yayınlar arasında korunur; sadakat puanı, ilk
  mesaj, kelime bütçesi gibi senaryolar yeniden başlatmada sıfırlanmaz.
- *Performans*: dict yazımı mesaj başına diske değil, 2 sn'lik flush'a bağlı;
  kurallar listesi yalnızca kural kümesi değişince yeniden çizilir (flicker yok).
- *Şeffaflık*: dashboard hangi kuralın etkin olduğunu ve kaç kez tetiklendiğini
  gösterir; "neden çalışmadı?" sorusunu arayüzden yanıtlar.

**Doğrulama (bu tur):**
- `.venv/Scripts/python.exe -m unittest discover -s tests -q` → **66 test geçti**
  (yeni `test_studio_presets.py` dahil).
- `node --check` → `app.js`, `i18n.js`, `blocks.js`, `docs/docs.js` temiz.
- Değişiklikler `d1443d5` olarak `main`'e commit'lendi ve GitHub'a push edildi;
  `dist/` (exe) **yeniden derlenmedi** — paket istenirse `build_exe.bat`.
- Headless sunucu smoke (`--no-window --no-browser --port 8799`):
  `/health` 200; `/api/state` → 2 kural, `rulesEnabled`; `/api/presets` → 9;
  `POST /api/rules/enabled {false}` → `rulesEnabled:false` ve `ui.json`'a yazıldı;
  `POST /api/rules/toggle` → ilgili kural `enabled:false`, `disabledRules`'a
  eklendi; `/api/dicts` → `{ok:true, summary:{}}`.

**Bilinen açıklar / riskler (bu tur):**
- ~~Dict kayıtlarında üst sınır/TTL yok; çok uzun süre çalışan yayında sözlük
  büyüyebilir (`entries(limit=…)` yalnızca okuma tarafını sınırlar).~~
  → §2.8'de düzeltildi (`MAX_ENTRIES`).
- ~~Kural tercihleri **ada** göre saklanır; iki kural aynı adı taşırsa ikisi de
  aynı anahtarı paylaşır.~~ → §2.8'de kararlı anahtara çevrildi.
- ~~`fires` sayacı bot oturumu boyunca artar; yeniden başlatmada sıfırlanır.~~
  → §2.8'de kalıcı toplama çevrildi.

---

### 2.8 Bu tur — Fonksiyonlar, kısmi kayıt, kararlı kural anahtarları, exe (2026-11-28)

Kullanıcı isteği: Dashboard simülasyonunda otomatik aşağı kaydırma; Code/Blocks
için **fonksiyon** desteği (isim + parametreler blokta görünsün); en son
düzenlenen sekmenin kuralları etkin olsun ve tek hata tüm sekmeyi kapatmasın;
silinen kurallar dashboard'da kalmasın, tıklayınca ilgisiz blok açılmasın;
palet kaydırma çubuğu hep üstte kalmasın; DougDoug/market analizi; dist exe'nin
klasörden açılmama sorunu.

Yapıldı:

1. ✅ **Dashboard otomatik kaydırma.** Feed "kullanıcı en alttaysa yapış" mantığı
   kullanır; yukarı kaydırınca yeni mesaj sayfayı aşağı zorlamaz
   (`overflow-anchor` + mesafe kontrolü). Simülasyon ve canlı akış aynı.
2. ✅ **Fonksiyonlar (Code + Blocks).**
   - DSL: `function ad with p1, p2` **veya** `function ad(p1, p2)`; gövde
     girintili. Çağrı: `call ad with "a", "b"` **veya** `call ad("a", "b")`.
     Parametreler gövdede `{p1}` olarak kullanılır. İleri referans serbest
     (fonksiyonlar 3 geçişte toplanır). Ayrıştırıcı: `itc/studio/dsl.py`.
   - Python: `UserFunctionAction` (tanım) + `CallUserFunctionAction` (çağrı);
     `_SafeDict`/`ctx.extra` ile parametreler render edilir. `bot.functions`
     kaydı çağrı anında çözülür.
   - Blocks: `fn_def` (ad + parametre alanları) ve `fn_call` blokları; çağrı
     bloğunun açılır listesi gerçek fonksiyon adlarını gösterir, seçilince
     **parametre sayısı kadar giriş** üretir (`FieldLabel`/dinamik giriş).
     Derleyici: `itc/studio/compiler.py`; iki geçişli fonksiyon toplama.
   - Code sayfası: `function`, `with`, `params`, `call` renklendirme/otomatik
     tamamlama; `call ` yazınca kullanıcının fonksiyon adları önerilir
     (`codeFunctionNames()`). "Examples" menüsüne `functions` örneği eklendi.
   - `docs/index.html`: EN/TR "Functions" bölümü + iki yazım biçimi, ileri
     referans ve blok davranışı belgelendi. `docs/` "Reading errors" metni
     kısmi kayıt davranışına göre güncellendi.
3. ✅ **Kısmi kayıt / etkin kural kaynağı.**
   - `POST /api/program` ve `POST /api/code` hatalı kuralı atlar, **geçerli
     kuralları uygular** (`_apply_compiled`); tek hata sekmenin tamamını
     kapatmaz. Hata listesi yine UI'da gösterilir. Son düzenlenen sekme
     (`program.json.meta.mode`) etkin kaynaktır.
   - Silinen kurallar: kayıt sonrası `_remember_program` + `_rule_rows`
     canlı bot yoksa derlenmiş programı kullanır; eski kural listesi kalmaz.
     Code kuralları tıklanınca satırına gider (`dsl-line-N`), bloklara değil.
4. ✅ **Kararlı kural anahtarları.** `_rule_keys()`: Blocks için
   `block:<block_id>` (düzenlemede korunur), Code için `<ad>#<sıra>`. Dashboard
   switch'i `key` gönderir; iki aynı adlı kural artık birlikte açılıp
   kapanmaz. Eski `disabledRules` düz adları geriye uyumlu okunur.
5. ✅ **Kalıcı `fires`.** `ui.json.ruleFires` anahtar→toplam. Oturum sayacı bot
   durunca/yeniden derlenince `_commit_rule_fires()` ile toplama eklenir;
   dashboard kümülatif gösterir.
6. ✅ **Dict üst sınırı.** `itc/dicts.py` `MAX_ENTRIES = 5000`; aşılırsa en eski
   anahtarlar atılır ve `WARNING` loglanır (`set`/`set_default`/`increment`).
   Yeni testler: `tests/test_studio_rules.py`.
7. ✅ **Analiz dosyaları.** `DougDougAnalysis.txt` (225 video, TR; her video için
   tek cümle konu + bir paragraf uygulanabilirlik; sonunda eksik gimmick'ler
   için modül/blok/DSL listesi ve İngilizce geliştirici prompt'u) ve
   `MarketAnalysis.txt` (TR; konumlandırma, tek seferlik+abonelik önerisi, pazar
   boşluğu, korsanlık önleme mimarisi, 90 günlük plan). İkisi de `.gitignore`
   içinde, repoya girmez.
8. ✅ **Exe açılmama teşhisi + sertleştirme.** Klasör exe'si headless modda
   sorunsuz çalışıyordu; sessiz çıkış ihtimallerine karşı:
   - `logs/startup-error.log` + `sys.excepthook`/`threading.excepthook`: donmuş
     pencere uygulamasında beklenmedik hata artık dosyaya yazılır ve
     `MessageBox` ile gösterilir (200 KB'da sıfırlanır).
   - `webview.create_window` da `try` içine alındı; native pencere hatası
     tarayıcı moduna düşer.
   - `_hold_open()`: app-mode tarayıcı 4 sn içinde kapanırsa (kilitli profil,
     ikinci örnek) normal tarayıcıda açıp sunucuyu ayakta tutar; eskiden süreç
     sessizce kapanıyordu.
   - `build_exe.bat` ile onedir exe + zip yeniden üretildi ve taşınabilirlik
     (başka klasöre kopyalayıp headless çalıştırma) doğrulandı.

9. ✅ **Son kapanış (commit `21715d9`).** `editor.notApplied` EN/TR metinleri
   kısmi uygulamaya göre güncellendi ("Kaydedildi. Geçerli kurallar etkin;
   aşağıdaki hataları düzeltin."). Exe yeniden derlendi, zip tazelendi ve
   frozen exe'de `/js/i18n.js` yeni metni döndürdüğü doğrulandı.

**Doğrulama:** `unittest discover -s tests -q` → **79 test geçti**;
`node --check` (app.js / blocks.js / i18n.js / docs.js) temiz; headless sunucu
smoke (`/api/state`, `POST /api/rules/toggle` key ile) 200; rebuild sonrası
frozen exe (`--port 8831`) `/health` + `/` + `/js/i18n.js` 200; frozen exe
smoke aşağıda §9'da.

---

## 3. Mimari ve veri akışı

```
                    studio_ui/ (HTML/CSS/JS + Blockly)
                              │  fetch /api/*
                              ▼
studio.py → itc.studio.app → StudioServer (aiohttp, 127.0.0.1:8766)
                              │
                              ├── StudioRuntime ── InteractiveBot (bot.py)
                              │        │                 ├── RuleBook (rules.py)
                              │        │                 ├── OBS / Overlay / Media / TTS
                              │        │                 └── TwitchChat / TwitchAPI
                              │        └── SSE: state / log / feed
                              │
                              └── dosyalar: %APPDATA%/InteractiveTwitchChat/
                                       config.yaml · program.json · ui.json
                                       code.itc · dicts.json · media/
                                       logs/studio.log · webview/
                                       browser-profile/
```

* **program.json** biçimi:
  ```json
  {"workspace": {"blocks": {"languageVersion": 0, "blocks": [ ... ]}},
   "meta": {"format": "itc-studio", "version": 1, "mode": "blocks"}}
  ```
  `workspace.blocks` doğrudan `Blockly.serialization.workspaces.save(ws)` çıktısıdır.
* **Kural bloğu** (`itc_rule`) alanları: `NAME` (text), `CONDITION` (input,
  condition bloğu), `DO` (statement input, action zinciri).
* Çalışırken kaydetme: `runtime.save_program_workspace()` derler; hata yoksa
  `session.bot.rules.replace(compiled.rules)` ile anında uygular.
* Blok değişkenleri `bot.vars` sözlüğündedir ve **her metin alanında**
  `{değişken}` olarak kullanılabilir (`ActionContext.render` + `extra`).

### önemli API uçları (`server.py`)
| Yöntem | Yol | Açıklama |
|---|---|---|
| GET | `/api/state` | `{state}`: app/ui/bot/config/program/features |
| GET | `/api/config` | Tam config (sırlar dahil; yerel uygulama) |
| POST | `/api/config` | Config kaydet; bot çalışıyorsa yeniden başlatır |
| GET | `/api/program` | `{program, issues, ruleCount}` |
| POST | `/api/program` | `{workspace}` kaydet + derle + uygula |
| POST | `/api/program/validate` | Sadece derle, `{issues, ruleCount}` |
| POST | `/api/program/test` | `{workspace \| source, content, user, roles[]}` → eşleşen kurallar |
| GET/POST | `/api/code` | Simple language kaynağını oku/kaydet + derle |
| GET/POST | `/api/mode` | `blocks` ↔ `dsl` modunu oku/değiştir |
| POST | `/api/bot/start` | `{mode:"live"\|"simulate", messages, delay}` |
| POST | `/api/bot/stop` | Botu durdur |
| GET | `/api/media` | `{items:[{name,path,size,modified,kind,url}]}` |
| POST | `/api/media/upload` | multipart `files`, max 300 MB/dosya |
| POST | `/api/media/delete` | `{path}` |
| GET | `/api/presets` | `{presets:[{id,name:{en,tr},description,source,workspace}]}` |
| POST | `/api/ui` | `{language:"en"\|"tr", theme:"dark"\|"light"}` |
| POST | `/api/rules/enabled` | `{enabled:bool}` → botu durdurmadan kural motorunu aç/kapa |
| POST | `/api/rules/toggle` | `{name, enabled}` → tek kuralı aç/kapa (`ui.json.disabledRules`) |
| GET | `/api/dicts` | `{summary:{ad:sayı}, data:{ad:{anahtar:değer}}}` |
| POST | `/api/dicts/clear` | `{name?}` → sözlüğü (veya tümünü) temizle |
| POST | `/api/open` | `{target:"data"\|"media"\|"overlay"\|"docs"}` |
| POST | `/api/quit` | Uygulamayı kapat |
| GET | `/api/events` | SSE: `hello`, `state`, `log`, `feed`, `bye` |

Not: `POST /api/program` gövdesi `{"workspace": <Blockly state>}` veya doğrudan
paket olabilir. `runtime` iki biçimi de kabul eder.

---

## 4. Python tarafındaki kritik ayrıntılar

* `InteractiveBot(config)` oluşturmak OBS/overlay sunucularını **başlatmaz**;
  preview bot güvenlidir.
* `bot.rules.replace(list)` — Studio'nun kullandığı atomik değişim.
* `rules.dispatch` şu olayları yayar: `rule_fired` (`(rule, message)`),
  `rule_error` (`rule`). Runtime bunları feed'e çevirir.
* Simülasyon `dry_run=True` zorlar; moderasyon gerçek Twitch'e gitmez.
* `runtime.start_bot("live")` önce `config.twitch.validate()` yapar; eksikse
  `{ok:false, code:"config", error}` döner (HTTP 400).
* `state["bot"]` alanları: `running, mode, simulationRunning, chatConnected,
  chatName, obsConnected, overlayStarted, overlayClients, messages, uptime,
  rules, mediaQueue, raffleActive, pollActive, error, startedAt`.
* `state["program"]`: `ruleCount, issues[{level,code,blockId,message,params}],
  savedAt`.
* `state["ui"]`: `language, theme, sidebar`. Arayüz açılışta `ui.language` ile
  localStorage'ı eşitlemeli; farklıysa kaydet + **sayfayı yenile** (Blockly
  yerelleştirmesi yükleme anında seçilir).
* `state["rules"]`: `[{name, enabled, fires, id, line}]` — çalışan bot varsa
  canlı `Rule` nesneleri, yoksa kayıtlı program; `enabled`, `ui.json`
  `disabledRules` listesini de yansıtır.
* `state["rulesEnabled"]`: global kural motoru anahtarı. `bot.rules_enabled`
  `False` iken `bot._handle_message` kural dispatch'ini atlar; built-in
  komutlar/sohbet/OBS/overlay çalışmaya devam eder.
* `state["dicts"]`: `{ad: kayıt_sayısı}`; detay `GET /api/dicts` ile alınır.
* Tema değişimi yeniden yükleme gerektirmez: `workspace.setTheme(...)`.

---

## 5. Derleyicinin kabul ettiği blok kataloğu (BİREBİR UYULMALI)

Alanlar `fields`, girişler ise `inputs`. Sayısal alanlar metne çevrilip
ayrıştırılır (virgül → nokta). Checkbox değerleri `"TRUE"`/`"FALSE"`.

### Kural
| type | alanlar / girişler |
|---|---|
| `itc_rule` | `NAME`; input `CONDITION`; statement `DO` |

### Koşullar (output: `Condition`)
| type | alanlar | değerler |
|---|---|---|
| `cond_always` | — | — |
| `cond_contains` | `TEXT`, `MODE`, `IGNORE_CASE` | MODE: contains/starts/ends/word/regex |
| `cond_from_user` | `USERS` | virgül/boşluk ayrık listeler |
| `cond_role` | `ROLE` | broadcaster/moderator/vip/subscriber/regular |
| `cond_nth` | `N`, `MODE` | MODE: exactly/every |
| `cond_random` | `PERCENT` | 0–100 |
| `cond_burst` | `COUNT`, `SECONDS` | |
| `cond_cooldown` | input `INNER`, `SECONDS`, `PER_USER` | PER_USER TRUE → kullanıcı başına |
| `cond_once` | input `INNER` | |
| `cond_and` | inputs `A`, `B` | |
| `cond_or` | inputs `A`, `B` | |
| `cond_not` | input `INNER` | |
| `cond_command` | `COMMAND`, `WHO` | WHO: everyone/admin |
| `cond_first_message` | — | |
| `cond_length` | `MIN`, `MAX` | |
| `cond_var` | `VAR`, `OP`, `VALUE` | OP: `= != > < >= <=` |

### Eylemler (statement)
| type | alanlar / girişler |
|---|---|
| `act_send_chat` | `TEXT` |
| `act_reply` | `TEXT` |
| `act_announce` | `TEXT`, `COLOR` (primary/blue/green/orange/purple) |
| `act_shoutout` | `USER` |
| `act_delete_message` | — |
| `act_ban_author` | `REASON` |
| `act_timeout_author` | `SECONDS`, `REASON` |
| `act_ban_user` | `USER`, `REASON` |
| `act_timeout_user` | `USER`, `SECONDS`, `REASON` |
| `act_unban_user` | `USER` |
| `act_play_media` | `PATH`, `SOURCE` (auto/obs/overlay), `VOLUME` (0–100), `DURATION`, `POSITION` (center/top/bottom/left/right/full), `TITLE` |
| `act_show_image` | `PATH`, `DURATION`, `POSITION`, `SIZE` (contain/cover) |
| `act_show_video` | `PATH`, `DURATION`, `POSITION`, `VOLUME` (0–100) |
| `act_show_text` | `TEXT`, `DURATION`, `POSITION` (top/center/bottom), `STYLE` (caption/huge/quiet) |
| `act_show_alert` | `TEXT`, `DURATION`, `TITLE` |
| `act_speak` | `TEXT`, `VOICE` |
| `act_obs_scene` | `SCENE` |
| `act_obs_source` | `SOURCE`, `STATE` (show/hide), `SCENE` |
| `act_obs_text` | `TEXT`, `SOURCE` |
| `act_obs_stop` | — |
| `act_obs_request` | `REQUEST`, `FIELDS` (JSON) |
| `act_wait` | `SECONDS` |
| `act_log` | `TEXT`, `LEVEL` (info/warning/error/debug) |
| `act_clear_overlay` | — |
| `act_clear_media` | — |
| `act_raffle_start` | `DURATION`, `KEYWORD`, `WINNERS` |
| `act_raffle_draw` | — |
| `act_raffle_cancel` | — |
| `act_poll_start` | `QUESTION`, `OPTIONS` (`\|` veya satır ayrık), `DURATION` |
| `act_poll_end` | — |
| `act_set_var` | `VAR`, `VALUE` |
| `act_change_var` | `VAR`, `AMOUNT` |
| `act_http` | `METHOD` (GET/POST/PUT/DELETE/PATCH), `URL`, `BODY`, `CONTENT_TYPE`, `HEADERS` (JSON), `SAVE_VAR` |
| `act_print_code` | `CODE` (çok satırlı) |
| `act_if` | input `CONDITION`; statement `DO`, `ELSE` |
| `act_repeat` | `TIMES`; statement `DO` |
| `act_random_branch` | statements `A`, `B` |

**Kural:** Yeni bir blok eklemek = `compiler.py` + `blocks.js` + `i18n.js` +
`blockCatalog` aynı anda güncellenir. İsimler yukarıdakiyle aynı olmalı.

Metin alanlarında kullanılabilen yer tutucular: `{name}`, `{user}`,
`{display_name}`, `{content}`, `{message}`, `{channel}`, `{count}`, `{n}` ve
tanımlı herhangi bir değişken adı.

### Simple language (`itc/studio/dsl.py`) — özet
* Her kural `when <koşul>` satırı + en az bir girintili (4 boşluk) eylem.
* Koşul örnekleri: `message is "!x"`, `message says "x"` (kelime),
  `message contains/starts with/ends with "x"`, `message matches "regex"`,
  `user is "a, b"`, `user has role vip`, `message count is N`,
  `message count is every N`, `random chance is N%`, `N messages in M seconds`,
  `first message`, `message length is between A and B`,
  `variable "x" is > N`, `and`/`or`/`not`, `always`.
* Başlık niteleyicileri: `only once`, `at most once every N seconds`
  (global cooldown), `once per user every N seconds`.
* Eylemler blok kataloğundaki karşılıklarıyla aynı adları kullanır
  (`send chat`, `reply`, `ban the author`, `timeout the author for N seconds`,
  `play media`, `show alert`, `show text`, `show image`, `switch scene`,
  `set variable`, `start giveaway`, `start poll`, `wait N seconds`, ...).
* Yapılar: `repeat N times:` + girinti; `if <koşul>:` / `else:`.
* Yorum `#`. Metinler çift tırnak. Hata → `line` alanlı `Issue`; UI
  `issue.dsl_<code>` çevirisiyle gösterir.

---

## 6. `app.js`'in yapması gerekenler (spesifikasyon)

### Açılış
1. `index.html` içinde `window.ITC_LANG` / `ITC_THEME` localStorage'dan gelir;
   `i18n.js` dilini ayarlar; Blockly + seçili `msg/<dil>.js` yüklenir.
2. `app.js` açılışta paralel: `GET /api/state`, `/api/config`, `/api/media`,
   `/api/program`.
3. Sunucudaki `ui.language` ile yerel dil farklıysa `localStorage`'ı güncelle ve
   `location.reload()`. Tema farklıysa temayı uygula.
4. Blockly'yi **yalnızca editör sayfası görünür olduğunda** başlat (gizli
   kapta 0 boyut sorunu). `renderer:"zelos"`, toolbox `ITC.buildToolbox()`,
   tema `ITC.blockThemes.dark|light`.
5. `Blockly.serialization.workspaces.load(program.workspace, ws)`.

### Editör
* Değişiklik dinleyicisi: UI olaylarını yok say; 1 sn debounce ile otomatik
  kaydet. Kaydet durumunu ("kaydediliyor / kaydedildi / hata") göster.
* Kaydet: `Blockly.serialization.workspaces.save(ws)` →
  `POST /api/program {workspace}`. Dönen `issues` ve `ruleCount` ile paneli güncelle.
* Ctrl+S kaydet; Ctrl+Enter test penceresi.
* Sorun paneli: her `issue` için tıkla → `workspace.highlightBlock(blockId)` +
  `workspace.centerOnBlock(blockId)`. Daralt/genişlet durumu localStorage.
* Test: mesaj/kullanıcı/roller → `/api/program/test`; eşleşen kural adlarını
  göster. (Eylemler çalıştırılmaz, sadece koşullar.)
* "Validate" kaydetmeden derleme yapar.

### Dashboard
* `state.bot` ile kartlar: mesaj, uptime, kural, sohbet, OBS, medya kuyruğu.
* Başlat: `POST /api/bot/start {mode:"live"}` veya
  `{mode:"simulate", messages, delay}`; hata → toast + `#bot-error`.
* Durdur: `/api/bot/stop`.
* SSE feed: `chat`, `rule`, `bot`, `notice`, `error`, `media`; filtre butonları
  all/chat/rules/bot/errors; en yeni üstte; en fazla 200 kayıt.

### SSE (`/api/events`)
* `hello`: `{state, logs, feed}` → durum/log/feed doldur.
* `state`: durum kartlarını güncelle.
* `log`: canlı log satırı ekle.
* `feed`: etkinlik ekle.
* `bye`: sunucu kapanıyor; EventSource'u kapat.

### Medya
* Grid: görsellerde `<img src=url>`, diğerlerinde tür ikonu; boyut; yolu kopyala;
  önizleme modalı; sil (onay modalı).
* Sürükle-bırak + dosya seçici → multipart `/api/media/upload`.
* Klasörü aç → `/api/open {target:"media"}`.

### Ayarlar
* `/api/config` ile şema tabanlı form: Twitch, OBS, Overlay, Media, Commands,
  TTS, Logging, General (dry_run), Interface (dil/tema).
* Kaydet → `POST /api/config`. Yanıtta `restarted` / `restartError` varsa uygun
  toast. Kaydettikten sonra `/api/config` ve `state` yenilenir.
* "Open data/media folder", "Quit" (`/api/quit`, onay modalı).

### Loglar
* `hello.logs` + canlı `log`; `<time> <LEVEL> <logger> <message>`; düzey filtresi,
  auto-scroll, istemci tarafı temizle.

### Yardım
* `ITC.blockCatalog` ve `ITC.t('blk.*' / 'tip.*')` üzerinden aranabilir blok
  başvurusu; yer tutucular ve kısayollar.

### Genel
* Tema: `document.documentElement[data-theme]`, `localStorage.itc.theme`,
  `POST /api/ui {theme}`, `workspace.setTheme`.
* Dil: `POST /api/ui {language}`, `localStorage.itc.lang`, `location.reload()`.
* Tüm metinler `data-i18n` / `ITC.t()` ile. HTML'e sabit Türkçe/İngilizce metin
  yazmayın.
* Fetch hataları kullanıcıya Türkçe/İngilizce toast olarak gösterilmeli.

---

## 7. Tasarım kuralları (kesin)

* **Neon yok, glow yok, gradient yok.** Sade, düz yüzeyler; ince kenarlıklar;
  küçük yarıçaplar (8–12 px); hafif gölgeler.
* İki tema: `:root[data-theme="dark"]` ve `[data-theme="light"]`; tüm renkler
  CSS değişkeni. Varsayılan koyu.
* **Emoji yok.** Yalnızca `index.html`'deki SVG sprite ikonları
  (`<svg><use href="#i-..."></use></svg>`). Yeni ikon gerekiyorsa sprite'a
  24×24 `stroke="currentColor"` sembol ekle.
* Yazı tipi: `system-ui, -apple-system, "Segoe UI", Roboto, sans-serif`.
* Erişilebilirlik: odak halkaları, `aria-label`, kontrast, klavye ile kullanım.
* Sidebar 240 px; <900 px'te ikon rayına daralır. İçerik en fazla ~1600 px.
* Blockly alanı kalan yüksekliği doldurmalı (`position:absolute; inset:0` +
  `ResizeObserver` ile `Blockly.svgResize`).
* Blok renkleri: koşullar teal, sohbet indigo, moderasyon gül, kaplama yeşil,
  OBS mor, oyunlar amber, değişkenler turuncu, kontrol mavi, gelişmiş gri,
  kural bloğu koyu gri. Her iki temada okunabilir, doygunluğu düşük tonlar.

---

## 8. Çalıştırma / doğrulama

```bash
# Bağımlılıklar (venv mevcut)
.venv/Scripts/python -m pip install -r requirements.txt
.venv/Scripts/python -m pip install pyinstaller pywebview

# Studio (tarayıcıda)
.venv/Scripts/python studio.py --browser --port 8766

# Yalnızca sunucu (headless doğrulama)
.venv/Scripts/python studio.py --no-window --no-browser

# Klasik bot / testler
.venv/Scripts/python run.py --simulate 200 --speed 0
.venv/Scripts/python -m unittest discover -s tests -q

# JS sözdizimi kontrolü
node --check studio_ui/js/app.js
node --check studio_ui/js/blocks.js
node --check studio_ui/js/i18n.js

# Görsel doğrulama (Edge headless ekran görüntüsü)
"/c/Program Files (x86)/Microsoft/Edge/Application/msedge.exe" \
  --headless=new --disable-gpu --window-size=1440,900 \
  --screenshot=.tmp/studio.png http://127.0.0.1:8766/
```

* Python: `.venv/Scripts/python.exe` → **3.15.2**. PyInstaller **6.22.3**,
  pywebview **6.2.1** kurulu. Pillow **yok** (ikon için saf stdlib kullan).
* Test verisi için `ITC_DATA_DIR` veya `--data-dir ./.tmp/data` kullanılabilir;
  varsayılan `%APPDATA%/InteractiveTwitchChat` kirlenmesin.

---

## 9. `.exe` paketleme (UYGULANMIŞ)

* **Kök neden:** eski spec `onefile` üretiyordu; onefile her açılışta kendini
  geçici klasöre açar. Kilitli Windows makinelerinde bu adım
  "cannot create temp files" ile patlayıp uygulamayı kapatıyordu.
* **Çözüm:** `InteractiveTwitchChat.spec` **onedir** yapıya çevrildi
  (`EXE(exclude_binaries=True)` + `COLLECT`). Çıktı:
  `dist/InteractiveTwitchChat/InteractiveTwitchChat.exe`; geçici klasör
  gerekmez. Kullanıcıya **klasörün tamamı** (veya zip) verilmeli.
* `datas`: `studio_ui/`, `overlay_assets/`, `docs/`, `assets/`,
  `media/README.md`, `README.md`, `DOCUMENTATION.md`.
  `hiddenimports`: `collect_submodules("itc")`; `webview` ve `obsws_python`
  kuruluysa `collect_all`.
* `build_exe.bat`: venv → bağımlılıklar → `pyinstaller --noconfirm --clean
  InteractiveTwitchChat.spec` → PowerShell ile
  `dist\InteractiveTwitchChat.zip`.
* Native pencere: pywebview `storage_path=%APPDATA%/InteractiveTwitchChat/webview`;
  `create_window`/`start` dahil her hata `_browser_fallback`'e düşer
  (Edge/Chrome `--app`, sonra normal tarayıcı). App-mode pencere 4 sn içinde
  kapanırsa `_hold_open()` normal tarayıcıyı açar ve sunucuyu ayakta tutar.
  Veri klasörü aynı; pencere kapanınca bot durur.
* **Sessiz çıkış teşhisi:** `_install_crash_logging()` her açılışta
  `%APPDATA%/InteractiveTwitchChat/logs/startup-error.log` dosyasına
  sürüm/donmuş bilgisini yazar; yakalanmamış hata (ana veya thread) traceback'i
  aynı dosyaya düşer ve donmuş modda `MessageBox` gösterilir. "Exe açılmıyor"
  diyen kullanıcıdan bu dosya istenmeli.
* Donmuş modda `itc/studio/paths.py` `sys._MEIPASS` kullanır; asset yolları
  buna göre çözülür. `multiprocessing.freeze_support()` `app.py`'de var.

---

## 10. Bilinen tuzaklar / notlar

* **Blockly gizli kapta inject edilirse 0 boyut** alır; sayfa görünürken inject et
  ve `Blockly.svgResize` çağır.
* Blockly dil dosyası (`msg/tr.js`) `Blockly.Msg`'yi yükler; dil değişiminde
  sayfa yeniden yüklenmeli. `document.write` index.html'de bunu yapar.
* Dinamik medya açılır listesi: `new Blockly.FieldDropdown(function(){...})`;
  özel değer için `field.setValidator` ile `prompt` kullan. Seçili değer medya
  listesinde yoksa seçeneklere ekle (aksi halde boş görünür).
* `field_number` değerleri sayı olarak serileşir; derleyici metne çevirir.
* `field_checkbox` serileşmiş değeri `"TRUE"`/`"FALSE"`; derleyici buna bakar.
* `act_if`/`act_repeat` gibi statement girişleri boşsa serileştirmede yoktur;
  derleyici `None` kabul eder.
* `itc_rule` blokları **yalnızca kök seviyededir**; birbirine `next` ile
  bağlanmamalı (derleyici sadece kök blokları gezer).
* Sunucuda `POST /api/program` / `POST /api/code` programı **her zaman
  kaydeder** ve hatalı kayıtları atlayıp geçerli kuralları yine uygular
  (`_apply_compiled`). Arayüz `errors[]` ile hangi kuralın atlandığını gösterir;
  tek hata tüm sekmeyi devre dışı bırakmaz.
* `runtime.state()` her 2 saniyede SSE ile yayınlanır; arayüz aynı değerleri
  tekrar tekrar toast'a çevirmemeli.
* Windows'ta `os.startfile` kullanılır; tarayıcı profil klasörü
  `data_dir/browser-profile`, pywebview profili `data_dir/webview` altında
  (geçici klasöre yazma gerektirmez).
* **Onefile'a geri dönmeyin.** `.exe` için daima `COLLECT` (onedir); hata
  "cannot create temp files" ise kullanıcı büyük olasılıkla tek dosyalık eski
  build'i çalıştırıyor veya klasörden yalnızca `.exe`'yi kopyalıyor.
* `docs/` site dili `html[data-lang]` ile gizlenir; yeni metin eklerken hem
  `.en` hem `.tr` sürümünü yazın, yoksa bir dilde boş görünür.
* Code sayfası `code.itc` + `program.json.meta.mode` kullanır; mod değişimi
  derlenmiş kuralları değiştirmez (ikisi de aynı `Rule` listesini üretir).
* Token'lar `config.yaml` içinde düz metindir (yerel uygulama). Dosya
  `.gitignore`'da; asla commit edilmemeli.
* `itc/bot.py` sonunda log mesajında emoji var ("Goodbye 👋") — bu **uygulama
  arayüzü değil**, mevcut kod; dokunmaya gerek yok. Arayüzde emoji kullanılmaz.
* **Dict'ler üst sınırlıdır.** Bir sözlük `MAX_ENTRIES = 5000` kaydı aşınca en
  eski anahtarlar atılır (loglanır); TTL yoktur, dashboard'daki tek sözlük/tümü
  temizle hâlâ geçerli. Sınıra ulaşan sözlükte eski izleyicilerin kaydı
  kaybolabilir — TTL istenirse değerleri `{v, t}` sarmalına çevirmek gerekir.
* **Kural tercihleri kararlı anahtarla saklanır** (`ui.json.disabledRules`):
  `block:<block_id>` veya `code:<ad>#<sıra>`. Eski düz adlar geriye uyumlu
  okunur; bir kuralı yeniden adlandırmak Blocks'ta tercihi bozmaz.
* `rules[].fires` dashboard'da **kümülatiftir** (`ui.json.ruleFires`); bot
  durunca/yeniden derlenince oturum sayacı toplama eklenir. Uygulama çökerse o
  oturumun sayacı yazılmamış olabilir (2 sn'lik state döngüsü değil, kapanış
  yazar).
* Preset'ler görsel editöre eklenirken blok id'leri yeniden yazılır ve yeni
  `itc_rule` kökleri mevcutların altına kaydırılır; aynı bloğu iki kez eklemek
  kopya kural üretir (bilinçli, kullanıcı kararı).
* `tests/` unittest tabanlıdır (CI `unittest discover` çalıştırır); `pytest`
  kurulu olmayabilir. Yerel koşum: `.venv/Scripts/python.exe -m unittest
  discover -s tests -q`.

---

## 11. Ajan için çalışma protokolü

1. Bu dosyayı oku; sadece değiştireceğin dosyaları aç.
2. Değişiklikten sonra `node --check` (JS) ve
   `.venv/Scripts/python.exe -m unittest discover -s tests -q` (Python)
   çalıştır. Mümkünse sunucuyu başlatıp headless ekran görüntüsüyle doğrula.
3. Bir kilometre taşı bitince bu dosyanın §2.4/§2.5 bölümlerini güncelle.
4. Kullanıcıya her zaman Türkçe özet ver; kod/commit mesajları İngilizce olabilir.
5. Commit/push yalnızca kullanıcı isterse. Commit mesajı sonuna:
   `Co-Authored-By: Claude Code <noreply@anthropic.com>`
