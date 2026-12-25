/* Freezer Map card. Plain web component: no build step, no dependencies. */

const SIZES = [
  { id: "small", label: "Klein", points: 1 },
  { id: "medium", label: "Medium", points: 2 },
  { id: "large", label: "Groot", points: 4 },
];
const SIZE = Object.fromEntries(SIZES.map((size) => [size.id, size]));
const WARN_DAYS = 7;

/* Keep in step with UNITS in const.py. "start" is what a new item begins with. */
const UNITS = [
  { id: "portion", label: "Porties", suffix: "", step: 1, start: 1, max: 999, decimals: 0 },
  { id: "piece", label: "Stuks", suffix: "st.", step: 1, start: 1, max: 999, decimals: 0 },
  { id: "g", label: "g", suffix: "g", step: 100, start: 500, max: 99999, decimals: 0, measured: true },
  { id: "kg", label: "kg", suffix: "kg", step: 0.5, start: 1, max: 999, decimals: 3, measured: true },
  { id: "ml", label: "ml", suffix: "ml", step: 100, start: 500, max: 99999, decimals: 0, measured: true },
  { id: "l", label: "l", suffix: "l", step: 0.5, start: 1, max: 999, decimals: 3, measured: true },
];
const UNIT = Object.fromEntries(UNITS.map((unit) => [unit.id, unit]));

/* ---------- helpers ---------- */

/** Create an element. Text always goes in as text, never as HTML. */
function h(tag, props = {}, ...children) {
  const el = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (key.startsWith("on")) el.addEventListener(key.slice(2), value);
    else if (key === "class") el.className = value;
    else if (key === "value") el.value = value;
    else if (key === "style") el.style.cssText = value;
    else el.setAttribute(key, value === true ? "" : value);
  }
  el.append(...children.flat().filter((c) => c !== null && c !== undefined && c !== false));
  return el;
}

const icon = (name) => h("ha-icon", { icon: `mdi:${name}`, "aria-hidden": "true" });

const isoDate = (date) =>
  [
    date.getFullYear(),
    String(date.getMonth() + 1).padStart(2, "0"),
    String(date.getDate()).padStart(2, "0"),
  ].join("-");

const formatNumber = (value) => String(value).replace(".", ",");

const formatQuantity = (value, unit) => `${formatNumber(value)} ${UNIT[unit].suffix}`.trim();

/** Parse "1,5" or "1.5"; null when it does not suit the unit. */
function parseQuantity(text, unit) {
  const clean = String(text).trim().replace(",", ".");
  if (!/^\d+(\.\d+)?$/.test(clean)) return null;
  const value = Number(clean);
  const { max, decimals } = UNIT[unit];
  return value > 0 && value <= max && Number(value.toFixed(decimals)) === value ? value : null;
}

const quantityError = (unit) =>
  UNIT[unit].decimals ? `Vul een aantal in tot ${UNIT[unit].max}, bijvoorbeeld 1,5.` : `Vul een geheel getal in van 1 tot ${UNIT[unit].max}.`;

/** Red from WARN_DAYS before the expiry date onwards. */
function isUrgent(expiry) {
  if (!expiry) return false;
  const limit = new Date();
  limit.setDate(limit.getDate() + WARN_DAYS);
  return expiry <= isoDate(limit);
}

function formatDate(expiry) {
  const [year, month, day] = expiry.split("-").map(Number);
  return new Date(year, month - 1, day).toLocaleDateString("nl-BE", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

/** Return the digits when this is a valid EAN/UPC/GTIN code, else null. */
function parseBarcode(value) {
  const code = String(value ?? "").replace(/\s+/g, "");
  if (!/^(\d{8}|\d{12,14})$/.test(code)) return null;
  const digits = [...code].map(Number);
  const check = digits.pop();
  const sum = digits.reverse().reduce((acc, d, i) => acc + d * (i % 2 ? 1 : 3), 0);
  return (10 - (sum % 10)) % 10 === check ? code : null;
}

const byExpiry = (a, b) =>
  (a.expiry ?? "9999").localeCompare(b.expiry ?? "9999") || a.title.localeCompare(b.title, "nl");

/* ---------- scanner of the Home Assistant app ---------- */

let scanning = false;

const hasScanner = (hass) => Boolean(hass?.auth?.external?.config?.hasBarCodeScanner);

/**
 * Scan with the native scanner of the companion app.
 *
 * Home Assistant offers no public way for custom cards to receive the result,
 * so window.externalBus (which the app calls) is wrapped for as long as the
 * scanner is open. Every other message goes straight to the original.
 *
 * Resolves to { code }, { manual: true } or { canceled: true }.
 */
function scanBarcode(hass, title) {
  const bus = hass.auth.external;
  const original = window.externalBus;
  if (scanning) return Promise.resolve({ canceled: true });
  if (typeof original !== "function") return Promise.resolve({ manual: true });
  scanning = true;

  return new Promise((resolve) => {
    let done = false;
    const finish = (result) => {
      done = true;
      scanning = false;
      if (window.externalBus === handler) window.externalBus = original;
      resolve(result);
    };
    const handler = (msg) => {
      const ours = msg?.type === "command" && String(msg.command).startsWith("bar_code/");
      if (done || !ours) return original(msg);
      bus.fireMessage({ id: msg.id, type: "result", success: true, result: null });
      if (msg.command === "bar_code/aborted") {
        finish(msg.payload?.reason === "alternative_options" ? { manual: true } : { canceled: true });
      } else if (msg.command === "bar_code/scan_result") {
        const code = parseBarcode(msg.payload?.rawValue);
        if (code) {
          bus.fireMessage({ type: "bar_code/close" });
          finish({ code });
        } else {
          bus.fireMessage({
            type: "bar_code/notify",
            payload: { message: "Dit is geen productbarcode. Probeer een andere." },
          });
        }
      }
      return undefined;
    };
    window.externalBus = handler;
    try {
      bus.fireMessage({
        type: "bar_code/scan",
        payload: {
          title,
          description: "Richt de camera op de barcode.",
          alternative_option_label: "Barcode intypen",
        },
      });
    } catch (err) {
      console.error("freezer-map: scanner failed", err);
      finish({ manual: true });
    }
  });
}

/* ---------- styles ---------- */

const STYLES = `
:host { display: block; --ice: var(--freezer-map-color, var(--primary-color, #0288a8));
  --line: var(--divider-color, #d9dee2); --muted: var(--secondary-text-color, #5f6b73);
  --red: var(--error-color, #c62828); --bg: var(--card-background-color, #fff);
  --soft: color-mix(in srgb, var(--ice) 10%, var(--bg)); }
* { box-sizing: border-box; }
ha-card { display: block; padding: 16px; color: var(--primary-text-color, #1b2327); }
button, input { font: inherit; color: inherit; }
button { cursor: pointer; -webkit-tap-highlight-color: transparent; touch-action: manipulation; }
button:disabled { opacity: .45; cursor: default; }
:focus-visible { outline: 2px solid var(--ice); outline-offset: 2px; }
header { display: flex; align-items: center; gap: 8px; margin-bottom: 12px; }
h2 { flex: 1; min-width: 0; margin: 0; font-size: 1.25rem; font-weight: 500; overflow-wrap: anywhere; }
.icon { width: 44px; height: 44px; flex: none; display: grid; place-items: center; padding: 0;
  border: 0; border-radius: 50%; background: none; }
.icon:hover { background: var(--soft); }
.tabs, .seg { display: flex; gap: 4px; padding: 4px; border-radius: 12px; background: var(--soft); }
.tabs { margin-bottom: 16px; }
.tabs button, .seg button { flex: 1; min-width: 0; min-height: 40px; padding: 4px 8px; border: 0; border-radius: 9px; background: none; }
.tabs [aria-pressed=true], .seg [aria-pressed=true] { background: var(--ice); color: var(--text-primary-color, #fff); }

.map { display: grid; grid-template-columns: 1.35fr 1fr; gap: 8px; }
.unit { display: flex; flex-direction: column; gap: 8px; padding: 8px; border: 2px solid var(--line); border-radius: 14px; }
.unit .rest { flex: 1; display: grid; place-items: center; color: var(--muted); font-size: .85rem;
  border-top: 2px solid var(--line); margin: 0 -8px -8px; }
.drawer { display: flex; flex-direction: column; gap: 8px; width: 100%; min-height: 84px; padding: 8px; text-align: left;
  border: 0; border-radius: 8px; background: var(--soft); }
.drawer:hover { background: color-mix(in srgb, var(--ice) 17%, var(--bg)); }
.drawer strong { font-size: .9rem; font-weight: 500; overflow-wrap: anywhere; hyphens: auto; }
.level { display: flex; gap: 2px; height: 14px; margin-top: auto; border-radius: 4px; overflow: hidden;
  background: color-mix(in srgb, var(--ice) 18%, var(--bg)); }
.level i { min-width: 0; background: var(--ice); }
.level .free { background: none; }
.small { color: var(--muted); font-size: .85rem; font-variant-numeric: tabular-nums; }
.gauge { margin: -4px 0 12px; }
.gauge .level { margin: 0 0 4px; }

ul { list-style: none; margin: 0; padding: 0; }
li { display: flex; align-items: center; gap: 8px; padding: 6px 0; border-bottom: 1px solid var(--line); }
li:last-child { border-bottom: 0; }
.item { flex: 1; min-width: 0; min-height: 48px; padding: 4px 0; border: 0; background: none; text-align: left; }
.item span { display: block; overflow-wrap: anywhere; }
.urgent { color: var(--red); font-weight: 600; }
.count { display: flex; align-items: center; }
.count output { min-width: 2.2ch; padding: 0 5px; white-space: nowrap; text-align: center; font-weight: 500; font-variant-numeric: tabular-nums; }
.round { width: 44px; height: 44px; padding: 0; display: grid; place-items: center; border: 1px solid var(--line); border-radius: 50%; background: none; }
.round:hover { background: var(--soft); }
.empty { padding: 28px 8px; text-align: center; color: var(--muted); }

.actions { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; margin-top: 16px; }
.btn { display: flex; align-items: center; justify-content: center; gap: 8px; min-height: 48px; padding: 8px 12px;
  border: 1px solid var(--line); border-radius: 12px; background: none; }
.btn:hover { background: var(--soft); }
.btn.main { background: var(--ice); border-color: var(--ice); color: var(--text-primary-color, #fff); }
.btn.danger { color: var(--red); }
.wide { grid-column: 1 / -1; }

input { width: 100%; min-height: 48px; padding: 8px 12px; font-size: 16px; border: 1px solid var(--line); border-radius: 10px;
  background: var(--bg); }
dialog { width: min(480px, calc(100vw - 16px)); max-height: calc(100dvh - 32px); overflow: auto; padding: 16px; border: 0;
  border-radius: 18px; background: var(--bg); color: var(--primary-text-color, #1b2327); }
dialog::backdrop { background: rgb(0 0 0 / .5); }
form { display: grid; gap: 14px; }
form header { margin: 0; }
fieldset { min-width: 0; margin: 0; padding: 0; border: 0; }
legend, label > span { display: block; padding: 0; margin-bottom: 6px; font-size: .9rem; color: var(--muted); }
.chips { display: flex; flex-wrap: wrap; gap: 6px; }
.chips button { min-height: 40px; padding: 4px 14px; border: 1px solid var(--line); border-radius: 20px; background: none; }
.chips [aria-pressed=true] { background: var(--ice); border-color: var(--ice); color: var(--text-primary-color, #fff); }
.row { display: flex; gap: 8px; align-items: center; }
.row > input { flex: 1; min-width: 0; }
.qty input { flex: 0 0 96px; text-align: center; }
.units { margin-top: 8px; }
.units button { flex: 1 1 auto; padding: 4px 6px; }
.note { margin: 0; padding: 10px 12px; border-radius: 10px; background: var(--soft); font-size: .9rem; }
.error { margin: 0; color: var(--red); }
.error:empty { display: none; }
.cap { display: grid; grid-template-columns: 1fr 96px; gap: 8px; }
.toast { position: sticky; bottom: 8px; z-index: 1; display: flex; align-items: center; gap: 12px; margin-top: 12px; padding: 6px 6px 6px 16px;
  min-height: 48px; border-radius: 12px; background: var(--primary-text-color, #1b2327); color: var(--bg); }
.toast span { flex: 1; min-width: 0; overflow-wrap: anywhere; }
.toast button { min-height: 40px; padding: 4px 12px; border: 0; background: none; font-weight: 600; text-decoration: underline; }
[hidden] { display: none !important; }
`;

/* ---------- card ---------- */

class FreezerMapCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._data = null;
    this._error = null;
    this._view = "map"; // "map", "list" or a compartment id
    this._query = "";
    this._body = h("div");
    this._toast = h("div", { class: "toast", role: "status", hidden: true });
    this._dialog = h("dialog", {
      onclick: (ev) => ev.target === this._dialog && this._dialog.close(),
      onclose: () => {
        // This event arrives late: the next dialog may be open already.
        if (this._dialog.open) return;
        this._dialog.replaceChildren();
        const closed = this._onDialogClosed;
        this._onDialogClosed = null;
        closed?.();
      },
    });
    this.shadowRoot.append(
      h("style", {}, STYLES),
      h("ha-card", { lang: "nl" }, this._body, this._toast),
      this._dialog
    );
  }

  static getStubConfig() {
    return {};
  }

  setConfig(config) {
    this._config = config;
    this._render();
  }

  getCardSize() {
    return 7;
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6 };
  }

  set hass(hass) {
    this._hass = hass;
    this._subscribe();
  }

  connectedCallback() {
    this._subscribe();
  }

  disconnectedCallback() {
    this._unsubscribe();
    clearTimeout(this._toastTimer);
    this._toast.hidden = true;
  }

  async _subscribe() {
    if (this._subscription || !this._hass || !this.isConnected) return;
    const subscription = this._hass.connection.subscribeMessage(
      (data) => {
        this._data = data;
        this._error = null;
        this._render();
      },
      { type: "freezer_map/subscribe" }
    );
    this._subscription = subscription;
    try {
      await subscription;
    } catch (err) {
      console.error("freezer-map: subscribe failed", err);
      if (this._subscription !== subscription) return;
      this._error = "De diepvriesinventaris is niet geladen. Controleer Freezer Map bij Apparaten en diensten.";
      this._render();
    }
  }

  _unsubscribe() {
    const subscription = this._subscription;
    this._subscription = null;
    subscription?.then((unsubscribe) => unsubscribe()).catch(() => {});
  }

  _call(type, data = {}) {
    return this._hass.callWS({ type: `freezer_map/${type}`, ...data });
  }

  /** Run an action from a button; show a failure instead of losing it. */
  async _try(action) {
    try {
      return await action();
    } catch (err) {
      console.error("freezer-map:", err);
      this._showToast(this._message(err));
      return undefined;
    }
  }

  _message(err) {
    if (err?.code === "not_found") return "Dit item bestaat niet meer.";
    if (err?.code === "limit_reached") return "Het maximum is bereikt.";
    if (err?.code === "invalid_quantity") return "Controleer het aantal.";
    if (err?.code === "invalid_format") return "Controleer de ingevulde gegevens.";
    return "Dat is niet gelukt. Controleer de verbinding en probeer opnieuw.";
  }

  /* ----- views ----- */

  _render() {
    const focused = this.shadowRoot.activeElement;
    const key = focused?.dataset?.key;
    const caret = focused?.selectionStart;
    this._body.replaceChildren(...this._content());
    if (!key) return;
    const target = this._body.querySelector(`[data-key="${CSS.escape(key)}"]`);
    target?.focus({ preventScroll: true });
    if (target?.type === "search" && caret !== undefined) target.setSelectionRange(caret, caret);
  }

  _content() {
    if (this._error) return [h("p", { class: "empty", role: "alert" }, this._error)];
    if (!this._data) return [h("p", { class: "empty" }, "Laden…")];
    const comp = this._data.compartments.find((c) => c.id === this._view);
    if (comp) return [...this._compartment(comp), this._actions()];
    return [
      h(
        "header",
        {},
        h("h2", {}, this._config?.title || "Diepvries"),
        this._hass.user?.is_admin &&
          h("button", { class: "icon", "aria-label": "Vakken instellen", onclick: () => this._openSettings() }, icon("cog"))
      ),
      h(
        "div",
        { class: "tabs" },
        this._tab("map", "Vakken"),
        this._tab("list", "Inventaris")
      ),
      this._view === "list" ? this._inventory() : this._map(),
      this._actions(),
    ];
  }

  _go(view) {
    this._view = view;
    this._render();
  }

  _tab(view, label) {
    return h(
      "button",
      { "data-key": `tab-${view}`, "aria-pressed": String(this._view === view), onclick: () => this._go(view) },
      label
    );
  }

  _map() {
    const drawers = (kind) =>
      this._data.compartments
        .filter((comp) => comp.kind === kind)
        .map((comp) =>
          h(
            "button",
            { class: "drawer", "data-key": `comp-${comp.id}`, onclick: () => this._go(comp.id) },
            h("strong", {}, comp.name),
            this._level(comp),
            this._usage(comp)
          )
        );
    return h(
      "div",
      { class: "map" },
      h("div", { class: "unit" }, drawers("freezer")),
      h("div", { class: "unit" }, drawers("fridge"), h("div", { class: "rest" }, "Koelkast"))
    );
  }

  /** One segment per item, as wide as the room it takes. */
  _level(comp) {
    const free = Math.max(0, comp.capacity - comp.used);
    return h(
      "div",
      { class: "level", "aria-hidden": "true" },
      this._itemsIn(comp.id).map((item) =>
        h("i", { style: `flex: ${item.points} 1 0` })
      ),
      free > 0 && h("i", { class: "free", style: `flex: ${free} 1 0` })
    );
  }

  _usage(comp) {
    return h("span", { class: "small" }, `${comp.percent}% ${comp.percent > 100 ? "overvol" : "bezet"}`);
  }

  _itemsIn(id) {
    return this._data.items.filter((item) => item.compartment === id).sort(byExpiry);
  }

  _compartment(comp) {
    const items = this._itemsIn(comp.id);
    return [
      h(
        "header",
        {},
        h("button", { class: "icon", "aria-label": "Terug", onclick: () => this._go("map") }, icon("arrow-left")),
        h("h2", {}, comp.name)
      ),
      h("div", { class: "gauge" }, this._level(comp), this._usage(comp)),
      items.length
        ? h("ul", {}, items.map((item) => this._row(item)))
        : h("p", { class: "empty" }, "Dit vak is leeg."),
    ];
  }

  _inventory() {
    const results = h("div");
    const fill = () => {
      const query = this._query.trim().toLocaleLowerCase("nl");
      const items = this._data.items
        .filter((item) => item.title.toLocaleLowerCase("nl").includes(query))
        .sort(byExpiry);
      results.replaceChildren(
        items.length
          ? h("ul", {}, items.map((item) => this._row(item, true)))
          : h("p", { class: "empty" }, query ? "Niets gevonden." : "Er zit nog niets in de diepvries.")
      );
    };
    fill();
    return h(
      "div",
      {},
      h("input", {
        type: "search",
        "data-key": "search",
        placeholder: "Zoeken",
        "aria-label": "Zoeken in de inventaris",
        value: this._query,
        oninput: (ev) => {
          this._query = ev.target.value;
          fill();
        },
      }),
      results
    );
  }

  _row(item, showCompartment = false) {
    const comp = this._data.compartments.find((c) => c.id === item.compartment);
    return h(
      "li",
      {},
      h(
        "button",
        { class: "item", "data-key": `edit-${item.id}`, onclick: () => this._openItem({ item }) },
        h("span", {}, item.title),
        h(
          "span",
          { class: "small" },
          item.expiry
            ? h("time", { class: isUrgent(item.expiry) ? "urgent" : "" }, formatDate(item.expiry))
            : "Geen datum",
          !UNIT[item.unit].measured && ` · ${SIZE[item.size].label}`,
          showCompartment && ` · ${comp?.name}`
        )
      ),
      h(
        "div",
        { class: "count" },
        h(
          "button",
          { class: "round", "data-key": `minus-${item.id}`, "aria-label": `Minder ${item.title}`, onclick: () => this._adjust(item, -1) },
          icon("minus")
        ),
        h("output", {}, formatQuantity(item.quantity, item.unit)),
        h(
          "button",
          {
            class: "round",
            "data-key": `plus-${item.id}`,
            "aria-label": `Meer ${item.title}`,
            disabled: item.quantity + UNIT[item.unit].step > UNIT[item.unit].max,
            onclick: () => this._adjust(item, 1),
          },
          icon("plus")
        )
      )
    );
  }

  _actions() {
    return h(
      "div",
      { class: "actions" },
      h("button", { class: "btn main", "data-key": "scan-in", onclick: () => this._scanIn() }, icon("barcode-scan"), "Insteken"),
      h("button", { class: "btn", "data-key": "scan-out", onclick: () => this._scanOut() }, icon("barcode-scan"), "Uithalen"),
      h("button", { class: "btn wide", "data-key": "manual", onclick: () => this._openItem({}) }, icon("pencil-plus"), "Zonder barcode toevoegen")
    );
  }

  /* ----- actions ----- */

  _showToast(text, undo) {
    clearTimeout(this._toastTimer);
    const hide = () => {
      this._toast.hidden = true;
    };
    this._toast.replaceChildren(
      h("span", {}, text),
      undo
        ? h("button", { onclick: () => { hide(); this._try(undo); } }, "Ongedaan maken")
        : ""
    );
    this._toast.hidden = false;
    this._toastTimer = setTimeout(hide, 8000);
  }

  _adjust(item, delta) {
    return this._try(async () => {
      const result = await this._call("item/adjust", { item_id: item.id, delta });
      if (result.removed) this._showRemoved(result.item);
    });
  }

  _showRemoved(item) {
    this._showToast(`${item.title} is verwijderd.`, () => this._call("item/restore", { item_id: item.id }));
  }

  /** Resolve to a barcode, or null when the user gives up. */
  async _getBarcode(title) {
    if (hasScanner(this._hass)) {
      const result = await scanBarcode(this._hass, title);
      if (result.canceled) return null;
      if (result.code) return result.code;
    }
    return this._askBarcode(title);
  }

  async _scanIn() {
    const barcode = await this._getBarcode("Insteken");
    if (!barcode) return;
    this._showToast("Product opzoeken…");
    let product;
    try {
      product = await this._call("lookup", { barcode });
    } catch (err) {
      console.error("freezer-map: lookup failed", err);
      product = { barcode, status: "unavailable" };
    }
    this._toast.hidden = true;
    this._openItem({ product });
  }

  async _scanOut() {
    const barcode = await this._getBarcode("Uithalen");
    if (!barcode) return;
    await this._try(async () => {
      const result = await this._call("take_out", { barcode });
      if (!result.item) this._showToast("Dit product zit niet in de diepvries.");
      else if (result.ask_amount) this._askAmount(result.item);
      else this._showTaken(result, 1);
    });
  }

  _showTaken({ item, removed }, amount) {
    if (removed) {
      this._showToast(`Laatste ${item.title} uitgehaald.`, () => this._call("item/restore", { item_id: item.id }));
    } else {
      this._showToast(`${item.title} uitgehaald, nog ${formatQuantity(item.quantity, item.unit)} over.`, () =>
        this._call("item/adjust", { item_id: item.id, amount })
      );
    }
  }

  /** Ask how much was taken of something kept by weight or volume. */
  _askAmount(item) {
    const input = h("input", { inputmode: "decimal", autocomplete: "off", value: formatNumber(item.quantity) });
    this._openDialog(
      "Uithalen",
      async () => {
        const amount = parseQuantity(input.value, item.unit);
        if (amount === null) return quantityError(item.unit);
        this._showTaken(await this._call("item/adjust", { item_id: item.id, amount: -amount }), amount);
        return null;
      },
      h("p", { class: "note" }, `${item.title}: ${formatQuantity(item.quantity, item.unit)} in de diepvries.`),
      h("label", {}, h("span", {}, `Hoeveel ${UNIT[item.unit].label} haal je eruit?`), input),
      h("button", { type: "submit", class: "btn main" }, "Uithalen")
    );
    input.select();
  }

  /* ----- dialogs ----- */

  _openDialog(title, onsubmit, ...content) {
    const error = h("p", { class: "error", role: "alert" });
    const form = h(
      "form",
      {
        novalidate: true,
        onsubmit: async (ev) => {
          ev.preventDefault();
          const submit = form.querySelector("[type=submit]");
          if (submit.disabled) return;
          submit.disabled = true;
          error.textContent = "";
          try {
            const problem = await onsubmit();
            if (problem) error.textContent = problem;
            else if (form.isConnected) this._dialog.close();
          } catch (err) {
            console.error("freezer-map:", err);
            error.textContent = this._message(err);
          }
          submit.disabled = false;
        },
      },
      h(
        "header",
        {},
        h("h2", { id: "dialog-title" }, title),
        h("button", { type: "button", class: "icon", "aria-label": "Sluiten", onclick: () => this._dialog.close() }, icon("close"))
      ),
      ...content.slice(0, -1),
      error,
      content.at(-1)
    );
    this._onDialogClosed = null;
    this._dialog.setAttribute("aria-labelledby", "dialog-title");
    this._dialog.replaceChildren(form);
    if (!this._dialog.open) this._dialog.showModal();
  }

  _askBarcode(title) {
    return new Promise((resolve) => {
      let result = null;
      const input = h("input", { inputmode: "numeric", autocomplete: "off", maxlength: 20 });
      this._openDialog(
        title,
        () => {
          result = parseBarcode(input.value);
          return result ? null : "Dit is geen geldige barcode. Controleer de cijfers.";
        },
        !hasScanner(this._hass) &&
          h("p", { class: "note" }, "Scannen met de camera werkt in de Home Assistant-app op je gsm. Hier kun je de cijfers intypen."),
        h("label", {}, h("span", {}, "Barcode"), input),
        h("button", { type: "submit", class: "btn main" }, "Verder")
      );
      input.focus();
      this._onDialogClosed = () => resolve(result);
    });
  }

  /** Buttons of which exactly one is chosen. */
  _choice(cls, options, value, onchange) {
    const buttons = options.map(({ id, label }) =>
      h(
        "button",
        {
          type: "button",
          "aria-pressed": String(id === value),
          onclick: () => {
            buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(options[i].id === id)));
            onchange(id);
          },
        },
        label
      )
    );
    const el = h("div", { class: cls }, buttons);
    el.select = (id) => buttons[options.findIndex((o) => o.id === id)]?.click();
    return el;
  }

  /** Add an item (optionally from a scanned product) or edit one. */
  _openItem({ item, product }) {
    const inView = this._data.compartments.some((c) => c.id === this._view) ? this._view : null;
    let compartment = item?.compartment ?? inView ?? this._lastCompartment ?? this._data.compartments[0].id;
    let size = item?.size ?? product?.size ?? "medium";
    let sizeTouched = Boolean(item || product?.size);
    let unit = item?.unit ?? product?.unit ?? "portion";
    let unitTouched = Boolean(item || product?.unit);
    let quantityTouched = Boolean(item);

    const sizes = this._choice("seg", SIZES, size, (id) => {
      size = id;
    });
    sizes.addEventListener("pointerdown", () => {
      sizeTouched = true;
    });
    const title = h("input", {
      maxlength: 120,
      autocomplete: "off",
      list: "recent",
      value: item?.title ?? product?.title ?? "",
      oninput: () => {
        const known = this._data.recent.find((r) => r.title.toLowerCase() === title.value.trim().toLowerCase());
        if (known && !sizeTouched) sizes.select(known.size);
        if (known?.unit && !unitTouched) units.select(known.unit);
      },
    });
    const quantity = h("input", {
      inputmode: "decimal",
      autocomplete: "off",
      maxlength: 8,
      "aria-label": "Aantal",
      value: formatNumber(item?.quantity ?? UNIT[unit].start),
      oninput: () => {
        quantityTouched = true;
      },
    });
    const step = (direction) => () => {
      const { step: size, max, decimals } = UNIT[unit];
      const next = Number(((parseQuantity(quantity.value, unit) ?? 0) + direction * size).toFixed(decimals));
      if (next > 0 && next <= max) quantity.value = formatNumber(next);
      quantityTouched = true;
    };
    const sizeField = h("fieldset", { hidden: UNIT[unit].measured }, h("legend", {}, "Grootte per portie of stuk"), sizes);
    const units = this._choice("seg units", UNITS, unit, (id) => {
      unit = id;
      if (!quantityTouched) quantity.value = formatNumber(UNIT[id].start);
      sizeField.hidden = Boolean(UNIT[id].measured);
    });
    units.addEventListener("pointerdown", () => {
      unitTouched = true;
    });
    const expiry = h("input", { type: "date", value: item?.expiry ?? "" });
    const barcode = h("input", {
      inputmode: "numeric", autocomplete: "off", maxlength: 20, value: item?.barcode ?? product?.barcode ?? "",
    });

    const notes = {
      unknown: "Dit product is nog niet bekend. Vul het één keer in, dan wordt het onthouden.",
      store_code: "Dit is een winkelcode. Vul het product zelf in, dan wordt het onthouden.",
      unavailable: "Opzoeken lukt nu niet. Vul het product zelf in.",
    };

    const submit = async () => {
      const count = parseQuantity(quantity.value, unit);
      if (!title.value.trim()) return "Vul een titel in.";
      if (count === null) return quantityError(unit);
      if (expiry.validity.badInput) return "Vul een volledige datum in.";
      const code = barcode.value.trim() ? parseBarcode(barcode.value) : null;
      if (barcode.value.trim() && !code) return "Dit is geen geldige barcode. Controleer de cijfers.";
      const fields = { title: title.value, compartment, size, unit, expiry: expiry.value || null, barcode: code };
      if (item) {
        // Leave the quantity alone unless it was edited: someone may have changed it.
        if (count !== item.quantity || unit !== item.unit) fields.quantity = count;
        await this._call("item/update", { item_id: item.id, ...fields });
      } else {
        await this._call("item/add", { ...fields, quantity: count });
        this._lastCompartment = compartment;
        this._showToast(`${title.value.trim()} is toegevoegd.`);
      }
      return null;
    };

    this._openDialog(
      item ? "Item bewerken" : "Toevoegen",
      submit,
      notes[product?.status] && h("p", { class: "note" }, notes[product.status]),
      h("label", {}, h("span", {}, "Titel"), title),
      h("datalist", { id: "recent" }, this._data.recent.map((r) => h("option", { value: r.title }))),
      h(
        "fieldset",
        {},
        h("legend", {}, "Vak"),
        this._choice(
          "chips",
          this._data.compartments.map((c) => ({ id: c.id, label: c.name })),
          compartment,
          (id) => {
            compartment = id;
          }
        )
      ),
      h(
        "fieldset",
        {},
        h("legend", {}, "Aantal"),
        h(
          "div",
          { class: "row qty" },
          h("button", { type: "button", class: "round", "aria-label": "Minder", onclick: step(-1) }, icon("minus")),
          quantity,
          h("button", { type: "button", class: "round", "aria-label": "Meer", onclick: step(1) }, icon("plus"))
        ),
        units
      ),
      sizeField,
      h("label", {}, h("span", {}, "Houdbaar tot (optioneel)"), expiry),
      h("label", {}, h("span", {}, "Barcode (optioneel)"), barcode),
      h(
        "div",
        { class: "actions", style: "margin: 0" },
        item &&
          h(
            "button",
            {
              type: "button",
              class: "btn danger",
              onclick: () =>
                this._try(async () => {
                  this._dialog.close();
                  const result = await this._call("item/remove", { item_id: item.id });
                  this._showRemoved(result.item);
                }),
            },
            "Verwijderen"
          ),
        h("button", { type: "submit", class: `btn main${item ? "" : " wide"}` }, "Bewaren")
      )
    );
    if (!item && !title.value) title.focus();
  }

  _openSettings() {
    const rows = this._data.compartments.map((comp) => ({
      comp,
      name: h("input", { maxlength: 40, "aria-label": `Naam van ${comp.name}`, value: comp.name }),
      capacity: h("input", {
        type: "number", inputmode: "numeric", min: 1, max: 500, "aria-label": `Capaciteit van ${comp.name}`, value: comp.capacity,
      }),
    }));
    this._openDialog(
      "Vakken instellen",
      async () => {
        for (const { name, capacity } of rows) {
          const value = Number(capacity.value);
          if (!name.value.trim()) return "Geef elk vak een naam.";
          if (!Number.isInteger(value) || value < 1 || value > 500) return "Kies een capaciteit van 1 tot 500.";
        }
        for (const { comp, name, capacity } of rows) {
          if (name.value.trim() === comp.name && Number(capacity.value) === comp.capacity) continue;
          await this._call("compartment/update", {
            compartment_id: comp.id, name: name.value, capacity: Number(capacity.value),
          });
        }
        return null;
      },
      h("p", { class: "note" }, "Capaciteit is het aantal kleine porties dat in het vak past. Medium telt voor 2, groot voor 4. Per gewicht of volume telt elke 250 g of 250 ml voor 1."),
      rows.map(({ name, capacity }) => h("div", { class: "cap" }, name, capacity)),
      h("button", { type: "submit", class: "btn main" }, "Bewaren")
    );
  }
}

if (!customElements.get("freezer-map-card")) {
  customElements.define("freezer-map-card", FreezerMapCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "freezer-map-card",
    name: "Freezer Map",
    description: "Inventaris en bezetting van je diepvries.",
  });
}
