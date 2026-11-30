/* InteractiveTwitchChat documentation — language, theme, search, navigation. */
(function () {
  "use strict";

  var root = document.documentElement;
  var LANG_KEY = "itc.docs.lang";
  var THEME_KEY = "itc.docs.theme";

  function stored(key, fallback) {
    try { return localStorage.getItem(key) || fallback; }
    catch (e) { return fallback; }
  }

  function store(key, value) {
    try { localStorage.setItem(key, value); } catch (e) { /* ignore */ }
  }

  function setLang(lang) {
    if (lang !== "tr") lang = "en";
    root.setAttribute("data-lang", lang);
    root.setAttribute("lang", lang);
    document.querySelectorAll(".seg [data-lang]").forEach(function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-lang") === lang);
    });
    var search = document.querySelector("#doc-search");
    if (search) {
      search.placeholder = lang === "tr" ? "Belgelerde ara" : "Search the guide";
    }
    store(LANG_KEY, lang);
    runSearch();
  }

  function setTheme(theme) {
    if (theme !== "light") theme = "dark";
    root.setAttribute("data-theme", theme);
    var use = document.querySelector("#theme-toggle use");
    if (use) use.setAttribute("href", theme === "dark" ? "#i-sun" : "#i-moon");
    store(THEME_KEY, theme);
  }

  /* ---------- syntax colours for the simple-language samples ---------- */

  var CODE_TOKEN_RE = new RegExp(
    "(#[^\\n]*)" +                                        // 1 comment
    "|(\"(?:[^\"\\\\]|\\\\.)*\")" +                       // 2 string
    "|(\\{[A-Za-z_][A-Za-z0-9_]*\\})" +                   // 3 placeholder
    "|(\\b\\d+(?:\\.\\d+)?\\b)" +                         // 4 number
    "|(\\b(?:" +                                          // 5 keyword
      "when|do|every|if|else|endif|repeat|times|function|call|end|" +
      "reply|say|send|whisper|delete|timeout|ban|unban|announce|log|wait|" +
      "play|show|hide|set|change|add|subtract|enable|disable|switch|start|" +
      "draw|only|once|at|most|per|user|users|first|message|messages|always|" +
      "command|contains|starts|ends|from|for|admins|moderators|subscriber|" +
      "vip|broadcaster|regular|not|and|or|is|greater|less|than|least|" +
      "exactly|between|randomly|unique|viewers|someone|subscribes|raid|" +
      "cheers|game|event|variable|media|because|as|titled|with" +
    ")\\b)", "gi");

  function escapeHtml(text) {
    return text.replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;").replace(/"/g, "&quot;");
  }

  function highlightCode(text) {
    var out = "";
    var last = 0;
    var match;
    CODE_TOKEN_RE.lastIndex = 0;
    while ((match = CODE_TOKEN_RE.exec(text)) !== null) {
      out += escapeHtml(text.slice(last, match.index));
      var cls = match[1] ? "tok-com"
        : match[2] ? "tok-str"
        : match[3] ? "tok-ph"
        : match[4] ? "tok-num"
        : "tok-kw";
      out += '<span class="' + cls + '">' + escapeHtml(match[0]) + "</span>";
      last = match.index + match[0].length;
    }
    return out + escapeHtml(text.slice(last));
  }

  function colorCodeSamples() {
    document.querySelectorAll("pre code").forEach(function (node) {
      if (node.querySelector("span")) return;
      var text = node.textContent;
      if (!text || text.length > 4000) return;
      node.innerHTML = highlightCode(text);
    });
  }

  function runSearch() {
    var input = document.querySelector("#doc-search");
    var noResults = document.querySelector("#no-results");
    if (!input) return;
    var query = input.value.trim().toLowerCase();
    var sections = Array.prototype.slice.call(document.querySelectorAll("[data-searchable]"));
    if (!query) {
      sections.forEach(function (section) { section.hidden = false; });
      if (noResults) noResults.classList.remove("is-shown");
      return;
    }
    var shown = 0;
    sections.forEach(function (section) {
      var text = section.textContent.toLowerCase();
      var match = text.indexOf(query) !== -1;
      section.hidden = !match;
      if (match) shown += 1;
    });
    if (noResults) noResults.classList.toggle("is-shown", shown === 0);
  }

  function setupScrollSpy() {
    var links = Array.prototype.slice.call(document.querySelectorAll(".side-link[href^='#']"));
    if (!links.length || !("IntersectionObserver" in window)) return;
    var map = {};
    links.forEach(function (link) {
      map[link.getAttribute("href").slice(1)] = link;
    });
    var observer = new IntersectionObserver(function (entries) {
      entries.forEach(function (entry) {
        var link = map[entry.target.id];
        if (!link) return;
        if (entry.isIntersecting) {
          links.forEach(function (other) { other.classList.remove("is-active"); });
          link.classList.add("is-active");
        }
      });
    }, { rootMargin: "-80px 0px -70% 0px", threshold: 0 });
    Object.keys(map).forEach(function (id) {
      var section = document.getElementById(id);
      if (section) observer.observe(section);
    });
  }

  function setupSearchShortcut() {
    document.addEventListener("keydown", function (event) {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        var input = document.querySelector("#doc-search");
        if (input) input.focus();
      }
      if (event.key === "Escape") {
        var input = document.querySelector("#doc-search");
        if (input && document.activeElement === input) {
          input.value = "";
          runSearch();
          input.blur();
        }
      }
    });
  }

  document.addEventListener("DOMContentLoaded", function () {
    setTheme(stored(THEME_KEY, "dark"));
    setLang(stored(LANG_KEY, "en"));
    colorCodeSamples();

    document.querySelectorAll(".seg [data-lang]").forEach(function (button) {
      button.addEventListener("click", function () {
        setLang(button.getAttribute("data-lang"));
      });
    });
    var themeToggle = document.querySelector("#theme-toggle");
    if (themeToggle) {
      themeToggle.addEventListener("click", function () {
        setTheme(root.getAttribute("data-theme") === "dark" ? "light" : "dark");
      });
    }
    var search = document.querySelector("#doc-search");
    if (search) search.addEventListener("input", runSearch);
    setupScrollSpy();
    setupSearchShortcut();
  });
})();
