// Injected into every page of the apply browser (Playwright MCP --init-script).
// Belt and braces for "never submit": a click on a final-action control (Submit / Send /
// Bewerbung abschicken …) or a programmatic form.submit() first needs a native confirm() dialog.
// The headless run is told never to accept dialogs (and has no dialog tool), so only a person
// at the visible browser can let the submission through.
(() => {
  if (window.__applyGuard) return;
  window.__applyGuard = true;
  const FINAL = [
    /^submit( (my |your |the )?application)?$/,
    /^send( (my |your |the )?application)?$/,
    /^(confirm|review) and submit$/,
    /^finish( application)?$/,
    /^(jetzt )?bewerbung (abschicken|absenden|senden|einreichen)$/,
    /^(abschicken|absenden|einreichen)$/,
    /^verzenden$/,
    /^sollicitatie (versturen|verzenden)$/,
  ];
  // "Apply now" on a job advert only opens the form; it is final where there is something to send.
  const MAYBE = [/^apply now$/, /^jetzt bewerben$/];
  const hasForm = () => !!document.querySelector("input[type=file], input[type=email], input[type=tel], textarea");
  const norm = (s) => String(s || "").replace(/\s+/g, " ").trim().toLowerCase();
  const label = (el) => norm(el.innerText || el.value || el.getAttribute("aria-label") || "");
  // Any other submit button of a form with a file upload is final too ("Apply", "Apply for this job", an unknown
  // language), except a clearly non-final step or upload button.
  const STEP = /^(next|continue|back|previous|save|review|weiter|zurück|speichern|volgende|vorige|opslaan|upload|attach|add|remove|browse|choose|select)\b/;
  const submitsUpload = (el) => (el.type === "submit" || el.type === "image") && !!el.form?.querySelector("input[type=file]") && !STEP.test(label(el));
  const isFinal = (el) => FINAL.some((re) => re.test(label(el))) || (MAYBE.some((re) => re.test(label(el))) && hasForm()) || submitsUpload(el);
  // One human OK covers this page for a few minutes: sites such as Lever run a captcha after the click and then
  // press a second, hidden submit button; stopping that one made the submit silently do nothing.
  const OK_MS = 5 * 60 * 1000;
  let okUntil = 0;
  const approved = () => Date.now() < okUntil;
  const ask = (what) => {
    if (approved()) return true;
    const ok = window.confirm(`Job-apply guard: "${what}" would submit this application.\n\nOK only if YOU (not the assistant) want to submit now.`);
    if (ok) okUntil = Date.now() + OK_MS;
    return ok;
  };

  document.addEventListener(
    "click",
    (ev) => {
      const el = ev.target instanceof Element ? ev.target.closest("button, input[type=submit], input[type=button], a, [role=button]") : null;
      // approved: let this same click through (a second el.click() inside a scripted click does nothing)
      if (!el || !isFinal(el) || ask(label(el))) return;
      ev.preventDefault();
      ev.stopImmediatePropagation();
    },
    true,
  );

  // Programmatic submits are gated only for forms that carry a final-action control (the application
  // form). Sites submit other hidden forms on load (consent/tracking bridges); a dialog there would
  // freeze the page for the automation.
  const finalButtonsOf = (form) =>
    [...form.querySelectorAll("button, input[type=submit], [role=button]")].concat(
      form.id ? [...document.querySelectorAll(`[form="${CSS.escape(form.id)}"]`)] : [],
    );
  const isApplicationForm = (form) => finalButtonsOf(form).some(isFinal);
  for (const name of ["submit", "requestSubmit"]) {
    const orig = HTMLFormElement.prototype[name];
    if (typeof orig !== "function") continue;
    HTMLFormElement.prototype[name] = function (...args) {
      if (isApplicationForm(this) && !ask(`form.${name}()`)) return undefined;
      return orig.apply(this, args);
    };
  }

  document.addEventListener(
    "submit",
    (ev) => {
      const by = ev.submitter;
      if (approved() || !by || !isFinal(by)) return;
      ev.preventDefault();
      ev.stopImmediatePropagation();
    },
    true,
  );
})();
