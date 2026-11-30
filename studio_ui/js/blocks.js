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
    ai: "#6e5f9e",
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
    ai: "#8168c9",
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

  def("conditions", "cond_said_word", {
    message0: ITC.t("blk.cond_said_word.title"),
    args0: [{ type: "field_input", name: "WORD", text: "jump", spellcheck: false }],
    output: "Condition"
  });

  def("conditions", "cond_event_game", {
    message0: ITC.t("blk.cond_event_game.title"),
    args0: [
      { type: "field_input", name: "NAME", text: "snake_died", spellcheck: false },
      { type: "field_input", name: "USER", text: "", spellcheck: false }
    ],
    output: "Condition"
  });

  def("conditions", "cond_viewer_count", {
    message0: ITC.t("blk.cond_viewer_count.title"),
    args0: [
      { type: "field_dropdown", name: "OP",
        options: [["=", "="], ["≠", "!="], [">", ">"], ["<", "<"], ["≥", ">="], ["≤", "<="]] },
      { type: "field_number", name: "COUNT", value: 10, min: 0, precision: 1 }
    ],
    output: "Condition"
  });

  def("conditions", "cond_on_sub", {
    message0: ITC.t("blk.cond_on_sub.title"),
    args0: [{ type: "field_number", name: "MIN_TIER", value: 1, min: 1, precision: 1 }],
    output: "Condition"
  });

  def("conditions", "cond_on_raid", {
    message0: ITC.t("blk.cond_on_raid.title"),
    args0: [{ type: "field_number", name: "MIN_VIEWERS", value: 0, min: 0, precision: 1 }],
    output: "Condition"
  });

  def("conditions", "cond_on_cheer", {
    message0: ITC.t("blk.cond_on_cheer.title"),
    args0: [{ type: "field_number", name: "MIN_BITS", value: 1, min: 1, precision: 1 }],
    output: "Condition"
  });

  def("conditions", "cond_unique_message", {
    message0: ITC.t("blk.cond_unique_message.title"),
    args0: [],
    output: "Condition"
  });

  def("conditions", "cond_emoji_count", {
    message0: ITC.t("blk.cond_emoji_count.title"),
    args0: [
      { type: "field_dropdown", name: "OP",
        options: [["=", "="], ["≠", "!="], [">", ">"], ["<", "<"], ["≥", ">="], ["≤", "<="]] },
      { type: "field_number", name: "COUNT", value: 3, min: 0, precision: 1 }
    ],
    output: "Condition"
  });

  def("conditions", "cond_sentiment", {
    message0: ITC.t("blk.cond_sentiment.title"),
    args0: [{ type: "field_dropdown", name: "LABEL", options: [
      [ITC.t("opt.sentiment.negative"), "negative"],
      [ITC.t("opt.sentiment.positive"), "positive"],
      [ITC.t("opt.sentiment.neutral"), "neutral"]
    ] }],
    output: "Condition"
  });

  def("ai", "cond_ai_judge", {
    message0: ITC.t("blk.cond_ai_judge.title"),
    args0: [
      { type: "field_input", name: "PROMPT", text: "Is this message friendly?", spellcheck: false }
    ],
    message1: ITC.t("blk.cond_ai_judge.expect"),
    args1: [{ type: "field_input", name: "EXPECT", text: "yes", spellcheck: false }],
    message2: ITC.t("blk.cond_ai_judge.options"),
    args2: [{ type: "field_input", name: "OPTIONS", text: "yes, no", spellcheck: false }],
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
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full", "custom"]) }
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
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full", "custom"]) },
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
        options: options("opt.position.", ["center", "top", "bottom", "left", "right", "full", "custom"]) },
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
        options: options("opt.position.", ["top", "center", "bottom", "custom"]) },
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
      { type: "field_input", name: "KEYWORD", text: "join", spellcheck: false },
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
      { type: "field_input", name: "OPTION0", text: "Option A", spellcheck: false },
      { type: "field_input", name: "OPTION1", text: "Option B", spellcheck: false },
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

  def("variables", "act_set_var_random", {
    message0: ITC.t("blk.act_set_var_random.title"),
    args0: [
      { type: "field_input", name: "VAR", text: "roll", spellcheck: false },
      { type: "field_number", name: "MIN", value: 1 },
      { type: "field_number", name: "MAX", value: 6 }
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
    args0: [
      { type: "field_number", name: "PCT0", value: 50, min: 0, max: 100,
        precision: 1 },
      { type: "input_statement", name: "DO0" }
    ],
    message1: ITC.t("blk.act_random_branch.or"),
    args1: [
      { type: "field_number", name: "PCT1", value: 50, min: 0, max: 100,
        precision: 1 },
      { type: "input_statement", name: "DO1" }
    ],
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

  def("advanced", "act_game_command", {
    message0: ITC.t("blk.act_game_command.title"),
    args0: [
      { type: "field_input", name: "NAME", text: "move", spellcheck: false },
      { type: "field_input", name: "ARGS", text: '{"dx": 1, "dy": 0}', spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_canvas_draw", {
    message0: ITC.t("blk.act_canvas_draw.title"),
    args0: [
      { type: "field_dropdown", name: "SHAPE", options: [
        [ITC.t("opt.canvas.pixel"), "pixel"],
        [ITC.t("opt.canvas.rect"), "rect"],
        [ITC.t("opt.canvas.line"), "line"],
        [ITC.t("opt.canvas.text"), "text"]
      ] },
      { type: "field_input", name: "X", text: "40", spellcheck: false },
      { type: "field_input", name: "Y", text: "40", spellcheck: false }
    ],
    message1: ITC.t("blk.act_canvas_draw.size"),
    args1: [
      { type: "field_input", name: "WIDTH", text: "24", spellcheck: false },
      { type: "field_input", name: "HEIGHT", text: "24", spellcheck: false },
      { type: "field_input", name: "SIZE", text: "8", spellcheck: false }
    ],
    message2: ITC.t("blk.act_canvas_draw.style"),
    args2: [
      { type: "field_input", name: "COLOR", text: "#a970ff", spellcheck: false },
      { type: "field_input", name: "TEXT", text: "", spellcheck: false }
    ],
    previousStatement: null,
    nextStatement: null
  });

  def("overlay", "act_canvas_clear", {
    message0: ITC.t("blk.act_canvas_clear.title"),
    args0: [],
    previousStatement: null,
    nextStatement: null
  });

  def("ai", "act_ai_generate", {
    message0: ITC.t("blk.act_ai_generate.title"),
    args0: [{ type: "field_input", name: "PROMPT", text: "Write a short welcome for {name}", spellcheck: false }],
    message1: ITC.t("blk.act_ai_generate.system"),
    args1: [{ type: "field_input", name: "SYSTEM", text: "You are a Twitch chat bot. Reply in one short sentence.", spellcheck: false }],
    message2: ITC.t("blk.act_ai_generate.save"),
    args2: [{ type: "field_input", name: "SAVE", text: "reply", spellcheck: false }],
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

  /* Custom overlay position -------------------------------------------
     Choosing "custom" reveals x/y percentage fields. Both accept
     {placeholders}, so the spot may come from the incoming message. The
     compiler turns them into "custom:40,75" and the overlay understands
     that form. */
  function rebuildPositionFields(block, value) {
    var custom = value === "custom";
    var hasRow = !!block.getInput("XY_ROW");
    if (custom === hasRow) return;
    if (custom) {
      block.appendDummyInput("XY_ROW")
        .appendField(ITC.t("blk.position.x"))
        .appendField(new Blockly.FieldTextInput("50"), "X")
        .appendField(ITC.t("blk.position.y"))
        .appendField(new Blockly.FieldTextInput("50"), "Y");
    } else {
      block.removeInput("XY_ROW");
    }
    if (block.rendered) block.render();
  }

  ["act_play_media", "act_show_image", "act_show_video", "act_show_text"]
    .forEach(function (type) {
      var definition = Blockly.Blocks[type];
      if (!definition || definition.__itcPosition) return;
      var originalInit = definition.init;
      definition.init = function () {
        var block = this;
        originalInit.call(block);
        var field = block.getField("POSITION");
        if (field) {
          field.setValidator(function (value) {
            setTimeout(function () {
              rebuildPositionFields(block, value);
            }, 0);
            return value;
          });
        }
        // Saved workspaces load their fields after init, so wait a tick.
        setTimeout(function () {
          rebuildPositionFields(block, block.getFieldValue("POSITION"));
        }, 0);
      };
      definition.__itcPosition = true;
    });

  /* If / else-if branches ---------------------------------------------
     The block starts with "if … do … else …". Right-clicking it lets the
     user add/remove the else branch and add extra "else if" branches.  The
     shape lives in extraState so it survives saving the workspace, and the
     compiler (itc/studio/compiler.py) understands the same input names. */

  function ifLabel(key) {
    return ITC.t(key).replace(/%1/g, "").trim();
  }

  function detachChild(block, name) {
    var input = block.getInput(name);
    if (!input || !input.connection) return null;
    var child = input.connection.targetBlock();
    if (child) input.connection.disconnect();
    return child;
  }

  function attachChild(block, name, child) {
    if (!child) return;
    var input = block.getInput(name);
    if (input && input.connection && !input.connection.isConnected()) {
      input.connection.connect(child);
    }
  }

  function rebuildIf(block, count, hasElse) {
    count = Math.max(0, count | 0);
    var old = block.elseIfCount_ || 0;
    var saved = [];
    for (var i = 0; i < old; i++) {
      saved.push(detachChild(block, "ELSEIF_DO" + i));
    }
    var elseChild = detachChild(block, "ELSE");

    /* Remove every branch input *and* the little "do" / "else" label input
       that belongs to it.  The old code only removed the statement
       inputs, so a removed else left its label floating in the block and
       every re-add added one more copy of the word. */
    function dropInput(name) {
      if (block.getInput(name)) block.removeInput(name);
    }
    for (var j = old - 1; j >= 0; j--) {
      dropInput("ELSEIF_DO" + j);
      dropInput("ELSEIF_DO_LABEL" + j);
      dropInput("ELSEIF_CONDITION" + j);
    }
    dropInput("ELSE");
    dropInput("ELSE_LABEL");

    for (var k = 0; k < count; k++) {
      block.appendValueInput("ELSEIF_CONDITION" + k)
        .setCheck("Condition")
        .appendField(ifLabel("blk.act_if.elseIf"));
      block.appendDummyInput("ELSEIF_DO_LABEL" + k)
        .appendField(ifLabel("blk.act_if.do"));
      block.appendStatementInput("ELSEIF_DO" + k);
    }
    if (hasElse) {
      block.appendDummyInput("ELSE_LABEL")
        .appendField(ifLabel("blk.act_if.else"));
      block.appendStatementInput("ELSE");
    }

    block.elseIfCount_ = count;
    block.hasElse_ = !!hasElse;
    for (var m = 0; m < Math.min(count, saved.length); m++) {
      attachChild(block, "ELSEIF_DO" + m, saved[m]);
    }
    attachChild(block, "ELSE", elseChild);
    if (block.render) block.render();
  }

  function ifContextMenu(options) {
    var block = this;
    var count = block.elseIfCount_ || 0;
    var hasElse = block.hasElse_ !== false;
    options.push({
      text: ITC.t("menu.if.addElseIf"),
      enabled: true,
      callback: function () { rebuildIf(block, count + 1, hasElse); }
    });
    if (!hasElse) {
      options.push({
        text: ITC.t("menu.if.addElse"),
        enabled: true,
        callback: function () { rebuildIf(block, count, true); }
      });
    } else {
      options.push({
        text: ITC.t("menu.if.removeElse"),
        enabled: true,
        callback: function () { rebuildIf(block, count, false); }
      });
    }
    if (count > 0) {
      options.push({
        text: ITC.t("menu.if.removeElseIf"),
        enabled: true,
        callback: function () { rebuildIf(block, count - 1, hasElse); }
      });
    }
  }

  (function installIfMutator() {
    var definition = Blockly.Blocks["act_if"];
    if (!definition || !definition.init) return;
    /* Build the whole shape ourselves.  The JSON definition ends with an
       "else" label + statement pair; keeping it and then removing only the
       statement input is what produced the ghost label. */
    definition.init = function () {
      this.appendValueInput("CONDITION")
        .setCheck("Condition")
        .appendField(ifLabel("blk.act_if.title"));
      this.appendDummyInput("DO_LABEL")
        .appendField(ifLabel("blk.act_if.do"));
      this.appendStatementInput("DO");
      this.setPreviousStatement(true, null);
      this.setNextStatement(true, null);
      this.setStyle("itc_control");
      this.setTooltip(ITC.t("tip.act_if"));
      this.helpUrl = "";
      this.elseIfCount_ = 0;
      this.hasElse_ = true;
      this.customContextMenu = ifContextMenu;
      rebuildIf(this, 0, true);
    };
    definition.saveExtraState = function () {
      return { elseIfCount: this.elseIfCount_ || 0,
               hasElse: this.hasElse_ !== false };
    };
    definition.loadExtraState = function (state) {
      if (typeof state === "string") {
        try { state = JSON.parse(state); } catch (e) { state = {}; }
      }
      state = state || {};
      this.elseIfCount_ = Math.max(0, state.elseIfCount | 0);
      this.hasElse_ = state.hasElse !== false;
      rebuildIf(this, this.elseIfCount_, this.hasElse_);
    };
  })();

  /* Random percentage branches -----------------------------------------
     Two branches by default (50% / 50%).  Right-click to add or remove a
     branch; each branch keeps its own percentage.  Percentages are
     relative, so 20 and 30 behave like 40% and 60%. */

  function rebuildRandom(block, count) {
    count = Math.max(2, count | 0);
    var old = block.branchCount_ || 2;
    var saved = [];
    var percentages = [];
    for (var i = 0; i < old; i++) {
      saved.push(detachChild(block, "DO" + i));
      var value = 50;
      try {
        if (block.getField("PCT" + i)) value = block.getFieldValue("PCT" + i);
      } catch (e) { value = 50; }
      percentages.push(value);
    }
    for (var j = old - 1; j >= 0; j--) {
      if (block.getInput("DO" + j)) block.removeInput("DO" + j);
      if (block.getInput("PCT_LABEL" + j)) block.removeInput("PCT_LABEL" + j);
    }
    for (var k = 0; k < count; k++) {
      var label = block.appendDummyInput("PCT_LABEL" + k)
        .appendField(ifLabel(k === 0 ? "blk.act_random_branch.title"
                                     : "blk.act_random_branch.or"));
      var current = k < percentages.length ? percentages[k] : 50;
      label.appendField(new Blockly.FieldNumber(
        current, 0, 100, 1), "PCT" + k);
      label.appendField("%");
      block.appendStatementInput("DO" + k);
    }
    block.branchCount_ = count;
    for (var m = 0; m < Math.min(count, saved.length); m++) {
      attachChild(block, "DO" + m, saved[m]);
    }
    if (block.render) block.render();
  }

  function randomContextMenu(options) {
    var block = this;
    var count = block.branchCount_ || 2;
    options.push({
      text: ITC.t("menu.if.addBranch"),
      enabled: count < 10,
      callback: function () { rebuildRandom(block, count + 1); }
    });
    options.push({
      text: ITC.t("menu.if.removeBranch"),
      enabled: count > 2,
      callback: function () { rebuildRandom(block, count - 1); }
    });
  }

  (function installRandomMutator() {
    var definition = Blockly.Blocks["act_random_branch"];
    if (!definition || !definition.init) return;
    definition.init = function () {
      this.setPreviousStatement(true, null);
      this.setNextStatement(true, null);
      this.setStyle("itc_control");
      this.setTooltip(ITC.t("tip.act_random_branch"));
      this.helpUrl = "";
      this.branchCount_ = 2;
      this.customContextMenu = randomContextMenu;
      rebuildRandom(this, 2);
    };
    definition.saveExtraState = function () {
      return { branchCount: this.branchCount_ || 2 };
    };
    definition.loadExtraState = function (state) {
      if (typeof state === "string") {
        try { state = JSON.parse(state); } catch (e) { state = {}; }
      }
      state = state || {};
      this.branchCount_ = Math.max(2, state.branchCount | 0);
      rebuildRandom(this, this.branchCount_);
    };
  })();

  /* Poll options -------------------------------------------------------
     One text field per option instead of a single "A | B" line. */

  function rebuildPoll(block, count) {
    count = Math.max(2, Math.min(8, count | 0));
    var old = block.optionCount_ || 2;
    var values = [];
    for (var i = 0; i < old; i++) {
      var text = i === 0 ? "Option A" : (i === 1 ? "Option B" : "");
      try {
        if (block.getField("OPTION" + i)) {
          text = block.getFieldValue("OPTION" + i);
        }
      } catch (e) { /* keep default */ }
      values.push(text);
    }
    for (var j = old - 1; j >= 0; j--) {
      if (block.getInput("OPT_LABEL" + j)) block.removeInput("OPT_LABEL" + j);
    }
    for (var k = 0; k < count; k++) {
      var row = block.appendDummyInput("OPT_LABEL" + k)
        .appendField(ifLabel(k === 0 ? "blk.act_poll_start.options"
                                     : "blk.act_poll_start.option"));
      row.appendField(new Blockly.FieldTextInput(
        k < values.length ? values[k] : ""), "OPTION" + k);
    }
    block.optionCount_ = count;
    if (block.render) block.render();
  }

  function pollContextMenu(options) {
    var block = this;
    var count = block.optionCount_ || 2;
    options.push({
      text: ITC.t("menu.poll.addOption"),
      enabled: count < 8,
      callback: function () { rebuildPoll(block, count + 1); }
    });
    options.push({
      text: ITC.t("menu.poll.removeOption"),
      enabled: count > 2,
      callback: function () { rebuildPoll(block, count - 1); }
    });
  }

  (function installPollMutator() {
    var definition = Blockly.Blocks["act_poll_start"];
    if (!definition || !definition.init) return;
    definition.init = function () {
      this.appendDummyInput("Q_ROW")
        .appendField(ifLabel("blk.act_poll_start.question"))
        .appendField(new Blockly.FieldTextInput("Which game next?"), "QUESTION")
        .appendField(ifLabel("blk.act_poll_start.duration"))
        .appendField(new Blockly.FieldNumber(120, 0, 86400, 1), "DURATION")
        .appendField(ifLabel("blk.act_poll_start.seconds"));
      this.optionCount_ = 2;
      this.customContextMenu = pollContextMenu;
      rebuildPoll(this, 2);
      this.setPreviousStatement(true, null);
      this.setNextStatement(true, null);
      this.setStyle("itc_games");
      this.setTooltip(ITC.t("tip.act_poll_start"));
      this.helpUrl = "";
    };
    definition.saveExtraState = function () {
      return { optionCount: this.optionCount_ || 2 };
    };
    definition.loadExtraState = function (state) {
      if (typeof state === "string") {
        try { state = JSON.parse(state); } catch (e) { state = {}; }
      }
      state = state || {};
      this.optionCount_ = Math.max(2, Math.min(8, state.optionCount | 0));
      rebuildPoll(this, this.optionCount_);
    };
  })();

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

  ITC.choicesFrom = function (list) {
    list = list || [];
    if (!list.length) return [[ITC.t("blk.act_call_function.none"), ""]];
    return list.map(function (fn) { return [fn.signature, fn.name]; });
  };

  /* Each workspace (the editor, a read-only example preview) has its own
     function blocks, so the choices must come from the workspace the call
     block lives in, not from one global list. */
  ITC.functionChoicesFor = function (workspace) {
    return ITC.choicesFrom(ITC.readFunctions(workspace));
  };

  ITC.functionChoices = function () {
    return ITC.choicesFrom(ITC.functions);
  };

  function updateCallHint(block) {
    if (!block || block.type !== "act_call_function") return;
    var hint = block.getField("PARAMS_HINT");
    if (!hint) return;
    var name = "";
    try { name = String(block.getFieldValue("FUNC") || ""); } catch (e) { name = ""; }
    var list = ITC.readFunctions(block.workspace) || [];
    var info = null;
    list.forEach(function (fn) {
      if (!info && fn.name === name) info = fn;
    });
    hint.setValue(info && info.params.length
      ? info.params.join(", ") : "");
    // The dropdown was created before the workspace finished loading, so its
    // cached labels may still say "no functions yet".  Regenerate options from
    // this workspace and re-apply the current name now that its function
    // blocks exist.
    var field = block.getField("FUNC");
    if (field) {
      field.menuGenerator_ = function () {
        return ITC.functionChoicesFor(block.workspace);
      };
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
      var dropdown = new Blockly.FieldDropdown(function () {
        return ITC.functionChoicesFor(block.workspace);
      });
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
      "cond_said_word", "cond_event_game", "cond_viewer_count", "cond_on_sub",
      "cond_on_raid", "cond_on_cheer", "cond_unique_message",
      "cond_emoji_count", "cond_sentiment", "cond_and",
      "cond_or", "cond_not"]],
    ["chat", ["act_send_chat", "act_reply", "act_announce", "act_shoutout"]],
    ["moderation", ["act_delete_message", "act_timeout_author", "act_ban_author",
      "act_timeout_user", "act_ban_user", "act_unban_user"]],
    ["overlay", ["act_play_media", "act_show_image", "act_show_video", "act_show_text",
      "act_show_alert", "act_speak", "act_clear_overlay", "act_clear_media",
      "act_canvas_draw", "act_canvas_clear"]],
    ["obs", ["act_obs_scene", "act_obs_source", "act_obs_text", "act_obs_stop",
      "act_obs_request"]],
    ["games", ["act_raffle_start", "act_raffle_draw", "act_raffle_cancel",
      "act_poll_start", "act_poll_end"]],
    ["variables", ["act_set_var", "act_set_var_random", "act_change_var", "act_dict_set",
      "act_dict_default", "act_dict_change", "act_dict_delete", "act_dict_clear"]],
    ["control", ["act_if", "act_repeat", "act_random_branch"]],
    ["ai", ["cond_ai_judge", "act_ai_generate"]],
    ["advanced", ["act_wait", "act_log", "act_http", "act_game_command",
      "act_print_code"]]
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

  /* Variable names used in the workspace.  Each one gets its own prefilled
     set/change blocks in the Variables category, so creating a variable also
     creates a block you can drag back in and edit by name. */
  ITC.readVariables = function (workspace) {
    var names = [];
    var seen = {};
    function add(name) {
      name = String(name || "").trim();
      if (!name || seen[name]) return;
      seen[name] = true;
      names.push(name);
    }
    if (workspace && workspace.getAllBlocks) {
      workspace.getAllBlocks(false).forEach(function (block) {
        if (block.type !== "act_set_var" && block.type !== "act_change_var") return;
        var field = block.getField("VAR");
        if (field) add(field.getValue());
      });
    }
    names.sort(function (a, b) { return a.localeCompare(b); });
    return names;
  };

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
      if (cat === "variables") {
        var variableNames = ITC.readVariables(window.__itcWorkspace);
        if (variableNames.length) {
          blocks.push({ kind: "sep" });
          variableNames.forEach(function (name) {
            blocks.push({
              kind: "block",
              type: "act_set_var",
              fields: { VAR: name, VALUE: "0" }
            });
            blocks.push({
              kind: "block",
              type: "act_change_var",
              fields: { VAR: name, AMOUNT: "1" }
            });
          });
        }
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
