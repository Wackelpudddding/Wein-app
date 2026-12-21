"use strict";

if ("serviceWorker" in navigator) {
  navigator.serviceWorker.register("/sw.js").catch(() => {});
}

// Filter sofort anwenden, wenn eine Auswahl geändert wird
document.querySelectorAll("[data-autosubmit]").forEach((el) => {
  el.addEventListener("change", () => el.form.submit());
});

// Rückfrage vor dem Löschen
document.addEventListener("click", (e) => {
  const btn = e.target.closest("[data-confirm]");
  if (btn && !window.confirm(btn.dataset.confirm)) e.preventDefault();
});

// ---------------------------------------------------------------- Plus-Knopf: sofort Kamera
const quickPhoto = document.getElementById("quick-photo");
if (quickPhoto) {
  const wait = document.getElementById("photo-wait");
  // Kamera abgebrochen: ohne Foto weiter ins Formular
  quickPhoto.addEventListener("cancel", () => location.assign("/weine/neu"));
  quickPhoto.addEventListener("change", async () => {
    const file = quickPhoto.files[0];
    if (!file) return;
    wait.hidden = false;
    let target = "/weine/neu";
    try {
      const data = new FormData();
      data.append("photo", file);
      const res = await fetch("/api/foto", { method: "POST", body: data });
      if (res.ok) target += "?foto=" + (await res.json()).photo;
      else if (res.status !== 401) window.alert("Das Foto konnte nicht gespeichert werden. Du kannst es im Formular noch einmal wählen.");
    } catch {
      window.alert("Der Keller ist gerade nicht erreichbar. Bitte die Verbindung zum NAS prüfen.");
      quickPhoto.value = "";
      wait.hidden = true;
      return;
    }
    location.assign(target);
  });
  // Beim Zurückblättern soll der Hinweis nicht stehen bleiben
  window.addEventListener("pageshow", () => { wait.hidden = true; quickPhoto.value = ""; });
}

// ---------------------------------------------------------------- Kartenstapel
const stack = document.getElementById("stapel");
if (stack) {
  const cards = [...stack.children];
  const buttons = document.querySelectorAll("[data-stapel]");
  const position = document.getElementById("stapel-stand");
  let current = 0;

  function showPosition() {
    const middle = stack.scrollLeft + stack.clientWidth / 2;
    const distance = (c) => Math.abs(c.offsetLeft - stack.offsetLeft + c.offsetWidth / 2 - middle);
    current = cards.reduce((best, c, i) => (distance(c) < distance(cards[best]) ? i : best), 0);
    position.textContent = `${current + 1} von ${cards.length}`;
    buttons[0].disabled = current === 0;
    buttons[1].disabled = current === cards.length - 1;
  }
  function go(step) {
    const card = cards[Math.max(0, Math.min(cards.length - 1, current + step))];
    stack.scrollTo({ left: card.offsetLeft - stack.offsetLeft - (stack.clientWidth - card.offsetWidth) / 2 });
  }
  buttons.forEach((b) => b.addEventListener("click", () => go(Number(b.dataset.stapel))));
  stack.addEventListener("keydown", (e) => {
    if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
    e.preventDefault();
    go(e.key === "ArrowLeft" ? -1 : 1);
  });
  stack.addEventListener("scroll", showPosition, { passive: true });
  showPosition();
}

// ---------------------------------------------------------------- PC: Karte rechts wechseln
const list = document.getElementById("liste");
if (list) {
  const pane = document.getElementById("pane-card");
  let request = 0;

  async function openCard(url, push) {
    const mine = ++request;
    try {
      const res = await fetch(url);
      const page = new DOMParser().parseFromString(await res.text(), "text/html");
      const next = page.getElementById("pane-card");
      if (!res.ok || !next) throw new Error("keine Karte");
      if (mine !== request) return; // inzwischen wurde ein anderer Wein gewählt
      pane.innerHTML = next.innerHTML;
      pane.scrollTop = 0;
      document.title = page.title;
      document.body.className = page.body.className;
      if (push) history.pushState(null, "", url);
      const shown = pane.querySelector(".karte")?.dataset.wine;
      list.querySelectorAll("a").forEach((a) => {
        if (a.dataset.wine === shown) a.setAttribute("aria-current", "true");
        else a.removeAttribute("aria-current");
      });
    } catch {
      location.assign(url);
    }
  }

  list.addEventListener("click", (e) => {
    const link = e.target.closest("a");
    if (!link || e.ctrlKey || e.metaKey || e.shiftKey) return;
    e.preventDefault();
    openCard(link.href, true);
  });
  window.addEventListener("popstate", () => openCard(location.href, false));
}

// ---------------------------------------------------------------- Weinformular
const form = document.getElementById("wine-form");
if (form) {
  const grapes = document.getElementById("grapes");
  const template = document.getElementById("grape-template");

  function addGrape(name = "", percent = "") {
    const row = template.content.firstElementChild.cloneNode(true);
    row.querySelector('[name="grape_name"]').value = name;
    row.querySelector('[name="grape_percent"]').value = percent;
    grapes.appendChild(row);
    return row;
  }

  document.getElementById("add-grape").addEventListener("click", () => {
    addGrape().querySelector("input").focus();
  });

  grapes.addEventListener("click", (e) => {
    const btn = e.target.closest(".remove-grape");
    if (!btn) return;
    const rows = grapes.querySelectorAll(".grape-row");
    if (rows.length > 1) btn.closest(".grape-row").remove();
    else rows[0].querySelectorAll("input").forEach((i) => (i.value = ""));
  });

  // Korken: Wende-Intervall von 90 Tagen vorschlagen, wenn noch leer
  const closure = document.getElementById("closure");
  const interval = document.getElementById("turn-interval");
  closure.addEventListener("change", () => {
    if (!interval.value && ["Naturkorken", "Presskorken"].includes(closure.value)) {
      interval.value = 90;
    }
  });

  // Weinart gewählt: passende Farbtafel zeigen
  const families = { Rot: "Rot", "Rosé": "Rosé" };
  document.getElementById("wine-type").addEventListener("change", (e) => {
    const family = families[e.target.value] || "Weiß";
    form.querySelector(`[name="_family"][value="${family}"]`).checked = true;
  });

  // Schieberegler: Fünfeck sofort mitzeichnen
  const levels = ["keine Angabe", "niedrig", "mittel-minus", "mittel", "mittel-plus", "hoch"];
  const radar = form.querySelector(".radar");
  const sliders = [...form.querySelectorAll('.regler input[type="range"]')];
  function drawRadar() {
    const { cx, cy, r } = radar.dataset;
    const points = sliders.map((slider, i) => {
      const angle = ((-90 + 72 * i) * Math.PI) / 180;
      const radius = (r * slider.value) / 5;
      return [Number(cx) + radius * Math.cos(angle), Number(cy) + radius * Math.sin(angle)];
    });
    radar.querySelector(".radar-area").setAttribute("points", points.map((p) => p.join(",")).join(" "));
    radar.querySelectorAll(".radar-dot").forEach((dot, i) => {
      dot.setAttribute("cx", points[i][0]);
      dot.setAttribute("cy", points[i][1]);
      dot.setAttribute("r", Number(sliders[i].value) ? 4 : 0);
      dot.querySelector("title").textContent = levels[sliders[i].value];
    });
    sliders.forEach((slider) => {
      const text = levels[slider.value];
      slider.setAttribute("aria-valuetext", text);
      slider.nextElementSibling.textContent = text;
      radar.querySelector(`[data-level="${slider.name}"]`).textContent = text;
    });
  }
  sliders.forEach((slider) => slider.addEventListener("input", drawRadar));
  drawRadar(); // der Browser stellt Regler beim Zurückblättern wieder her

  // Anzahl gewählter Aromen je Gruppe
  form.querySelectorAll(".aroma-gruppe").forEach((group) => {
    group.addEventListener("change", () => {
      group.querySelector(".aroma-zahl").textContent = group.querySelectorAll(":checked").length || "";
    });
  });

  // Foto-Vorschau und Etikett-Erkennung
  const photoInput = document.getElementById("photo-input");
  const preview = document.getElementById("label-preview");
  const labelBtn = document.getElementById("label-btn");
  const status = document.getElementById("label-status");
  const labelPhoto = document.getElementById("label-photo");

  photoInput.addEventListener("change", () => {
    const file = photoInput.files[0];
    if (!file) return;
    preview.src = URL.createObjectURL(file);
    preview.hidden = false;
    document.getElementById("photo-empty").hidden = true;
    labelPhoto.value = "";
    if (labelBtn) labelBtn.disabled = false;
  });

  function setField(name, value) {
    if (value === null || value === undefined || value === "") return;
    const el = form.elements[name];
    if (!el) return;
    el.value = String(value);
  }

  if (labelBtn) {
    labelBtn.addEventListener("click", async () => {
      // Ein Foto vom Plus-Knopf liegt schon auf dem Server
      const file = photoInput.files[0] || (await (await fetch(preview.src)).blob());
      const data = new FormData();
      data.append("photo", file, "etikett.jpg");
      data.append("research", document.getElementById("label-research").checked ? "1" : "0");
      labelBtn.disabled = true;
      status.innerHTML = '<span class="spinner"></span> Claude liest das Etikett …';
      try {
        const res = await fetch("/api/etikett", { method: "POST", body: data });
        const json = await res.json();
        if (json.photo) {
          // Foto liegt jetzt auf dem Server, nicht noch einmal hochladen
          labelPhoto.value = json.photo;
          photoInput.value = "";
        }
        if (!res.ok) throw new Error(json.error || "Fehler bei der Erkennung");

        ["name", "producer", "vintage", "country", "region", "appellation", "color",
         "sweetness", "alcohol", "closure", "drink_from", "drink_until"].forEach((k) => setField(k, json[k]));
        if (json.size_ml) setField("size_ml", json.size_ml);
        if (json.color) form.elements.color.dispatchEvent(new Event("change"));
        if (json.closure) closure.dispatchEvent(new Event("change"));
        if (json.notes && !form.elements.notes.value) form.elements.notes.value = json.notes;
        if (Array.isArray(json.grapes) && json.grapes.length) {
          grapes.innerHTML = "";
          json.grapes.forEach((g) => addGrape(g.name || "", g.percent ?? ""));
        }
        const sure = { hoch: "sicher", mittel: "ziemlich sicher", niedrig: "unsicher" }[json.confidence] || "";
        status.textContent = `Erkannt${sure ? " (" + sure + ")" : ""}. Bitte prüfen und speichern.`;
      } catch (err) {
        status.textContent = err.message;
      } finally {
        labelBtn.disabled = false;
      }
    });
  }
}
