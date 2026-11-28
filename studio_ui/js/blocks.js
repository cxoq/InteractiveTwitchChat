/* InteractiveTwitchChat Studio — Blockly block definitions.
 *
 * Every block here maps 1:1 to a type accepted by itc/studio/compiler.py.
 * Adding a block means touching compiler.py, this file and i18n.js together.
 */
(function () {
  "use strict";

  var ITC = (window.ITC = window.ITC || {});
  if (!window.Blockly) return;

  /* ------------------------------------------------------------------
     Palette — muted, readable in both themes.
     ------------------------------------------------------------------ */
  var C = {
    rule: "#3f4650",
    conditions: "#4d8b82",
    chat: "#5568a8",
    moderation: "#9c6470",
    overlay: "#548266",
    obs: "#74649e",
    games: "#a0804c",
    variables: "#a2704c",
    control: "#557396",
    functions: "#5b7f6a",
    advanced: "#646b77"
  };
  ITC.blockColours = C;

  /* Same hues, lighter and more saturated so blocks read as "light mode".
     Text stays white, so values must remain mid-tone rather than pastel. */
  var C_LIGHT = {
    rule: "#64748b",
    conditions: "#2f9e8f",
    chat: "#4a7fd4",
    moderation: "#bf5a6f",
    overlay: "#3f9c63",
    obs: "#7a63c9",
    games: "#b98538",
    variables: "#b8763f",
    control: "#4f7fb5",
    functions: "#3f8f62",
    advanced: "#6b7482"
  };

  function shade(hex, amount) {
    var value = parseInt(hex.slice(1), 16);
    var red = (value >> 16) & 255;
    var green = (value >> 8) & 255;
    var blue = value & 255;
    function mix(channel) {
      var target = amount < 0 ? 0 : 255;
      return Math.round(channel + (target - channel) * Math.abs(amount));
    }
    return "#" + [mix(red), mix(green), mix(blue)]
      .map(function (part) { return (part < 16 ? "0" : "") + part.toString(16); })
      .join("");
  }

  function blockStylesFor(palette) {
    var styles = {};
    Object.keys(palette).forEach(function (name) {
      var primary = palette[name];
      styles["itc_" + name] = {
        colourPrimary: primary,
        colourSecondary: shade(primary, -0.14),
        colourTertiary: shade(primary, -0.28)
      };
    });
    return styles;
  }

  function opt(key, value) {
    return [ITC.t(key), value];
  }

  function options(prefix, values) {
    return values.map(function (value) {
      return [ITC.t(prefix + value), value];
    });
  }

  /* ------------------------------------------------------------------
     Custom fields: media picker and multi-line Python editor.
     ------------------------------------------------------------------ */
  ITC.media = ITC.media || [];

  ITC.mediaChoices = function () {
    var items = ITC.media || [];
    var values = [];
    for (var i = 0; i < items.length; i++) {
      if (items[i] && items[i].path) values.push(items[i].path);
    }
    return values;
  };

  ITC.mediaOptions = function () {
    var values = ITC.mediaChoices();
    var current = "";
    try {
      current = this && this.getValue ? String(this.getValue() || "") : "";
    } catch (e) { current = ""; }
    if (current && current !== "__custom__" && values.indexOf(current) === -1) {
      values.unshift(current);
    }
    var list = values.map(function (value) {
      return [value, value];
    });
    if (!list.length) list.push([ITC.t("block.noMedia"), ""]);
    list.push([ITC.t("block.customMedia"), "__custom__"]);
    return list;
  };

  function mediaValidator(value) {
    if (value === "__custom__") {
      var previous = "";
      try { previous = this.getValue() || ""; } catch (e) { previous = ""; }
      var next = window.prompt(ITC.t("block.customPrompt"), previous);
      if (next === null) return previous || null;
      next = String(next).trim();
      return next || (previous || null);
    }
    return value;
  }

  var canRegister = !!(Blockly.fieldRegistry && Blockly.fieldRegistry.register);

  if (canRegister) {
    try {
      var MediaField = class extends Blockly.FieldDropdown {
        constructor(value) {
          super(ITC.mediaOptions.bind(ITC), mediaValidator);
          if (value) this.setValue(String(value));
        }
        static fromJson(options) {
          return new MediaField(options && options.value);
        }
        getOptions() {
          this.menuGenerator_ = ITC.mediaOptions;
          return Blockly.FieldDropdown.prototype.getOptions.call(this, false);
        }
      };
      Blockly.fieldRegistry.register("field_media", MediaField);
    } catch (e) {
      if (window.console) console.warn("Media field unavailable:", e);
      canRegister = false;
    }
  }

  var codeFieldType = "field_input";
  if (canRegister) {
    try {
      var CodeField = class extends Blockly.FieldTextInput {
        constructor(value) {
          super(value || "");
        }
        showEditor_() {
          var self = this;
          if (ITC.editCode) {
            ITC.editCode(this.getValue() || "", function (next) {
              if (next !== null && next !== undefined) self.setValue(next);
            });
            return;
          }
          return Blockly.FieldTextInput.prototype.showEditor_.call(this);
        }
      };
      Blockly.fieldRegistry.register("field_itc_code", CodeField);
      codeFieldType = "field_itc_code";
    } catch (e) {
      if (window.console) console.warn("Code field unavailable:", e);
    }
  }

  /* ------------------------------------------------------------------
     Block definitions
     ------------------------------------------------------------------ */
  var defs = [];

  function def(cat, type, json) {
    json.type = type;
    json.style = "itc_" + (C[cat] ? cat : "advanced");
    json.tooltip = ITC.t("tip." + type);
    json.helpUrl = "";
    defs.push(json);
    return json;
  }

  /* Rule ------------------------------------------------------------- */
  def("rule", "itc_rule", {
    message0: ITC.t("blk.itc_rule.title"),
    args0: [{ type: "field_input", name: "NAME", text: "New rule", spellcheck: false }],
    message1: ITC.t("blk.itc_rule.when"),
    args1: [{ type: "input_value", name: "CONDITION", check: "Condition" }],
    message2: ITC.t("blk.itc_rule.do"),
    args2: [{ type: "input_statement", name: "DO" }],
    hat: "cap",
    deletable: true
  });

  def("rules", "itc_function", {
    message0: ITC.t("blk.itc_function.title"),
    args0: [{ type: "field_input", name: "NAME", text: "greet", spellcheck: false }],
    message1: ITC.t("blk.itc_function.params"),
    args1: [{ type: "field_input", name: "PARAMS", text: "message, name", spellcheck: false }],
    message2: ITC.t("blk.itc_function.do"),
    args2: [{ type: "input_statement", name: "DO" }],
    hat: "cap",
    deletable: true
  });

  /* Conditions ------------------------------------------------------- */
  def("conditions", "cond_always", {
    message0: ITC.t("blk.cond_always.title"),
    output: "Condition"
  });

  def("conditions", "cond_contains", {
    message0: ITC.t("blk.cond_contains.title"),
    args0: [
      { type: "field_dropdown", name: "MODE",
        options: options("opt.mode.", ["contains", "starts", "ends", "word", "regex"]) },
      { type: "field_input", name: "TEXT", text: "hello", spellcheck: false }
    ],
    message1: "%1",
    args1: [{ type: "field_checkbox", name: "IGNORE_CASE", checked: true }],
    output: "Condition"
  });

  def("conditions", "cond_from_user", {
    message0: ITC.t("blk.cond_from_user.title"),
    args0: [{ type: "field_input", name: "USERS", text: "moderator_name", spellcheck: false }],
    output: "Condition"
  });

  def("conditions", "cond_role", {
    message0: ITC.t("blk.cond_role.title"),
    args0: [{ type: "field_dropdown", name: "ROLE",
      options: options("opt.role.", ["broadcaster", "moderator", "vip", "subscriber", "regular"]) }],
    output: "Condition"
  });

  def("conditions", "cond_nth", {
    message0: ITC.t("blk.cond_nth.title"),
    args0: [{ type: "field_number", name: "N", value: 100, min: 1, precision: 1 }],
    message1: ITC.t("blk.cond_nth.mode"),
    args1: [{ type: "field_dropdown", name: "MODE",
      options: options("opt.nth.", ["exactly", "every"]) }],
    output: "Condition"
  });

  def("conditions", "cond_random", {
    message0: ITC.t("blk.cond_random.title"),
    args0: [{ type: "field_number", name: "PERCENT", value: 10, min: 0, max: 100, precision: 1 }],
    output: "Condition"
  });

  def("conditions", "cond_burst", {
    message0: ITC.t("blk.cond_burst.title"),
    args0: [
      { type: "field_number", name: "COUNT", value: 10, min: 1, precision: 1 },
      { type: "field_number", name: "SECONDS", value: 5, min: 0.1, precision: 0.1 }
    ],
    output: "Condition"
  });

  def("conditions", "cond_cooldown", {
    message0: ITC.t("blk.cond_cooldown.title"),
    args0: [{ type: "field_number", name: "SECONDS", value: 10, min: 0.1, precision: 0.1 }],
    message1: ITC.t("blk.cond_cooldown.perUser"),
    args1: [{ type: "field_checkbox", name: "PER_USER", checked: false }],
    message2: ITC.t("blk.cond_cooldown.inner"),
    args2: [{ type: "input_value", name: "INNER", check: "Condition" }],
    output: "Condition"
  });

  def("conditions", "cond_once", {
    message0: ITC.t("blk.cond_once.title"),
    message1: ITC.t("blk.cond_once.inner"),
    args1: [{ type: "input_value", name: "INNER", check: "Condition" }],
    output: "Condition"
  });

  def("conditions", "cond_and", {
    message0: ITC.t("blk.cond_and.title"),
    args0: [
      { type: "input_value", name: "A", check: "Condition" },
      { type: "input_value", name: "B", check: "Condition" }
    ],
    output: "Condition"
  });

  def("conditions", "cond_or", {
    message0: ITC.t("blk.cond_or.title"),
    args0: [
      { type: "input_value", name: "A", check: "Condition" },
      { type: "input_value", name: "B", check: "Condition" }
    ],
    output: "Condition"
  });

  def("conditions", "cond_not", {
    message0: ITC.t("blk.cond_not.title"),
    args0: [{ type: "input_value", name: "INNER", check: "Condition" }],
    output: "Condition"
  });

  def("conditions", "cond_command", {
    message0: ITC.t("blk.cond_command.title"),
    args0: [
      { type: "field_input", name: "COMMAND", text: "hello", spellcheck: false },
      { type: "field_dropdown", name: "WHO",
        options: options("opt.who.", ["everyone", "admin"]) }
    ],
    output: "Condition"
  });

  def("conditions", "cond_first_message", {
    message0: ITC.t("blk.cond_first_message.title"),
    output: "Condition"
  });

  def("conditions", "cond_length", {
    message0: ITC.t("blk.cond_length.title"),
    args0: [
      { type: "field_number", name: "MIN", value: 0, min: 0, precision: 1 },
      { type: "field_number", name: "MAX", value: 200, min: 0, precision: 1 }
    ],
    output: "Condition"
  });

  def("conditions", "cond_var", {
    message0: ITC.t("blk.cond_var.title"),
    args0: [
      { type: "field_input", name: "VAR", text: "points", spellcheck: false },
      { type: "field_dropdown", name: "OP",
        options: [["=", "="], ["≠", "!="], [">", ">"], ["<", "<"], ["≥", ">="], ["≤", "<="]] },
      { type: "field_input", name: "VALUE", text: "0", spellcheck: false }
    ],
    output: "Condition"
  });

  def("conditions", "cond_dict", {
    message0: ITC.t("blk.cond_dict.title"),
    args0: [
      { type: "field_input", name: "DICT", text: "budget", spellcheck: false },
      { type: "field_input", name: "KEY", text: "{user}", spellcheck: false },
      { type: "field_dropdown", name: "OP", options: [
        [ITC.t("opt.dictop.exists"), "exists"],
        [ITC.t("opt.dictop.missing"), "missing"],
        ["=", "="], ["≠", "!="], [">", ">"], ["<", "<"],
        ["≥", ">="], ["≤", "<="]
      ] },
      { type: "field_input", name: "VALUE", text: "0", spellcheck: false }
    ],
    output: "Condition"
  });

  /* Chat ------------------------------------------------------------- */
  def("chat", "act_send_chat", {
    message0: ITC.t("blk.act_send_chat.title"),
    args0: [{ type: "field_input", name: "TEXT", text: "Hello {name}!", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("chat", "act_reply", {
    message0: ITC.t("blk.act_reply.title"),
    args0: [{ type: "field_input", name: "TEXT", text: "Thanks {name}!", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("chat", "act_announce", {
    message0: ITC.t("blk.act_announce.title"),
    args0: [
      { type: "field_input", name: "TEXT", text: "Announcement", spellcheck: false },
      { type: "field_dropdown", name: "COLOR",
        options: options("opt.color.", ["primary", "blue", "green", "orange", "purple"]) }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("chat", "act_shoutout", {
    message0: ITC.t("blk.act_shoutout.title"),
    args0: [{ type: "field_input", name: "USER", text: "{user}", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  /* Moderation ------------------------------------------------------- */
  def("moderation", "act_delete_message", {
    message0: ITC.t("blk.act_delete_message.title"),
    previousStatement: null,
    nextStatement: null
  });

  def("moderation", "act_ban_author", {
    message0: ITC.t("blk.act_ban_author.title"),
    args0: [{ type: "field_input", name: "REASON", text: "Chat rules", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("moderation", "act_timeout_author", {
    message0: ITC.t("blk.act_timeout_author.title"),
    args0: [
      { type: "field_number", name: "SECONDS", value: 600, min: 1, precision: 1 },
      { type: "field_input", name: "REASON", text: "Chat rules", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("moderation", "act_ban_user", {
    message0: ITC.t("blk.act_ban_user.title"),
    args0: [
      { type: "field_input", name: "USER", text: "{user}", spellcheck: false },
      { type: "field_input", name: "REASON", text: "Chat rules", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("moderation", "act_timeout_user", {
    message0: ITC.t("blk.act_timeout_user.title"),
    args0: [
      { type: "field_input", name: "USER", text: "{user}", spellcheck: false },
      { type: "field_number", name: "SECONDS", value: 600, min: 1, precision: 1 },
      { type: "field_input", name: "REASON", text: "Chat rules", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("moderation", "act_unban_user", {
    message0: ITC.t("blk.act_unban_user.title"),
    args0: [{ type: "field_input", name: "USER", text: "{user}", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  /* Overlay ---------------------------------------------------------- */
  def("overlay", "act_play_media", {
    message0: ITC.t("blk.act_play_media.title"),
    args0: [{ type: "field_media", name: "PATH" }],
    message1: ITC.t("blk.act_play_media.source"),
    args1: [
      { type: "field_dropdown", name: "SOURCE",
        options: options("opt.source.", ["auto", "obs", "overlay"]) },
      { type: "field_number", name: "VOLUME", value: 80, min: 0, max: 100, precision: 1 }
    ],
    message2: ITC.t("blk.act_play_media.layout"),
    args2: [
      { type: "field_number", name: "DURATION", value: 0, min: 0, precision: 1 },
      { type: "field_dropdown", name: "POSITION",
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full"]) }
    ],
    message3: ITC.t("blk.act_play_media.titleText"),
    args3: [{ type: "field_input", name: "TITLE", text: "", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_show_image", {
    message0: ITC.t("blk.act_show_image.title"),
    args0: [{ type: "field_media", name: "PATH" }],
    message1: ITC.t("blk.act_show_image.options"),
    args1: [
      { type: "field_number", name: "DURATION", value: 5, min: 0, precision: 0.1 },
      { type: "field_dropdown", name: "POSITION",
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full"]) },
      { type: "field_dropdown", name: "SIZE", options: options("opt.size.", ["contain", "cover"]) }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_show_video", {
    message0: ITC.t("blk.act_show_video.title"),
    args0: [{ type: "field_media", name: "PATH" }],
    message1: ITC.t("blk.act_show_video.options"),
    args1: [
      { type: "field_number", name: "DURATION", value: 0, min: 0, precision: 0.1 },
      { type: "field_dropdown", name: "POSITION",
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full"]) },
      { type: "field_number", name: "VOLUME", value: 80, min: 0, max: 100, precision: 1 }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_show_text", {
    message0: ITC.t("blk.act_show_text.title"),
    args0: [{ type: "field_input", name: "TEXT", text: "{name}: {content}", spellcheck: false }],
    message1: ITC.t("blk.act_show_text.options"),
    args1: [
      { type: "field_number", name: "DURATION", value: 4, min: 0, precision: 0.1 },
      { type: "field_dropdown", name: "POSITION",
        options: options("opt.position.", ["top", "center", "bottom"]) },
      { type: "field_dropdown", name: "STYLE", options: options("opt.style.", ["caption", "huge", "quiet"]) }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_show_alert", {
    message0: ITC.t("blk.act_show_alert.title"),
    args0: [{ type: "field_input", name: "TEXT", text: "{name} just followed!", spellcheck: false }],
    message1: ITC.t("blk.act_show_alert.options"),
    args1: [
      { type: "field_number", name: "DURATION", value: 3, min: 0, precision: 0.1 },
      { type: "field_input", name: "TITLE", text: "Alert", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_speak", {
    message0: ITC.t("blk.act_speak.title"),
    args0: [
      { type: "field_input", name: "TEXT", text: "{content}", spellcheck: false },
      { type: "field_input", name: "VOICE", text: "", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_clear_overlay", {
    message0: ITC.t("blk.act_clear_overlay.title"),
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_clear_media", {
    message0: ITC.t("blk.act_clear_media.title"),
    previousStatement: null,
    nextStatement: null
  });

  /* OBS -------------------------------------------------------------- */
  def("obs", "act_obs_scene", {
    message0: ITC.t("blk.act_obs_scene.title"),
    args0: [{ type: "field_input", name: "SCENE", text: "Main", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("obs", "act_obs_source", {
    message0: ITC.t("blk.act_obs_source.title"),
    args0: [
      { type: "field_dropdown", name: "STATE", options: options("opt.state.", ["show", "hide"]) },
      { type: "field_input", name: "SOURCE", text: "ChatText", spellcheck: false },
      { type: "field_input", name: "SCENE", text: "", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("obs", "act_obs_text", {
    message0: ITC.t("blk.act_obs_text.title"),
    args0: [
      { type: "field_input", name: "SOURCE", text: "ChatText", spellcheck: false },
      { type: "field_input", name: "TEXT", text: "{name}: {content}", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("obs", "act_obs_stop", {
    message0: ITC.t("blk.act_obs_stop.title"),
    previousStatement: null,
    nextStatement: null
  });

  def("obs", "act_obs_request", {
    message0: ITC.t("blk.act_obs_request.title"),
    args0: [
      { type: "field_input", name: "REQUEST", text: "GetSceneList", spellcheck: false },
      { type: "field_input", name: "FIELDS", text: "{}", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  /* Games ------------------------------------------------------------ */
  def("games", "act_raffle_start", {
    message0: ITC.t("blk.act_raffle_start.title"),
    args0: [
      { type: "field_number", name: "DURATION", value: 120, min: 0, precision: 1 },
      { type: "field_input", name: "KEYWORD", text: "!join", spellcheck: false },
      { type: "field_number", name: "WINNERS", value: 1, min: 1, precision: 1 }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("games", "act_raffle_draw", {
    message0: ITC.t("blk.act_raffle_draw.title"),
    previousStatement: null,
    nextStatement: null
  });

  def("games", "act_raffle_cancel", {
    message0: ITC.t("blk.act_raffle_cancel.title"),
    previousStatement: null,
    nextStatement: null
  });

  def("games", "act_poll_start", {
    message0: ITC.t("blk.act_poll_start.title"),
    args0: [{ type: "field_input", name: "QUESTION", text: "Which game next?", spellcheck: false }],
    message1: ITC.t("blk.act_poll_start.options"),
    args1: [
      { type: "field_input", name: "OPTIONS", text: "Option A | Option B", spellcheck: false },
      { type: "field_number", name: "DURATION", value: 120, min: 0, precision: 1 }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("games", "act_poll_end", {
    message0: ITC.t("blk.act_poll_end.title"),
    previousStatement: null,
    nextStatement: null
  });

  /* Variables -------------------------------------------------------- */
  def("variables", "act_set_var", {
    message0: ITC.t("blk.act_set_var.title"),
    args0: [
      { type: "field_input", name: "VAR", text: "points", spellcheck: false },
      { type: "field_input", name: "VALUE", text: "0", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_change_var", {
    message0: ITC.t("blk.act_change_var.title"),
    args0: [
      { type: "field_input", name: "VAR", text: "points", spellcheck: false },
      { type: "field_input", name: "AMOUNT", text: "1", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_dict_set", {
    message0: ITC.t("blk.act_dict_set.title"),
    args0: [
      { type: "field_input", name: "DICT", text: "points", spellcheck: false },
      { type: "field_input", name: "KEY", text: "{user}", spellcheck: false },
      { type: "field_input", name: "VALUE", text: "0", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_dict_default", {
    message0: ITC.t("blk.act_dict_default.title"),
    args0: [
      { type: "field_input", name: "DICT", text: "budget", spellcheck: false },
      { type: "field_input", name: "KEY", text: "{user}", spellcheck: false },
      { type: "field_input", name: "VALUE", text: "100", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_dict_change", {
    message0: ITC.t("blk.act_dict_change.title"),
    args0: [
      { type: "field_input", name: "DICT", text: "points", spellcheck: false },
      { type: "field_input", name: "KEY", text: "{user}", spellcheck: false },
      { type: "field_input", name: "AMOUNT", text: "1", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_dict_delete", {
    message0: ITC.t("blk.act_dict_delete.title"),
    args0: [
      { type: "field_input", name: "DICT", text: "points", spellcheck: false },
      { type: "field_input", name: "KEY", text: "{user}", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("variables", "act_dict_clear", {
    message0: ITC.t("blk.act_dict_clear.title"),
    args0: [{ type: "field_input", name: "DICT", text: "", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  /* Control ---------------------------------------------------------- */
  def("control", "act_if", {
    message0: ITC.t("blk.act_if.title"),
    args0: [{ type: "input_value", name: "CONDITION", check: "Condition" }],
    message1: ITC.t("blk.act_if.do"),
    args1: [{ type: "input_statement", name: "DO" }],
    message2: ITC.t("blk.act_if.else"),
    args2: [{ type: "input_statement", name: "ELSE" }],
    previousStatement: null,
    nextStatement: null
  });

  def("control", "act_repeat", {
    message0: ITC.t("blk.act_repeat.title"),
    args0: [{ type: "field_number", name: "TIMES", value: 3, min: 1, precision: 1 }],
    message1: ITC.t("blk.act_repeat.do"),
    args1: [{ type: "input_statement", name: "DO" }],
    previousStatement: null,
    nextStatement: null
  });

  def("control", "act_random_branch", {
    message0: ITC.t("blk.act_random_branch.title"),
    args0: [{ type: "input_statement", name: "A" }],
    message1: ITC.t("blk.act_random_branch.else"),
    args1: [{ type: "input_statement", name: "B" }],
    previousStatement: null,
    nextStatement: null
  });

  /* Advanced --------------------------------------------------------- */
  def("advanced", "act_wait", {
    message0: ITC.t("blk.act_wait.title"),
    args0: [{ type: "field_number", name: "SECONDS", value: 1, min: 0, precision: 0.1 }],
    previousStatement: null,
    nextStatement: null
  });

  def("advanced", "act_log", {
    message0: ITC.t("blk.act_log.title"),
    args0: [
      { type: "field_input", name: "TEXT", text: "{name}: {content}", spellcheck: false },
      { type: "field_dropdown", name: "LEVEL",
        options: options("opt.level.", ["info", "warning", "error", "debug"]) }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("advanced", "act_http", {
    message0: ITC.t("blk.act_http.title"),
    args0: [
      { type: "field_dropdown", name: "METHOD",
        options: options("opt.method.", ["GET", "POST", "PUT", "DELETE", "PATCH"]) },
      { type: "field_input", name: "URL", text: "https://", spellcheck: false }
    ],
    message1: ITC.t("blk.act_http.body"),
    args1: [{ type: "field_input", name: "BODY", text: "", spellcheck: false }],
    message2: ITC.t("blk.act_http.meta"),
    args2: [
      { type: "field_input", name: "HEADERS", text: "{}", spellcheck: false },
      { type: "field_input", name: "CONTENT_TYPE", text: "application/json", spellcheck: false }
    ],
    message3: ITC.t("blk.act_http.save"),
    args3: [{ type: "field_input", name: "SAVE_VAR", text: "", spellcheck: false }],
    previousStatement: null,
    nextStatement: null
  });

  def("advanced", "act_print_code", {
    message0: ITC.t("blk.act_print_code.title"),
    args0: [{ type: codeFieldType, name: "CODE", text: "bot.vars['hello'] = 'world'" }],
    previousStatement: null,
    nextStatement: null
  });

  try {
    Blockly.defineBlocksWithJsonArray(defs);
  } catch (e) {
    ITC.defsError = (e && e.message) || String(e);
  }
  ITC.missingBlocks = defs
    .filter(function (definition) { return !Blockly.Blocks[definition.type]; })
    .map(function (definition) { return definition.type; });

  /* User functions ---------------------------------------------------
     The call block is built in code (not JSON) because its dropdown must be
     rebuilt from the function blocks that currently exist on the workspace. */
  ITC.functions = [];

  ITC.readFunctions = function (workspace) {
    var found = [];
    if (!workspace || !workspace.getAllBlocks) return found;
    workspace.getAllBlocks(false).forEach(function (block) {
      if (!block || block.type !== "itc_function") return;
      var name = "";
      var params = [];
      try { name = String(block.getFieldValue("NAME") || "").trim(); }
      catch (e) { name = ""; }
      try {
        params = String(block.getFieldValue("PARAMS") || "")
          .split(",").map(function (part) { return part.trim(); })
          .filter(Boolean);
      } catch (e) { params = []; }
      if (!name) return;
      found.push({
        name: name,
        params: params,
        signature: name + (params.length ? "(" + params.join(", ") + ")" : "()")
      });
    });
    return found;
  };

  ITC.functionChoices = function () {
    var list = ITC.functions || [];
    if (!list.length) return [[ITC.t("blk.act_call_function.none"), ""]];
    return list.map(function (fn) { return [fn.signature, fn.name]; });
  };

  function updateCallHint(block) {
    if (!block || block.type !== "act_call_function") return;
    var hint = block.getField("PARAMS_HINT");
    if (!hint) return;
    var name = "";
    try { name = String(block.getFieldValue("FUNC") || ""); } catch (e) { name = ""; }
    var info = null;
    (ITC.functions || []).forEach(function (fn) {
      if (!info && fn.name === name) info = fn;
    });
    hint.setValue(info && info.params.length
      ? info.params.join(", ") : "");
    // The dropdown was created before the workspace finished loading, so its
    // cached labels may still say "no functions yet".  Regenerate options and
    // re-apply the current name now that ITC.functions is populated.
    var field = block.getField("FUNC");
    if (field) {
      field.menuGenerator_ = ITC.functionChoices;
      if (typeof field.forceRerender === "function") field.forceRerender();
      if (info && field.getValue() !== name) field.setValue(name);
    }
  }
  ITC.updateCallHints = function (workspace) {
    if (!workspace || !workspace.getAllBlocks) return;
    workspace.getAllBlocks(false).forEach(updateCallHint);
  };

  Blockly.Blocks["act_call_function"] = {
    init: function () {
      var block = this;
      var dropdown = new Blockly.FieldDropdown(ITC.functionChoices);
      dropdown.setValidator(function (value) {
        setTimeout(function () { updateCallHint(block); }, 0);
        return value;
      });
      this.appendDummyInput()
        .appendField(ITC.t("blk.act_call_function.title")
          .replace("%1", "").trim())
        .appendField(dropdown, "FUNC")
        .appendField(new Blockly.FieldLabel("", "itc-fn-params"), "PARAMS_HINT");
      this.appendDummyInput()
        .appendField(ITC.t("blk.act_call_function.args")
          .replace("%1", "").trim())
        .appendField(new Blockly.FieldTextInput("", function (value) {
          return value;
        }), "ARGS");
      this.setPreviousStatement(true, null);
      this.setNextStatement(true, null);
      this.setStyle("itc_functions");
      this.setTooltip(ITC.t("tip.act_call_function"));
      setTimeout(function () { updateCallHint(block); }, 0);
    }
  };

  /* ------------------------------------------------------------------
     Toolbox and block catalog
     ------------------------------------------------------------------ */
  var CATALOG = [
    ["rules", ["itc_rule", "itc_function", "act_call_function"]],
    ["conditions", ["cond_always", "cond_contains", "cond_from_user", "cond_command",
      "cond_role", "cond_first_message", "cond_length", "cond_nth", "cond_random",
      "cond_burst", "cond_cooldown", "cond_once", "cond_var", "cond_dict",
      "cond_and", "cond_or", "cond_not"]],
    ["chat", ["act_send_chat", "act_reply", "act_announce", "act_shoutout"]],
    ["moderation", ["act_delete_message", "act_timeout_author", "act_ban_author",
      "act_timeout_user", "act_ban_user", "act_unban_user"]],
    ["overlay", ["act_play_media", "act_show_image", "act_show_video", "act_show_text",
      "act_show_alert", "act_speak", "act_clear_overlay", "act_clear_media"]],
    ["obs", ["act_obs_scene", "act_obs_source", "act_obs_text", "act_obs_stop",
      "act_obs_request"]],
    ["games", ["act_raffle_start", "act_raffle_draw", "act_raffle_cancel",
      "act_poll_start", "act_poll_end"]],
    ["variables", ["act_set_var", "act_change_var", "act_dict_set",
      "act_dict_default", "act_dict_change", "act_dict_delete", "act_dict_clear"]],
    ["control", ["act_if", "act_repeat", "act_random_branch"]],
    ["advanced", ["act_wait", "act_log", "act_http", "act_print_code"]]
  ];

  ITC.blockCatalog = [];
  var byCat = {};
  CATALOG.forEach(function (pair) {
    byCat[pair[0]] = pair[1];
    pair[1].forEach(function (type) {
      ITC.blockCatalog.push({ type: type, category: pair[0] });
    });
  });

  function toolboxBlock(type) {
    return { kind: "block", type: type };
  }

  ITC.buildToolbox = function () {
    var contents = [];
    CATALOG.forEach(function (pair, index) {
      var cat = pair[0];
      var blocks = pair[1].map(toolboxBlock);
      if (cat === "rules") {
        blocks = [{
          kind: "block",
          type: "itc_rule",
          inputs: {
            CONDITION: {
              shadow: {
                type: "cond_command",
                fields: { COMMAND: "hello", WHO: "everyone" }
              }
            },
            DO: {
              shadow: {
                type: "act_reply",
                fields: { TEXT: "Hello {name}!" }
              }
            }
          }
        }, { kind: "block", type: "itc_function" }];
        (ITC.functions || []).forEach(function (fn) {
          blocks.push({
            kind: "block",
            type: "act_call_function",
            fields: { FUNC: fn.name }
          });
        });
      }
      if (index > 0) contents.push({ kind: "sep" });
      contents.push({
        kind: "category",
        name: ITC.t("toolbox." + cat),
        colour: C[cat] || C.advanced,
        contents: blocks
      });
    });
    return { kind: "categoryToolbox", contents: contents };
  };

  ITC.catalogTitle = function (entry) {
    var raw = ITC.t("blk." + entry.type + ".title");
    return raw.replace(/%\d+/g, "").replace(/\s+/g, " ").trim();
  };

  /* ------------------------------------------------------------------
     Themes (dark / light)
     ------------------------------------------------------------------ */
  var base = Blockly.Themes && Blockly.Themes.Classic ? Blockly.Themes.Classic : undefined;

  ITC.blockThemes = {
    dark: Blockly.Theme.defineTheme("itc-dark", {
      base: base,
      blockStyles: blockStylesFor(C),
      componentStyles: {
        workspaceBackgroundColour: "#1a1d22",
        toolboxBackgroundColour: "#1f2329",
        toolboxForegroundColour: "#e6e8ec",
        toolboxHoverBackgroundColour: "#2a2f37",
        toolboxSelectedBackgroundColour: "#333945",
        toolboxSelectedForegroundColour: "#ffffff",
        flyoutBackgroundColour: "#1a1d22",
        flyoutForegroundColour: "#e6e8ec",
        flyoutOpacity: 0.97,
        scrollbarColour: "#4a515c",
        scrollbarOpacity: 0.6,
        insertionMarkerColour: "#e6e8ec",
        insertionMarkerOpacity: 0.35,
        markerColour: "#7d8cf0",
        cursorColour: "#7d8cf0"
      }
    }),
    light: Blockly.Theme.defineTheme("itc-light", {
      base: base,
      blockStyles: blockStylesFor(C_LIGHT),
      componentStyles: {
        workspaceBackgroundColour: "#f7f8fa",
        toolboxBackgroundColour: "#ffffff",
        toolboxForegroundColour: "#1e2329",
        toolboxHoverBackgroundColour: "#f0f2f5",
        toolboxSelectedBackgroundColour: "#e4e8f5",
        toolboxSelectedForegroundColour: "#111418",
        flyoutBackgroundColour: "#f7f8fa",
        flyoutForegroundColour: "#1e2329",
        flyoutOpacity: 0.98,
        scrollbarColour: "#b6bdc7",
        scrollbarOpacity: 0.7,
        insertionMarkerColour: "#1e2329",
        insertionMarkerOpacity: 0.3,
        markerColour: "#4a5bd0",
        cursorColour: "#4a5bd0"
      }
    })
  };

  ITC.themeFor = function (name) {
    return name === "light" ? ITC.blockThemes.light : ITC.blockThemes.dark;
  };
})();
