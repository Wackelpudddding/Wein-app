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
    preview.classList.remove("hidden");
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
      const file = photoInput.files[0];
      if (!file) return;
      const data = new FormData();
      data.append("photo", file);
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
        labelBtn.disabled = !photoInput.files[0];
      }
    });
  }
}
