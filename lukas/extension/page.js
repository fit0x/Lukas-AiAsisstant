/* Runs inside a page: lists the controls, and uses one when asked. Shared by the extension and Lukas's own browser. */
globalThis.lukasPage ??= (() => {
  let found = [];
  const PICK = 'a[href],button,input,textarea,select,summary,[role=button],[role=link],[role=tab],[role=menuitem],[role=option],[role=checkbox],[role=switch],[role=combobox],[role=textbox],[role=searchbox],[contenteditable=""],[contenteditable=true],[onclick]';
  const clean = s => (s || "").replace(/\s+/g, " ").trim();
  function* all(root) { for (const e of root.querySelectorAll("*")) { if (e.matches(PICK)) yield e; if (e.shadowRoot) yield* all(e.shadowRoot); } }
  const secret = e => e.type === "password" || /^(cc-|one-time|current-password|new-password)/.test(e.autocomplete || "");
  const label = e => clean([e.getAttribute("aria-label"), e.labels?.[0]?.innerText, e.innerText, ["submit", "button"].includes(e.type) ? e.value : "", e.placeholder, e.title, e.querySelector?.("img[alt]")?.alt, e.name].find(x => clean(x))).slice(0, 90);
  const kind = e => e.tagName === "A" ? "link" : e.getAttribute("role") || (e.isContentEditable ? "textbox" : e.tagName === "INPUT" ? e.type : e.tagName.toLowerCase());
  const get = n => { const e = found[n - 1]; if (!e?.isConnected) throw new Error("That control is gone. Read the page again."); return e; };
  return {
    scan() {
      found = []; const out = [];
      for (const e of all(document)) {
        const r = e.getBoundingClientRect(), s = getComputedStyle(e);
        if (r.width < 3 || r.height < 3 || s.visibility === "hidden" || s.opacity === "0" || e.disabled || r.bottom < -100 || r.top > innerHeight * 2.5) continue;
        const text = label(e); if (!text && !/INPUT|TEXTAREA|SELECT/.test(e.tagName) && !e.isContentEditable) continue;
        if (found.push(e) > 170) break;
        const v = secret(e) ? "" : e.tagName === "SELECT" ? ` options: ${[...e.options].slice(0, 15).map(o => clean(o.text)).join(" / ")}` : /checkbox|radio/.test(e.type) ? (e.checked ? " (on)" : " (off)") : /INPUT|TEXTAREA/.test(e.tagName) && e.value && e.type !== "submit" ? ` contains "${clean(e.value).slice(0, 60)}"` : "";
        out.push(`${found.length}: ${kind(e)} "${text}"${v}`);
      }
      const h = document.documentElement, more = Math.round((scrollY + innerHeight) / h.scrollHeight * 100);
      return `${document.title}\n${location.origin}${location.pathname}\nScrolled to ${Math.min(100, more)}% of the page\n\nCONTROLS\n${out.join("\n")}\n\nTEXT\n${clean((document.querySelector("main,[role=main],article") || document.body).innerText).slice(0, 6500)}`;
    },
    info(n) {
      const e = get(n), t = label(e), f = e.closest("form");
      return {label: t, kind: kind(e), host: location.host, secret: secret(e), names: clean([t, e.name, e.id].join(" ")), link: e.tagName === "A" && /^https?:/.test(e.href) && !e.getAttribute("role"),
        search: e.type === "search" || /search/i.test(e.getAttribute("role") || "") || /^(q|query|search\w*)$/i.test(e.name || "") || f?.getAttribute("role") === "search" || /search|بحث/i.test(t),
        submit: !!f && (e.type === "submit" || e.type === "image")};
    },
    click(n) { const e = get(n); e.scrollIntoView({block: "center"}); e.focus?.(); for (const k of ["pointerdown", "mousedown", "pointerup", "mouseup"]) e.dispatchEvent(new (k[0] === "p" ? PointerEvent : MouseEvent)(k, {bubbles: true, cancelable: true, composed: true, view: window})); e.click(); return true; },
    type(n, text, enter) {
      const e = get(n); if (secret(e)) throw new Error("That is for the user to type personally."); e.scrollIntoView({block: "center"}); e.focus();
      if (e.tagName === "SELECT") { const o = [...e.options].find(o => clean(o.text).toLowerCase() === text.toLowerCase()) || [...e.options].find(o => clean(o.text).toLowerCase().includes(text.toLowerCase())); if (!o) throw new Error("No such option."); e.value = o.value; }
      else if (e.isContentEditable) { getSelection().selectAllChildren(e); document.execCommand("insertText", false, text); }
      else Object.getOwnPropertyDescriptor(e.tagName === "TEXTAREA" ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype, "value").set.call(e, text);
      if (!e.isContentEditable) for (const k of ["input", "change"]) e.dispatchEvent(new Event(k, {bubbles: true}));
      if (enter) { const o = {key: "Enter", code: "Enter", keyCode: 13, which: 13, bubbles: true, cancelable: true, composed: true}, go = e.dispatchEvent(new KeyboardEvent("keydown", o)); e.dispatchEvent(new KeyboardEvent("keypress", o)); e.dispatchEvent(new KeyboardEvent("keyup", o)); if (go && e.form && location.href === globalThis.__at) e.form.requestSubmit(); }
      return true;
    },
    scroll(where) { scrollBy({top: (where === "up" ? -1 : 1) * innerHeight * .85, behavior: "instant"}); if (where === "top") scrollTo(0, 0); return true; }
  };
})();
globalThis.__at = location.href;
