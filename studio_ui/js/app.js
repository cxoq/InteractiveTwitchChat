/* InteractiveTwitchChat Studio — application shell.
 *
 * Talks to the local aiohttp server, drives Blockly and renders every page.
 */
(function () {
  "use strict";

  var ITC = (window.ITC = window.ITC || {});
  var t = ITC.t;

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $$(sel, root) {
    return Array.prototype.slice.call((root || document).querySelectorAll(sel));
  }

  function el(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function icon(name, className) {
    var svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    if (className) svg.setAttribute("class", className);
    var use = document.createElementNS("http://www.w3.org/2000/svg", "use");
    use.setAttribute("href", "#i-" + name);
    svg.appendChild(use);
    return svg;
  }

  function clear(node) {
    while (node.firstChild) node.removeChild(node.firstChild);
  }

  /* ------------------------------------------------------------------
     State
     ------------------------------------------------------------------ */
  var S = {
    app: null,
    summary: null,
    ui: { language: ITC.lang, theme: document.documentElement.getAttribute("data-theme") || "dark" },
    bot: null,
    program: null,
    programData: null,
    programMode: "blocks",
    features: null,
    config: null,
    ai: null,
    media: [],
    presets: [],
    ruleRows: [],
    rulesEnabled: true,
    ruleSig: "",
    dicts: {},
    dictSig: "",
    booted: false
  };

  var currentPage = "editor";
  var blocklyReady = false;
  var suppressChange = false;
  // Snapshot last loaded from the server.  Autosave ignores a workspace that
  // still matches it, so merely opening the Editor can never overwrite the
  // active Code program with an older block copy.
  var loadedSnapshot = "";
  var highlightedBlockId = "";
  var highlightTimer = 0;
  var functionSig = "";
  var toolboxSyncing = false;
  var saveTimer = null;
  var saveSeq = 0;
  var saveBusy = false;
  var pendingSave = false;
  var issuesCollapsed = false;
  var fileFilter = "all";
  var feedFilter = "all";
  var logLevel = "all";
  var logs = [];
  var feedEntries = [];
  var events = null;
  var eventsWarned = false;
  var MAX_FEED = 200;
  var MAX_LOGS = 800;

  try {
    issuesCollapsed = localStorage.getItem("itc.issuesCollapsed") === "1";
  } catch (e) { /* ignore */ }

  /* ------------------------------------------------------------------
     API
     ------------------------------------------------------------------ */
  function readJson(response) {
    return response.json().catch(function () { return null; });
  }

  function api(path, options) {
    var opts = options || {};
    var init = {
      method: opts.method || "GET",
      headers: { "Content-Type": "application/json" },
      cache: "no-store"
    };
    if (opts.body !== undefined) {
      init.body = typeof opts.body === "string" ? opts.body : JSON.stringify(opts.body);
    }
    return fetch(path, init).then(function (response) {
      return readJson(response).then(function (data) {
        if (!response.ok || (data && data.ok === false)) {
          var error = (data && data.error) || ("HTTP " + response.status);
          var err = new Error(error);
          err.status = response.status;
          err.data = data;
          throw err;
        }
        return data || {};
      });
    });
  }

  function apiAllowError(path, body) {
    return fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      cache: "no-store",
      body: JSON.stringify(body)
    }).then(function (response) {
      return readJson(response).then(function (data) {
        if (!data) throw new Error("HTTP " + response.status);
        return data;
      });
    });
  }

  /* ------------------------------------------------------------------
     Toasts
     ------------------------------------------------------------------ */
  var TOAST_ICONS = {
    success: "check",
    error: "alert",
    warning: "alert",
    info: "info"
  };

  function toast(message, kind) {
    kind = kind || "info";
    var host = $("#toasts");
    if (!host) return;
    var node = el("div", "toast toast-" + kind);
    var mark = el("span", "toast-icon");
    mark.appendChild(icon(TOAST_ICONS[kind] || "info"));
    var text = el("span", "toast-text", message);
    var close = el("button", "toast-close");
    close.type = "button";
    close.setAttribute("aria-label", t("action.close"));
    close.appendChild(icon("x"));
    close.addEventListener("click", function () { remove(); });
    node.appendChild(mark);
    node.appendChild(text);
    node.appendChild(close);
    host.appendChild(node);
    while (host.children.length > 5) host.removeChild(host.firstChild);
    var timer = setTimeout(remove, kind === "error" ? 7000 : 4200);
    function remove() {
      clearTimeout(timer);
      if (node.parentNode) node.parentNode.removeChild(node);
    }
  }

  ITC.toast = toast;

  /* ------------------------------------------------------------------
     Modal helpers
     ------------------------------------------------------------------ */
  var activeModal = null;

  function openModal(config) {
    closeModal();
    var backdrop = $("#modal-backdrop");
    var title = $("#modal-title");
    var body = $("#modal-body");
    var foot = $("#modal-foot");
    title.textContent = config.title || "";
    clear(body);
    clear(foot);
    if (typeof config.body === "string") {
      body.appendChild(el("p", "modal-text", config.body));
    } else if (config.body) {
      body.appendChild(config.body);
    }
    var actions = config.actions || [{ label: t("action.close"), kind: "" }];
    actions.forEach(function (action) {
      var button = el("button", "btn" + (action.kind ? " btn-" + action.kind : ""),
        action.label);
      button.type = "button";
      button.addEventListener("click", function () {
        if (action.onClick) {
          var keep = action.onClick(button);
          if (keep === false) return;
        }
        if (action.close !== false) closeModal();
      });
      foot.appendChild(button);
    });
    var modal = $(".modal", backdrop);
    if (modal) modal.classList.toggle("is-wide", !!config.wide);
    backdrop.hidden = false;
    activeModal = { onClose: config.onClose || null };
    document.documentElement.classList.add("modal-open");
    var focusable = body.querySelector("input, textarea, select, button");
    if (focusable) focusable.focus();
    return { close: closeModal, body: body };
  }

  function closeModal() {
    var backdrop = $("#modal-backdrop");
    if (!backdrop || backdrop.hidden) return;
    backdrop.hidden = true;
    document.documentElement.classList.remove("modal-open");
    var callback = activeModal && activeModal.onClose;
    activeModal = null;
    if (callback) callback();
  }

  function confirmDialog(title, message, confirmLabel, danger) {
    return new Promise(function (resolve) {
      openModal({
        title: title,
        body: message,
        actions: [
          { label: t("action.cancel"), kind: "" },
          {
            label: confirmLabel || t("action.delete"),
            kind: danger === false ? "primary" : "danger",
            onClick: function () { resolve(true); }
          }
        ],
        onClose: function () { resolve(false); }
      });
    });
  }

  /* ------------------------------------------------------------------
     Formatting
     ------------------------------------------------------------------ */
  function pad(n) { return n < 10 ? "0" + n : String(n); }

  function formatUptime(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    var days = Math.floor(seconds / 86400);
    var hours = Math.floor((seconds % 86400) / 3600);
    var minutes = Math.floor((seconds % 3600) / 60);
    var secs = seconds % 60;
    var parts = [];
    if (days) parts.push(days + t("time.day"));
    if (hours || days) parts.push(hours + t("time.hour"));
    if (minutes || hours || days) parts.push(minutes + t("time.minute"));
    parts.push(secs + t("time.second"));
    return parts.join(" ");
  }

  function formatSize(bytes) {
    bytes = Number(bytes) || 0;
    if (bytes < 1024) return bytes + " B";
    var units = ["KB", "MB", "GB"];
    var value = bytes / 1024;
    var index = 0;
    while (value >= 1024 && index < units.length - 1) {
      value /= 1024;
      index += 1;
    }
    return (value >= 10 ? Math.round(value) : value.toFixed(1)) + " " + units[index];
  }

  function formatDate(seconds) {
    if (!seconds) return t("dash.never");
    var date = new Date(Number(seconds) * 1000);
    if (isNaN(date.getTime())) return t("dash.never");
    var now = new Date();
    var sameDay = date.toDateString() === now.toDateString();
    var time = pad(date.getHours()) + ":" + pad(date.getMinutes());
    if (sameDay) return time;
    return pad(date.getDate()) + "." + pad(date.getMonth() + 1) + " " + time;
  }

  /* ------------------------------------------------------------------
     Theme
     ------------------------------------------------------------------ */
  function applyTheme(theme, options) {
    options = options || {};
    if (theme !== "light") theme = "dark";
    S.ui.theme = theme;
    document.documentElement.setAttribute("data-theme", theme);
    try { localStorage.setItem("itc.theme", theme); } catch (e) { /* ignore */ }
    var use = $("#theme-icon use");
    if (use) use.setAttribute("href", theme === "dark" ? "#i-sun" : "#i-moon");
    var toggle = $("#theme-toggle");
    if (toggle) {
      toggle.setAttribute("title", theme === "dark"
        ? t("settings.theme.light") : t("settings.theme.dark"));
    }
    if (blocklyReady && window.Blockly) {
      try { workspace().setTheme(ITC.themeFor(theme)); } catch (e) { /* ignore */ }
    }
    var settingsTheme = $("#interface-theme");
    if (settingsTheme) settingsTheme.value = theme;
    if (options.sync !== false) {
      api("/api/ui", { method: "POST", body: { theme: theme } }).catch(function () {});
    }
  }

  /* ------------------------------------------------------------------
     Navigation
     ------------------------------------------------------------------ */
  function workspace() { return window.__itcWorkspace || null; }

  function setPageTitle(page) {
    var title = t("page." + page + ".title");
    var subtitle = t("page." + page + ".subtitle");
    $("#page-title").textContent = title;
    $("#page-subtitle").textContent = subtitle;
  }

  function go(page, options) {
    options = options || {};
    var known = ["editor", "code", "dashboard", "media", "logs", "settings", "examples", "help"];
    if (known.indexOf(page) === -1) page = "editor";
    currentPage = page;
    $$(".nav-item").forEach(function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-page") === page);
    });
    $$(".page").forEach(function (section) {
      section.classList.toggle("is-active", section.getAttribute("data-page") === page);
    });
    setPageTitle(page);
    if (!options.keepHash) {
      try { history.replaceState(null, "", "#/" + page); } catch (e) { /* ignore */ }
    }
    if (page === "editor") {
      if (S.booted) initBlockly();
      requestAnimationFrame(function () {
        if (workspace()) {
          try { window.Blockly.svgResize(workspace()); } catch (e) { /* ignore */ }
        }
      });
    } else if (page === "code") {
      if (S.booted) {
        loadCode();
        requestAnimationFrame(syncCodeGutter);
      }
    }
  }

  function pageFromHash() {
    var match = /^#\/?([a-z]+)/i.exec(location.hash || "");
    if (match && ["editor", "code", "dashboard", "media", "logs", "settings", "examples", "help"]
      .indexOf(match[1]) !== -1) {
      return match[1];
    }
    return "editor";
  }

  /* ------------------------------------------------------------------
     Editor
     ------------------------------------------------------------------ */
  function gridOptions(theme) {
    return theme === "light"
      ? { spacing: 26, length: 2, colour: "#e3e7ec", snap: false }
      : { spacing: 26, length: 2, colour: "#272c33", snap: false };
  }

  function functionsFromData(data) {
    var packageData = data && (data.workspace || data);
    var top = packageData && packageData.blocks && packageData.blocks.blocks;
    if (!top || !top.length) return [];
    return top.filter(function (block) {
      return block && block.type === "itc_function";
    }).map(function (block) {
      var name = String((block.fields || {}).NAME || "").trim();
      var params = String((block.fields || {}).PARAMS || "")
        .split(",").map(function (part) { return part.trim(); })
        .filter(Boolean);
      return {
        name: name, params: params,
        signature: name + (params.length ? "(" + params.join(", ") + ")" : "()")
      };
    }).filter(function (fn) { return !!fn.name; });
  }

  function initBlockly() {
    if (blocklyReady) return;
    if (!S.booted) return;
    if (currentPage !== "editor") return;
    if (!window.Blockly) {
      var loading = $("#blockly-loading");
      if (loading) loading.textContent = t("toast.loadFailed");
      return;
    }
    var div = $("#blocklyDiv");
    if (!div) return;
    // Populate function signatures before loading the workspace; otherwise a
    // dropdown call block cannot find its function and resets to an empty value.
    ITC.functions = functionsFromData(S.programData);
    try {
      var ws = window.Blockly.inject(div, {
        renderer: "zelos",
        toolbox: ITC.buildToolbox(),
        theme: ITC.themeFor(S.ui.theme),
        grid: gridOptions(S.ui.theme),
        zoom: { controls: true, wheel: true, startScale: 0.9, minScale: 0.3, maxScale: 1.8 },
        move: { scrollbars: true, drag: true, wheel: true },
        trashcan: true,
        media: "vendor/blockly/media/",
        sounds: false
      });
      window.__itcWorkspace = ws;

      var saved = null;
      if (S.programData) saved = S.programData.workspace || S.programData;
      suppressChange = true;
      try {
        window.Blockly.serialization.workspaces.load(saved || {
          blocks: { languageVersion: 0, blocks: [] }
        }, ws);
      } catch (err) {
        if (window.console) console.error("Could not load the workspace", err);
        toast(t("toast.loadFailed"), "error");
      }
      loadedSnapshot = snapshotJson();
      ws.addChangeListener(onWorkspaceChange);
      blocklyReady = true;
      // Function hints rewrite a few field values while the workspace is
      // prepared.  Those are not user edits, so keep autosave off until the
      // initial sync has finished; otherwise merely opening the Editor could
      // replace the active Code program with an older block workspace.
      syncFunctions(ws, false);
      setTimeout(function () { suppressChange = false; }, 250);
      var loading = $("#blockly-loading");
      if (loading) loading.classList.add("is-hidden");
      applyIssuesCollapse();

      if (typeof ResizeObserver !== "undefined") {
        var observer = new ResizeObserver(function () {
          try { window.Blockly.svgResize(ws); } catch (e) { /* ignore */ }
        });
        observer.observe($(".blockly-wrap") || div);
      }
      txtSaveState("saved");
    } catch (err) {
      if (window.console) console.error(err);
      toast(t("toast.loadFailed") + ": " + (err.message || err), "error");
    }
  }

  function syncFunctions(ws, force) {
    if (!ws || !ITC.readFunctions) return;
    var list = ITC.readFunctions(ws);
    var sig = list.map(function (fn) { return fn.signature; }).join("|");
    if (ITC.readVariables) sig += "#" + ITC.readVariables(ws).join("|");
    ITC.functions = list;
    ITC.updateCallHints(ws);
    if (sig === functionSig && !force) return;
    functionSig = sig;
    if (!force && typeof ws.updateToolbox === "function") {
      toolboxSyncing = true;
      try { ws.updateToolbox(ITC.buildToolbox()); } catch (e) { /* ignore */ }
      setTimeout(function () { toolboxSyncing = false; }, 0);
    }
  }

  function onWorkspaceChange(event) {
    if (suppressChange || !S.booted || toolboxSyncing) return;
    if (!event) return;
    if (event.isUiEvent) return;
    var type = event.type || "";
    if (type === "ui" || type === "viewport_change" || type === "theme_change" ||
      type === "selected" || type === "click" || type === "drag") {
      return;
    }
    clearBlockHighlight();
    syncFunctions(workspace(), false);
    txtSaveState("unsaved");
    scheduleSave();
  }

  function txtSaveState(kind) {
    var box = $("#save-state");
    var text = $("#save-state-text");
    if (!box || !text) return;
    box.setAttribute("data-state", kind);
    text.textContent = t("editor." + kind);
  }

  function scheduleSave() {
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(function () { saveProgram(false); }, 1200);
  }

  function snapshotWorkspace() {
    if (blocklyReady && workspace()) {
      try { return window.Blockly.serialization.workspaces.save(workspace()); }
      catch (e) { return null; }
    }
    if (S.programData) return S.programData.workspace || S.programData;
    return { blocks: { languageVersion: 0, blocks: [] } };
  }

  function snapshotJson() {
    var snapshot = snapshotWorkspace();
    if (!snapshot) return "";
    try { return JSON.stringify(snapshot); } catch (e) { return ""; }
  }

  function saveProgram(explicit) {
    if (!blocklyReady) {
      if (explicit) toast(t("toast.noChanges"), "info");
      return Promise.resolve();
    }
    if (saveTimer) { clearTimeout(saveTimer); saveTimer = null; }
    if (saveBusy) {
      pendingSave = true;
      return Promise.resolve();
    }
    var snapshot = snapshotWorkspace();
    if (!snapshot) return Promise.resolve();
    var current = snapshotJson();
    if (current && current === loadedSnapshot) {
      txtSaveState("saved");
      if (explicit) toast(t("toast.noChanges"), "info");
      return Promise.resolve();
    }
    saveBusy = true;
    var seq = ++saveSeq;
    txtSaveState("saving");
    return apiAllowError("/api/program", { workspace: snapshot }).then(function (result) {
      if (seq !== saveSeq) return;
      txtSaveState(result && result.ok === false ? "error" : "saved");
      if (result && result.ok === false) {
        toast(t("toast.saveFailed", { error: result.error || t("toast.unknownError") }), "error");
        return;
      }
      S.programData = { workspace: snapshot, meta: { format: "itc-studio", version: 1 } };
      loadedSnapshot = current;
      renderIssues(result.issues || [], result.ruleCount || 0);
      var errorCount = (result.issues || []).filter(function (i) { return i.level === "error"; }).length;
      if (explicit) {
        if (errorCount) {
          toast(t("toast.savedWithIssues", { n: errorCount }), "warning");
        } else {
          toast(t("toast.saved"), "success");
        }
      }
    }).catch(function (err) {
      if (seq !== saveSeq) return;
      txtSaveState("error");
      if (explicit) {
        toast(t("toast.saveFailed", { error: err.message || t("toast.unknownError") }), "error");
      }
    }).then(function () {
      saveBusy = false;
      if (pendingSave) {
        pendingSave = false;
        saveProgram(false);
      }
    });
  }

  function issueText(issue) {
    if (!issue) return "";
    var key = "issue." + (issue.code || "");
    var text = ITC.has(key) ? t(key) : (issue.message || t("issue.default"));
    if (issue.params && issue.params.value !== undefined) {
      var value = String(issue.params.value);
      if (value && text.indexOf(value) === -1) text += " (" + value + ")";
    }
    return text;
  }

  function renderIssues(issues, ruleCount) {
    issues = issues || [];
    S.issues = issues;
    if (typeof ruleCount === "number") S.ruleCount = ruleCount;

    var count = issues.length;
    var errorCount = issues.filter(function (i) { return i.level === "error"; }).length;
    ["#issue-count", "#issue-count-mini"].forEach(function (sel) {
      var node = $(sel);
      if (node) node.textContent = String(count);
    });
    var panel = $("#issues-panel");
    if (panel) panel.classList.toggle("has-errors", errorCount > 0);

    var list = $("#issues-list");
    if (list) {
      clear(list);
      issues.forEach(function (issue) {
        var li = el("li", "issue issue-" + (issue.level || "error"));
        var button = el("button", "issue-button");
        button.type = "button";
        button.setAttribute("title", t("editor.issueClick"));
        button.appendChild(icon(issue.level === "warning" ? "info" : "alert"));
        button.appendChild(el("span", "", issueText(issue)));
        button.addEventListener("click", function () {
          if (issue.blockId) focusBlock(issue.blockId);
        });
        li.appendChild(button);
        list.appendChild(li);
      });
      list.hidden = issues.length === 0;
    }
    var empty = $("#issues-empty");
    if (empty) empty.hidden = issues.length > 0;

    var rulesLabel = ITC.plural(S.ruleCount || 0, "editor.rule", "editor.rules");
    var editorRules = $("#rules-count");
    if (editorRules) editorRules.textContent = rulesLabel;
    var programRules = $("#program-rules");
    if (programRules) programRules.textContent = String(S.ruleCount || 0);
    var programIssues = $("#program-issues");
    if (programIssues) programIssues.textContent = String(count);

    var summary = $("#rules-count");
    if (summary) {
      summary.textContent = rulesLabel + (count ? " · " + count + " " + t("editor.issues") : "");
    }
    if (!blocklyReady) return;
    // Re-highlight nothing; Blockly clears the highlight itself on edits.
  }

  function focusBlock(blockId) {
    if (!blockId) return;
    go("editor");
    initBlockly();
    if (!blocklyReady) return;
    setTimeout(function () {
      try {
        var ws = workspace();
        ws.highlightBlock(blockId);
        ws.centerOnBlock(blockId);
        highlightedBlockId = blockId;
        if (highlightTimer) clearTimeout(highlightTimer);
        highlightTimer = setTimeout(clearBlockHighlight, 2600);
      } catch (e) { /* ignore */ }
    }, 30);
  }

  function clearBlockHighlight() {
    if (!highlightedBlockId) return;
    highlightedBlockId = "";
    if (highlightTimer) {
      clearTimeout(highlightTimer);
      highlightTimer = 0;
    }
    if (!blocklyReady) return;
    try { workspace().highlightBlock(null); } catch (e) { /* ignore */ }
  }

  function applyIssuesCollapse() {
    var panel = $("#issues-panel");
    var handle = $("#issues-handle");
    if (!panel) return;
    panel.classList.toggle("is-collapsed", issuesCollapsed);
    if (handle) handle.hidden = !issuesCollapsed;
    var collapse = $("#issues-collapse");
    if (collapse) {
      collapse.setAttribute("title", issuesCollapsed ? t("action.preview") : t("action.close"));
      var use = collapse.querySelector("use");
      if (use) {
        use.setAttribute("href", issuesCollapsed ? "#i-chevron-right" : "#i-chevron-right");
      }
    }
  }

  function toggleIssues() {
    issuesCollapsed = !issuesCollapsed;
    try { localStorage.setItem("itc.issuesCollapsed", issuesCollapsed ? "1" : "0"); } catch (e) { /* ignore */ }
    applyIssuesCollapse();
    setTimeout(function () {
      if (blocklyReady) {
        try { window.Blockly.svgResize(workspace()); } catch (e) { /* ignore */ }
      }
    }, 20);
  }

  /* ------------------------------------------------------------------
     Test / validate
     ------------------------------------------------------------------ */
  function openTestDialog() {
    var body = el("div", "test-form");

    var contentRow = el("label", "field");
    contentRow.appendChild(el("span", "", t("editor.testContent")));
    var content = el("input", "");
    content.type = "text";
    content.value = "hello";
    contentRow.appendChild(content);

    var userRow = el("label", "field");
    userRow.appendChild(el("span", "", t("editor.testUser")));
    var user = el("input", "");
    user.type = "text";
    user.value = "test_viewer";
    userRow.appendChild(user);

    var rolesBox = el("div", "field");
    rolesBox.appendChild(el("span", "", t("editor.testRoles")));
    var rolesGrid = el("div", "check-grid");
    var roleInputs = {};
    ["broadcaster", "moderator", "vip", "subscriber"].forEach(function (role) {
      var label = el("label", "check-inline");
      var input = el("input", "");
      input.type = "checkbox";
      roleInputs[role] = input;
      label.appendChild(input);
      label.appendChild(el("span", "", t("editor.testRole." + role)));
      rolesGrid.appendChild(label);
    });
    rolesBox.appendChild(rolesGrid);

    var note = el("p", "hint", t("editor.testBody"));
    body.appendChild(contentRow);
    body.appendChild(userRow);
    body.appendChild(rolesBox);
    body.appendChild(note);

    var result = el("div", "test-result");
    result.hidden = true;
    body.appendChild(result);

    function run(button) {
      button.disabled = true;
      var roles = Object.keys(roleInputs).filter(function (role) {
        return roleInputs[role].checked;
      });
      var area = currentPage === "code" ? $("#code-editor") : null;
      var payload = {
        content: content.value,
        user: user.value || "test_viewer",
        roles: roles
      };
      if (area) payload.source = area.value;
      else payload.workspace = snapshotWorkspace();
      apiAllowError("/api/program/test", payload).then(function (data) {
        clear(result);
        var title = el("h4", "", t("editor.testMatched"));
        result.appendChild(title);
        var matched = data.matched || [];
        if (matched.length) {
          var list = el("ul", "test-matches");
          matched.forEach(function (item) {
            var li = el("li", "");
            var button = el("button", "link-button", item.name || item.id);
            button.type = "button";
            button.addEventListener("click", function () {
              closeModal();
              if (item.id && item.id.indexOf("dsl-line-") === 0) {
                var line = parseInt(item.id.slice(9), 10);
                go("code");
                setTimeout(function () { focusCodeLine(line); }, 40);
              } else {
                focusBlock(item.id);
              }
            });
            li.appendChild(button);
            list.appendChild(li);
          });
          result.appendChild(list);
        } else {
          result.appendChild(el("p", "hint", t("editor.testNone")));
        }
        result.appendChild(el("p", "hint",
          t("editor.testChecked", { n: data.checked || 0 })));
        result.hidden = false;
        result.scrollIntoView({ block: "nearest" });
      }).catch(function (err) {
        result.textContent = t("toast.saveFailed", { error: err.message || "" });
        result.hidden = false;
      }).then(function () {
        button.disabled = false;
      });
    }

    openModal({
      title: t("editor.testTitle"),
      body: body,
      actions: [
        { label: t("action.close"), kind: "" },
        {
          label: t("action.run"), kind: "primary", close: false,
          onClick: function (button) { run(button); return false; }
        }
      ]
    });
  }

  function validateProgram() {
    var snapshot = snapshotWorkspace();
    apiAllowError("/api/program/validate", { workspace: snapshot }).then(function (data) {
      var issues = data.issues || [];
      renderIssues(issues, data.ruleCount || 0);
      var errors = issues.filter(function (i) { return i.level === "error"; }).length;
      if (errors) {
        toast(t("toast.validatedIssues", { n: issues.length }), "warning");
      } else if (issues.length) {
        toast(t("toast.validatedIssues", { n: issues.length }), "warning");
      } else {
        toast(t("toast.validated", { n: data.ruleCount || 0 }), "success");
      }
    }).catch(function (err) {
      toast(t("toast.saveFailed", { error: err.message || "" }), "error");
    });
  }

  /* ------------------------------------------------------------------
     Simple language page
     ------------------------------------------------------------------ */
  var codeLoaded = false;
  var codeDirty = false;
  var codeSaving = false;
  var codePending = false;
  var codeSaveTimer = null;
  var codeRuleCount = 0;

  function codeStatus(kind) {
    var node = $("#code-save-state");
    var text = $("#code-save-state-text");
    if (node) node.setAttribute("data-state", kind);
    if (!text) return;
    text.textContent = t(kind === "saving" ? "editor.saving"
      : kind === "unsaved" ? "editor.unsaved"
        : kind === "error" ? "editor.error" : "editor.saved");
  }

  var CODE_KEYWORDS = ("when every if else repeat times only once at most per " +
    "user users second seconds minute minutes hour hours and or not is are " +
    "contains has says command message messages length randomly random " +
    "chance from by for with without in on the a an to titled as because " +
    "first role moderator vip subscriber broadcaster regular admin admins " +
    "someone chat always more than less between dict dictionary key keys " +
    "exists missing default function with params").split(" ");
  var CODE_ACTIONS = ("say send reply respond announce shoutout ban timeout " +
    "unban delete show hide play clear stop switch change set speak wait " +
    "log start draw cancel end add increase decrease do http request give " +
    "run python media video sound audio image text alert source scene " +
    "variable overlay call").split(" ");
  var CODE_UNITS = ("time winner winners keyword volume percent").split(" ");
  var CODE_WORD_INDEX = {};
  CODE_KEYWORDS.forEach(function (word) { CODE_WORD_INDEX[word] = "tok-keyword"; });
  CODE_ACTIONS.forEach(function (word) { CODE_WORD_INDEX[word] = "tok-action"; });
  CODE_UNITS.forEach(function (word) {
    if (!CODE_WORD_INDEX[word]) CODE_WORD_INDEX[word] = "tok-unit";
  });

  function escapeHtml(text) {
    return String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  var CODE_TOKEN_RE = new RegExp(
    '#[^\\n]*|"(?:[^"\\\\\\n]|\\\\.)*"?|\\{[^{}\\n]*\\}|' +
    '\\b\\d+(?:[.,]\\d+)?%?\\b|[A-Za-z_][A-Za-z0-9_]*', "g");

  function highlightCodeHtml(source) {
    var html = "";
    var last = 0;
    var match;
    CODE_TOKEN_RE.lastIndex = 0;
    while ((match = CODE_TOKEN_RE.exec(source)) !== null) {
      if (match.index > last) html += escapeHtml(source.slice(last, match.index));
      var token = match[0];
      var cls = "";
      if (token.charAt(0) === "#") cls = "tok-comment";
      else if (token.charAt(0) === "\"") cls = "tok-string";
      else if (token.charAt(0) === "{") cls = "tok-placeholder";
      else if (/^\d/.test(token)) cls = "tok-number";
      else cls = CODE_WORD_INDEX[token.toLowerCase()] || "";
      html += cls ? '<span class="' + cls + '">' + escapeHtml(token) + "</span>"
        : escapeHtml(token);
      last = match.index + token.length;
    }
    html += escapeHtml(source.slice(last));
    return html;
  }

  function syncCodeGutter() {
    var area = $("#code-editor");
    var gutter = $("#code-gutter");
    if (!area || !gutter) return;
    var count = area.value.split("\n").length;
    if (count < 1) count = 1;
    var parts = [];
    for (var i = 1; i <= count; i += 1) parts.push(String(i));
    gutter.textContent = parts.join("\n");
    gutter.scrollTop = area.scrollTop;

    var code = $("#code-highlight-code");
    if (code) code.innerHTML = highlightCodeHtml(area.value);
    syncCodeScroll();
    if (suggestOpen()) placeSuggestions();
  }

  function syncCodeScroll() {
    var area = $("#code-editor");
    var layer = $("#code-highlight");
    if (!area || !layer) return;
    layer.scrollTop = area.scrollTop;
    layer.scrollLeft = area.scrollLeft;
  }

  /* ------------------------------------------------------------------
     Autocomplete for the simple language
     ------------------------------------------------------------------ */
  var CONDITION_SUGGESTIONS = [
    'when message contains ""',
    'when message is ""',
    'when message says ""',
    'when message starts with ""',
    'when message ends with ""',
    'when message matches ""',
    'when message count is 100',
    'when every 100 messages',
    'when command "command"',
    'when someone says ""',
    'when from a moderator',
    'when from a subscriber',
    'when from a vip',
    'when first message',
    'when randomly 10%',
    'when 10 messages in 5 seconds',
    'when message length is between 1 and 200',
    'when variable "points" is greater than 0',
    'when dict "budget" key "{user}" exists',
    'when dict "budget" key "{user}" is at most 0',
    'when always',
    'only once',
    'at most once every 10 seconds',
    'once per user every 30 seconds'
  ];
  var ACTION_SUGGESTIONS = [
    'say ""',
    'reply ""',
    'announce ""',
    'ban the author because ""',
    'timeout the author for 600 seconds',
    'delete their message',
    'play media ""',
    'show text ""',
    'show text "" for 4 seconds at bottom as caption',
    'show alert "" titled ""',
    'show image ""',
    'show video ""',
    'speak ""',
    'wait 1 second',
    'log ""',
    'set variable "points" to 0',
    'change variable "points" by 1',
    'set default in dict "budget" key "{user}" to 100',
    'change dict "budget" key "{user}" by -{words}',
    'delete dict "budget" key "{user}"',
    'start giveaway for 60 seconds keyword "join" with 1 winner',
    'draw giveaway',
    'cancel giveaway',
    'start poll "" with "", ""',
    'end poll',
    'switch the scene to ""',
    'show source ""',
    'hide source ""',
    'set text ""',
    'clear overlay',
    'stop media',
    'call "myFunction" with ""',
    'repeat 3 times:',
    'if randomly 50%:',
    'else:'
  ];
  var CODE_WORDS = ["when", "every", "if", "else", "repeat", "times", "only",
    "once", "at", "most", "per", "user", "and", "or", "not", "always",
    "contains", "says", "starts", "ends", "matches", "command", "from",
    "randomly", "first", "say", "reply", "announce", "shoutout", "ban",
    "timeout", "unban", "delete", "play", "show", "hide", "clear", "stop",
    "switch", "change", "set", "speak", "wait", "log", "start", "draw",
    "cancel", "end", "because", "titled", "seconds", "minutes", "dict",
    "dictionary", "key", "exists", "missing", "default", "function", "with",
    "call"];

  // Functions declared in the Code editor, so "call" autocompletes real names.
  function codeFunctionNames() {
    var area = $("#code-editor");
    if (!area) return [];
    var names = [];
    var re = /^[ \t]*function[ \t]+([A-Za-z_][A-Za-z0-9_]*)/gm;
    var match;
    while ((match = re.exec(area.value)) !== null) {
      if (names.indexOf(match[1]) < 0) names.push(match[1]);
    }
    return names;
  }

  var suggestState = { items: [], index: -1, start: 0, end: 0 };

  function suggestOpen() {
    var box = $("#code-suggest");
    return !!(box && !box.hidden && suggestState.items.length);
  }

  function closeSuggestions() {
    var box = $("#code-suggest");
    if (box) { box.hidden = true; clear(box); }
    suggestState.items = [];
    suggestState.index = -1;
  }

  function codeContext() {
    var area = $("#code-editor");
    if (!area) return null;
    var caret = area.selectionStart;
    if (caret !== area.selectionEnd) return null;
    var before = area.value.slice(0, caret);
    var lineStart = before.lastIndexOf("\n") + 1;
    var line = before.slice(lineStart);
    var indent = /^[ \t]*/.exec(line)[0].length;
    var typed = line.slice(indent);
    return {
      area: area, caret: caret, lineStart: lineStart, indent: indent,
      typed: typed, lower: typed.toLowerCase().trim()
    };
  }

  function updateSuggestions(force) {
    var context = codeContext();
    var area = context && context.area;
    if (!area || currentPage !== "code") { closeSuggestions(); return; }
    var prefix = context.lower;
    if (prefix && prefix.length < 2 && !force) { closeSuggestions(); return; }
    var pool = context.indent > 0 ? ACTION_SUGGESTIONS : CONDITION_SUGGESTIONS;
    var matches = [];
    // Offer the user's own functions while typing inside "call".
    if (context.indent > 0 && /^call([ \t]+[A-Za-z0-9_]*)?$/i.test(prefix)) {
      codeFunctionNames().forEach(function (name) {
        matches.push({ text: "call " + name, kind: "action" });
      });
    }
    if (!prefix) {
      if (force) {
        matches = pool.map(function (text) {
          return { text: text, kind: context.indent > 0 ? "action" : "when" };
        });
      }
    } else {
      pool.forEach(function (text) {
        if (text.toLowerCase().indexOf(prefix) === 0) {
          matches.push({ text: text,
            kind: context.indent > 0 ? "action" : "when" });
        }
      });
      if (!matches.length && !/\s$/.test(context.typed)) {
        var token = /([A-Za-z]+)$/.exec(context.typed);
        if (token && token[1].length >= 2) {
          var wordPrefix = token[1].toLowerCase();
          CODE_WORDS.forEach(function (word) {
            if (word.indexOf(wordPrefix) === 0) {
              matches.push({ text: word, kind: "word",
                start: context.caret - token[1].length });
            }
          });
        }
      }
    }
    if (force && !matches.length) matches = pool.map(function (text) {
      return { text: text, kind: context.indent > 0 ? "action" : "when" };
    });
    matches = matches.slice(0, 14);
    var box = $("#code-suggest");
    if (!matches.length || !box) { closeSuggestions(); return; }

    suggestState.items = matches;
    suggestState.index = 0;
    suggestState.start = context.lineStart + context.indent;
    suggestState.end = context.caret;
    if (matches[0].start !== undefined) suggestState.start = matches[0].start;
    renderSuggestions();
    box.hidden = false;
    placeSuggestions();
  }

  function renderSuggestions() {
    var box = $("#code-suggest");
    if (!box) return;
    clear(box);
    suggestState.items.forEach(function (item, index) {
      var row = el("div", "code-suggest-item" + (index === suggestState.index
        ? " is-active" : ""));
      row.setAttribute("role", "option");
      if (item.kind === "word") {
        row.appendChild(el("span", "code-suggest-kind", "word"));
      }
      row.appendChild(el("span", "", item.text));
      row.addEventListener("mousedown", function (event) {
        event.preventDefault();
        suggestState.index = index;
        acceptSuggestion();
      });
      box.appendChild(row);
    });
    var active = box.children[suggestState.index];
    if (active) {
      var top = active.offsetTop;
      if (top < box.scrollTop) box.scrollTop = top;
      else if (top + active.offsetHeight > box.scrollTop + box.clientHeight) {
        box.scrollTop = top + active.offsetHeight - box.clientHeight;
      }
    }
  }

  function moveSuggestion(delta) {
    if (!suggestOpen()) return;
    var count = suggestState.items.length;
    suggestState.index = (suggestState.index + delta + count) % count;
    renderSuggestions();
  }

  var measureCanvas = null;

  function measureText(text, style) {
    if (!measureCanvas) measureCanvas = document.createElement("canvas");
    var context = measureCanvas.getContext("2d");
    context.font = (style.fontStyle || "normal") + " " +
      (style.fontWeight || "400") + " " + style.fontSize + " " +
      style.fontFamily;
    return context.measureText(text).width;
  }

  function placeSuggestions() {
    var box = $("#code-suggest");
    var area = $("#code-editor");
    var host = $("#code-area");
    if (!box || !area || !host || box.hidden) return;
    var style = getComputedStyle(area);
    var lineHeight = parseFloat(style.lineHeight) || 22;
    var padLeft = parseFloat(style.paddingLeft) || 0;
    var padTop = parseFloat(style.paddingTop) || 0;
    var before = area.value.slice(0, area.selectionStart);
    var lines = before.split("\n");
    var current = lines[lines.length - 1].replace(/\t/g, "    ");
    var x = padLeft + measureText(current, style) - area.scrollLeft;
    var y = padTop + lines.length * lineHeight - area.scrollTop + 2;
    var hostWidth = host.clientWidth;
    var hostHeight = host.clientHeight;
    var boxWidth = Math.min(460, Math.max(260, box.offsetWidth || 320));
    if (x + boxWidth > hostWidth - 8) x = Math.max(8, hostWidth - boxWidth - 8);
    if (x < 8) x = 8;
    var boxHeight = box.offsetHeight || 200;
    if (y + boxHeight > hostHeight - 8) {
      y = padTop + (lines.length - 1) * lineHeight - area.scrollTop
        - boxHeight - 4;
    }
    if (y < 4) y = 4;
    box.style.left = Math.round(x) + "px";
    box.style.top = Math.round(y) + "px";
  }

  function acceptSuggestion() {
    if (!suggestOpen()) return;
    var item = suggestState.items[suggestState.index];
    var area = $("#code-editor");
    if (!item || !area) { closeSuggestions(); return; }
    var start = suggestState.start;
    var end = suggestState.end;
    area.setRangeText(item.text, start, end, "end");
    var gap = item.text.indexOf('""');
    var caret = gap === -1 ? start + item.text.length : start + gap + 1;
    if (item.kind === "word") caret = start + item.text.length;
    try { area.setSelectionRange(caret, caret); } catch (e) { /* ignore */ }
    closeSuggestions();
    onCodeInput();
    /* onCodeInput refreshes the list for the new text; after an accept the
       popup should stay closed until the user types something else. */
    closeSuggestions();
    area.focus();
  }

  function codeIssueText(issue) {
    var text = issueText(issue);
    if (issue && issue.line) {
      return t("code.line", { n: issue.line }) + " · " + text;
    }
    return text;
  }

  function renderCodeIssues(issues, ruleCount) {
    issues = issues || [];
    if (typeof ruleCount === "number") codeRuleCount = ruleCount;
    var errorCount = issues.filter(function (i) { return i.level === "error"; }).length;
    var count = $("#code-issue-count");
    if (count) count.textContent = String(issues.length);
    var panel = $("#code-issues-panel");
    if (panel) panel.classList.toggle("has-errors", errorCount > 0);
    var label = $("#code-rules-count");
    if (label) {
      label.textContent = ITC.plural(codeRuleCount, "editor.rule", "editor.rules");
    }
    var list = $("#code-issues-list");
    if (list) {
      clear(list);
      issues.forEach(function (issue) {
        var li = el("li", "issue issue-" + (issue.level || "error"));
        var button = el("button", "issue-button");
        button.type = "button";
        button.appendChild(icon(issue.level === "warning" ? "info" : "alert"));
        button.appendChild(el("span", "", codeIssueText(issue)));
        button.addEventListener("click", function () { focusCodeLine(issue.line); });
        li.appendChild(button);
        list.appendChild(li);
      });
      list.hidden = issues.length === 0;
    }
    var empty = $("#code-issues-empty");
    if (empty) empty.hidden = issues.length > 0;
  }

  function focusCodeLine(line) {
    var area = $("#code-editor");
    if (!area || !line) return;
    var offset = 0;
    var rows = area.value.split("\n");
    for (var i = 0; i < line - 1 && i < rows.length; i += 1) {
      offset += rows[i].length + 1;
    }
    area.focus();
    var end = offset + (rows[line - 1] || "").length;
    try { area.setSelectionRange(offset, end); } catch (e) { /* ignore */ }
    var lineHeight = parseFloat(getComputedStyle(area).lineHeight) || 22;
    area.scrollTop = Math.max(0, (line - 3) * lineHeight);
    syncCodeGutter();
  }

  function fillCodeExamples(examples) {
    var select = $("#code-examples");
    if (!select) return;
    var current = select.value;
    clear(select);
    var placeholder = el("option", "", t("code.chooseExample"));
    placeholder.value = "";
    select.appendChild(placeholder);
    Object.keys(examples || {}).forEach(function (key) {
      var option = el("option", "", ITC.has("code.ex." + key)
        ? t("code.ex." + key) : key);
      option.value = key;
      select.appendChild(option);
    });
    select.value = current || "";
    select.disabled = false;
  }

  function loadCode(force) {
    if (codeLoaded && !force) return Promise.resolve();
    return api("/api/code").then(function (data) {
      codeLoaded = true;
      S.code = data;
      var area = $("#code-editor");
      if (area && !area.value) {
        area.value = data.exists ? data.source : (data.starter || "");
        codeDirty = false;
        codeStatus("saved");
      }
      fillCodeExamples(data.examples || {});
      syncCodeGutter();
      if (area && area.value) {
        codeValidate({ silent: true });
      } else {
        renderCodeIssues([], 0);
      }
    }).catch(function (err) {
      codeStatus("error");
      toast(t("toast.saveFailed", { error: err.message || "" }), "error");
    });
  }

  function codeValidate(options) {
    options = options || {};
    var area = $("#code-editor");
    if (!area) return Promise.resolve();
    return apiAllowError("/api/code/validate", { source: area.value })
      .then(function (data) {
        renderCodeIssues(data.issues || [], data.ruleCount || 0);
        if (!options.silent) {
          var issues = (data.issues || []).length;
          if (issues) {
            toast(t("toast.validatedIssues", { n: issues }), "warning");
          } else {
            toast(t("toast.validated", { n: data.ruleCount || 0 }), "success");
          }
        }
        return data;
      })
      .catch(function (err) {
        if (options.silent) return null;
        toast(t("toast.saveFailed", { error: err.message || "" }), "error");
        return null;
      });
  }

  function saveCode(explicit) {
    var area = $("#code-editor");
    if (!area) return Promise.resolve();
    if (codeSaveTimer) { clearTimeout(codeSaveTimer); codeSaveTimer = null; }
    if (codeSaving) {
      codePending = true;
      return Promise.resolve();
    }
    codeSaving = true;
    codeStatus("saving");
    return apiAllowError("/api/code", { source: area.value }).then(function (data) {
      if (!data || data.ok === false) {
        codeStatus("error");
        if (explicit) {
          toast(t("toast.saveFailed", {
            error: (data && data.error) || t("toast.unknownError")
          }), "error");
        }
        return;
      }
      codeDirty = false;
      codeStatus("saved");
      S.programMode = data.mode || "dsl";
      renderModeChip();
      renderCodeIssues(data.issues || [], data.ruleCount || 0);
      renderIssues(data.issues || [], data.ruleCount || 0);
      reloadBlockWorkspace();
      if (explicit) {
        var errors = (data.issues || []).filter(function (i) {
          return i.level === "error";
        }).length;
        if (errors) toast(t("code.savedIssues", { n: errors }), "warning");
        else toast(t("code.saved"), "success");
      }
    }).catch(function (err) {
      codeStatus("error");
      if (explicit) {
        toast(t("toast.saveFailed", { error: err.message || "" }), "error");
      }
    }).then(function () {
      codeSaving = false;
      if (codePending) {
        codePending = false;
        saveCode(false);
      }
    });
  }

  function scheduleCodeSave() {
    if (codeSaveTimer) clearTimeout(codeSaveTimer);
    codeSaveTimer = setTimeout(function () {
      codeSaveTimer = null;
      if (codeDirty) saveCode(false);
    }, 1200);
  }

  function onCodeInput() {
    codeDirty = true;
    codeStatus("unsaved");
    syncCodeGutter();
    updateSuggestions(false);
    scheduleCodeSave();
  }

  function useBlocksMode() {
    confirmDialog(t("code.useBlocks"), t("code.confirmBlocks"),
      t("code.useBlocks"), false).then(function (ok) {
      if (!ok) return;
      api("/api/mode", { method: "POST", body: { mode: "blocks" } })
        .then(function (data) {
          S.programMode = "blocks";
          renderModeChip();
          renderIssues(data.issues || [], data.ruleCount || 0);
          var errors = (data.issues || []).filter(function (i) {
            return i.level === "error";
          }).length;
          toast(errors ? t("code.switchedBlocksIssues") : t("code.switchedBlocks"),
            errors ? "warning" : "success");
          reloadBlockWorkspace().then(function () { go("editor"); });
        }).catch(function (err) {
          toast(t("toast.saveFailed", { error: err.message || "" }), "error");
        });
    });
  }

  function reloadBlockWorkspace() {
    return api("/api/program").then(function (data) {
      S.programData = data;
      if (!blocklyReady || !workspace()) return;
      var ws = workspace();
      suppressChange = true;
      try {
        var saved = data.workspace || data;
        window.Blockly.serialization.workspaces.load(saved || {
          blocks: { languageVersion: 0, blocks: [] }
        }, ws);
        syncFunctions(ws, true);
      } catch (err) {
        if (window.console) console.error("Could not refresh the workspace", err);
      }
      loadedSnapshot = snapshotJson();
      setTimeout(function () {
        suppressChange = false;
        try { window.Blockly.svgResize(ws); } catch (e) { /* ignore */ }
      }, 300);
    }).catch(function () { /* keep the current workspace */ });
  }

  function renderModeChip() {
    var chip = $("#mode-chip");
    if (!chip) return;
    var dsl = S.programMode === "dsl";
    var label = t(dsl ? "code.modeDsl" : "code.modeBlocks");
    var text = $("#mode-chip-text");
    if (text) text.textContent = label;
    chip.setAttribute("title", t("code.modeChip", { mode: label }));
    var use = chip.querySelector("use");
    if (use) use.setAttribute("href", dsl ? "#i-code" : "#i-editor");
  }

  function openFrameModal(title, url, target, hint) {
    var body = el("div", "modal-frame-body");
    if (hint) body.appendChild(el("p", "modal-url", hint));
    var frame = document.createElement("iframe");
    frame.className = "modal-frame";
    frame.title = title;
    frame.src = url;
    body.appendChild(frame);
    openModal({
      title: title,
      body: body,
      wide: true,
      actions: [
        {
          label: t("action.openInBrowser"),
          onClick: function () {
            apiAllowError("/api/open", { target: target }).then(function (data) {
              if (data && data.ok === false) {
                toast(t("code.guideManual", { url: url }), "warning");
              }
            });
            return false;
          }
        },
        { label: t("action.close") }
      ]
    });
  }

  function openGuide() {
    // The guide is a local page.  Showing it in the app means the button works
    // even when Windows has no external browser association.
    var url = location.origin + "/docs/";
    openFrameModal(t("guide.title"), url, "docs", t("guide.previewHint"));
  }

  function applyCodeExample(name) {
    if (!name) return;
    var examples = (S.code && S.code.examples) || {};
    var source = examples[name];
    if (typeof source !== "string") return;
    var area = $("#code-editor");
    if (!area) return;
    var apply = function () {
      area.value = source;
      codeDirty = true;
      codeStatus("unsaved");
      syncCodeGutter();
      renderCodeIssues([], 0);
      scheduleCodeSave();
      area.focus();
    };
    if (!area.value.trim()) {
      apply();
      return;
    }
    confirmDialog(t("code.examples"), t("code.confirmExample"),
      t("code.examples"), false).then(function (ok) {
      if (ok) apply();
    });
  }

  /* ------------------------------------------------------------------
     Python code editor field
     ------------------------------------------------------------------ */
  ITC.editCode = function (value, callback) {
    var wrap = el("div", "code-editor");
    wrap.appendChild(el("p", "hint", t("codeEditor.body")));
    var label = el("label", "field");
    label.appendChild(el("span", "", t("codeEditor.label")));
    var area = el("textarea", "code-textarea");
    area.value = value || "";
    area.rows = 12;
    area.spellcheck = false;
    label.appendChild(area);
    wrap.appendChild(label);

    openModal({
      title: t("codeEditor.title"),
      body: wrap,
      actions: [
        { label: t("action.cancel"), kind: "" },
        {
          label: t("action.save"), kind: "primary",
          onClick: function () {
            if (callback) callback(area.value);
          }
        }
      ]
    });
    area.focus();
    area.select();
  };

  /* ------------------------------------------------------------------
     State rendering
     ------------------------------------------------------------------ */
  function setDot(node, active) {
    if (!node) return;
    node.classList.toggle("is-on", !!active);
    node.classList.toggle("is-off", !active);
  }

  function applyState(state) {
    if (!state) return;
    if (state.app) {
      S.app = state.app;
      var appVersion = $("#app-version");
      if (appVersion) appVersion.textContent = state.app.version || "—";
      var studioVersion = $("#studio-version");
      if (studioVersion) studioVersion.textContent = state.app.studioVersion || "—";
      var dataPath = $("#data-path");
      if (dataPath) dataPath.textContent = t("settings.dataPath", { path: state.app.dataDir || "" });
    }
    if (state.ui) {
      S.ui.language = state.ui.language || S.ui.language;
      S.ui.theme = state.ui.theme || S.ui.theme;
    }
    if (state.config) {
      S.summary = state.config;
      if (state.config.overlayUrl) S.overlayUrl = state.config.overlayUrl;
      var overlayHint = $("#overlay-test-url");
      if (overlayHint && S.overlayUrl && !overlayHint.getAttribute("data-shown")) {
        overlayHint.textContent = t("dash.overlayUrl", { url: S.overlayUrl });
        overlayHint.setAttribute("data-shown", "1");
      }
    }
    if (state.ai) {
      S.ai = state.ai;
      renderAgent(state.ai);
    }
    if (state.features) S.features = state.features;
    if (state.program) {
      S.program = state.program;
      if (state.program.mode) S.programMode = state.program.mode;
      renderModeChip();
      var saved = $("#program-saved");
      if (saved) saved.textContent = formatDate(state.program.savedAt);
      if (!blocklyReady) renderIssues(state.program.issues || [], state.program.ruleCount || 0);
      else {
        var rules = $("#program-rules");
        if (rules) rules.textContent = String(state.program.ruleCount || 0);
        var issues = $("#program-issues");
        if (issues) issues.textContent = String((state.program.issues || []).length);
      }
    }
    if (state.bot) {
      S.bot = state.bot;
      renderBot(state.bot);
    }
    if (typeof state.rulesEnabled === "boolean") S.rulesEnabled = state.rulesEnabled;
    if (Array.isArray(state.rules)) {
      S.ruleRows = state.rules;
      renderRules();
    }
    if (state.dicts && typeof state.dicts === "object") {
      S.dicts = state.dicts;
      renderDicts();
    }
  }

  function renderBot(bot) {
    var running = !!bot.running;
    var mode = bot.mode || "";
    var summary = S.summary || {};

    var statusText = running
      ? (mode === "simulate" ? t("status.simulating") : t("status.running"))
      : t("status.stopped");
    var botStatus = $("#bot-status");
    if (botStatus) botStatus.textContent = statusText;
    var controlStatus = $("#control-status");
    if (controlStatus) controlStatus.textContent = statusText;
    var channel = summary.channel ? "#" + summary.channel : "—";
    var botChannel = $("#bot-channel");
    if (botChannel) botChannel.textContent = running ? channel : "";
    var controlDetail = $("#control-detail");
    if (controlDetail) {
      controlDetail.textContent = running
        ? (mode === "simulate" ? t("dash.startSim") : channel)
        : "";
    }

    ["#bot-dot", "#control-dot"].forEach(function (sel) { setDot($(sel), running); });
    var chip = $("#live-chip");
    if (chip) {
      chip.hidden = !running;
      var chipText = $("#live-chip-text");
      if (chipText) chipText.textContent = mode === "simulate"
        ? t("status.simulating") : (channel + " · " + t("status.running"));
    }

    var statMessages = $("#stat-messages");
    if (statMessages) statMessages.textContent = Number(bot.messages || 0).toLocaleString();
    var statUptime = $("#stat-uptime");
    if (statUptime) statUptime.textContent = running ? formatUptime(bot.uptime) : "—";
    var statRules = $("#stat-rules");
    if (statRules) {
      statRules.textContent = String(
        bot.rules || (S.program && S.program.ruleCount) || 0);
    }
    var statChat = $("#stat-chat");
    if (statChat) statChat.textContent = bot.chatConnected
      ? (bot.chatName || t("status.connected")) : t("status.off");
    var statObs = $("#stat-obs");
    if (statObs) statObs.textContent = bot.obsConnected ? t("status.on") : t("status.off");
    var statMedia = $("#stat-media");
    if (statMedia) statMedia.textContent = String(bot.mediaQueue || 0);

    setDot($("#conn-chat-dot"), bot.chatConnected);
    setDot($("#conn-obs-dot"), bot.obsConnected);
    setDot($("#conn-overlay-dot"), bot.overlayStarted);
    var chatInfo = $("#conn-chat");
    if (chatInfo) chatInfo.textContent = bot.chatConnected
      ? (bot.chatName || t("status.connected")) : t("status.disconnected");
    var obsInfo = $("#conn-obs");
    if (obsInfo) obsInfo.textContent = bot.obsConnected
      ? t("status.connected") : t("status.disconnected");
    var overlayInfo = $("#conn-overlay");
    if (overlayInfo) {
      overlayInfo.textContent = bot.overlayStarted
        ? (bot.overlayClients
          ? t("status.clients", { n: bot.overlayClients }) : t("status.on"))
        : t("status.off");
    }

    var startLive = $("#btn-start-live");
    var startSim = $("#btn-start-sim");
    var stop = $("#btn-stop-bot");
    if (startLive) startLive.hidden = running;
    if (startSim) startSim.hidden = running;
    if (stop) stop.hidden = !running;
    var simOptions = $("#sim-options");
    if (simOptions) simOptions.hidden = running;

    var errorBox = $("#bot-error");
    if (errorBox) {
      if (bot.error) {
        errorBox.hidden = false;
        errorBox.textContent = bot.error;
        errorBox.classList.add("is-error");
      } else {
        errorBox.hidden = true;
        errorBox.textContent = "";
        errorBox.classList.remove("is-error");
      }
    }
  }

  /* ------------------------------------------------------------------
     Dashboard: rules and dictionaries
     ------------------------------------------------------------------ */
  function renderRules() {
    var list = $("#rules-list");
    var empty = $("#rules-empty");
    var summary = $("#rules-summary");
    var hint = $("#rules-hint");
    if (!list) return;
    var rules = S.ruleRows || [];
    var paused = !S.rulesEnabled;
    var active = rules.filter(function (rule) { return rule.enabled; }).length;

    list.classList.toggle("is-paused", paused);
    if (summary) {
      summary.textContent = rules.length
        ? (paused ? t("dash.rulesPaused")
          : t("dash.rulesSummary", { active: active, total: rules.length }))
        : "";
    }
    if (empty) empty.hidden = rules.length > 0;
    if (hint) hint.hidden = rules.length === 0;

    var master = $("#rules-enabled");
    if (master) {
      master.checked = !paused;
      master.disabled = false;
    }

    var sig = rules.map(function (rule, index) {
      return (rule.id || "") + "\u0001" + (rule.name || "") + "\u0001" + index;
    }).join("\u0002");
    var rebuild = sig !== S.ruleSig;
    if (rebuild) {
      S.ruleSig = sig;
      clear(list);
      rules.forEach(function (rule) { list.appendChild(ruleRow(rule)); });
    }
    $$(".rule-row", list).forEach(function (row, index) {
      var rule = rules[index];
      if (!rule) return;
      row.classList.toggle("is-enabled", !!rule.enabled && !paused);
      row.classList.toggle("is-disabled", !rule.enabled || paused);
      var fires = $(".rule-fires", row);
      if (fires) fires.textContent = rule.fires ? t("dash.ruleFires", { n: rule.fires }) : "";
      var input = $("input", row);
      if (input && document.activeElement !== input) input.checked = !!rule.enabled;
    });
  }

  function ruleRow(rule) {
    var row = el("li", "rule-row");
    row.setAttribute("data-rule", rule.key || rule.name || "");
    var name = el("button", "rule-name", rule.name || t("dash.never"));
    name.type = "button";
    name.title = t("dash.rulesHint");
    name.addEventListener("click", function () { openRuleInEditor(rule); });
    row.appendChild(name);
    row.appendChild(el("span", "rule-fires"));
    var label = el("label", "switch rule-switch");
    label.title = t("dash.ruleToggle");
    var input = el("input");
    input.type = "checkbox";
    input.checked = !!rule.enabled;
    input.setAttribute("aria-label", rule.name || "");
    input.addEventListener("change", function () {
      toggleRule(rule.key || rule.name, input.checked, input, rule.name);
    });
    label.appendChild(input);
    label.appendChild(el("span", "switch-track"));
    row.appendChild(label);
    return row;
  }

  function toggleRule(key, enabled, input, name) {
    if (!key) return;
    name = name || key;
    if (input) input.disabled = true;
    api("/api/rules/toggle", { method: "POST", body: { key: key, name: name, enabled: enabled } })
      .then(function (data) {
        if (data.state) applyState(data.state);
        toast(enabled
          ? t("toast.ruleEnabled", { name: name })
          : t("toast.ruleDisabled", { name: name }), "success");
      })
      .catch(function (err) {
        if (input) input.checked = !enabled;
        toast(t("toast.saveFailed", { error: err.message || t("toast.unknownError") }), "error");
      })
      .then(function () { if (input) input.disabled = false; });
  }

  function openRuleInEditor(rule) {
    if (!rule) return;
    // Code rules point at their source line; never send them to a random block.
    if (rule.id && rule.id.indexOf("dsl-line-") === 0) {
      var line = parseInt(rule.id.slice(9), 10) || rule.line || 0;
      go("code");
      var attempts = 0;
      (function focusCode() {
        var area = $("#code-editor");
        if (area && area.value) {
          focusCodeLine(line);
          return;
        }
        if (attempts++ < 20) setTimeout(focusCode, 100);
      })();
      return;
    }
    go("editor");
    // Trust the block id: a stale row from an older program must not jump to an
    // unrelated block just because its name happens to match another rule.
    if (rule.id) {
      var tries = 0;
      (function focusById() {
        var done = false;
        if (blocklyReady && workspace()) {
          try {
            done = workspace().getBlockById(rule.id) !== null;
          } catch (e) { done = false; }
        }
        if (done) {
          focusBlock(rule.id);
          return;
        }
        if (tries++ < 10) setTimeout(focusById, 150);
      })();
      return;
    }
    if (!rule.name) return;
    var attempts = 0;
    (function focusByName() {
      var ws = workspace();
      if (blocklyReady && ws) {
        var found = null;
        (ws.getAllBlocks(false) || []).forEach(function (block) {
          if (found) return;
          try {
            if (block.type === "itc_rule" && block.getFieldValue("NAME") === rule.name) {
              found = block;
            }
          } catch (e) { /* ignore */ }
        });
        if (found) {
          ws.centerOnBlock(found.id);
          try { found.select(); } catch (e) { /* ignore */ }
          return;
        }
      }
      if (attempts++ < 10) setTimeout(focusByName, 150);
    })();
  }

  function renderDicts() {
    var host = $("#dicts-list");
    var empty = $("#dicts-empty");
    if (!host) return;
    var names = Object.keys(S.dicts || {}).sort();
    var sig = names.map(function (name) { return name + ":" + S.dicts[name]; }).join("|");
    if (empty) empty.hidden = names.length > 0;
    var clearAll = $("#btn-clear-dicts");
    if (clearAll) clearAll.disabled = names.length === 0;
    if (sig === S.dictSig) return;
    S.dictSig = sig;
    clear(host);
    names.forEach(function (name) {
      var row = el("div", "dict-row");
      var info = el("button", "dict-info");
      info.type = "button";
      info.appendChild(el("strong", "", name));
      info.appendChild(el("small", "", t("dash.dictEntries", { n: S.dicts[name] })));
      info.addEventListener("click", function () { showDict(name); });
      row.appendChild(info);
      var remove = el("button", "icon-btn icon-btn-sm icon-danger");
      remove.type = "button";
      remove.title = t("dash.dictClear");
      remove.appendChild(icon("trash"));
      remove.addEventListener("click", function () { clearDict(name); });
      row.appendChild(remove);
      host.appendChild(row);
    });
  }

  function showDict(name) {
    api("/api/dicts").then(function (data) {
      var entries = (data.data && data.data[name]) || {};
      var body = el("div", "dict-entries");
      var keys = Object.keys(entries);
      if (!keys.length) {
        body.appendChild(el("p", "hint", t("dash.dictEmpty")));
      } else {
        keys.forEach(function (key) {
          var row = el("div", "dict-entry");
          row.appendChild(el("span", "dict-key", key));
          row.appendChild(el("span", "dict-value", String(entries[key])));
          body.appendChild(row);
        });
      }
      openModal({
        title: t("dash.dictViewTitle", { name: name }),
        body: body,
        actions: [
          {
            label: t("dash.dictClear"), kind: "danger",
            onClick: function () { clearDict(name); }
          },
          { label: t("action.close"), kind: "" }
        ]
      });
    }).catch(function (err) {
      toast(t("toast.loadFailed") + ": " + (err.message || ""), "error");
    });
  }

  function clearDict(name) {
    var title = name ? t("dash.dictClearTitle", { name: name }) : t("dash.dictsClearTitle");
    var message = name ? t("dash.dictClearBody") : t("dash.dictsClearBody");
    confirmDialog(title, message, t("dash.dictClear")).then(function (ok) {
      if (!ok) return;
      api("/api/dicts/clear", { method: "POST", body: name ? { name: name } : {} })
        .then(function (data) {
          if (data.summary) {
            S.dicts = data.summary;
            renderDicts();
          }
          toast(name
            ? t("dash.dictCleared", { name: name })
            : t("dash.dictsCleared"), "success");
        })
        .catch(function (err) {
          toast(t("toast.saveFailed", { error: err.message || t("toast.unknownError") }), "error");
        });
    });
  }

  /* ------------------------------------------------------------------
     Presets
     ------------------------------------------------------------------ */
  function localized(value) {
    if (!value) return "";
    if (typeof value === "string") return value;
    return value[ITC.lang] || value.en || value.tr || "";
  }

  function openPresets() {
    var body = el("div", "preset-list");
    var presets = S.presets || [];
    if (!presets.length) {
      body.appendChild(el("p", "hint", t("preset.empty")));
    }
    presets.forEach(function (preset) {
      var row = el("div", "preset-row");
      var text = el("div", "preset-text");
      text.appendChild(el("strong", "preset-name", localized(preset.name)));
      text.appendChild(el("p", "preset-desc", localized(preset.description)));
      row.appendChild(text);
      var actions = el("div", "preset-actions");
      var visual = el("button", "btn btn-primary btn-sm",
        t("preset.visual"));
      visual.type = "button";
      visual.addEventListener("click", function () { addVisualPreset(preset); });
      actions.appendChild(visual);
      var code = el("button", "btn btn-ghost btn-sm", t("preset.code"));
      code.type = "button";
      code.addEventListener("click", function () { useCodePreset(preset); });
      actions.appendChild(code);
      row.appendChild(actions);
      body.appendChild(row);
    });
    openModal({
      title: t("preset.title"),
      body: body,
      actions: [{ label: t("action.close"), kind: "" }]
    });
  }

  function addVisualPreset(preset) {
    closeModal();
    go("editor");
    if (!blocklyReady || !workspace()) {
      toast(t("preset.needEditor"), "warning");
      return;
    }
    var ws = workspace();
    var base;
    try { base = window.Blockly.serialization.workspaces.save(ws); }
    catch (e) { base = snapshotWorkspace(); }
    base = JSON.parse(JSON.stringify(base || { blocks: {} }));
    base.blocks = base.blocks || { languageVersion: 0, blocks: [] };
    var existing = base.blocks.blocks || [];
    var incoming = JSON.parse(JSON.stringify(
      (preset.workspace && preset.workspace.blocks && preset.workspace.blocks.blocks) || []));

    var prefix = "pp" + Date.now().toString(36);
    var counter = 0;
    function rewrite(block) {
      if (!block || typeof block !== "object") return;
      block.id = prefix + "-" + (counter++);
      if (block.next && block.next.block) rewrite(block.next.block);
      if (block.inputs) {
        Object.keys(block.inputs).forEach(function (key) {
          var input = block.inputs[key];
          if (input && input.block) rewrite(input.block);
        });
      }
    }
    var offset = 0;
    existing.forEach(function (block) {
      if (typeof block.y === "number") offset = Math.max(offset, block.y + 220);
    });
    incoming.forEach(function (block) {
      rewrite(block);
      if (typeof block.y === "number") block.y += offset;
    });

    base.blocks.blocks = existing.concat(incoming);
    suppressChange = true;
    try {
      window.Blockly.serialization.workspaces.load(base, ws);
    } catch (err) {
      suppressChange = false;
      toast(t("toast.loadFailed") + ": " + (err.message || err), "error");
      return;
    }
    suppressChange = false;
    txtSaveState("unsaved");
    scheduleSave();
    toast(t("preset.added", { name: localized(preset.name) }), "success");
    if (incoming.length) {
      setTimeout(function () {
        try { ws.centerOnBlock(prefix + "-0"); } catch (e) { /* ignore */ }
      }, 80);
    }
  }

  function useCodePreset(preset) {
    closeModal();
    var name = localized(preset.name);
    confirmDialog(t("preset.codeConfirmTitle"),
      t("preset.codeConfirmBody", { name: name }),
      t("preset.code"), false).then(function (ok) {
      if (!ok) return;
      go("code");
      loadCode(true).then(function () {
        var area = $("#code-editor");
        if (!area) return;
        area.value = preset.source || "";
        codeDirty = true;
        codeStatus("unsaved");
        codeValidate({ silent: true });
        saveCode(true);
        toast(t("preset.codeApplied", { name: name }), "success");
      });
    });
  }

  /* ------------------------------------------------------------------
     Feed
     ------------------------------------------------------------------ */
  var FEED_ICONS = {
    chat: "message",
    rule: "editor",
    bot: "logo",
    notice: "info",
    error: "alert",
    media: "media",
    mod: "shield"
  };

  function feedKind(entry) {
    var type = entry.type || "bot";
    if (type === "chat") return "chat";
    if (type === "rule") return "rule";
    if (type === "error") return "error";
    if (type === "notice") return "notice";
    if (type === "media") return "media";
    if (type === "moderation") return "mod";
    return "bot";
  }

  function feedMatches(kind) {
    if (feedFilter === "all") return true;
    if (feedFilter === "chat") return kind === "chat";
    if (feedFilter === "rule") return kind === "rule";
    if (feedFilter === "error") return kind === "error";
    if (feedFilter === "mod") return kind === "mod";
    if (feedFilter === "bot") return kind === "bot" || kind === "notice" || kind === "media";
    return true;
  }

  function feedLabel(kind) {
    if (kind === "chat") return t("filter.chat");
    if (kind === "rule") return t("filter.rules");
    if (kind === "error") return t("filter.errors");
    if (kind === "media") return t("nav.media");
    if (kind === "mod") return t("filter.mod");
    if (kind === "notice") return t("nav.dashboard");
    return t("filter.bot");
  }

  function moderationText(entry) {
    var action = entry.action || "action";
    var key = "feed.mod." + action;
    var text = ITC.has(key) ? t(key, {
      user: entry.user || "?",
      seconds: entry.duration || 0,
      text: entry.text || ""
    }) : (action + " " + (entry.user || ""));
    if (entry.dry_run) text += " " + t("feed.mod.dryRun");
    if (entry.ok === false) text += " " + t("feed.mod.failed");
    return text;
  }

  function addFeed(entry, options) {
    options = options || {};
    feedEntries.push(entry);
    while (feedEntries.length > MAX_FEED) feedEntries.shift();
    var host = $("#feed");
    if (!host) return;
    var empty = $("#feed .feed-empty") || $("#feed-empty");
    var item = buildFeedItem(entry);
    if (!options.append) host.insertBefore(item, host.firstChild);
    else host.appendChild(item);
    while (host.children.length > MAX_FEED) {
      var last = host.lastElementChild;
      if (!last || last.classList.contains("feed-empty")) break;
      host.removeChild(last);
    }
    if (empty && empty.parentNode) empty.parentNode.removeChild(empty);
    item.hidden = !feedMatches(feedKind(entry));
    updateFeedEmpty();
  }

  function buildFeedItem(entry) {
    var kind = feedKind(entry);
    var item = el("div", "feed-item feed-" + kind);
    item.setAttribute("data-kind", kind);
    item.appendChild(el("span", "feed-time", entry.time || ""));

    var mark = el("span", "feed-icon");
    mark.appendChild(icon(FEED_ICONS[kind] || "info"));
    item.appendChild(mark);

    var main = el("div", "feed-main");
    var tag = el("span", "feed-tag", feedLabel(kind));
    main.appendChild(tag);

    var text = el("span", "feed-text");
    if (kind === "chat") {
      var user = el("strong", "feed-user", entry.user || entry.login || "");
      if (entry.color && /^#[0-9a-f]{3,8}$/i.test(entry.color)) {
        user.style.color = entry.color;
      }
      text.appendChild(user);
      text.appendChild(document.createTextNode(": " + (entry.text || "")));
    } else if (kind === "rule") {
      text.appendChild(el("strong", "feed-user", entry.name || ""));
      if (entry.user || entry.text) {
        text.appendChild(document.createTextNode(" · " + (entry.user || "") +
          (entry.text ? ": " + entry.text : "")));
      }
    } else if (kind === "mod") {
      text.textContent = moderationText(entry);
    } else {
      text.textContent = entry.text || "";
    }
    main.appendChild(text);
    item.appendChild(main);
    return item;
  }

  function updateFeedEmpty() {
    var host = $("#feed");
    if (!host) return;
    var empty = $("#feed .feed-empty");
    var visible = $$(".feed-item", host).some(function (item) { return !item.hidden; });
    if (!visible) {
      if (!empty) {
        empty = el("div", "feed-empty", t("dash.feedEmpty"));
        host.appendChild(empty);
      }
      empty.hidden = false;
    } else if (empty) {
      empty.hidden = true;
    }
  }

  function setFeedFilter(filter) {
    feedFilter = filter;
    $$("#feed-filters .filter").forEach(function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-filter") === filter);
    });
    $$(".feed-item").forEach(function (item) {
      item.hidden = !feedMatches(item.getAttribute("data-kind"));
    });
    updateFeedEmpty();
  }

  /* ------------------------------------------------------------------
     Logs
     ------------------------------------------------------------------ */
  function nearBottom(host, slack) {
    if (!host) return true;
    var gap = host.scrollHeight - host.scrollTop - host.clientHeight;
    return gap <= (slack == null ? 28 : slack);
  }

  function addLog(entry, options) {
    options = options || {};
    logs.push(entry);
    if (logs.length > MAX_LOGS) logs = logs.slice(logs.length - MAX_LOGS);
    var host = $("#log-console");
    if (!host) return;
    // Follow new lines only when the reader was already at the bottom.  A
    // stream of simulated messages must not yank the page back down while the
    // user is scrolling through older output.
    var stick = nearBottom(host);
    var row = buildLogRow(entry);
    host.appendChild(row);
    while (host.children.length > MAX_LOGS) host.removeChild(host.firstChild);
    if (options.scroll !== false) {
      var autoscroll = $("#log-autoscroll");
      if ((!autoscroll || autoscroll.checked) && stick) {
        host.scrollTop = host.scrollHeight;
      }
    }
    updateLogsEmpty();
  }

  function buildLogRow(entry) {
    var row = el("div", "log-row log-" + String(entry.level || "INFO").toLowerCase());
    row.appendChild(el("span", "log-time", entry.time || ""));
    row.appendChild(el("span", "log-level", entry.level || "INFO"));
    row.appendChild(el("span", "log-logger", entry.logger || ""));
    row.appendChild(el("span", "log-message", entry.message || ""));
    return row;
  }

  function renderLogs() {
    var host = $("#log-console");
    if (!host) return;
    var stick = nearBottom(host);
    clear(host);
    logs.forEach(function (entry) {
      var row = buildLogRow(entry);
      if (logLevel !== "all" && String(entry.level || "").toUpperCase() !== logLevel) {
        row.hidden = true;
      }
      host.appendChild(row);
    });
    var autoscroll = $("#log-autoscroll");
    if (stick && (!autoscroll || autoscroll.checked)) {
      host.scrollTop = host.scrollHeight;
    }
    updateLogsEmpty();
  }

  function updateLogsEmpty() {
    var empty = $("#logs-empty");
    var host = $("#log-console");
    if (!empty || !host) return;
    empty.hidden = host.children.length > 0;
  }

  function setLogLevel(level) {
    logLevel = level;
    $$("#log-levels button").forEach(function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-level") === level);
    });
    $$("#log-console .log-row").forEach(function (row) {
      var rowLevel = row.className.indexOf("log-") !== -1
        ? row.className.split("log-").pop().toUpperCase() : "";
      row.hidden = level !== "all" && rowLevel !== level;
    });
    updateLogsEmpty();
  }

  /* ------------------------------------------------------------------
     Bot control
     ------------------------------------------------------------------ */
  function startBot(mode) {
    var messages = parseInt($("#sim-count") ? $("#sim-count").value : "250", 10) || 250;
    var delay = parseFloat($("#sim-delay") ? $("#sim-delay").value : "0.08");
    if (isNaN(delay) || delay < 0.01) delay = 0.01;
    var buttons = ["#btn-start-live", "#btn-start-sim"];
    buttons.forEach(function (sel) { var b = $(sel); if (b) b.disabled = true; });
    ["#bot-status", "#control-status"].forEach(function (sel) {
      var node = $(sel);
      if (node) node.textContent = t("status.starting");
    });
    var errorBox = $("#bot-error");
    if (errorBox) { errorBox.hidden = true; errorBox.textContent = ""; }
    api("/api/bot/start", {
      method: "POST",
      body: mode === "simulate"
        ? { mode: "simulate", messages: messages, delay: delay }
        : { mode: "live" }
    }).then(function (data) {
      if (data.state) applyState(data.state);
      toast(t("toast.started"), "success");
      if (S.summary && S.summary.dryRun) toast(t("toast.dryRun"), "info");
    }).catch(function (err) {
      var message = (err.data && err.data.error) || err.message || t("toast.unknownError");
      if (errorBox) {
        errorBox.hidden = false;
        errorBox.textContent = message;
        errorBox.classList.add("is-error");
      }
      toast(t("toast.startFailed", { error: message }), "error");
    }).then(function () {
      buttons.forEach(function (sel) { var b = $(sel); if (b) b.disabled = false; });
    });
  }

  function stopBot() {
    var stop = $("#btn-stop-bot");
    if (stop) stop.disabled = true;
    api("/api/bot/stop", { method: "POST", body: {} }).then(function (data) {
      if (data.state) applyState(data.state);
      toast(t("toast.stopped"), "success");
    }).catch(function (err) {
      toast(t("toast.startFailed", { error: err.message || "" }), "error");
    }).then(function () {
      if (stop) stop.disabled = false;
    });
  }

  function apiError(err) {
    return (err && err.data && err.data.error) || (err && err.message) ||
      t("toast.unknownError");
  }

  function openOverlay() {
    apiAllowError("/api/open", { target: "overlay", open: false })
      .then(function (data) {
        if (!data || data.ok === false) {
          toast(t("dash.overlayFailed", {
            error: (data && (data.error || data.warning)) || apiError(null)
          }), "error");
          return;
        }
        var hint = $("#overlay-test-url");
        if (hint && data.url) {
          hint.textContent = t("dash.overlayUrl", { url: data.url });
          hint.setAttribute("data-shown", "1");
        }
        openFrameModal(t("overlay.previewTitle"), data.url, "overlay",
          t("overlay.previewHint", { url: data.url || "" }));
        if (data.warning) {
          toast(t("dash.overlayManual", { url: data.url || "" }), "warning");
        } else {
          toast(t("dash.overlayOpened", { url: data.url || "" }), "success");
        }
      })
      .catch(function (err) {
        toast(t("dash.overlayFailed", { error: apiError(err) }), "error");
      });
  }

  function sendTestMessage() {
    var area = $("#test-text");
    var text = area ? area.value.trim() : "";
    if (!text) {
      if (area) area.focus();
      return;
    }
    var button = $("#btn-send-test");
    var result = $("#test-result");
    if (button) button.disabled = true;
    api("/api/simulate/message", {
      method: "POST",
      body: {
        text: text,
        user: $("#test-user") ? $("#test-user").value : "test_viewer",
        role: $("#test-role") ? $("#test-role").value : "viewer"
      }
    }).then(function (data) {
      if (result) {
        result.hidden = false;
        result.textContent = t("dash.testSent", { user: data.user, text: data.text });
      }
      if (area) area.value = "";
    }).catch(function (err) {
      if (result) {
        result.hidden = false;
        result.textContent = apiError(err);
      }
      toast(apiError(err), "error");
    }).then(function () {
      if (button) button.disabled = false;
    });
  }

  function runOverlayTest(kind) {
    var body = { kind: kind };
    if (kind === "alert") body.text = t("dash.overlaySampleAlert");
    if (kind === "text") body.text = t("dash.overlaySampleText");
    if (kind === "video") {
      var select = $("#test-media-select");
      body.path = select ? select.value : "";
      if (!body.path) {
        toast(t("dash.pickVideo"), "warning");
        return;
      }
    }
    api("/api/overlay/test", { method: "POST", body: body })
      .then(function (data) {
        var hint = $("#overlay-test-url");
        if (hint && data.clients === 0) {
          hint.textContent = t("dash.overlayNoClient", { url: S.overlayUrl || "" });
        }
        toast(data.clients ? t("dash.overlaySent") : t("dash.overlayQueued"),
          data.clients ? "success" : "warning");
      })
      .catch(function (err) {
        toast(t("dash.overlayFailed", { error: apiError(err) }), "error");
      });
  }

  function testObsConnection() {
    var out = $("#obs-test-result");
    var button = $("#btn-test-obs");
    if (button) button.disabled = true;
    if (out) {
      out.hidden = false;
      out.textContent = t("dash.obsTesting");
    }
    api("/api/obs/test", { method: "POST", body: {} })
      .then(function (data) {
        if (out) {
          out.textContent = data.scene
            ? t("dash.obsOk", { scene: data.scene })
            : t("dash.obsOkNoScene");
          if (data.note) out.textContent += " " + data.note;
        }
        toast(data.scene ? t("dash.obsOk", { scene: data.scene })
                         : t("dash.obsOkNoScene"), "success");
        if (data.updatedSettings) {
          api("/api/config").then(function (cfg) {
            buildSettings(cfg);
          }).catch(function () {});
        }
      }).catch(function (err) {
        if (out) out.textContent = t("dash.obsFailed", { error: apiError(err) });
        toast(t("dash.obsFailed", { error: apiError(err) }), "error");
      }).then(function () {
        if (button) button.disabled = false;
      });
  }

  /* ------------------------------------------------------------------
     Media
     ------------------------------------------------------------------ */
  var MEDIA_ICONS = { image: "image", video: "video", audio: "music" };

  function setMedia(items) {
    S.media = items || [];
    ITC.media = S.media;
    renderMedia();
  }

  function renderMedia() {
    var grid = $("#media-grid");
    var empty = $("#media-empty");
    if (!grid) return;
    clear(grid);
    S.media.forEach(function (item) {
      grid.appendChild(buildMediaCard(item));
    });
    if (empty) empty.hidden = S.media.length > 0;
    var count = $("#media-count");
    if (count) count.textContent = ITC.plural(S.media.length, "media.count", "media.count");
    populateTestMedia();
  }

  function populateTestMedia() {
    var select = $("#test-media-select");
    if (!select) return;
    var current = select.value;
    clear(select);
    var none = document.createElement("option");
    none.value = "";
    none.textContent = t("dash.testNoMedia");
    select.appendChild(none);
    S.media.forEach(function (item) {
      if (item.kind !== "video" && item.kind !== "image") return;
      var option = document.createElement("option");
      option.value = item.path;
      option.textContent = item.name + " (" + t("media.kind." + item.kind) + ")";
      select.appendChild(option);
    });
    if (current) select.value = current;
  }

  function buildMediaCard(item) {
    var card = el("article", "media-card");
    var preview = el("button", "media-preview");
    preview.type = "button";
    preview.setAttribute("title", t("action.preview"));
    if (item.kind === "image") {
      var img = el("img", "media-thumb");
      img.src = item.url;
      img.alt = item.name;
      img.loading = "lazy";
      preview.appendChild(img);
    } else {
      var mark = el("span", "media-kind-media");
      mark.appendChild(icon(MEDIA_ICONS[item.kind] || "file"));
      preview.appendChild(mark);
    }
    preview.addEventListener("click", function () { openMediaPreview(item); });
    card.appendChild(preview);

    var info = el("div", "media-info");
    var name = el("strong", "media-name", item.name);
    name.title = item.path;
    info.appendChild(name);
    info.appendChild(el("span", "media-meta",
      t("media.kind." + (item.kind || "file")) + " · " + formatSize(item.size)));
    card.appendChild(info);

    var actions = el("div", "media-actions");
    var copy = el("button", "icon-btn icon-btn-sm");
    copy.type = "button";
    copy.setAttribute("title", t("action.copy"));
    copy.appendChild(icon("copy"));
    copy.addEventListener("click", function () {
      var value = item.path;
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(value).then(function () {
          toast(t("media.copied"), "success");
        }).catch(function () { toast(t("toast.copyFailed"), "error"); });
      } else {
        toast(t("toast.copyFailed"), "error");
      }
    });
    var remove = el("button", "icon-btn icon-btn-sm icon-danger");
    remove.type = "button";
    remove.setAttribute("title", t("action.delete"));
    remove.appendChild(icon("trash"));
    remove.addEventListener("click", function () {
      confirmDialog(t("media.deleteTitle"),
        t("media.deleteBody", { name: item.name }),
        t("action.delete")).then(function (ok) {
        if (!ok) return;
        api("/api/media/delete", { method: "POST", body: { path: item.path } })
          .then(function (data) { setMedia(data.items || []); })
          .catch(function () { toast(t("media.deleteFailed"), "error"); });
      });
    });
    actions.appendChild(copy);
    actions.appendChild(remove);
    card.appendChild(actions);
    return card;
  }

  function openMediaPreview(item) {
    var body = el("div", "media-preview-body");
    if (item.kind === "image") {
      var img = el("img", "preview-image");
      img.src = item.url;
      img.alt = item.name;
      body.appendChild(img);
    } else if (item.kind === "video") {
      var video = el("video", "preview-video");
      video.src = item.url;
      video.controls = true;
      video.autoplay = true;
      body.appendChild(video);
    } else {
      var audio = el("audio", "preview-audio");
      audio.src = item.url;
      audio.controls = true;
      audio.autoplay = true;
      body.appendChild(audio);
    }
    body.appendChild(el("p", "hint", item.path + " · " + formatSize(item.size)));
    openModal({
      title: t("media.previewTitle") + " — " + item.name,
      body: body,
      actions: [{ label: t("action.close"), kind: "" }],
      onClose: function () {
        var media = body.querySelector("video, audio");
        if (media) { try { media.pause(); } catch (e) { /* ignore */ } }
      }
    });
  }

  function uploadFiles(files) {
    if (!files || !files.length) return;
    var form = new FormData();
    for (var i = 0; i < files.length; i++) form.append("files", files[i]);
    var drop = $("#dropzone");
    if (drop) drop.classList.add("is-busy");
    return fetch("/api/media/upload", { method: "POST", body: form })
      .then(readJson)
      .then(function (data) {
        if (!data || data.ok === false) {
          throw new Error((data && data.error) || "upload failed");
        }
        setMedia(data.all || []);
        var uploaded = (data.items || []).length;
        toast(t("media.uploaded", { n: uploaded }), "success");
      })
      .catch(function (err) {
        toast(t("media.uploadFailed", { error: err.message || "" }), "error");
      })
      .then(function () {
        if (drop) drop.classList.remove("is-busy");
        var input = $("#file-input");
        if (input) input.value = "";
      });
  }

  function refreshMedia() {
    return api("/api/media").then(function (data) {
      setMedia(data.items || []);
    }).catch(function () {
      toast(t("media.loadFailed"), "error");
    });
  }

  /* ------------------------------------------------------------------
     Settings
     ------------------------------------------------------------------ */
  var LEVEL_OPTIONS = ["DEBUG", "INFO", "WARNING", "ERROR"];

  var SETTINGS_SCHEMA = [
    { key: "twitch", fields: [
      { k: "channel", type: "text" },
      { k: "bot_username", type: "text" },
      { k: "oauth_token", type: "password" },
      { k: "bot_user_id", type: "text" },
      { k: "client_id", type: "text" },
      { k: "client_secret", type: "password" }
    ] },
    { key: "obs", fields: [
      { k: "enabled", type: "bool" },
      { k: "host", type: "text" },
      { k: "port", type: "number", step: 1 },
      { k: "password", type: "password" },
      { k: "scene", type: "text" },
      { k: "media_source", type: "text" },
      { k: "text_source", type: "text" },
      { k: "auto_create_sources", type: "bool" },
      { k: "connect_timeout", type: "number", step: 0.5 }
    ] },
    { key: "overlay", fields: [
      { k: "enabled", type: "bool" },
      { k: "host", type: "text" },
      { k: "port", type: "number", step: 1 },
      { k: "assets_dir", type: "text" },
      { k: "media_dir", type: "text" },
      { k: "open_browser", type: "bool" },
      { k: "volume", type: "number", step: 0.1 },
      { k: "public_url", type: "text" },
      { k: "token", type: "password" }
    ] },
    { key: "media", fields: [
      { k: "enabled", type: "bool" },
      { k: "default_volume", type: "number", step: 0.1 },
      { k: "obs_timeout", type: "number", step: 5 },
      { k: "queue_size", type: "number", step: 1 }
    ] },
    { key: "commands", fields: [
      { k: "enabled", type: "bool" },
      { k: "prefix", type: "text" },
      { k: "admin_users", type: "list" },
      { k: "allow_mods", type: "bool" }
    ] },
    { key: "tts", fields: [
      { k: "enabled", type: "bool" },
      { k: "engine", type: "select", options: ["auto", "sapi", "onecore"] },
      { k: "voice", type: "text" },
      { k: "rate", type: "number", step: 1 },
      { k: "max_chars", type: "number", step: 10 }
    ] },
    { key: "bridge", fields: [
      { k: "enabled", type: "bool" },
      { k: "host", type: "text" },
      { k: "port", type: "number", step: 1 },
      { k: "token", type: "password" },
      { k: "command_timeout", type: "number", step: 1 }
    ] },
    { key: "speech", fields: [
      { k: "enabled", type: "bool" },
      { k: "source", type: "select", options: ["auto", "whisper", "sapi"] },
      { k: "model", type: "text" },
      { k: "device", type: "select", options: ["auto", "cpu", "cuda"] },
      { k: "language", type: "text" },
      { k: "phrase_time_limit", type: "number", step: 1 }
    ] },
    { key: "eventsub", fields: [
      { k: "enabled", type: "bool" },
      { k: "viewer_poll_seconds", type: "number", step: 5 }
    ] },
    { key: "ai", fields: [
      { k: "enabled", type: "bool" },
      { k: "provider", type: "select", options: ["auto", "openai", "anthropic", "ollama"] },
      { k: "model", type: "text" },
      { k: "base_url", type: "text" },
      { k: "timeout", type: "number", step: 1 },
      { k: "max_tokens", type: "number", step: 10 }
    ] },
    { key: "logging", fields: [
      { k: "level", type: "select", options: LEVEL_OPTIONS },
      { k: "file", type: "text" },
      { k: "color", type: "bool" }
    ] },
    { key: "general", fields: [
      { k: "dry_run", type: "bool" }
    ] }
  ];

  function buildSettings(config) {
    var host = $("#settings-sections");
    if (!host) return;
    clear(host);
    SETTINGS_SCHEMA.forEach(function (section) {
      var card = el("section", "card settings-card");
      var head = el("header", "card-head");
      head.appendChild(el("h2", "", t("settings.sections." + section.key)));
      card.appendChild(head);
      var body = el("div", "card-body settings-grid");
      var values = section.key === "general"
        ? { dry_run: config.dry_run }
        : (config[section.key] || {});
      section.fields.forEach(function (field) {
        body.appendChild(buildSettingField(section.key, field, values[field.k]));
      });
      card.appendChild(body);
      host.appendChild(card);
    });

    // Interface preferences (saved separately through /api/ui).
    var iface = el("section", "card settings-card");
    var ifaceHead = el("header", "card-head");
    ifaceHead.appendChild(el("h2", "", t("settings.interface")));
    iface.appendChild(ifaceHead);
    var ifaceBody = el("div", "card-body settings-grid");

    var langField = el("label", "field");
    langField.appendChild(el("span", "", t("settings.language")));
    var langSelect = el("select", "");
    langSelect.id = "interface-language";
    [["en", "English"], ["tr", "Türkçe"]].forEach(function (pair) {
      var option = el("option", "", pair[1]);
      option.value = pair[0];
      if (pair[0] === S.ui.language) option.selected = true;
      langSelect.appendChild(option);
    });
    langSelect.addEventListener("change", function () {
      changeLanguage(langSelect.value);
    });
    langField.appendChild(langSelect);
    ifaceBody.appendChild(langField);

    var themeField = el("label", "field");
    themeField.appendChild(el("span", "", t("settings.theme")));
    var themeSelect = el("select", "");
    themeSelect.id = "interface-theme";
    [["dark", t("settings.theme.dark")], ["light", t("settings.theme.light")]]
      .forEach(function (pair) {
        var option = el("option", "", pair[1]);
        option.value = pair[0];
        if (pair[0] === S.ui.theme) option.selected = true;
        themeSelect.appendChild(option);
      });
    themeSelect.addEventListener("change", function () {
      applyTheme(themeSelect.value);
    });
    themeField.appendChild(themeSelect);
    ifaceBody.appendChild(themeField);

    iface.appendChild(ifaceBody);
    host.appendChild(iface);

    var savedBtn = $("#btn-save-settings");
    if (savedBtn) savedBtn.disabled = false;
  }

  function buildSettingField(sectionKey, field, value) {
    var id = "cfg-" + sectionKey + "-" + field.k;
    var labelText = t("settings.f." + field.k);
    var hintKey = "settings.f." + field.k + ".hint";

    if (field.type === "bool") {
      var row = el("label", "field field-switch");
      var textWrap = el("span", "switch-text");
      textWrap.appendChild(el("span", "switch-label", labelText));
      if (ITC.has(hintKey)) textWrap.appendChild(el("small", "switch-hint", t(hintKey)));
      row.appendChild(textWrap);
      var toggle = el("span", "switch");
      var input = el("input", "");
      input.type = "checkbox";
      input.id = id;
      input.checked = !!value;
      toggle.appendChild(input);
      toggle.appendChild(el("span", "switch-track"));
      row.appendChild(toggle);
      return row;
    }

    var wrapper = el("label", "field");
    wrapper.htmlFor = id;
    wrapper.appendChild(el("span", "", labelText));
    var control;
    if (field.type === "select") {
      control = el("select", "");
      (field.options || []).forEach(function (optionValue) {
        var option = el("option", "", optionValue);
        option.value = optionValue;
        if (String(value) === optionValue) option.selected = true;
        control.appendChild(option);
      });
    } else {
      control = el("input", "");
      control.type = field.type === "number" ? "number"
        : (field.type === "password" ? "password" : "text");
      if (field.type === "number") {
        control.step = field.step !== undefined ? String(field.step) : "any";
      }
      if (field.type === "list") {
        control.type = "text";
        control.value = Array.isArray(value) ? value.join(", ") : (value || "");
      } else if (value !== undefined && value !== null) {
        control.value = String(value);
      }
      if (field.type === "password") control.autocomplete = "off";
    }
    control.id = id;
    control.setAttribute("data-section", sectionKey);
    control.setAttribute("data-key", field.k);
    control.setAttribute("data-type", field.type || "text");
    wrapper.appendChild(control);
    if (ITC.has(hintKey)) wrapper.appendChild(el("small", "field-hint", t(hintKey)));
    return wrapper;
  }

  function readSettings() {
    var payload = {};
    SETTINGS_SCHEMA.forEach(function (section) {
      section.fields.forEach(function (field) {
        var input = $("#cfg-" + section.key + "-" + field.k);
        if (!input) return;
        var value;
        if (field.type === "bool") value = !!input.checked;
        else if (field.type === "number") {
          value = input.value === "" ? 0 : Number(input.value);
          if (isNaN(value)) value = 0;
        } else if (field.type === "list") {
          value = String(input.value || "").split(/[,;\s]+/)
            .map(function (part) { return part.trim().replace(/^@/, ""); })
            .filter(Boolean);
        } else value = input.value;
        if (section.key === "general") payload[field.k] = value;
        else {
          if (!payload[section.key]) payload[section.key] = {};
          payload[section.key][field.k] = value;
        }
      });
    });
    return payload;
  }

  function saveSettings(event) {
    if (event) event.preventDefault();
    var button = $("#btn-save-settings");
    var hint = $("#settings-hint");
    if (button) button.disabled = true;
    if (hint) hint.textContent = t("editor.saving");
    api("/api/config", { method: "POST", body: readSettings() }).then(function (data) {
      if (hint) hint.textContent = t("settings.saved");
      toast(t("settings.saved"), "success");
      if (data.restarted) toast(t("settings.restarted"), "success");
      else if (data.restartError) {
        toast(t("settings.restartFailed", { error: data.restartError }), "warning");
      }
      if (data.state) applyState(data.state);
      return api("/api/config").then(function (cfg) {
        S.config = cfg.config;
        buildSettings(cfg.config);
        if (hint) hint.textContent = t("settings.saved");
      });
    }).catch(function (err) {
      if (hint) hint.textContent = "";
      toast(t("settings.saveFailed", { error: err.message || "" }), "error");
    }).then(function () {
      if (button) button.disabled = false;
    });
  }

  function changeLanguage(lang) {
    if (lang === S.ui.language && lang === ITC.lang) return;
    api("/api/ui", { method: "POST", body: { language: lang } }).then(function () {
      try { localStorage.setItem("itc.lang", lang); } catch (e) { /* ignore */ }
      location.reload();
    }).catch(function () {
      try { localStorage.setItem("itc.lang", lang); } catch (e) { /* ignore */ }
      location.reload();
    });
  }

  /* ------------------------------------------------------------------
     Help
     ------------------------------------------------------------------ */
  function blockTitleIfAny(entry) {
    return ITC.catalogTitle(entry);
  }

  function helpCategory(entry) {
    return t("help.category." + entry.category);
  }

  function blockUseCases(entry) {
    if (ITC.blockHelp && ITC.blockHelp[entry.type] &&
        ITC.blockHelp[entry.type].uses) {
      var custom = ITC.blockHelp[entry.type].uses[ITC.lang] ||
        ITC.blockHelp[entry.type].uses.en;
      if (custom && custom.length) return custom;
    }
    var common = {
      en: {
        rules: [
          "Start a new automation — every rule begins with this block.",
          "Give it a clear name so the rule is easy to find in the editor.",
          "Attach a condition in “when” and chain actions in “do”."
        ],
        conditions: [
          "Place it in the “when” socket of a rule.",
          "Combine it with and / or / not to narrow the moment.",
          "Use it inside an if block when only part of a rule needs it."
        ],
        chat: [
          "Put it in the “do” section of a rule.",
          "Use {name} and {content} to personalise the message.",
          "Add a cooldown to a rule that could otherwise spam chat."
        ],
        moderation: [
          "Put it in the “do” section of a rule that detects unwanted chat.",
          "Combine it with a delete or timeout action for repeat offenders.",
          "Test it with the Test dialog before it touches a real viewer."
        ],
        overlay: [
          "Put it in the “do” section of a rule.",
          "Keep the overlay open in OBS or in a browser to see the result.",
          "Use media names exactly as they appear on the Media page."
        ],
        obs: [
          "Put it in the “do” section of a rule.",
          "Enable OBS WebSocket in Settings and use exact scene/source names.",
          "Keep stream-changing actions admin-only."
        ],
        games: [
          "Put it in the “do” section of a rule.",
          "Gate start and draw actions with a “for admins” command.",
          "Announce the entry keyword so chat knows what to type."
        ],
        variables: [
          "Put it in the “do” section of a rule.",
          "Read the stored value later with a variable condition or {variable}.",
          "Reset counters at the start of a new stream when needed."
        ],
        control: [
          "Put it in the “do” section; its contents are indented one level.",
          "Nest actions inside its body to run them conditionally or repeatedly.",
          "Use if/else for two outcomes; repeat for a fixed number of rounds."
        ],
        advanced: [
          "Put it in the “do” section of a rule.",
          "Use it when the built-in actions need a lower-level tool.",
          "Check the Logs page if the action reports a failure."
        ]
      },
      tr: {
        rules: [
          "Yeni bir otomasyon başlatın — her kural bu blokla başlar.",
          "Editörde kolay bulunması için ona açık bir ad verin.",
          "“koşul” tarafına bir koşul, “yap” tarafına eylemler ekleyin."
        ],
        conditions: [
          "Kuralın “koşul” yuvasına yerleştirin.",
          "Anı daraltmak için and / or / not ile birleştirin.",
          "Kuralın yalnızca bir bölümünde gerekiyorsa if bloğu içinde kullanın."
        ],
        chat: [
          "Kuralın “yap” bölümüne koyun.",
          "Mesajı kişiselleştirmek için {name} ve {content} kullanın.",
          "Sohbeti spam'leyebilecek bir kurala bekleme süresi ekleyin."
        ],
        moderation: [
          "İstenmeyen sohbeti yakalayan kuralın “yap” bölümüne koyun.",
          "Tekrar edenler için silme veya susturma eylemiyle birleştirin.",
          "Gerçek bir izleyiciye dokunmadan önce Test penceresinde deneyin."
        ],
        overlay: [
          "Kuralın “yap” bölümüne koyun.",
          "Sonucu görmek için kaplamayı OBS'te veya tarayıcıda açık tutun.",
          "Medya adlarını Medya sayfasındakiyle tam aynı yazın."
        ],
        obs: [
          "Kuralın “yap” bölümüne koyun.",
          "Ayarlar'dan OBS WebSocket'i açın ve sahne/kaynak adlarını tam yazın.",
          "Yayını değiştiren eylemleri yalnızca yöneticilere açık tutun."
        ],
        games: [
          "Kuralın “yap” bölümüne koyun.",
          "Başlatma ve çekme eylemlerini “for admins” komutuyla koruyun.",
          "Sohbetin ne yazacağını bilmesi için katılım kelimesini duyurun."
        ],
        variables: [
          "Kuralın “yap” bölümüne koyun.",
          "Saklanan değeri sonra değişken koşulu veya {variable} ile okuyun.",
          "Gerekirse yeni yayın başında sayaçları sıfırlayın."
        ],
        control: [
          "Kuralın “yap” bölümüne koyun; içeriği bir kademe girintilidir.",
          "Eylemleri koşullu veya tekrarlı çalıştırmak için gövdesine yerleştirin.",
          "İki sonuç için if/else, belirli tur sayısı için repeat kullanın."
        ],
        advanced: [
          "Kuralın “yap” bölümüne koyun.",
          "Yerleşik eylemler daha alt seviye bir araca ihtiyaç duyduğunda kullanın.",
          "Eylem başarısız olursa Kayıtlar sayfasına bakın."
        ]
      }
    };
    return (common[ITC.lang] || common.en)[entry.category] ||
      (common[ITC.lang] || common.en).advanced;
  }

  function blockNote(entry) {
    var custom = ITC.blockHelp && ITC.blockHelp[entry.type];
    if (custom && custom.note) {
      return custom.note[ITC.lang] || custom.note.en;
    }
    var notes = {
      en: {
        rules: "A rule needs at least one action in “do”. A condition is optional; without one the rule matches every message.",
        conditions: "Conditions only decide when a rule may run. They never change chat by themselves.",
        chat: "Messages are sent as the bot account, so make sure it has permission to chat in your channel.",
        moderation: "Moderation actions affect real viewers. Use dry-run mode or the Test dialog while you are learning.",
        overlay: "The overlay is a browser source. If nothing appears, check that the overlay page is connected.",
        obs: "OBS actions fail quietly when OBS is not connected; the Logs page shows the reason.",
        games: "Only one giveaway and one poll run at a time.",
        variables: "Variable names are case-sensitive. Keep them short and consistent across rules.",
        control: "Actions inside the body run only when the block allows it.",
        advanced: "Advanced blocks can reach outside the app. Read the tooltip before enabling them."
      },
      tr: {
        rules: "Bir kuralın “yap” bölümünde en az bir eylem olmalı. Koşul isteğe bağlıdır; yoksa kural her mesajla eşleşir.",
        conditions: "Koşullar yalnızca kuralın ne zaman çalışacağını belirler. Tek başlarına sohbeti değiştirmezler.",
        chat: "Mesajlar bot hesabı üzerinden gönderilir; hesabın kanalınızda sohbet izni olduğundan emin olun.",
        moderation: "Moderasyon eylemleri gerçek izleyicileri etkiler. Öğrenirken kuru çalışma veya Test penceresini kullanın.",
        overlay: "Kaplama bir tarayıcı kaynağıdır. Hiçbir şey görünmüyorsa kaplama sayfasının bağlı olduğunu kontrol edin.",
        obs: "OBS bağlı değilse OBS eylemleri sessizce başarısız olur; nedeni Kayıtlar sayfasında görünür.",
        games: "Aynı anda yalnızca bir çekiliş ve bir anket çalışır.",
        variables: "Değişken adları büyük/küçük harfe duyarlıdır. Kısa ve kurallar arasında tutarlı tutun.",
        control: "Gövde içindeki eylemler yalnızca blok izin verdiğinde çalışır.",
        advanced: "Gelişmiş bloklar uygulama dışına erişebilir. Açmadan önce ipucunu okuyun."
      }
    };
    return (notes[ITC.lang] || notes.en)[entry.category] ||
      (notes[ITC.lang] || notes.en).advanced;
  }

  function helpDiagram(entry) {
    var wrap = el("div", "bh-diagram");
    var category = entry.category;
    var made = { rule: false, condition: false, action: false };

    function node(label, cls, isThis) {
      var n = el("span", "bh-node " + cls + (isThis ? " is-this" : ""), label);
      return n;
    }
    function line(children, indent) {
      var row = el("div", "bh-line" + (indent ? " is-indent" : ""));
      children.forEach(function (child) { if (child) row.appendChild(child); });
      wrap.appendChild(row);
      return row;
    }
    var arrow = function () { return el("span", "bh-arrow", "›"); };

    if (category === "rules") {
      line([node(t("help.popup.rule"), "is-rule", true)]);
      line([arrow(), node(t("help.popup.when"), "is-dim"),
        node(t("help.popup.conditions"), "is-condition"),
        arrow(), node(t("help.popup.do"), "is-dim"),
        node(t("help.popup.actions"), "is-action")], true);
      return wrap;
    }
    if (entry.type === "act_call_function") {
      line([node(t("help.popup.do"), "is-dim"), arrow(),
        node(blockTitleIfAny(entry), "is-action", true)]);
      return wrap;
    }
    if (category === "conditions") {
      line([node(t("help.popup.rule"), "is-rule")]);
      line([arrow(), node(t("help.popup.when"), "is-dim"),
        node(blockTitleIfAny(entry), "is-condition", true)], true);
      line([arrow(), node(t("help.popup.do"), "is-dim"),
        node(t("help.popup.actions"), "is-action")], true);
      return wrap;
    }
    line([node(t("help.popup.rule"), "is-rule")]);
    line([arrow(), node(t("help.popup.when"), "is-dim"),
      node(t("help.popup.conditions"), "is-condition")], true);
    line([arrow(), node(t("help.popup.do"), "is-dim"),
      node(blockTitleIfAny(entry), "is-action", true)], true);
    if (category === "control") {
      line([arrow(), node(t("help.popup.actions"), "is-action")], true);
    }
    return wrap;
  }

  var exampleUsagePromise = null;
  var exampleUsage = null;

  function blockTypesInWorkspace(workspaceData) {
    var found = {};
    function walk(block) {
      if (!block || !block.type) return;
      found[block.type] = true;
      var inputs = block.inputs || {};
      Object.keys(inputs).forEach(function (key) {
        var input = inputs[key] || {};
        if (input.block) walk(input.block);
        else if (input.shadow) walk(input.shadow);
      });
      if (block.next && block.next.block) walk(block.next.block);
    }
    var roots = workspaceData && workspaceData.blocks &&
      workspaceData.blocks.blocks;
    (roots || []).forEach(walk);
    return found;
  }

  function ensureExampleUsage() {
    if (exampleUsagePromise) return exampleUsagePromise;
    var templates = ITC.exampleTemplates || [];
    exampleUsage = {};
    exampleUsagePromise = Promise.all(templates.map(function (entry) {
      return loadExampleBlocks(entry).then(function (data) {
        return { entry: entry, types: blockTypesInWorkspace(data) };
      });
    })).then(function (results) {
      results.forEach(function (result) {
        Object.keys(result.types).forEach(function (type) {
          if (!exampleUsage[type]) exampleUsage[type] = [];
          exampleUsage[type].push(result.entry);
        });
      });
      return exampleUsage;
    }).catch(function () { return exampleUsage || {}; });
    return exampleUsagePromise;
  }

  function openExampleFromHelp(exampleId) {
    closeModal();
    go("examples");
    var attempt = 0;
    function find() {
      var item = document.getElementById("example-" + exampleId);
      if (!item) {
        attempt += 1;
        if (attempt < 30) setTimeout(find, 120);
        return;
      }
      var search = $("#examples-search");
      if (search && search.value) {
        search.value = "";
        search.dispatchEvent(new Event("input"));
      }
      item.hidden = false;
      item.open = true;
      try { item.scrollIntoView({ behavior: "smooth", block: "start" }); }
      catch (e) { item.scrollIntoView(); }
    }
    find();
  }

  function openBlockHelp(entry) {
    var body = document.createDocumentFragment();
    var head = el("div", "bh-head");
    var badge = el("span", "bh-badge");
    var dot = el("span", "bh-dot");
    dot.style.background = ITC.blockColours[entry.category] || "#646b77";
    badge.appendChild(dot);
    badge.appendChild(document.createTextNode(helpCategory(entry)));
    head.appendChild(badge);
    head.appendChild(el("span", "bh-type", entry.type));
    body.appendChild(head);

    var what = el("section", "bh-section");
    what.appendChild(el("h3", "", t("help.popup.what")));
    what.appendChild(el("p", "", t("tip." + entry.type)));
    body.appendChild(what);

    var where = el("section", "bh-section");
    where.appendChild(el("h3", "", t("help.popup.where")));
    where.appendChild(helpDiagram(entry));
    body.appendChild(where);

    var uses = el("section", "bh-section");
    uses.appendChild(el("h3", "", t("help.popup.uses")));
    var list = el("ul");
    blockUseCases(entry).forEach(function (text) {
      list.appendChild(el("li", "", text));
    });
    uses.appendChild(list);
    body.appendChild(uses);

    var exSection = el("section", "bh-section");
    exSection.appendChild(el("h3", "", t("help.popup.examples")));
    var exList = el("ul", "bh-example-links");
    var exLoading = el("li", "bh-example-loading",
      t("help.popup.examplesLoading"));
    exList.appendChild(exLoading);
    exSection.appendChild(exList);
    body.appendChild(exSection);
    ensureExampleUsage().then(function (usage) {
      exLoading.remove();
      var examples = (usage && usage[entry.type]) || [];
      if (!examples.length) {
        exList.appendChild(el("li", "bh-example-none",
          t("help.popup.noExamples")));
        return;
      }
      examples.forEach(function (example) {
        var item = el("li");
        var link = el("button", "bh-example-link");
        link.type = "button";
        link.appendChild(el("span", "bh-example-title",
          example.title[ITC.lang] || example.title.en));
        link.appendChild(el("span", "bh-example-cat",
          exampleCategoryName(example.cat)));
        link.addEventListener("click", function () {
          openExampleFromHelp(example.id);
        });
        item.appendChild(link);
        exList.appendChild(item);
      });
    });

    var note = el("section", "bh-section");
    note.appendChild(el("h3", "", t("help.popup.notes")));
    note.appendChild(el("p", "", blockNote(entry)));
    body.appendChild(note);

    openModal({
      title: blockTitleIfAny(entry),
      body: body,
      actions: [
        {
          label: t("help.popup.openEditor"), kind: "primary",
          onClick: function () {
            go("editor");
            var ws = workspace();
            if (ws && entry.category !== "advanced") {
              try {
                var block = ws.newBlock(entry.type);
                block.initSvg();
                block.render();
                block.moveBy(60, 60);
                if (block.select) block.select();
              } catch (e) { /* type may need a parent */ }
            }
          }
        },
        { label: t("action.close"), kind: "" }
      ]
    });
  }

  function buildHelp() {
    var host = $("#help-blocks");
    if (!host || !ITC.blockCatalog) return;
    clear(host);
    var groups = {};
    ITC.blockCatalog.forEach(function (entry) {
      if (!groups[entry.category]) groups[entry.category] = [];
      groups[entry.category].push(entry);
    });
    Object.keys(groups).forEach(function (category) {
      var section = el("section", "help-group");
      var title = el("h3", "", t("help.category." + category));
      section.appendChild(title);
      var grid = el("div", "help-grid");
      groups[category].forEach(function (entry) {
        var card = el("article", "help-card");
        card.setAttribute("data-search",
          (entry.type + " " + ITC.catalogTitle(entry) + " " +
            t("tip." + entry.type)).toLowerCase());
        card.setAttribute("role", "button");
        card.setAttribute("tabindex", "0");
        card.setAttribute("aria-label", ITC.catalogTitle(entry));
        card.addEventListener("click", function () { openBlockHelp(entry); });
        card.addEventListener("keydown", function (event) {
          if (event.key === "Enter" || event.key === " ") {
            event.preventDefault();
            openBlockHelp(entry);
          }
        });
        var head = el("div", "help-card-head");
        var swatch = el("span", "help-swatch");
        swatch.style.background = ITC.blockColours[category] || "#646b77";
        head.appendChild(swatch);
        head.appendChild(el("h4", "", ITC.catalogTitle(entry)));
        card.appendChild(head);
        card.appendChild(el("p", "", t("tip." + entry.type)));
        card.appendChild(el("span", "help-more", t("help.popup.uses") + " ›"));
        grid.appendChild(card);
      });
      section.appendChild(grid);
      host.appendChild(section);
    });

    var search = $("#help-search");
    if (search) {
      search.addEventListener("input", function () {
        var query = search.value.trim().toLowerCase();
        var any = false;
        $$(".help-card", host).forEach(function (card) {
          var match = !query || card.getAttribute("data-search").indexOf(query) !== -1;
          card.hidden = !match;
          if (match) any = true;
        });
        $$(".help-group", host).forEach(function (group) {
          var visible = $$(".help-card", group).some(function (card) { return !card.hidden; });
          group.hidden = !visible;
        });
        var empty = $("#help-empty");
        if (!empty) {
          empty = el("p", "empty-state", t("help.searchEmpty"));
          empty.id = "help-empty";
          host.appendChild(empty);
        }
        empty.hidden = any;
      });
    }
  }

  /* ------------------------------------------------------------------
     Examples
     ------------------------------------------------------------------ */
  var EXAMPLE_CAT_COLOURS = {
    welcome: "#3d7fd0", commands: "#3f8f62", moderation: "#b9545c",
    games: "#8a58c0", media: "#c1853a", variables: "#2f8f8f",
    events: "#7b63b8", obs: "#c06a3a", gamebridge: "#4a7fb5", ai: "#a458b0"
  };

  function exampleCategoryName(cat) {
    var entry = ITC.exampleCategories && ITC.exampleCategories[cat];
    if (!entry) return cat;
    return entry[ITC.lang] || entry.en;
  }

  function copyText(text) {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var area = el("textarea");
      area.value = text;
      area.style.position = "fixed";
      area.style.opacity = "0";
      document.body.appendChild(area);
      area.select();
      var ok = false;
      try { ok = document.execCommand("copy"); } catch (e) { ok = false; }
      document.body.removeChild(area);
      if (ok) resolve(); else reject(new Error("copy failed"));
    });
  }

  function loadExampleIntoEditor(entry) {
    go("code");
    var apply = function () {
      var area = $("#code-editor");
      if (!area) return;
      var existing = area.value.replace(/\s+$/, "");
      var addition = String(entry.code || "").trim();
      // Append below whatever is already there instead of replacing the
      // user's program.  Two blank lines keep rules visually separate.
      area.value = existing
        ? existing + "\n\n" + addition + "\n"
        : addition + "\n";
      var end = area.value.length;
      area.focus();
      try { area.setSelectionRange(end, end); } catch (e) { /* ignore */ }
      codeDirty = true;
      codeStatus("unsaved");
      syncCodeGutter();
      renderCodeIssues([], 0);
      toast(t("examples.appended"), "success");
    };
    if (S.booted && !codeLoaded) {
      loadCode().then(apply).catch(apply);
    } else {
      apply();
    }
  }

  var EXAMPLE_BLOCK_COLOURS = {
    when: "#4d8b82", every: "#4d8b82", randomly: "#4d8b82", chance: "#4d8b82",
    if: "#557396", else: "#557396", repeat: "#557396", function: "#5b7f6a",
    call: "#5b7f6a", run: "#5b7f6a",
    reply: "#5568a8", say: "#5568a8", send: "#5568a8", announce: "#5568a8",
    shoutout: "#5568a8",
    delete: "#9c6470", timeout: "#9c6470", ban: "#9c6470", unban: "#9c6470",
    show: "#548266", play: "#548266", speak: "#548266", clear: "#548266",
    stop: "#548266",
    switch: "#74649e", set: "#a2704c", change: "#a2704c", add: "#a2704c",
    increase: "#a2704c", decrease: "#a2704c",
    start: "#a0804c", draw: "#a0804c", end: "#a0804c", cancel: "#a0804c",
    wait: "#646b77", log: "#646b77", ask: "#6e5f9e"
  };

  /* A compact visual "block view" of a code template: every line becomes a
     coloured row, and indentation becomes nesting. It mirrors what the same
     rule looks like in the Blocks editor without loading a second workspace. */
  function exampleBlockView(entry) {
    var wrap = el("div", "example-blocks");
    String(entry.code || "").split("\n").forEach(function (raw) {
      var line = raw.replace(/\s+$/, "");
      var text = line.trim();
      if (!text || text.charAt(0) === "#") return;
      var indent = line.length - line.replace(/^\s+/, "").length;
      var first = text.split(/\s+/)[0].toLowerCase();
      var colour = EXAMPLE_BLOCK_COLOURS[first] || "#646b77";
      var row = el("div", "example-block-row");
      row.style.paddingLeft = Math.min(indent, 12) * 3 + "px";
      var chip = el("div", "example-block");
      chip.style.borderLeftColor = colour;
      chip.appendChild(el("span", "example-block-keyword", first));
      chip.appendChild(el("span", "example-block-text",
        text.slice(first.length)));
      row.appendChild(chip);
      wrap.appendChild(row);
    });
    return wrap;
  }

  function loadExampleBlocks(entry) {
    return apiAllowError("/api/dsl/blocks", { source: entry.code })
      .then(function (data) {
        return data && data.workspace ? data.workspace : null;
      })
      .catch(function () { return null; });
  }

  function arrangeExampleBlocks(ws) {
    // The DSL preview stacks every rule at the same y offset, so long
    // examples drew their blocks on top of each other.  Lay the top-level
    // stacks out one below another using their real heights.
    var tops = ws.getTopBlocks(true);
    if (!tops.length) return 0;
    tops.sort(function (a, b) {
      var pa = a.getRelativeToSurfaceXY();
      var pb = b.getRelativeToSurfaceXY();
      return (pa.y - pb.y) || (pa.x - pb.x);
    });
    var y = 16;
    tops.forEach(function (block) {
      var pos = block.getRelativeToSurfaceXY();
      if (pos.y !== y) block.moveBy(0, y - pos.y);
      var size = block.getHeightWidth();
      y += (size.height || 40) + 20;
    });
    return y;
  }

  function renderExampleBlockly(host, entry, details) {
    if (details.__itcBlockState === "ready" ||
        details.__itcBlockState === "loading") return;
    details.__itcBlockState = "loading";
    var loading = el("p", "example-block-loading", t("examples.blockLoading"));
    host.appendChild(loading);
    loadExampleBlocks(entry).then(function (workspaceData) {
      loading.remove();
      var roots = workspaceData &&
        workspaceData.blocks && workspaceData.blocks.blocks;
      if (!roots || !roots.length || !window.Blockly) {
        details.__itcBlockState = "fallback";
        host.appendChild(exampleBlockView(entry));
        return;
      }
      var div = el("div", "example-blockly");
      host.appendChild(div);
      try {
        var ws = window.Blockly.inject(div, {
          readOnly: true,
          renderer: "zelos",
          theme: ITC.themeFor(S.ui.theme),
          grid: gridOptions(S.ui.theme),
          zoom: {
            controls: true, wheel: true, startScale: 0.8,
            minScale: 0.25, maxScale: 1.4
          },
          move: { scrollbars: true, drag: true, wheel: true },
          media: "vendor/blockly/media/",
          sounds: false
        });
        window.Blockly.serialization.workspaces.load(workspaceData, ws);
        if (ITC.updateCallHints) ITC.updateCallHints(ws);
        details.__itcBlockWorkspace = ws;
        details.__itcBlockState = "ready";
        setTimeout(function () {
          try {
            var contentHeight = arrangeExampleBlocks(ws);
            if (contentHeight > 0) {
              div.style.height = Math.min(
                Math.max(320, contentHeight + 24), 720) + "px";
            }
            window.Blockly.svgResize(ws);
            if (ws.zoomToFit) {
              ws.zoomToFit();
            } else if (ws.zoomCenter) {
              ws.zoomCenter(0.6);
            }
          } catch (e) { /* ignore */ }
        }, 30);
      } catch (err) {
        if (window.console) console.error("Could not show the example blocks", err);
        div.remove();
        details.__itcBlockState = "fallback";
        host.appendChild(exampleBlockView(entry));
      }
    });
  }

  function appendBlocksToEditor(incoming, messageKey) {
    if (!incoming.length) {
      toast(t("agent.noBlocks"), "warning");
      return;
    }
    var attempts = 0;
    function apply() {
      var ws = workspace();
      if (!ws) {
        go("editor");
        attempts += 1;
        if (attempts < 40) setTimeout(apply, 150);
        return;
      }
      var snapshot = null;
      try { snapshot = window.Blockly.serialization.workspaces.save(ws); }
      catch (e) { snapshot = null; }
      if (!snapshot) snapshot = {};
      if (!snapshot.blocks) snapshot.blocks = { languageVersion: 0, blocks: [] };
      if (!snapshot.blocks.blocks) snapshot.blocks.blocks = [];
      var topY = 40;
      snapshot.blocks.blocks.forEach(function (block) {
        var y = Number(block && block.y);
        if (isFinite(y) && y >= topY) topY = y + 280;
      });
      incoming.forEach(function (block, index) {
        var copy = JSON.parse(JSON.stringify(block));
        copy.x = 40;
        copy.y = topY + index * 280;
        snapshot.blocks.blocks.push(copy);
      });
      suppressChange = true;
      try {
        window.Blockly.serialization.workspaces.load(snapshot, ws);
      } catch (err) {
        if (window.console) console.error("Could not add the example blocks", err);
        toast(t("toast.loadFailed"), "error");
      }
      suppressChange = false;
      syncFunctions(ws, true);
      go("editor");
      saveProgram(true);
      toast(t(messageKey), "success");
    }
    apply();
  }

  function useExampleBlocks(entry, details, button) {
    var apply = function (data) {
      var roots = data && data.blocks && data.blocks.blocks;
      if (!roots || !roots.length) {
        toast(t("examples.blocksFailed"), "error");
        return;
      }
      appendBlocksToEditor(roots, "examples.blocksUsed");
    };
    if (details.__itcBlockData) {
      apply(details.__itcBlockData);
      return;
    }
    if (button) button.disabled = true;
    loadExampleBlocks(entry).then(function (data) {
      if (button) button.disabled = false;
      if (data) details.__itcBlockData = data;
      apply(data);
    });
  }

  function buildExamples() {
    var host = $("#examples-list");
    if (!host || !ITC.exampleTemplates) return;
    clear(host);
    var templates = ITC.exampleTemplates;

    templates.forEach(function (entry) {
      var details = document.createElement("details");
      details.className = "example-item";
      details.id = "example-" + entry.id;
      details.setAttribute("data-search",
        (entry.code + " " + entry.id + " " +
          exampleCategoryName(entry.cat) + " " +
          (entry.title[ITC.lang] || entry.title.en) + " " +
          (entry.desc[ITC.lang] || entry.desc.en)).toLowerCase());

      var summary = document.createElement("summary");
      var dot = el("span", "example-cat-dot");
      dot.style.background = EXAMPLE_CAT_COLOURS[entry.cat] || "#646b77";
      summary.appendChild(dot);
      summary.appendChild(el("span", "example-title",
        entry.title[ITC.lang] || entry.title.en));
      summary.appendChild(el("span", "example-cat", exampleCategoryName(entry.cat)));
      summary.appendChild(el("span", "example-arrow", "▶"));
      details.appendChild(summary);

      var body = el("div", "example-body");
      body.appendChild(el("p", "example-desc", entry.desc[ITC.lang] || entry.desc.en));

      body.appendChild(el("h4", "example-label", t("examples.codeView")));
      var pre = el("pre", "example-code");
      var codeEl = document.createElement("code");
      codeEl.innerHTML = highlightCodeHtml(entry.code);
      pre.appendChild(codeEl);
      body.appendChild(pre);

      body.appendChild(el("h4", "example-label", t("examples.blockView")));
      var blockHost = el("div", "example-block-host");
      body.appendChild(blockHost);

      details.addEventListener("toggle", function () {
        if (!details.open) return;
        renderExampleBlockly(blockHost, entry, details);
      });

      var actions = el("div", "example-actions");
      var use = el("button", "btn btn-primary btn-sm", t("examples.use"));
      use.type = "button";
      use.addEventListener("click", function () { loadExampleIntoEditor(entry); });
      var useBlocks = el("button", "btn btn-ghost btn-sm",
        t("examples.useBlocks"));
      useBlocks.type = "button";
      useBlocks.addEventListener("click", function () {
        useExampleBlocks(entry, details, useBlocks);
      });
      var copy = el("button", "btn btn-ghost btn-sm", t("examples.copy"));
      copy.type = "button";
      copy.addEventListener("click", function () {
        copyText(entry.code).then(function () {
          toast(t("examples.copied"), "success");
        }).catch(function () {
          toast(t("examples.copyFailed"), "error");
        });
      });
      actions.appendChild(use);
      actions.appendChild(useBlocks);
      actions.appendChild(copy);
      body.appendChild(actions);
      details.appendChild(body);
      host.appendChild(details);
    });

    var search = $("#examples-search");
    if (search) {
      search.addEventListener("input", function () {
        var query = search.value.trim().toLowerCase();
        var any = false;
        $$(".example-item", host).forEach(function (item) {
          var match = !query ||
            item.getAttribute("data-search").indexOf(query) !== -1;
          item.hidden = !match;
          if (match) any = true;
        });
        var empty = $("#examples-empty");
        if (!empty) {
          empty = el("p", "empty-state", t("examples.empty"));
          empty.id = "examples-empty";
          host.appendChild(empty);
        }
        empty.hidden = any;
      });
    }
    // Build the block -> examples index in the background so the first Help
    // popup can show shortcuts immediately.
    setTimeout(ensureExampleUsage, 400);
  }

  /* ------------------------------------------------------------------
     Boot
     ------------------------------------------------------------------ */
  /* ------------------------------------------------------------------
     AI agent bubble
     ------------------------------------------------------------------ */
  function agentLog(text, kind) {
    var log = $("#ai-agent-log");
    if (!log) return;
    var line = el("p", "agent-message" + (kind ? " " + kind : ""));
    line.textContent = text;
    log.appendChild(line);
    log.scrollTop = log.scrollHeight;
    return line;
  }

  function closeAgent() {
    var panel = $("#ai-agent-panel");
    if (panel) panel.hidden = true;
  }

  function renderAgent(ai) {
    var box = $("#ai-agent");
    if (!box) return;
    var connected = !!(ai && ai.connected);
    box.hidden = !connected;
    if (!connected) closeAgent();
  }

  function insertAgentCode(code) {
    return loadCode().then(function () {
      var area = $("#code-editor");
      if (!area) return;
      area.value = code;
      codeDirty = true;
      syncCodeGutter();
      go("code");
      saveCode(true);
      closeAgent();
    });
  }

  function insertAgentBlocks(data) {
    var incoming = ((data.workspace || {}).blocks || {}).blocks || [];
    if (!incoming.length) {
      toast(t("agent.noBlocks"), "warning");
      return;
    }
    var attempts = 0;
    function apply() {
      var ws = workspace();
      if (!ws) {
        go("editor");
        attempts += 1;
        if (attempts < 40) setTimeout(apply, 150);
        return;
      }
      var snapshot = null;
      try { snapshot = window.Blockly.serialization.workspaces.save(ws); }
      catch (e) { snapshot = null; }
      if (!snapshot) snapshot = { blocks: { languageVersion: 0, blocks: [] } };
      if (!snapshot.blocks) snapshot.blocks = { languageVersion: 0, blocks: [] };
      if (!snapshot.blocks.blocks) snapshot.blocks.blocks = [];
      incoming.forEach(function (block) { snapshot.blocks.blocks.push(block); });
      suppressChange = true;
      try {
        window.Blockly.serialization.workspaces.load(snapshot, ws);
      } catch (err) {
        if (window.console) console.error("Could not add the AI blocks", err);
        toast(t("toast.loadFailed"), "error");
      }
      suppressChange = false;
      syncFunctions(ws, true);
      go("editor");
      saveProgram(true);
      closeAgent();
    }
    apply();
  }

  function agentResultCard(data) {
    var log = $("#ai-agent-log");
    if (!log) return;
    var card = el("div", "agent-card");
    if (data.code) {
      var pre = el("pre");
      pre.textContent = data.code;
      card.appendChild(pre);
    }
    var issues = data.issues || [];
    if (issues.length) {
      var list = el("ul", "agent-issues");
      issues.slice(0, 4).forEach(function (issue) {
        var item = el("li", "", issue.message || issue.code || "");
        list.appendChild(item);
      });
      card.appendChild(list);
    }
    var actions = el("div", "agent-card-actions");
    if (data.code) {
      var codeButton = el("button", "btn btn-ghost btn-sm",
        t("agent.useCode"));
      codeButton.type = "button";
      codeButton.addEventListener("click", function () {
        insertAgentCode(data.code);
      });
      actions.appendChild(codeButton);
    }
    if (((data.workspace || {}).blocks || {}).blocks) {
      var blockButton = el("button", "btn btn-primary btn-sm",
        t("agent.useBlocks"));
      blockButton.type = "button";
      blockButton.addEventListener("click", function () {
        insertAgentBlocks(data);
      });
      actions.appendChild(blockButton);
    }
    if (actions.children.length) card.appendChild(actions);
    log.appendChild(card);
    log.scrollTop = log.scrollHeight;
  }

  function sendAgentPrompt(event) {
    if (event) event.preventDefault();
    var input = $("#ai-agent-input");
    if (!input) return;
    var prompt = input.value.trim();
    if (!prompt) return;
    agentLog(prompt, "user");
    input.value = "";
    var button = $("#ai-agent-send");
    if (button) button.disabled = true;
    var thinking = agentLog(t("agent.thinking"));
    apiAllowError("/api/agent", { prompt: prompt }).then(function (data) {
      if (thinking) thinking.remove();
      if (!data || data.ok === false) {
        agentLog((data && data.error) || t("toast.unknownError"), "error");
        return;
      }
      if (data.reply) agentLog(data.reply);
      agentResultCard(data);
    }).catch(function (err) {
      if (thinking) thinking.remove();
      agentLog(t("toast.saveFailed", { error: err.message || "" }), "error");
    }).then(function () {
      if (button) button.disabled = false;
    });
  }

  function bindAgent() {
    var bubble = $("#ai-agent-bubble");
    var close = $("#ai-agent-close");
    var form = $("#ai-agent-form");
    var input = $("#ai-agent-input");
    if (bubble) {
      bubble.addEventListener("click", function () {
        var panel = $("#ai-agent-panel");
        if (!panel) return;
        panel.hidden = !panel.hidden;
        if (!panel.hidden && input) input.focus();
      });
    }
    if (close) close.addEventListener("click", closeAgent);
    if (form) form.addEventListener("submit", sendAgentPrompt);
    if (input) {
      input.addEventListener("keydown", function (event) {
        if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
          event.preventDefault();
          sendAgentPrompt();
        }
      });
    }
  }

  function bindUi() {
    $$(".nav-item").forEach(function (button) {
      button.addEventListener("click", function () {
        go(button.getAttribute("data-page"));
      });
    });
    var conn = $("#conn-card");
    if (conn) conn.addEventListener("click", function () { go("dashboard"); });

    var themeToggle = $("#theme-toggle");
    if (themeToggle) {
      themeToggle.addEventListener("click", function () {
        applyTheme(S.ui.theme === "dark" ? "light" : "dark");
      });
    }
    $$(".lang-switch button").forEach(function (button) {
      button.classList.toggle("is-active", button.getAttribute("data-lang") === ITC.lang);
      button.addEventListener("click", function () {
        changeLanguage(button.getAttribute("data-lang"));
      });
    });

    var overlay = $("#btn-overlay");
    if (overlay) overlay.addEventListener("click", openOverlay);
    var overlayDash = $("#btn-open-overlay-dash");
    if (overlayDash) overlayDash.addEventListener("click", openOverlay);
    var sendTest = $("#btn-send-test");
    if (sendTest) sendTest.addEventListener("click", sendTestMessage);
    var testText = $("#test-text");
    if (testText) {
      testText.addEventListener("keydown", function (event) {
        if (event.key === "Enter") { event.preventDefault(); sendTestMessage(); }
      });
    }
    var testPhoto = $("#btn-test-photo");
    if (testPhoto) testPhoto.addEventListener("click", function () { runOverlayTest("image"); });
    var testAlert = $("#btn-test-alert");
    if (testAlert) testAlert.addEventListener("click", function () { runOverlayTest("alert"); });
    var testOverlayText = $("#btn-test-text");
    if (testOverlayText) testOverlayText.addEventListener("click", function () { runOverlayTest("text"); });
    var testClear = $("#btn-test-clear");
    if (testClear) testClear.addEventListener("click", function () { runOverlayTest("clear"); });
    var testVideo = $("#btn-test-video");
    if (testVideo) testVideo.addEventListener("click", function () { runOverlayTest("video"); });
    var testObs = $("#btn-test-obs");
    if (testObs) testObs.addEventListener("click", testObsConnection);

    var save = $("#btn-save");
    if (save) save.addEventListener("click", function () { saveProgram(true); });
    var validate = $("#btn-validate");
    if (validate) validate.addEventListener("click", validateProgram);
    var test = $("#btn-test");
    if (test) test.addEventListener("click", openTestDialog);
    var presets = $("#btn-presets");
    if (presets) presets.addEventListener("click", openPresets);

    var rulesSwitch = $("#rules-enabled");
    if (rulesSwitch) {
      rulesSwitch.addEventListener("change", function () {
        var enabled = !!rulesSwitch.checked;
        rulesSwitch.disabled = true;
        api("/api/rules/enabled", { method: "POST", body: { enabled: enabled } })
          .then(function (data) {
            if (data.state) applyState(data.state);
            toast(enabled ? t("toast.rulesResumed") : t("toast.rulesPaused"), "success");
          })
          .catch(function (err) {
            rulesSwitch.checked = !enabled;
            toast(t("toast.saveFailed", { error: err.message || t("toast.unknownError") }), "error");
          })
          .then(function () { rulesSwitch.disabled = false; });
      });
    }
    var clearDicts = $("#btn-clear-dicts");
    if (clearDicts) clearDicts.addEventListener("click", function () { clearDict(null); });

    var docs = $("#btn-docs");
    if (docs) docs.addEventListener("click", openGuide);
    var guide = $("#btn-code-guide");
    if (guide) guide.addEventListener("click", openGuide);
    var modeChip = $("#mode-chip");
    if (modeChip) {
      modeChip.addEventListener("click", function () {
        go(S.programMode === "dsl" ? "code" : "editor");
      });
    }

    var codeArea = $("#code-editor");
    if (codeArea) {
      codeArea.addEventListener("input", onCodeInput);
      codeArea.addEventListener("scroll", function () {
        syncCodeScroll();
        placeSuggestions();
      });
      codeArea.addEventListener("click", function () {
        updateSuggestions(false);
      });
      codeArea.addEventListener("blur", function () {
        setTimeout(closeSuggestions, 120);
      });
      codeArea.addEventListener("keyup", function (event) {
        if (["ArrowDown", "ArrowUp", "Enter", "Tab", "Escape", "Shift",
          "Control", "Alt", "Meta"].indexOf(event.key) !== -1) return;
        updateSuggestions(false);
      });
      codeArea.addEventListener("keydown", function (event) {
        if (suggestOpen()) {
          if (event.key === "ArrowDown") {
            event.preventDefault();
            moveSuggestion(1);
            return;
          }
          if (event.key === "ArrowUp") {
            event.preventDefault();
            moveSuggestion(-1);
            return;
          }
          if (event.key === "Enter" || event.key === "Tab") {
            event.preventDefault();
            acceptSuggestion();
            return;
          }
          if (event.key === "Escape") {
            event.preventDefault();
            closeSuggestions();
            return;
          }
        }
        if ((event.ctrlKey || event.metaKey) && event.key === " ") {
          event.preventDefault();
          updateSuggestions(true);
          return;
        }
        if (event.key === "Tab") {
          event.preventDefault();
          var start = codeArea.selectionStart;
          var end = codeArea.selectionEnd;
          codeArea.setRangeText("    ", start, end, "end");
          onCodeInput();
        }
      });
    }
    var codeExamples = $("#code-examples");
    if (codeExamples) {
      codeExamples.addEventListener("change", function () {
        var name = codeExamples.value;
        codeExamples.value = "";
        applyCodeExample(name);
      });
    }
    var codeSave = $("#btn-code-save");
    if (codeSave) codeSave.addEventListener("click", function () { saveCode(true); });
    var codeValidateButton = $("#btn-code-validate");
    if (codeValidateButton) {
      codeValidateButton.addEventListener("click", function () { codeValidate(); });
    }
    var codeTest = $("#btn-code-test");
    if (codeTest) codeTest.addEventListener("click", openTestDialog);
    var useBlocks = $("#btn-use-blocks");
    if (useBlocks) useBlocks.addEventListener("click", useBlocksMode);

    var collapse = $("#issues-collapse");
    if (collapse) collapse.addEventListener("click", toggleIssues);
    var handle = $("#issues-handle");
    if (handle) handle.addEventListener("click", toggleIssues);

    var startLive = $("#btn-start-live");
    if (startLive) startLive.addEventListener("click", function () { startBot("live"); });
    var startSim = $("#btn-start-sim");
    if (startSim) startSim.addEventListener("click", function () { startBot("simulate"); });
    var stop = $("#btn-stop-bot");
    if (stop) stop.addEventListener("click", stopBot);
    var openEditor = $("#btn-open-editor");
    if (openEditor) openEditor.addEventListener("click", function () { go("editor"); });

    $$("#feed-filters .filter").forEach(function (button) {
      button.addEventListener("click", function () {
        setFeedFilter(button.getAttribute("data-filter"));
      });
    });

    var upload = $("#btn-upload");
    var fileInput = $("#file-input");
    if (upload && fileInput) {
      upload.addEventListener("click", function () { fileInput.click(); });
      fileInput.addEventListener("change", function () { uploadFiles(fileInput.files); });
    }
    var dropzone = $("#dropzone");
    if (dropzone) {
      dropzone.addEventListener("click", function () { if (fileInput) fileInput.click(); });
      dropzone.addEventListener("keydown", function (event) {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          if (fileInput) fileInput.click();
        }
      });
      ["dragenter", "dragover"].forEach(function (name) {
        dropzone.addEventListener(name, function (event) {
          event.preventDefault();
          dropzone.classList.add("is-drag");
        });
      });
      ["dragleave", "drop"].forEach(function (name) {
        dropzone.addEventListener(name, function (event) {
          event.preventDefault();
          dropzone.classList.remove("is-drag");
        });
      });
      dropzone.addEventListener("drop", function (event) {
        if (event.dataTransfer && event.dataTransfer.files) {
          uploadFiles(event.dataTransfer.files);
        }
      });
    }
    var refresh = $("#btn-refresh-media");
    if (refresh) refresh.addEventListener("click", refreshMedia);
    var openMediaDir = $("#btn-open-media-dir");
    if (openMediaDir) {
      openMediaDir.addEventListener("click", function () {
        api("/api/open", { method: "POST", body: { target: "media" } }).catch(function () {});
      });
    }
    var openMediaDir2 = $("#btn-open-media-dir2");
    if (openMediaDir2) {
      openMediaDir2.addEventListener("click", function () {
        api("/api/open", { method: "POST", body: { target: "media" } }).catch(function () {});
      });
    }
    var openData = $("#btn-open-data");
    if (openData) {
      openData.addEventListener("click", function () {
        api("/api/open", { method: "POST", body: { target: "data" } }).catch(function () {});
      });
    }

    $$("#log-levels button").forEach(function (button) {
      button.addEventListener("click", function () {
        setLogLevel(button.getAttribute("data-level"));
      });
    });
    var clearLogs = $("#btn-clear-logs");
    if (clearLogs) {
      clearLogs.addEventListener("click", function () {
        logs = [];
        renderLogs();
        toast(t("toast.logsCleared"), "info");
      });
    }

    var form = $("#settings-form");
    if (form) form.addEventListener("submit", saveSettings);

    var quit = $("#btn-quit");
    if (quit) {
      quit.addEventListener("click", function () {
        confirmDialog(t("settings.quitTitle"), t("settings.quitBody"),
          t("settings.quit"), true).then(function (ok) {
          if (!ok) return;
          api("/api/quit", { method: "POST", body: {} }).catch(function () {});
          setTimeout(function () { window.close(); }, 400);
        });
      });
    }

    var backdrop = $("#modal-backdrop");
    if (backdrop) {
      backdrop.addEventListener("click", function (event) {
        if (event.target === backdrop) closeModal();
      });
    }
    var modalClose = $("#modal-close");
    if (modalClose) modalClose.addEventListener("click", closeModal);

    document.addEventListener("keydown", function (event) {
      if (event.key === "Escape" && activeModal) {
        closeModal();
        return;
      }
      var mod = event.ctrlKey || event.metaKey;
      if (mod && (event.key === "s" || event.key === "S")) {
        event.preventDefault();
        if (currentPage === "code") saveCode(true);
        else saveProgram(true);
      } else if (mod && event.key === "Enter" && currentPage === "editor") {
        event.preventDefault();
        openTestDialog();
      } else if (mod && event.key === "Enter" && currentPage === "code") {
        event.preventDefault();
        openTestDialog();
      }
    });

    window.addEventListener("hashchange", function () {
      go(pageFromHash(), { keepHash: true });
    });

    applyIssuesCollapse();
  }

  function connectEvents() {
    if (events) return;
    try { events = new EventSource("/api/events"); }
    catch (e) { return; }
    events.onmessage = function (event) {
      eventsWarned = false;
      var message;
      try { message = JSON.parse(event.data); } catch (e) { return; }
      if (!message) return;
      if (message.type === "hello") {
        if (message.state) applyState(message.state);
        if (message.logs) {
          logs = message.logs.slice(-MAX_LOGS);
          renderLogs();
        }
        if (message.feed) {
          feedEntries = [];
          var host = $("#feed");
          if (host) {
            clear(host);
            message.feed.slice().reverse().forEach(function (entry) {
              addFeed(entry, { append: true });
            });
            updateFeedEmpty();
          }
        }
      } else if (message.type === "state") {
        applyState(message.state);
      } else if (message.type === "log") {
        addLog(message.entry);
      } else if (message.type === "feed") {
        addFeed(message.entry);
      } else if (message.type === "bye") {
        eventsWarned = true;
        try { events.close(); } catch (e) { /* ignore */ }
        events = null;
        toast(t("toast.offline"), "warning");
      }
    };
    events.onerror = function () {
      if (!eventsWarned) {
        eventsWarned = true;
        toast(t("toast.offline"), "warning");
      }
    };
  }

  function showDebug(parts) {
    var text = parts.filter(Boolean).join(" · ");
    if (!text) return;
    var banner = document.getElementById("js-error-banner");
    if (!banner) {
      banner = el("div", "js-error-banner");
      banner.id = "js-error-banner";
      banner.setAttribute("role", "alert");
      document.body.appendChild(banner);
    }
    banner.textContent = text;
  }

  window.addEventListener("error", function (event) {
    showDebug([event.message, event.filename ? event.filename.split("/").pop() : "",
      event.lineno ? "line " + event.lineno : ""]);
  });

  window.addEventListener("unhandledrejection", function (event) {
    var reason = event.reason;
    showDebug([reason && (reason.message || reason)]);
  });

  function boot() {
    bindUi();
    bindAgent();
    if (ITC.defsError) showDebug(["Block definitions failed: " + ITC.defsError]);
    else if (ITC.missingBlocks && ITC.missingBlocks.length) {
      showDebug(["Unregistered blocks: " + ITC.missingBlocks.join(", ")]);
    }
    var initial = pageFromHash();
    go(initial, { keepHash: true });

    var requests = [
      api("/api/state"),
      api("/api/config"),
      api("/api/program"),
      api("/api/media"),
      api("/api/presets")
    ];

    Promise.all(requests).then(function (results) {
      var state = results[0].state || {};
      var serverLang = (state.ui && state.ui.language) || "en";
      var localLang = ITC.lang;
      var languageGuard = false;
      try {
        languageGuard = sessionStorage.getItem("itc.langGuard") === "1";
      } catch (e) { /* ignore */ }
      if (serverLang !== localLang && !languageGuard) {
        try {
          localStorage.setItem("itc.lang", serverLang);
          sessionStorage.setItem("itc.langGuard", "1");
        } catch (e) { /* ignore */ }
        location.reload();
        return;
      }
      var serverTheme = (state.ui && state.ui.theme) || "dark";
      if (serverTheme !== S.ui.theme) applyTheme(serverTheme, { sync: false });

      S.config = results[1].config || null;
      S.programData = results[2].program || null;
      S.media = results[3].items || [];
      ITC.media = S.media;
      S.presets = results[4].presets || [];

      applyState(state);
      renderMedia();
      renderIssues(results[2].issues || [], results[2].ruleCount || 0);
      if (S.config) buildSettings(S.config);
      buildHelp();
      buildExamples();

      S.booted = true;
      if (currentPage === "editor") {
        // Wait one frame so Blockly measures the visible container.
        requestAnimationFrame(function () { initBlockly(); });
      } else if (currentPage === "code") {
        loadCode();
      }
      connectEvents();
    }).catch(function (err) {
      if (window.console) console.error(err);
      toast(t("toast.loadFailed") + ": " + (err.message || ""), "error");
      buildHelp();
      buildExamples();
      // Still try to connect so logs/state arrive once the server is ready.
      connectEvents();
    });
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
