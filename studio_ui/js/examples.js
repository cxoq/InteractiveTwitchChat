/* InteractiveTwitchChat Studio — ready-made rule templates.
 *
 * Every entry is a complete, valid program in the simple language.  The
 * Examples page renders the list as an accordion: the title says what the
 * rule does, and the body explains when to use it and which setting or file
 * it expects.  "Use in Code editor" copies the source into the code page.
 *
 * Keep `code` free of double quotes inside the surrounding template literal.
 */
(function () {
  "use strict";

  var ITC = (window.ITC = window.ITC || {});

  ITC.exampleCategories = {
    welcome: { en: "Welcomes and milestones", tr: "Karşılama ve kilometre taşları" },
    commands: { en: "Chat commands", tr: "Sohbet komutları" },
    moderation: { en: "Moderation", tr: "Moderasyon" },
    games: { en: "Giveaways and polls", tr: "Çekiliş ve anketler" },
    media: { en: "Overlay and media", tr: "Kaplama ve medya" },
    variables: { en: "Variables and counters", tr: "Değişkenler ve sayaçlar" },
    events: { en: "Twitch events", tr: "Twitch olayları" },
    obs: { en: "OBS control", tr: "OBS kontrolü" },
    gamebridge: { en: "Game bridge and speech", tr: "Oyun köprüsü ve konuşma" },
    ai: { en: "AI helpers", tr: "Yapay zekâ yardımcıları" }
  };

  ITC.exampleTemplates = [
    {
      id: "first-message-greeting",
      cat: "welcome",
      title: { en: "Greet every viewer on their first message", tr: "Her izleyiciyi ilk mesajında karşıla" },
      desc: {
        en: "Replies to a viewer once, the first time they ever type in your chat. No cooldown is needed because the first-message trigger fires only once per person.",
        tr: "Bir izleyici sohbetinize ilk kez yazdığında ona bir kez yanıt verir. İlk mesaj koşulu kişi başına yalnızca bir kez çalıştığı için bekleme süresine gerek yoktur."
      },
      code: 'when first message\n    reply "Welcome to the stream, {name}! Glad you are here."'
    },
    {
      id: "hello-keyword",
      cat: "welcome",
      title: { en: "Answer anyone who says hello", tr: "Merhaba diyene yanıt ver" },
      desc: {
        en: "Watches every message for the word hello (anywhere in the sentence) and replies with a greeting. The trigger is case-insensitive by default.",
        tr: "Her mesajda merhaba kelimesini (cümlenin herhangi bir yerinde) arar ve bir karşılama ile yanıtlar. Koşul varsayılan olarak büyük/küçük harfe duyarsızdır."
      },
      code: 'when message contains "hello"\n    reply "Hey {name}! Welcome in."'
    },
    {
      id: "returning-viewer",
      cat: "welcome",
      title: { en: "Welcome back a named regular", tr: "Belirli bir düzenli izleyiciyi karşıla" },
      desc: {
        en: "Fires only for the logins listed in the condition. Separate several names with commas. Useful for inside jokes with your regulars.",
        tr: "Yalnızca koşulda listelenen giriş adları için çalışır. Birden çok adı virgülle ayırın. Düzenli izleyicilerinizle şakalaşmak için kullanışlıdır."
      },
      code: 'when from user "alice,bob"\n    reply "Look who is back: {name}!"'
    },
    {
      id: "subscriber-thanks",
      cat: "welcome",
      title: { en: "Thank a new subscriber", tr: "Yeni aboneye teşekkür et" },
      desc: {
        en: "Uses the EventSub subscription event, not chat. Enable EventSub in Settings first. The message can use {name} for the subscriber.",
        tr: "Sohbeti değil EventSub abonelik olayını kullanır. Önce Ayarlar'dan EventSub'u açın. Mesajda abone için {name} kullanılabilir."
      },
      code: 'when someone subscribes\n    announce "Thank you for subscribing, {name}!" as purple\n    reply "You are the best, {name}!"'
    },
    {
      id: "raid-welcome",
      cat: "welcome",
      title: { en: "Welcome a raid of any size", tr: "Her büyüklükteki raid'i karşıla" },
      desc: {
        en: "Reacts when another channel raids you. Add at least 50 viewers to ignore tiny raids. Raid events arrive through EventSub.",
        tr: "Başka bir kanal size raid gönderdiğinde tepki verir. Küçük raid'leri yok saymak için en az 50 izleyici ekleyin. Raid olayları EventSub üzerinden gelir."
      },
      code: 'when a raid arrives with at least 10 viewers\n    announce "Welcome raiders! Thanks for the raid." as blue'
    },
    {
      id: "cheer-thanks",
      cat: "welcome",
      title: { en: "Thank anyone who cheers bits", tr: "Bit gönderene teşekkür et" },
      desc: {
        en: "Fires on cheer events. Amount is in bits; use the cheer condition with a minimum to ignore 1-bit cheers.",
        tr: "Cheer olaylarında çalışır. Miktar bit cinsindendir; 1 bitlik cheer'leri yok saymak için koşula alt sınır ekleyin."
      },
      code: 'when someone cheers at least 50 bits\n    reply "Thanks for the {amount} bits, {name}!"'
    },
    {
      id: "cheer-bits-alert",
      cat: "events",
      title: { en: "Bits alert with name, amount and message", tr: "İsim, miktar ve mesajla bit uyarısı" },
      desc: {
        en: "Every cheer of 100 bits or more fills a second OBS text source with the sender, the exact bit count and the message that came with the bits, then shows an overlay alert. Chat cheers carry the same bits tag, so it works for both IRC cheer messages and EventSub cheers. Rename BitAlert to your own text source.",
        tr: "100 bit ve üzeri her cheer'de ikinci bir OBS metin kaynağına gönderenin adını, tam bit sayısını ve bitten sonra gelen mesajı yazar, ardından kaplamada uyarı gösterir. Sohbet cheer'leri de aynı bits etiketini taşıdığı için hem IRC cheer mesajlarında hem EventSub cheer'lerinde çalışır. BitAlert adını kendi metin kaynağınızla değiştirin."
      },
      code: 'when someone cheers at least 100 bits\n    set text "{name} sent {bits} bits: {content}" on source "BitAlert"\n    show alert "{name} sent {bits} bits!" for 6 seconds titled "CHEER"\n    announce "Thank you {name} for {bits} bits!" as orange'
    },
    {
      id: "every-hundred",
      cat: "welcome",
      title: { en: "Celebrate every 100th chat message", tr: "Her 100. sohbet mesajını kutla" },
      desc: {
        en: "Runs on message 100, 200, 300 and so on. The {count} placeholder shows the current message number.",
        tr: "100, 200, 300 ve sonraki mesajlarda çalışır. {count} yer tutucusu o anki mesaj numarasını gösterir."
      },
      code: 'every 100 messages\n    say "We just reached message {count}. Thanks for chatting!"'
    },
    {
      id: "milestone-once",
      cat: "welcome",
      title: { en: "Celebrate the 1000th message exactly once", tr: "1000. mesajı yalnızca bir kez kutla" },
      desc: {
        en: "only once makes sure the celebration never repeats, even if the bot restarts mid-session.",
        tr: "only once sayesinde bot oturum ortasında yeniden başlasa bile kutlama asla tekrarlanmaz."
      },
      code: 'when message number 1000 only once\n    show alert "Message 1000!" titled "MILESTONE" for 6 seconds\n    say "Thank you all for 1000 messages!"'
    },
    {
      id: "command-dance",
      cat: "commands",
      title: { en: "A dance command with a 10 second cooldown", tr: "10 saniye bekleme süreli dance komutu" },
      desc: {
        en: "Everyone can use it, but it runs at most once every 10 seconds across the whole chat. Change the file name to a clip in your media folder.",
        tr: "Herkes kullanabilir, ancak tüm sohbet için en fazla 10 saniyede bir çalışır. Dosya adını medya klasörünüzdeki bir klibe göre değiştirin."
      },
      code: 'when command "dance" at most once every 10 seconds\n    play media "dance.mp4"\n    show alert "Dance time!" for 3 seconds titled "HYPE"'
    },
    {
      id: "command-admin",
      cat: "commands",
      title: { en: "An admin-only command", tr: "Yalnızca yöneticilere açık komut" },
      desc: {
        en: "for admins limits the command to you, the broadcaster and the admin list in Settings. Use it for anything that changes the stream.",
        tr: "for admins komutu size, yayıncıya ve Ayarlar'daki yönetici listesine kısıtlar. Yayını değiştiren her şey için kullanın."
      },
      code: 'when command "raidmode" for admins\n    announce "Raid mode is on. Be nice to the new people!" as orange\n    switch scene to "Raid"'
    },
    {
      id: "command-roll",
      cat: "commands",
      title: { en: "Roll a virtual dice", tr: "Sanal zar at" },
      desc: {
        en: "Picks a random result with an if/else block. The random condition accepts any percentage.",
        tr: "If/else bloğu ile rastgele bir sonuç seçer. Rastgele koşulu herhangi bir yüzde değeri alır."
      },
      code: 'when command "roll"\n    if randomly 50%:\n        say "{name} rolled a natural 20!"\n    else:\n        say "{name} rolled a 7. Better luck next time."'
    },
    {
      id: "command-dice",
      cat: "variables",
      title: { en: "Roll a real die and store the result", tr: "Gerçek zar at ve sonucu sakla" },
      desc: {
        en: "The random value block stores a number between the two limits. Change 1 and 6 to any range, then reuse {roll} in later rules or OBS text. Every run picks a new number.",
        tr: "Rastgele değer bloğu iki sınır arasında bir sayı saklar. 1 ve 6'yı istediğiniz aralıkla değiştirin, sonra {roll} değerini başka kurallarda veya OBS metninde kullanın. Her çalışmada yeni bir sayı seçilir."
      },
      code: 'when command "dice"\n    set variable roll to random 1 6\n    reply "{name} rolled {roll}!"\n\nwhen command "loot"\n    set variable roll to random 1 100\n    say "{name} looted a chest and found {roll} gold."'
    },
    {
      id: "command-coinflip",
      cat: "commands",
      title: { en: "Flip a coin", tr: "Yazı tura at" },
      desc: {
        en: "A 50 percent chance with two outcomes. Add a cooldown if chat spams the command.",
        tr: "İki sonuçlu yüzde 50 şans. Sohbet komutu spam'larsa bekleme süresi ekleyin."
      },
      code: 'when command "coin" at most once every 3 seconds\n    if randomly 50%:\n        reply "Heads!"\n    else:\n        reply "Tails!"'
    },
    {
      id: "command-shoutout",
      cat: "commands",
      title: { en: "Shout out the person who asks", tr: "İsteyen kişiye shoutout ver" },
      desc: {
        en: "Uses the sender shorthand. Replace sender with a quoted name to shout out somebody else.",
        tr: "Gönderen kısayolunu kullanır. Başka birine shoutout vermek için sender yerine tırnak içinde bir ad yazın."
      },
      code: 'when command "so"\n    shoutout sender\n    reply "Go follow {name}, they are great!"'
    },
    {
      id: "command-repeat",
      cat: "commands",
      title: { en: "Repeat a message three times", tr: "Bir mesajı üç kez tekrarla" },
      desc: {
        en: "The repeat block runs its indented actions a fixed number of times. wait adds a pause between messages.",
        tr: "Tekrar bloğu girintili eylemlerini belirli sayıda çalıştırır. wait mesajlar arasına bekleme ekler."
      },
      code: 'when command "hype" for admins\n    repeat 3 times:\n        say "HYPE HYPE HYPE"\n        wait 1 second'
    },
    {
      id: "command-countdown",
      cat: "commands",
      title: { en: "Run a three-step countdown on the overlay", tr: "Kaplamada üç adımlı geri sayım çalıştır" },
      desc: {
        en: "Shows three numbers with a one second pause. The overlay must be open in OBS or a browser.",
        tr: "Bir saniye arayla üç sayı gösterir. Kaplama OBS'te veya tarayıcıda açık olmalıdır."
      },
      code: 'when command "countdown" for admins\n    show text "3" for 1 second at center as huge\n    wait 1 second\n    show text "2" for 1 second at center as huge\n    wait 1 second\n    show text "1" for 1 second at center as huge'
    },
    {
      id: "command-fact",
      cat: "commands",
      title: { en: "Fetch a cat fact from a public API", tr: "Herkese açık API'den kedi bilgisi al" },
      desc: {
        en: "Makes an HTTP GET request and stores the response in the variable fact. Works without an API key; the endpoint is a third-party service.",
        tr: "HTTP GET isteği yapar ve yanıtı fact değişkenine kaydeder. API anahtarı gerektirmez; adres üçüncü taraf bir servistir."
      },
      code: 'when command "catfact" at most once every 10 seconds\n    send http get "https://catfact.ninja/fact" saving result in "fact"\n    say "Cat fact: {fact}"'
    },
    {
      id: "command-hello-function",
      cat: "commands",
      title: { en: "Reuse one greeting with a function", tr: "Bir karşılamayı fonksiyonla yeniden kullan" },
      desc: {
        en: "A function groups actions and takes parameters. Call it from as many rules as you like; parameters become placeholders inside the body.",
        tr: "Bir fonksiyon eylemleri gruplar ve parametre alır. İstediğiniz kadar kuraldan çağırın; parametreler gövde içinde yer tutucuya dönüşür."
      },
      code: 'function welcome with message, who\n    reply "{message}, {who}!"\n\nwhen command "hello"\n    call welcome with "Hello", "{name}"\n\nwhen first message\n    call welcome with "Welcome aboard", "{name}"'
    },
    {
      id: "mod-badword",
      cat: "moderation",
      title: { en: "Delete a message containing a bad word", tr: "Kötü kelime içeren mesajı sil" },
      desc: {
        en: "Deletes the triggering message and times the sender out for ten minutes. Change the word and the duration to fit your chat.",
        tr: "Tetikleyen mesajı siler ve göndereni on dakika susturur. Kelimeyi ve süreyi sohbetinize göre değiştirin."
      },
      code: 'when message contains "badword"\n    delete their message\n    timeout sender for 600 seconds because "bad language"\n    log "{user} was timed out" as warning'
    },
    {
      id: "mod-long-message",
      cat: "moderation",
      title: { en: "Delete very long messages", tr: "Çok uzun mesajları sil" },
      desc: {
        en: "Catches walls of text before they flood the chat. The length is character count; adjust the number to taste.",
        tr: "Sohbeti dolduran uzun metinleri yakalar. Uzunluk karakter sayısıdır; sayıyı kendi zevkinize göre ayarlayın."
      },
      code: 'when message is longer than 450\n    delete their message\n    log "Deleted a long message from {user}" as info'
    },
    {
      id: "mod-spam-burst",
      cat: "moderation",
      title: { en: "React when chat moves too fast", tr: "Sohbet çok hızlanınca tepki ver" },
      desc: {
        en: "A burst trigger fires when at least N messages arrive inside the time window. Handy for slowing down hype moments or detecting spam.",
        tr: "Seri mesaj koşulu, zaman aralığında en az N mesaj geldiğinde çalışır. Hype anlarını yavaşlatmak veya spam yakalamak için kullanışlıdır."
      },
      code: 'when 20 messages in 5 seconds at most once every 30 seconds\n    say "Whoa, slow down a little. Chat is moving fast!"'
    },
    {
      id: "mod-first-message-ban",
      cat: "moderation",
      title: { en: "Ban the 1000th message author", tr: "1000. mesajın sahibini yasakla" },
      desc: {
        en: "A joke rule for milestone streams: whoever sends message 1000 gets banned. only once keeps it from repeating.",
        tr: "Kilometre taşı yayınları için şaka kuralı: 1000. mesajı gönderen yasaklanır. only once tekrar etmesini engeller."
      },
      code: 'when message number 1000 only once\n    show alert "{name} sent message 1000" titled "BAN HAMMER" for 6 seconds\n    ban sender because "Sent the 1000th message"'
    },
    {
      id: "mod-timeout-command",
      cat: "moderation",
      title: { en: "Timeout a named user with a command", tr: "Komutla belirli bir kullanıcıyı sustur" },
      desc: {
        en: "Type cool followed by the login to time out, for example cool troublemaker. The command is admin-only.",
        tr: "Yöneticilere özel moderasyon kısayolu. Sohbet komutu adı taşıyamadığı için başka biri gerektiğinde eylemdeki tırnak içi giriş adını düzenleyin."
      },
      code: 'when command "cool" for admins\n    timeout "{arg1}" for 300 seconds because "Cool down"\n    reply "{arg1} can come back in five minutes."'
    },
    {
      id: "mod-unban",
      cat: "moderation",
      title: { en: "Lift a ban from chat", tr: "Sohbetten yasağı kaldır" },
      desc: {
        en: "Type unban followed by the login to free, for example unban troublemaker. Keep it admin-only so viewers cannot free each other.",
        tr: "Eylemde yazılan giriş adının yasağını kaldırır. İzleyiciler birbirini serbest bırakamasın diye yalnızca yöneticilere açık tutun."
      },
      code: 'when command "unban" for admins\n    unban user "{arg1}"\n    say "The ban has been lifted for {arg1}."'
    },
    {
      id: "mod-announce",
      cat: "moderation",
      title: { en: "Post a highlighted announcement", tr: "Öne çıkan bir duyuru gönder" },
      desc: {
        en: "Type announce followed by your message. Announcements stand out in chat; colours are primary, blue, green, orange and purple.",
        tr: "announce komutundan sonra mesajınızı yazın. Duyurular sohbette öne çıkar; renkler primary, blue, green, orange ve purple'dır."
      },
      code: 'when command "announce" for admins\n    announce "{args}" as green'
    },
    {
      id: "mod-sentiment",
      cat: "moderation",
      title: { en: "Notice messages that feel negative", tr: "Olumsuz hissettiren mesajları fark et" },
      desc: {
        en: "Uses a small built-in word list, not AI, so it is instant and free. Treat the result as a hint, not a verdict.",
        tr: "Yapay zekâ değil, yerleşik küçük bir kelime listesi kullanır; bu yüzden anında ve ücretsizdir. Sonucu kesin hüküm değil, ipucu olarak görün."
      },
      code: 'when message feels "negative"\n    log "Negative message from {user}: {content}" as warning'
    },
    {
      id: "mod-unique-message",
      cat: "moderation",
      title: { en: "First person to say something wins", tr: "Bir şeyi ilk söyleyen kazanır" },
      desc: {
        en: "Matches only when nobody sent almost the same text in the last five minutes. Great for 'first one to type X' games.",
        tr: "Son beş dakikada neredeyse aynı metni kimse göndermediyse eşleşir. 'İlk X yazan' oyunları için harikadır."
      },
      code: 'when message is unique and message is the word "banana" only once\n    announce "{name} was the first to say banana. Legend." as orange'
    },
    {
      id: "giveaway-start",
      cat: "games",
      title: { en: "Start a giveaway with your own duration and winners", tr: "Süresi ve kazanan sayısı senin verdiğin çekiliş" },
      desc: {
        en: "The admin writes the duration in seconds and the number of winners after the command, for example giveaway 120 2. Chat enters by typing join (the prefix is added automatically). With no arguments the rule uses 120 seconds and one winner.",
        tr: "Yönetici komuttan sonra süreyi saniye ve kazanan sayısını yazar, örneğin giveaway 120 2. Sohbet join yazarak katılır (prefix otomatik eklenir). Argüman verilmezse kural 120 saniye ve bir kazanan kullanır."
      },
      code: 'when command "giveaway" for admins\n    start giveaway for {arg1} seconds keyword "join" with {arg2} winners\n    announce "Giveaway started! Type join to enter." as green'
    },
    {
      id: "giveaway-draw",
      cat: "games",
      title: { en: "Draw a giveaway winner", tr: "Çekiliş kazananını çek" },
      desc: {
        en: "Picks a random entrant immediately. Run it after the entry window closes.",
        tr: "Katılımcılardan hemen rastgele birini seçer. Katılım süresi kapandıktan sonra çalıştırın."
      },
      code: 'when command "drawwinner" for admins\n    draw giveaway'
    },
    {
      id: "giveaway-cancel",
      cat: "games",
      title: { en: "Cancel a running giveaway", tr: "Süren çekilişi iptal et" },
      desc: {
        en: "Stops the drawing without picking a winner. Useful when a raid turns the chat chaotic.",
        tr: "Kazanan seçmeden çekilişi durdurur. Bir raid sohbeti karıştırdığında kullanışlıdır."
      },
      code: 'when command "cancelgiveaway" for admins\n    cancel giveaway\n    say "Giveaway cancelled. No winner this time."'
    },
    {
      id: "poll-start",
      cat: "games",
      title: { en: "Start a 90 second poll", tr: "90 saniyelik anket başlat" },
      desc: {
        en: "Chat votes with 1, 2 or 3. Polls support two to eight options.",
        tr: "Sohbet 1, 2 veya 3 ile oy verir. Anketler iki ile sekiz seçeneği destekler."
      },
      code: 'when command "poll" for admins\n    start poll "What should we play?" with "Minecraft", "Valorant", "Just Chatting" for 90 seconds\n    announce "Vote with 1, 2 or 3!" as blue'
    },
    {
      id: "poll-end",
      cat: "games",
      title: { en: "Close the current poll", tr: "Açık anketi kapat" },
      desc: {
        en: "Ends voting and shows the final tally. The bot announces the result.",
        tr: "Oylamayı bitirir ve son sayımı gösterir. Bot sonucu duyurur."
      },
      code: 'when command "endpoll" for admins\n    end poll\n    say "Poll closed. Thanks for voting!"'
    },
    {
      id: "media-dance",
      cat: "media",
      title: { en: "Play a video clip on command", tr: "Komutla video klip oynat" },
      desc: {
        en: "The file name must exist in the Media page. Source auto uses OBS when connected, otherwise the overlay.",
        tr: "Dosya adı Medya sayfasında bulunmalıdır. Kaynak auto ise bağlıyken OBS'i, değilse kaplamayı kullanır."
      },
      code: 'when command "clip"\n    play media "funny.mp4"\n    show alert "Clip incoming!" for 3 seconds titled "MEDIA"'
    },
    {
      id: "media-sound",
      cat: "media",
      title: { en: "Play a sound effect at lower volume", tr: "Daha düşük seste ses efekti çal" },
      desc: {
        en: "Volume is a percentage. Sound effects are queued so two commands in a row do not cut each other off.",
        tr: "Ses yüzdedir. Ses efektleri kuyruğa alınır; art arda iki komut birbirini kesmez."
      },
      code: 'when command "ding"\n    play sound "ding.mp3" volume 60'
    },
    {
      id: "media-meme",
      cat: "media",
      title: { en: "Show a meme image in the overlay", tr: "Kaplamada meme görseli göster" },
      desc: {
        en: "Images can be fitted with contain or cover. The overlay is transparent except where the image appears.",
        tr: "Görseller contain veya cover ile sığdırılır. Kaplama, görselin göründüğü yer dışında şeffaftır."
      },
      code: 'when message contains "pog"\n    show image "pog.png" for 4 seconds at center fit cover'
    },
    {
      id: "media-clear",
      cat: "media",
      title: { en: "Clear everything from the overlay", tr: "Kaplamadaki her şeyi temizle" },
      desc: {
        en: "Removes every overlay element. Use clear media instead to only empty the media queue.",
        tr: "Tüm kaplama öğelerini kaldırır. Yalnızca medya kuyruğunu boşaltmak için clear media kullanın."
      },
      code: 'when command "clearoverlay" for admins\n    clear overlay\n    log "Overlay cleared by {user}" as info'
    },
    {
      id: "media-stop",
      cat: "media",
      title: { en: "Stop the current playback", tr: "Mevcut oynatmayı durdur" },
      desc: {
        en: "Stops video or audio that is playing now. Useful when a long clip needs an emergency brake.",
        tr: "Şu anda oynayan video veya sesi durdurur. Uzun bir klip acil fren gerektirdiğinde kullanışlıdır."
      },
      code: 'when command "stop" for admins\n    stop media\n    say "Playback stopped."'
    },
    {
      id: "overlay-count",
      cat: "media",
      title: { en: "Show the message count on screen", tr: "Mesaj sayısını ekranda göster" },
      desc: {
        en: "Uses the {count} placeholder in overlay text. Position and style are fixed per rule.",
        tr: "Kaplama metninde {count} yer tutucusunu kullanır. Konum ve stil kural başına sabittir."
      },
      code: 'every 10 messages\n    show text "Messages: {count}" for 3 seconds at top as caption'
    },
    {
      id: "overlay-user",
      cat: "media",
      title: { en: "Put the latest chatter on screen", tr: "Son sohbet edeni ekrana koy" },
      desc: {
        en: "Combines message text and display name. Add a cooldown if the overlay gets too busy.",
        tr: "Mesaj metni ile görünen adı birleştirir. Kaplama çok yoğunlaşırsa bekleme süresi ekleyin."
      },
      code: 'when message contains "hi"\n    show text "{name}: {content}" for 4 seconds at bottom as quiet'
    },
    {
      id: "var-points",
      cat: "variables",
      title: { en: "Show and add to a shared points pool", tr: "Ortak puan havuzunu göster ve artır" },
      desc: {
        en: "Keeps one number in a variable and lets chat see it. For per-viewer values, make one variable per viewer name, for example points_alice.",
        tr: "Bir sayıyı değişkende tutar ve sohbetin görmesini sağlar. İzleyici başına değer için her izleyici adına bir değişken yapın, örneğin points_alice."
      },
      code: 'when command "points"\n    reply "The stream pool has {points} points."\n\nwhen command "addpoints" for admins\n    increase variable "points" by 10\n    say "10 points added. Pool: {points}"'
    },
    {
      id: "var-wins",
      cat: "variables",
      title: { en: "Count how many times a command was used", tr: "Bir komutun kaç kez kullanıldığını say" },
      desc: {
        en: "increase adds to a stored number. Run the reset command when you start a new stream.",
        tr: "increase saklanan sayıya ekler. Yeni yayın başlattığınızda sıfırlama komutunu çalıştırın."
      },
      code: 'when command "bonus"\n    increase variable "bonus" by 1\n    reply "Bonus counter is now {bonus}."\n\nwhen command "resetbonus" for admins\n    set variable "bonus" to "0"\n    say "Bonus counter reset."'
    },
    {
      id: "var-deaths",
      cat: "variables",
      title: { en: "Track a death counter", tr: "Ölüm sayacını takip et" },
      desc: {
        en: "A manual counter for games. decrease subtracts one each time; the overlay text reads the same variable.",
        tr: "Oyunlar için manuel sayaç. decrease her seferinde bir çıkarır; kaplama metni aynı değişkeni okur."
      },
      code: 'when command "died" for admins\n    increase variable "deaths" by 1\n    say "Deaths: {deaths}. Pain."\n    show text "Deaths: {deaths}" for 5 seconds at top as huge'
    },
    {
      id: "var-check",
      cat: "variables",
      title: { en: "Unlock a message after enough points", tr: "Yeterli puandan sonra mesajı aç" },
      desc: {
        en: "Uses a variable condition inside an if block. Values are compared as numbers when possible.",
        tr: "If bloğu içinde değişken koşulu kullanır. Değerler mümkün olduğunda sayı olarak karşılaştırılır."
      },
      code: 'when command "secret"\n    if variable "points" is at least 100:\n        reply "Secret unlocked. You are a legend, {name}."\n    else:\n        reply "You need 100 points for this one."'
    },
    {
      id: "var-viewers",
      cat: "variables",
      title: { en: "React when the stream gets busy", tr: "Yayın kalabalıklaşınca tepki ver" },
      desc: {
        en: "Reads the live viewer count that Twitch reports about once a minute. Needs EventSub enabled.",
        tr: "Twitch'in yaklaşık dakikada bir bildirdiği canlı izleyici sayısını okur. EventSub açık olmalıdır."
      },
      code: 'when viewers at least 25 at most once every 300 seconds\n    say "We have {viewers} viewers right now. Welcome everyone!"'
    },
    {
      id: "event-sub",
      cat: "events",
      title: { en: "Special thank-you for tier 2 and above", tr: "Tier 2 ve üstü için özel teşekkür" },
      desc: {
        en: "At tier 2 means the subscription must be at least tier 2. Lower tiers are ignored by this rule.",
        tr: "At tier 2 aboneliğin en az tier 2 olması gerekir. Daha düşük kademeler bu kural tarafından yok sayılır."
      },
      code: 'when someone subscribes at tier 2\n    announce "A big thank you to {name} for tier {tier}!" as purple\n    play sound "applause.mp3" volume 50'
    },
    {
      id: "event-raid-alert",
      cat: "events",
      title: { en: "Show a raid alert with viewer count", tr: "İzleyici sayısıyla raid uyarısı göster" },
      desc: {
        en: "The raid condition can filter small raids. The alert gives you a visual pop on stream.",
        tr: "Raid koşulu küçük raid'leri filtreleyebilir. Uyarı, yayında görsel bir patlama sağlar."
      },
      code: 'when a raid arrives with at least 25 viewers\n    show alert "Welcome raiders! {viewers} new friends." for 6 seconds titled "RAID"\n    announce "Thanks for the raid!" as blue'
    },
    {
      id: "event-ai-moderation",
      cat: "events",
      title: { en: "Let AI flag suspicious messages", tr: "Yapay zekânın şüpheli mesajları işaretlemesini sağla" },
      desc: {
        en: "The condition asks the AI helper a yes/no question for each message. AI must be enabled in Settings and this costs one request per message, so keep the trigger narrow.",
        tr: "Koşul her mesaj için yapay zekâ yardımcısına evet/hayır sorusu sorar. Ayarlar'da AI açık olmalı ve bu her mesaj için bir istek harcar; tetikleyiciyi dar tutun."
      },
      code: 'when message is longer than 20 and ai judges "does this look like spam or an advertisement?"\n    delete their message\n    log "AI flagged a message from {user}" as warning'
    },
    {
      id: "obs-scene",
      cat: "obs",
      title: { en: "Switch to a scene on command", tr: "Komutla sahne değiştir" },
      desc: {
        en: "Type scene followed by any scene name, for example scene Gaming. Needs OBS WebSocket enabled and matching credentials in Settings; the name must match OBS exactly.",
        tr: "Komuttan sonra herhangi bir sahne adı yazın, örneğin scene Gaming. OBS WebSocket'in açık ve Ayarlar'daki bilgilerin eşleşiyor olması gerekir; ad OBS ile tam eşleşmelidir."
      },
      code: 'when command "scene" for admins\n    switch scene to "{args}"\n    announce "Switched the stream scene." as green'
    },
    {
      id: "obs-source",
      cat: "obs",
      title: { en: "Hide and show a webcam source", tr: "Webcam kaynağını gizle ve göster" },
      desc: {
        en: "Type sourceoff or sourceon followed by any source name, for example sourceoff Webcam. Use the exact name from OBS.",
        tr: "sourceoff veya sourceon komutundan sonra kaynak adını yazın, örneğin sourceoff Webcam. OBS'teki adı tam olarak kullanın."
      },
      code: 'when command "sourceoff" for admins\n    hide source "{args}"\n\nwhen command "sourceon" for admins\n    show source "{args}"'
    },
    {
      id: "obs-text",
      cat: "obs",
      title: { en: "Update an OBS text source with the latest message", tr: "OBS metin kaynağını son mesajla güncelle" },
      desc: {
        en: "Changes the text of a source without touching the scene. Add a cooldown to avoid rapid updates.",
        tr: "Sahneye dokunmadan bir kaynağın metnini değiştirir. Hızlı güncellemelerden kaçınmak için bekleme süresi ekleyin."
      },
      code: 'when message contains "question" at most once every 5 seconds\n    set text "{name} asks: {content}" on source "Latest"'
    },
    {
      id: "obs-two-texts",
      cat: "obs",
      title: { en: "Edit two OBS text sources from chat", tr: "İki OBS metin kaynağını sohbetten düzenle" },
      desc: {
        en: "The admin types what should appear after the command and the whole rest of the line becomes the source text. toptext Back in 5 minutes writes any text to TopText, while bottomtext controls a second source. The source names must match OBS exactly.",
        tr: "Yönetici komuttan sonra görünecek metni yazar ve satırın geri kalanının tamamı kaynak metni olur. toptext 5 dakika sonra dönüyorum herhangi bir metni TopText'e yazar; bottomtext ikinci kaynağı yönetir. Kaynak adları OBS ile tam eşleşmelidir."
      },
      code: 'when command "toptext" for admins\n    set text "{args}" on source "TopText"\n\nwhen command "bottomtext" for admins\n    set text "{args}" on source "BottomText"'
    },
    {
      id: "obs-mute-alert",
      cat: "obs",
      title: { en: "Alert on screen when a moderator speaks", tr: "Moderatör konuşunca ekranda uyar" },
      desc: {
        en: "Combines a role condition with an overlay alert. The from a moderator condition uses the broadcaster's chat badges.",
        tr: "Rol koşulunu kaplama uyarısıyla birleştirir. from a moderator koşulu yayıncının sohbet rozetlerini kullanır."
      },
      code: 'when from a moderator and message contains "important"\n    show alert "Moderator announcement!" for 4 seconds titled "HEADS UP"\n    say "Listen up, chat."'
    },
    {
      id: "bridge-event",
      cat: "gamebridge",
      title: { en: "React to an event from a connected game", tr: "Bağlı oyundan gelen olaya tepki ver" },
      desc: {
        en: "The game sends an event through the local bridge. Leave the optional from name empty to accept every player.",
        tr: "Oyun yerel köprü üzerinden olay gönderir. Her oyuncuyu kabul etmek için isteğe bağlı from adını boş bırakın."
      },
      code: 'when game event "snake_died" from "alice"\n    say "Alice died at length {value}. Respect."\n    show text "SNAKE DOWN" for 3 seconds at center as huge'
    },
    {
      id: "bridge-command",
      cat: "gamebridge",
      title: { en: "Send a command to the game from chat", tr: "Sohbetten oyuna komut gönder" },
      desc: {
        en: "The action sends a named command with arguments over the bridge. The game decides what the arguments mean.",
        tr: "Eylem köprü üzerinden argümanlarla adlandırılmış bir komut gönderir. Argümanların anlamına oyun karar verir."
      },
      code: 'when command "flash" for admins\n    send game "flash" with "red"\n    say "Screen flashed!"'
    },
    {
      id: "speech-phrase",
      cat: "gamebridge",
      title: { en: "Trigger a rule when you say a phrase", tr: "Bir ifade söylediğinizde kuralı tetikle" },
      desc: {
        en: "Uses microphone speech recognition. Enable speech in Settings and pick a model; recognition stays local.",
        tr: "Mikrofon konuşma tanımayı kullanır. Ayarlar'dan konuşmayı açın ve bir model seçin; tanıma yerelde kalır."
      },
      code: 'when I say "clutch"\n    play sound "airhorn.mp3" volume 50\n    show text "CLUTCH!" for 3 seconds at center as huge'
    },
    {
      id: "ai-welcome",
      cat: "ai",
      title: { en: "Generate a fresh welcome message with AI", tr: "Yapay zekâ ile taze bir karşılama mesajı üret" },
      desc: {
        en: "Sends a prompt and stores the answer in a variable. Add a cooldown; each run costs one AI request. The answer is spoken as plain text.",
        tr: "Bir istem gönderir ve yanıtı değişkende saklar. Bekleme süresi ekleyin; her çalışma bir AI isteği harcar. Yanıt düz metin olarak gönderilir."
      },
      code: 'when first message at most once every 60 seconds\n    ask ai "Write a short, friendly welcome for a Twitch viewer named {name}. One sentence." saving result in "reply"\n    say "{reply}"'
    },
    {
      id: "ai-recap",
      cat: "moderation",
      title: { en: "Trim very long messages without AI", tr: "Yapay zekâ olmadan çok uzun mesajları kısalt" },
      desc: {
        en: "Every action and notification is built in. Long introductions are answered with their length and word count, so chat gets a useful summary without spending an AI request.",
        tr: "Bütün eylemler ve bildirimler yerleşiktir. Uzun tanıtım mesajlarına uzunluk ve kelime sayısıyla yanıt verilir; böylece AI isteği harcamadan sohbet faydalı bir özet alır."
      },
      code: 'when message is longer than 120 at most once every 30 seconds\n    reply "That was {chars} characters and {words} words, {name}. Thanks for the detail!"\n    log "{user} sent a long message ({chars} chars)" as info'
    },

    /* ---- Advanced multi-block examples --------------------------- */
    {
      id: "adv-points-shop",
      cat: "variables",
      title: { en: "Advanced: daily points shop", tr: "Gelişmiş: günlük puan dükkânı" },
      desc: {
        en: "Combines a daily cooldown, a dictionary, a variable check and chat replies. Dictionaries keep one value per viewer; the cooldown limits the command to once an hour.",
        tr: "Günlük bekleme süresini, bir sözlüğü, değişken kontrolünü ve sohbet yanıtlarını birleştirir. Sözlükler izleyici başına bir değer tutar; bekleme süresi komutu saatte bire indirir."
      },
      code: 'when command "daily" at most once every 3600 seconds\n    set default in dict "points" key "{user}" to "0"\n    change dict "points" key "{user}" by 10\n    reply "You collected 10 points, {name}!"\n\nwhen command "spend"\n    if dict "points" key "{user}" is at least 50:\n        change dict "points" key "{user}" by -50\n        say "{name} spent 50 points!"\n    else:\n        reply "You need 50 points first, {name}."'
    },
    {
      id: "adv-http-scoreboard",
      cat: "gamebridge",
      title: { en: "Advanced: live scoreboard from HTTP", tr: "Gelişmiş: HTTP'den canlı skor tablosu" },
      desc: {
        en: "Calls an HTTP endpoint, stores the response in a variable, then sends it to the game and reads it in chat. Add a cooldown so a busy chat does not hammer the endpoint.",
        tr: "Bir HTTP adresini çağırır, yanıtı değişkende saklar, ardından oyuna gönderir ve sohbette okur. Yoğun sohbetin adresi dövmemesi için bekleme süresi ekleyin."
      },
      code: 'when command "score" at most once every 30 seconds\n    send http get "http://127.0.0.1:8080/score" saving result in "score"\n    reply "Current score: {score}"\n    send game "show_score" with "value={score}"'
    },
    {
      id: "adv-obs-director",
      cat: "obs",
      title: { en: "Advanced: one-command OBS director", tr: "Gelişmiş: tek komutla OBS yönetimi" },
      desc: {
        en: "Changes the scene, updates a text source and hides the webcam together. A second rule restores everything. Works only when OBS is connected in Settings.",
        tr: "Sahneyi değiştirir, bir metin kaynağını günceller ve kamerayı birlikte gizler. İkinci kural her şeyi geri getirir. Yalnızca Ayarlar'da OBS bağlıyken çalışır."
      },
      code: 'when command "brb" for admins\n    switch scene to "BRB"\n    set text "Back in a minute" on source "Title"\n    hide source "{args}"\n\nwhen command "back" for admins\n    show source "{args}"\n    set text "Live now" on source "Title"\n    switch scene to "Main"'
    },
    {
      id: "adv-hype-train",
      cat: "media",
      title: { en: "Advanced: overlays, video and speech together", tr: "Gelişmiş: kaplama, video ve konuşma birlikte" },
      desc: {
        en: "Shows an alert, plays a video, speaks a line and then clears the screen. The wait gives the video time before cleanup. Keep the media file in the Media page first.",
        tr: "Bir uyarı gösterir, video oynatır, bir cümle söyler ve ardından ekranı temizler. Bekleme, temizlikten önce videoya süre tanır. Medya dosyasını önce Medya sayfasına yükleyin."
      },
      code: 'when command "hype" for admins\n    show alert "HYPE TRAIN" for 5 seconds titled "Chat"\n    show video "hype.mp4" for 8 seconds volume 80 at center\n    speak "Hype train incoming!"\n    show text "HYPE" for 3 seconds at center as huge\n    wait 8 seconds\n    stop media\n    clear overlay'
    },
    {
      id: "adv-giveaway-flow",
      cat: "games",
      title: { en: "Advanced: full giveaway flow", tr: "Gelişmiş: eksiksiz çekiliş akışı" },
      desc: {
        en: "Starts a giveaway, reminds chat, waits for the timer and draws the winner in one rule. The wait runs in the background, so other rules keep working.",
        tr: "Çekilişi başlatır, sohbeti hatırlatır, süreyi bekler ve kazananı tek kuralla seçer. Bekleme arka planda çalışır, diğer kurallar çalışmaya devam eder."
      },
      code: 'when command "giveaway" for admins\n    start giveaway for 60 seconds keyword "join" with 1 winner\n    say "Type join to enter the giveaway!"\n    wait 60 seconds\n    draw giveaway\n    show text "Winner picked!" for 3 seconds at top as huge'
    },
    {
      id: "adv-moderation-ladder",
      cat: "moderation",
      title: { en: "Advanced: moderation ladder", tr: "Gelişmiş: kademeli moderasyon" },
      desc: {
        en: "Uses length, burst and role conditions in one program. Long messages are removed and timed out, a fast chat gets an announcement, and moderators can ban or unban a named viewer by command.",
        tr: "Uzunluk, seri mesaj ve rol koşullarını tek programda kullanır. Uzun mesajlar silinip zaman aşımına uğratılır, hızlı sohbete duyuru yapılır, moderatörler komutla belirli bir izleyiciyi yasaklayabilir veya yasağı kaldırabilir."
      },
      code: 'when message is longer than 400\n    delete their message\n    timeout sender for 300 seconds because "too long"\n\nwhen 8 messages in 5 seconds\n    announce "Slow down, chat!" as orange\n\nwhen someone with role moderator\n    say "A moderator is here."\n\nwhen command "banhammer" for admins\n    ban user "{arg1}" because "{args}"\n\nwhen command "unban" for admins\n    unban user "{arg1}"\n    reply "Unbanned {arg1}."'
    },
    {
      id: "adv-obs-text-console",
      cat: "obs",
      title: { en: "Ultimate: OBS text console with arguments", tr: "Zirve: argümanlı OBS metin konsolu" },
      desc: {
        en: "Controls several OBS text sources from chat. Everything after the command becomes the new text, so toptext Back in 5 minutes writes any message you like. Source names must match OBS exactly; rename TopText, BottomText and ScoreText in the code to your own sources.",
        tr: "Sohbetten birkaç OBS metin kaynağını yönetir. Komuttan sonraki her şey yeni metin olur; yani toptext 5 dakika sonra dönüyorum istediğiniz mesajı yazar. Kaynak adları OBS ile tam eşleşmelidir; koddaki TopText, BottomText ve ScoreText adlarını kendi kaynaklarınızla değiştirin."
      },
      code: 'when command "toptext" for admins\n    set text "{args}" on source "TopText"\n    reply "Top text updated, {name}."\n\nwhen command "bottomtext" for admins\n    set text "{args}" on source "BottomText"\n\nwhen command "scoretext" for admins\n    set text "Score: {args}" on source "ScoreText"\n\nwhen command "cleartexts" for admins\n    set text "" on source "TopText"\n    set text "" on source "BottomText"\n    set text "" on source "ScoreText"'
    },
    {
      id: "adv-functions-greeter",
      cat: "commands",
      title: { en: "Advanced: reusable welcome function", tr: "Gelişmiş: yeniden kullanılabilir karşılama fonksiyonu" },
      desc: {
        en: "Declares a function once and calls it from two commands with different arguments. Parameters become placeholders, so the same actions serve many rules.",
        tr: "Bir fonksiyonu bir kez tanımlar ve iki komuttan farklı argümanlarla çağırır. Parametreler yer tutucuya dönüşür, böylece aynı eylemler birçok kurala hizmet eder."
      },
      code: 'function greet with who, message\n    reply "{message}, {who}!"\n    log "Greeted {who}" as info\n\nwhen command "welcome"\n    call greet with "{name}", "Welcome aboard"\n\nwhen command "hi"\n    call greet with "{name}", "Hey there"'
    },
    {
      id: "adv-milestones",
      cat: "events",
      title: { en: "Advanced: every Twitch milestone in one place", tr: "Gelişmiş: tüm Twitch kilometre taşları tek yerde" },
      desc: {
        en: "Shows viewer-count, cheer, raid, subscription and emoji rules side by side. EventSub must be enabled for the sub, raid and cheer rules.",
        tr: "İzleyici sayısı, bit, raid, abonelik ve emoji kurallarını yan yana gösterir. Abonelik, raid ve bit kuralları için EventSub açık olmalıdır."
      },
      code: 'when viewers are at least 100 at most once every 300 seconds\n    announce "100+ viewers! Thank you all!" as purple\n\nwhen someone cheers at least 500 bits\n    show alert "{name} cheered!" for 4 seconds titled "Bits"\n\nwhen a raid arrives with at least 25 viewers\n    reply "Welcome raiders!"\n\nwhen someone subscribes at tier 3\n    announce "Tier 3 sub from {name}!" as green\n\nwhen emoji count is at least 5 at most once every 15 seconds\n    reply "So many emojis, {name}!"'
    },
    {
      id: "adv-smart-filters",
      cat: "moderation",
      title: { en: "Advanced: regex and smart chat filters", tr: "Gelişmiş: regex ve akıllı sohbet filtreleri" },
      desc: {
        en: "Mixes regular expressions, exact words, link detection, random replies, message numbers, variables and dictionaries. A compact tour of the matching conditions.",
        tr: "Düzenli ifadeleri, tam kelimeleri, bağlantı algılamayı, rastgele yanıtları, mesaj numaralarını, değişkenleri ve sözlükleri karıştırır. Koşullara kısa bir tur."
      },
      code: 'when message matches "^(buy|sell) .+" at most once every 10 seconds\n    reply "No trading here, {name}."\n\nwhen message is the word "pog"\n    say "POG"\n\nwhen message starts with "https://" matching case\n    delete their message\n\nwhen message number 500\n    announce "500 messages!" as blue\n\nwhen randomly 5%\n    say "Random hello!"\n\nwhen variable "streak" is at least 10\n    say "What a streak!"\n\nwhen dict "points" key "{user}" is at least 50\n    reply "You can spend your points now!"'
    },
    {
      id: "adv-canvas-doodle",
      cat: "media",
      title: { en: "Advanced: draw on the overlay canvas", tr: "Gelişmiş: kaplama tuvaline çizim" },
      desc: {
        en: "Clears the drawing layer, draws a rectangle and text, then shows a short caption. Canvas coordinates are pixels from the top-left corner. Use it for simple games, scoreboards and countdowns.",
        tr: "Çizim katmanını temizler, bir dikdörtgen ve metin çizer, ardından kısa bir altyazı gösterir. Tuval koordinatları sol üst köşeden itibaren pikseldir. Basit oyunlar, skor tabelaları ve geri sayımlar için kullanın."
      },
      code: 'when command "doodle" for admins\n    clear canvas\n    draw rect at 10 10 width 120 height 60 color "#6e5f9e"\n    draw text "GG" at 30 30 size 28 color "#ffffff"\n    show text "Doodle sent" for 2 seconds at bottom\n\nwhen command "wipecanvas" for admins\n    clear canvas\n    reply "Canvas cleared."'
    },
    {
      id: "adv-obs-raw-request",
      cat: "obs",
      title: { en: "Advanced: raw OBS request and panic stop", tr: "Gelişmiş: ham OBS isteği ve panik durdurma" },
      desc: {
        en: "Sends an obs-websocket request by name with JSON fields, and a second rule stops playback and clears the overlay. Use this for OBS features that do not have their own block.",
        tr: "Adı ve JSON alanlarıyla doğrudan bir obs-websocket isteği gönderir; ikinci kural oynatmayı durdurup kaplamayı temizler. Kendi bloğu olmayan OBS özellikleri için kullanın."
      },
      code: 'when command "obsdebug" for admins\n    obs request "GetSceneList" with "{}"\n    log "OBS scene list requested" as info\n\nwhen command "panic" for admins\n    stop obs\n    clear media\n    clear overlay\n    reply "Everything stopped."'
    },
    {
      id: "adv-dict-maintenance",
      cat: "variables",
      title: { en: "Advanced: clean up dictionaries and run Python", tr: "Gelişmiş: sözlükleri temizle ve Python çalıştır" },
      desc: {
        en: "Deletes one dictionary key, clears a whole dictionary, and uses the advanced Python escape hatch for a value the normal blocks do not cover. Admin-only commands keep it safe.",
        tr: "Tek bir sözlük anahtarını siler, tüm sözlüğü temizler ve normal blokların kapsamadığı bir değer için gelişmiş Python kaçış kapısını kullanır. Yalnızca yönetici komutları onu güvenli tutar."
      },
      code: 'when command "purgepoints" for admins\n    delete dict "points" key "{content}"\n    reply "Removed the points entry for {content}."\n\nwhen command "resetpoints" for admins\n    clear dict "points"\n    say "The points dictionary is empty again."\n\nwhen command "flag" for admins\n    run code "bot.vars[\'flagged\'] = True"\n    log "Manual flag stored" as warning'
    },
    {
      id: "adv-logic-combinations",
      cat: "moderation",
      title: { en: "Advanced: and, or and not in one filter", tr: "Gelişmiş: ve, veya, değil tek filtrede" },
      desc: {
        en: "Combines conditions with and/or/not. The first rule catches one of two friendly words, the second removes long messages only when they do not come from staff, and the third highlights moderator notes.",
        tr: "Koşulları ve/veya/değil ile birleştirir. İlk kural iki dostça kelimeden birini yakalar, ikinci yalnızca ekipten gelmeyen uzun mesajları siler, üçüncü moderatör notlarını öne çıkarır."
      },
      code: 'when message contains "gg" or message contains "wp" at most once every 10 seconds\n    reply "GG, {name}!"\n\nwhen not from a moderator and message is longer than 450\n    delete their message\n    log "Removed a long non-staff message" as info\n\nwhen from a moderator and message contains "important"\n    announce "Moderator note: {content}" as orange'
    },
    {
      id: "adv-weighted-loot",
      cat: "games",
      title: { en: "Advanced: weighted loot drop and timed reminder", tr: "Gelişmiş: ağırlıklı ödül ve zamanlanmış hatırlatma" },
      desc: {
        en: "The first rule rolls a weighted outcome: 70% common, 25% rare, 5% legendary. Percentages are relative, so 20 and 30 behave like 40% and 60%. The second rule uses 'when always' with a five-minute cooldown for a rotating reminder that does not flood chat.",
        tr: "İlk kural ağırlıklı bir sonuç seçer: %70 sıradan, %25 nadir, %5 efsanevi. Yüzdeler birbirine göredir; 20 ve 30, %40 ve %60 gibi çalışır. İkinci kural, sohbeti doldurmayan, beş dakikada bir çalışan bir hatırlatma için 'when always' kullanır."
      },
      code: 'when command "loot" at most once every 15 seconds\n    random branch:\n        70%:\n            reply "Common item for {name}."\n        25%:\n            reply "Rare item for {name}!"\n        5%:\n            reply "Legendary item for {name}!"\n            announce "{name} found a legendary!" as purple\n\nwhen always at most once every 300 seconds\n    say "Follow the channel so you never miss a stream!"'
    },
    {
      id: "adv-boss-raid",
      cat: "games",
      title: { en: "Ultimate: co-op boss raid", tr: "Zirve: ortak boss baskını" },
      desc: {
        en: "Chat fights one shared boss whose health lives in a dictionary. Every attack rolls a normal, heavy or critical hit (55/30/15), the weapon name comes from the command arguments, and the killing blow is announced to everyone. An admin can spawn a new boss when the raid is over.",
        tr: "Sohbet, canı bir sözlükte tutulan tek bir bossa karşı savaşır. Her attack normal, ağır ya da kritik vuruş için zar atar (55/30/15), silah adı komut argümanlarından gelir ve son vuruş herkese duyurulur. Baskın bitince yönetici yeni bir boss çağırabilir."
      },
      code: 'when command "join"\n    set default in dict "boss" key "hp" to "1000"\n    set default in dict "boss" key "{user}" to "ready"\n    reply "You are in the raid, {name}. Type attack sword to hit the boss."\n\nwhen command "attack"\n    if dict "boss" key "hp" is at most 0:\n        reply "The boss is already down. An admin can start a new raid."\n    else:\n        random branch:\n            55%:\n                change dict "boss" key "hp" by -10\n                reply "{name} strikes with {arg1} for 10 damage."\n            30%:\n                change dict "boss" key "hp" by -25\n                announce "{name} lands a heavy hit for 25!" as orange\n            15%:\n                change dict "boss" key "hp" by -60\n                announce "{name} finds a weak point for 60 damage!" as purple\n        if dict "boss" key "hp" is at most 0:\n            announce "The boss falls! Everyone who joined wins." as green\n\nwhen command "newboss" for admins\n    set dict "boss" key "hp" to "1000"\n    announce "A new boss appears with 1000 health!" as purple'
    },
    {
      id: "adv-market-economy",
      cat: "variables",
      title: { en: "Ultimate: player market with arguments", tr: "Zirve: argümanlı oyuncu pazarı" },
      desc: {
        en: "A daily-gold economy where viewers buy anything they name: buy potion, buy diamond sword. The whole argument list is echoed back ({args}), the purchase is charged against the player's dictionary balance, and the cooldown makes the daily reward truly daily.",
        tr: "İzleyicilerin adını söylediği her şeyi satın aldığı günlük altın ekonomisi: buy iksir, buy elmas kılıç. Argümanların tamamı geri yansıtılır ({args}), satın alma oyuncunun sözlük bakiyesinden düşülür ve bekleme süresi günlük ödülü gerçekten günlük yapar."
      },
      code: 'when command "daily" at most once every 86400 seconds\n    set default in dict "gold" key "{user}" to "0"\n    change dict "gold" key "{user}" by 100\n    reply "Daily reward claimed, {name}! Try buy potion."\n\nwhen command "buy"\n    if dict "gold" key "{user}" is at least 50:\n        change dict "gold" key "{user}" by -50\n        set default in dict "inventory" key "{user}" to "nothing"\n        reply "Bought {args} for 50 gold, {name}. Use it well!"\n    else:\n        reply "Not enough gold for {args}, {name}. Claim daily first."\n\nwhen command "wallet"\n    reply "{name}, your wallet: 0 or more gold. Spend it with buy."'
    },
    {
      id: "adv-heist-night",
      cat: "games",
      title: { en: "Ultimate: heist night with an alarm meter", tr: "Zirve: alarm ölçerli soygun gecesi" },
      desc: {
        en: "A cooperative event with a shared alarm counter. Each noise pushes the meter up 10; at 50 the alarm fires, resets, and everyone is warned. When an admin opens vault, a weighted roll decides whether the crew escapes with the gold.",
        tr: "Ortak bir alarm sayacı olan işbirlikçi bir etkinlik. Her noise ölçeri 10 artırır; 50'de alarm çalar, sıfırlanır ve herkes uyarılır. Yönetici vault açtığında ağırlıklı bir zar ekibin altınla kaçıp kaçamadığını belirler."
      },
      code: 'when command "heist"\n    set default in dict "heist" key "{user}" to "in"\n    reply "You joined the heist, {name}. Type noise to test the alarm."\n\nwhen command "noise"\n    change dict "heist" key "alarm" by 10\n    if dict "heist" key "alarm" is at least 50:\n        announce "The alarm is blaring! Everyone scram!" as orange\n        change dict "heist" key "alarm" by -50\n    else:\n        reply "The alarm is rising, {name}. Careful."\n\nwhen command "vault" for admins\n    random branch:\n        65%:\n            announce "The crew escapes with the gold!" as green\n        35%:\n            announce "Security catches the crew at the door!" as purple\n    clear dict "heist"'
    },
    {
      id: "adv-text-adventure",
      cat: "commands",
      title: { en: "Ultimate: text adventure with functions", tr: "Zirve: fonksiyonlu metin macerası" },
      desc: {
        en: "Builds a tiny adventure on top of a function. describe() takes a place and an item, replies with both and writes a log line. Every explorer has their own progress counter in a dictionary; on the third step they reach the dragon cave, and the item they find is whatever they typed after explore.",
        tr: "Bir fonksiyonun üzerine küçük bir macera kurar. describe() bir yer ve bir eşya alır, ikisini de yanıtlar ve günlüğe yazar. Her kâşifin sözlükte kendi ilerleme sayacı vardır; üçüncü adımda ejderha mağarasına ulaşırlar ve buldukları eşya explore'dan sonra yazdıkları şeydir."
      },
      code: 'function describe with place, item\n    reply "You arrive at {place} and spot {item}."\n    log "Explored {place}" as info\n\nwhen command "explore"\n    set default in dict "explore" key "{user}" to "0"\n    change dict "explore" key "{user}" by 1\n    if dict "explore" key "{user}" is at least 3:\n        call describe with "the dragon cave", "a golden sword"\n        announce "{name} reached the dragon cave!" as purple\n        set dict "explore" key "{user}" to "0"\n    else:\n        reply "You wander deeper, {name}."\n        call describe with "a dark forest", "{args}"'
    },
    {
      id: "adv-auction-house",
      cat: "variables",
      title: { en: "Ultimate: open auction house with any bid", tr: "Zirve: serbest teklifli açık artırma" },
      desc: {
        en: "An admin opens a lot with auction rare loot; the lot name is whatever follows the command. Anyone bids any whole amount with bid 50. The rule checks the bidder's gold balance and the current high bid in dictionaries, so no fixed bid buttons are needed. sold charges the winner and clears the board.",
        tr: "Yönetici auction nadir ganimet ile bir parti açar; parti adı komuttan sonra yazılan her şeydir. Herkes bid 50 gibi istediği tam sayı teklifi verebilir. Kural, teklif verenin altın bakiyesini ve sözlükteki güncel en yüksek teklifi kontrol eder; sabit teklif düğmelerine gerek yoktur. sold kazananın altınını düşer ve tahtayı temizler."
      },
      code: 'when first message\n    set default in dict "gold" key "{user}" to "100"\n\nwhen command "auction" for admins\n    set dict "auction" key "high" to "0"\n    set dict "auction" key "leader" to ""\n    set dict "auction" key "item" to "{args}"\n    announce "Auction for {args}! Bid with bid 50." as blue\n\nwhen command "bid"\n    set default in dict "gold" key "{user}" to "100"\n    if dict "gold" key "{user}" is at least {arg1}:\n        if dict "auction" key "high" is at least {arg1}:\n            reply "{arg1} is not enough; the current bid is {dict.auction.high}, {name}."\n        else:\n            set dict "auction" key "high" to "{arg1}"\n            set dict "auction" key "leader" to "{user}"\n            announce "{name} bids {arg1} gold for {dict.auction.item}!" as orange\n    else:\n        reply "You only have {dict.gold.{user}} gold, {name}."\n\nwhen command "sold" for admins\n    if dict "auction" key "leader" is not "":\n        change dict "gold" key "{dict.auction.leader}" by "-{dict.auction.high}"\n        announce "SOLD to {dict.auction.leader} for {dict.auction.high} gold!" as green\n    else:\n        announce "No bids, the lot stays unsold." as blue\n    set dict "auction" key "high" to "0"\n    set dict "auction" key "leader" to ""'
    }
  ];
})();
