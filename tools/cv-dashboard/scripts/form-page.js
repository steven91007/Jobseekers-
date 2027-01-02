// Runs inside the application form's page (server/form.ts evaluates it over CDP). Reads the questions with their
// options and sets one answer. It never touches a submit button: act() only works on the controls scan() lists.
(() => {
  const clean = (s) => String(s || "").replace(/[*✱＊]/g, " ").replace(/\s+/g, " ").trim();
  const low = (s) => clean(s).toLowerCase();
  const YESNO = /^(yes|no|ja|nein|nee|oui|non)$/i;

  /** This document and its same-origin frames, with the frame's offset in the page. */
  const docs = [];
  const collect = (doc, x, y) => {
    docs.push({ doc, x, y });
    for (const f of doc.querySelectorAll("iframe")) {
      try {
        if (f.contentDocument?.body) {
          const r = f.getBoundingClientRect();
          collect(f.contentDocument, x + r.left, y + r.top);
        }
      } catch {
        /* other origin */
      }
    }
  };
  collect(document, 0, 0);

  const shown = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    const s = el.ownerDocument.defaultView.getComputedStyle(el);
    return r.width > 1 && r.height > 1 && s.visibility !== "hidden" && s.display !== "none" && !el.closest("[aria-hidden=true]");
  };
  const byIds = (el, attr) => (el.getAttribute(attr) || "").split(/\s+/).map((i) => i && el.ownerDocument.getElementById(i)).filter(Boolean);
  const textOf = (el) => {
    const c = el.cloneNode(true);
    for (const x of c.querySelectorAll("input,select,textarea,button,script,style,svg,[role=listbox],[role=option]")) x.remove();
    return clean(c.textContent);
  };
  /** Text of the nearest block that holds only these controls: how forms without <label for> name a question. */
  const around = (els, optionEls) => {
    let box = els[0].parentElement;
    while (box && !els.every((e) => box.contains(e))) box = box.parentElement;
    for (let n = 0; box && box !== box.ownerDocument.body && n < 7; n++, box = box.parentElement) {
      const others = [...box.querySelectorAll("input:not([type=hidden]),select,textarea")].some((c) => !els.includes(c) && (shown(c) || c.labels?.length));
      if (others) return "";
      const legend = box.querySelector("legend");
      if (legend && clean(legend.textContent)) return clean(legend.textContent);
      const skip = new Set(optionEls);
      const w = box.ownerDocument.createTreeWalker(box, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT, {
        acceptNode: (k) =>
          k.nodeType === 3 ? NodeFilter.FILTER_ACCEPT
            : skip.has(k) || /^(SCRIPT|STYLE|SELECT|TEXTAREA|BUTTON|svg)$/.test(k.tagName) || k.getAttribute("role") === "listbox" ? NodeFilter.FILTER_REJECT : NodeFilter.FILTER_SKIP,
      });
      let t = "";
      while (w.nextNode() && t.length < 700) t += ` ${w.currentNode.nodeValue}`;
      if (clean(t)) return t.trim();
    }
    return "";
  };
  const nameOf = (el) => {
    const by = byIds(el, "aria-labelledby").map(textOf).filter(Boolean).join(" ");
    if (by) return by;
    const lab = [...(el.labels || [])].map(textOf).find(Boolean);
    return lab || clean(el.getAttribute("aria-label")) || around([el], []) || clean(el.placeholder) || "";
  };
  const optionName = (el) => [...(el.labels || [])].map(textOf).find(Boolean) || byIds(el, "aria-labelledby").map(textOf).join(" ") || clean(el.getAttribute("aria-label")) || clean(el.textContent) || clean(el.value);
  const optionBox = (el) => el.labels?.[0] || el;
  const starred = (raw) => /[*✱＊]|\(required\)|pflichtfeld/i.test(raw || "");
  const rawLabel = (el) => [...(el.labels || [])].map((l) => l.textContent).join(" ") + byIds(el, "aria-labelledby").map((l) => l.textContent).join(" ");

  function build() {
    const out = [];
    for (const { doc, x, y } of docs) {
      const done = new Set();
      const all = [...doc.querySelectorAll("input,select,textarea,[role=combobox],[role=radio],button")];
      const add = (f) => out.push({ ...f, x, y, doc });
      for (const el of all) {
        if (done.has(el)) continue;
        const tag = el.tagName;
        const type = (el.getAttribute("type") || "").toLowerCase();
        if (/^(hidden|submit|button|image|reset|password|search)$/.test(type) && tag === "INPUT") continue;
        if (/captcha/i.test(`${el.name} ${el.id} ${el.className}`)) continue;
        if (el.closest("[id*=cookie i],[class*=cookie i],[id*=onetrust i],[id*=usercentrics i]")) continue;
        const combo = el.getAttribute("role") === "combobox" || (tag === "BUTTON" && el.getAttribute("aria-haspopup") === "listbox");
        if (tag === "BUTTON" && !combo && el.getAttribute("role") !== "radio") {
          // a yes/no pair made of two plain buttons (Ashby)
          const pair = YESNO.test(clean(el.textContent)) && [...el.parentElement.children].filter((b) => b.tagName === "BUTTON");
          if (!pair || pair.length !== 2 || !pair.every((b) => YESNO.test(clean(b.textContent)))) continue;
          pair.forEach((b) => done.add(b));
          for (const c of el.parentElement.querySelectorAll("input")) done.add(c);
          const on = pair.find((b) => b.getAttribute("aria-pressed") === "true" || /active|selected/i.test(b.className));
          const raw = around([el.parentElement], pair);
          add({ type: "radio", raw, els: pair, options: pair.map((b) => clean(b.textContent)), value: on ? [clean(on.textContent)] : [], required: starred(raw) || /required/i.test(el.parentElement.parentElement?.innerHTML.slice(0, 600) || "") });
          continue;
        }
        if (type === "radio" || el.getAttribute("role") === "radio") {
          const box = el.closest("[role=radiogroup]");
          const group = type === "radio" && el.name ? all.filter((e) => e.type === "radio" && e.name === el.name && e.form === el.form) : box ? [...box.querySelectorAll(type === "radio" ? "input[type=radio]" : "[role=radio]")] : [el];
          group.forEach((g) => done.add(g));
          if (!group.some((g) => shown(optionBox(g)) || shown(g))) continue;
          const named = box && (byIds(box, "aria-labelledby").map((l) => l.textContent).join(" ") || box.getAttribute("aria-label"));
          const raw = named || around(group, group.map(optionBox));
          const on = group.filter((g) => g.checked || g.getAttribute("aria-checked") === "true");
          add({ type: "radio", raw, els: group, options: group.map(optionName), value: on.map(optionName), required: group.some((g) => g.required) || box?.getAttribute("aria-required") === "true" || starred(raw) });
          continue;
        }
        if (type === "checkbox") {
          const set = el.closest("fieldset,[role=group]");
          let group = el.name ? all.filter((e) => e.type === "checkbox" && e.name === el.name && e.form === el.form) : [el];
          if (group.length === 1 && set) group = [...set.querySelectorAll("input[type=checkbox]")];
          group.forEach((g) => done.add(g));
          if (!group.some((g) => shown(optionBox(g)) || shown(g))) continue;
          if (group.length === 1) {
            add({ type: "checkbox", raw: rawLabel(el) || nameOf(el), els: group, options: [], value: el.checked ? ["yes"] : [], required: el.required || starred(rawLabel(el)) });
          } else {
            const raw = around(group, group.map(optionBox));
            add({ type: "checkboxes", raw, els: group, options: group.map(optionName), value: group.filter((g) => g.checked).map(optionName), required: group.some((g) => g.required) || starred(raw) });
          }
          continue;
        }
        done.add(el);
        const raw = nameOf(el);
        const required = el.required || el.getAttribute("aria-required") === "true" || starred(rawLabel(el)) || starred(raw);
        if (type === "file") {
          if (!shown(el) && !el.labels?.length && !shown(el.parentElement)) continue;
          add({ type: "file", raw, els: [el], options: [], value: [...(el.files || [])].map((f) => f.name), required });
          continue;
        }
        if (tag === "SELECT") {
          if (!shown(el) && !(el.labels?.length && shown(el.parentElement))) continue;
          const opts = [...el.options].filter((o) => !o.disabled && o.value !== "" && clean(o.text));
          const cur = el.selectedOptions[0];
          add({ type: "select", raw, els: [el], options: opts.map((o) => clean(o.text)), value: cur && cur.value !== "" ? [clean(cur.text)] : [], required });
          continue;
        }
        if (combo) {
          if (!shown(el) && !shown(el.parentElement)) continue;
          const ctl = el.closest('[class*="control" i]') || el;
          const picked = [...ctl.querySelectorAll('[class*="single-value" i],[class*="singleValue" i],[class*="multi-value__label" i]')].map((v) => clean(v.textContent)).filter(Boolean);
          const typed = tag === "INPUT" ? clean(el.value) : clean(el.textContent);
          const value = picked.length ? picked : typed && !/^(select|choose|please|bitte|auswählen|wählen)\b/i.test(typed) && !el.hasAttribute("data-placeholder") ? [typed] : [];
          add({ type: "combobox", raw, els: [el], options: [], value, required });
          continue;
        }
        if (!shown(el)) continue; // hidden helpers and honeypots
        if (tag === "INPUT" && !/^(|text|email|tel|url|number|date|month)$/.test(type)) continue;
        add({ type: tag === "TEXTAREA" ? "textarea" : type === "date" ? "date" : type === "number" ? "number" : "text", raw, els: [el], options: [], value: el.value ? [el.value] : [], required });
      }
    }
    const seen = new Map();
    return out
      .map((f) => ({ ...f, label: clean(f.raw).slice(0, 600) }))
      .filter((f) => f.label)
      .map((f) => {
        const k = `${f.type}|${low(f.label).slice(0, 160)}`;
        const n = (seen.get(k) || 0) + 1;
        seen.set(k, n);
        return { ...f, key: `${k}|${n}` };
      });
  }
  const find = (key) => build().find((f) => f.key === key);
  const fire = (el, ...names) => names.forEach((n) => el.dispatchEvent(new Event(n, { bubbles: true })));
  const setNative = (el, v) => {
    const w = el.ownerDocument.defaultView;
    const proto = el.tagName === "TEXTAREA" ? w.HTMLTextAreaElement : el.tagName === "SELECT" ? w.HTMLSelectElement : w.HTMLInputElement;
    Object.getOwnPropertyDescriptor(proto.prototype, "value").set.call(el, v);
  };

  return {
    scan: () => build().map(({ key, label, type, options, value, required }) => ({ key, label, type, options, value, required })),
    /** Scrolls the control into view; its centre for a real mouse click. covered: an option of an open list lies there. */
    place(key) {
      const f = find(key);
      if (!f) return null;
      const el = f.els[0];
      el.scrollIntoView({ block: "center", behavior: "instant" });
      const box = f.type === "combobox" ? el.closest('[class*="control" i]') || el : el;
      const again = find(key); // frame offsets after the scroll
      const r = box.getBoundingClientRect();
      const hit = f.doc.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      return { x: again.x + r.left + r.width / 2, y: again.y + r.top + r.height / 2, covered: !!hit?.closest?.("[role=option],[role=listbox]") };
    },
    /** Options of the list that is open now, with their position. */
    list(key) {
      const f = find(key);
      if (!f) return [];
      const el = f.els[0];
      const box = byIds(el, "aria-controls")[0] || byIds(el, "aria-owns")[0];
      let o = box ? [...box.querySelectorAll("[role=option]")] : [];
      if (!o.length) o = [...f.doc.querySelectorAll("[role=option]")].filter(shown);
      return o.filter((e) => e.getAttribute("aria-disabled") !== "true").map((e) => clean(e.textContent)).filter(Boolean).slice(0, 400);
    },
    pickOption(key, text) {
      const f = find(key);
      if (!f) return null;
      const box = byIds(f.els[0], "aria-controls")[0] || byIds(f.els[0], "aria-owns")[0];
      let o = box ? [...box.querySelectorAll("[role=option]")] : [];
      if (!o.length) o = [...f.doc.querySelectorAll("[role=option]")].filter(shown);
      const el = o.find((e) => clean(e.textContent) === text) || o.find((e) => low(e.textContent) === low(text));
      if (!el) return null;
      el.scrollIntoView({ block: "nearest", behavior: "instant" });
      const r = el.getBoundingClientRect();
      // the click must land on this very option, not on a neighbour or something on top
      const hit = f.doc.elementFromPoint(r.left + Math.min(r.width / 2, 60), r.top + r.height / 2);
      if (!hit || !(el === hit || el.contains(hit))) return null;
      return { x: f.x + r.left + Math.min(r.width / 2, 60), y: f.y + r.top + r.height / 2 };
    },
    expanded(key) {
      const f = find(key);
      return f?.els[0].getAttribute("aria-expanded") === "true";
    },
    /** Empties a text control and focuses it, so the answer can be typed with real input. */
    focus(key) {
      const f = find(key);
      if (!f) return false;
      const el = f.els[0];
      el.scrollIntoView({ block: "center", behavior: "instant" });
      el.focus();
      el.select?.();
      return f.doc.activeElement === el;
    },
    blur(key) {
      const f = find(key);
      if (f) {
        fire(f.els[0], "change");
        f.els[0].blur();
      }
    },
    act(key, answer) {
      const f = find(key);
      if (!f) return { ok: false, error: "gone" };
      const want = answer.map(low);
      if (f.type === "select") {
        const el = f.els[0];
        const o = [...el.options].find((q) => low(q.text) === want[0]);
        if (want.length && !o) return { ok: false, error: "option" };
        setNative(el, o ? o.value : "");
        fire(el, "input", "change", "blur");
      } else if (f.type === "radio") {
        const i = f.options.findIndex((q) => low(q) === want[0]);
        if (i < 0) return { ok: false, error: "option" };
        if (low(f.value[0]) !== want[0]) f.els[i].click();
      } else if (f.type === "checkboxes") {
        if (want.some((w) => !f.options.some((q) => low(q) === w))) return { ok: false, error: "option" };
        f.els.forEach((el, i) => el.checked !== want.includes(low(f.options[i])) && el.click());
      } else if (f.type === "checkbox") {
        if (f.els[0].checked !== want.length > 0) f.els[0].click();
      } else {
        const el = f.els[0];
        setNative(el, answer[0] ?? "");
        fire(el, "input", "change", "blur");
      }
      return { ok: true };
    },
  };
})()
