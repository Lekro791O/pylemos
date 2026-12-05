"use strict";

const form = document.querySelector("[data-upload]");
const zone = form.querySelector(".upload-zone");
const input = form.elements.photo;
const choose = zone.querySelector("label");
const check = zone.querySelector("[data-check-photo]");
const save = form.querySelector("button[value=save]");
const preview = form.querySelector(".upload-preview");
const photo = preview.querySelector("img");
const filename = preview.querySelector("figcaption");
const error = form.querySelector(".upload-error");
const status = form.querySelector("[data-upload-status]");
const recognition = document.querySelector(".recognition-status");
const nutrition = form.querySelector("[data-nutrition-summary]");
const massFields = form.querySelector("[data-mass-fields]");
const summary = form.querySelector("[data-detection-summary]");
const initialRecognition = "Выберите фото для анализа.";

let pending;
const draft = form.elements.draft_id;
const revision = form.elements.revision;

input.classList.add("sr-only");
choose.hidden = false;
check.hidden = true;

massFields?.addEventListener("input", () => {
    if (save) save.disabled = true;
});

form.addEventListener("submit", (event) => {
    const intent = event.submitter?.value;
    if (intent === "save") {
        input.disabled = true;
        return;
    }
    event.preventDefault();
    checkPhoto(intent === "refresh" || (!intent && !!draft.value));
});

async function checkPhoto(refresh = false) {
    const [file] = input.files;
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    const body = new FormData();
    const fields = refresh ? massFields.querySelectorAll("input") : [];
    if (refresh) {
        body.set("intent", "refresh");
        body.set("draft_id", draft.value);
        for (const field of fields) {
            body.set(field.name, field.value);
            field.readOnly = true;
        }
    } else {
        draft.value = "";
        revision.value = "";
        massFields?.replaceChildren();
        preview.hidden = true;
        photo.removeAttribute("src");
        summary.replaceChildren();
        recognition.textContent = initialRecognition;
        nutrition.replaceChildren();
        input.removeAttribute("aria-invalid");
        check.hidden = true;
        if (file) body.set("photo", file);
    }
    error.textContent = "";
    if (save) save.disabled = true;
    status.textContent = refresh ? "Обновляем КБЖУ…" : file ? "Проверяем фото…" : "";
    if (!refresh && !file) return;

    body.set("csrfmiddlewaretoken", form.elements.csrfmiddlewaretoken.value);
    try {
        const response = await fetch(form.action, {
            method: "POST",
            body,
            headers: { Accept: "application/json" },
            signal: controller.signal,
        });
        const result = await response.json();
        if (controller.signal.aborted) return;
        status.textContent = "";
        if (!response.ok) {
            if (!refresh && response.status === 400 && !result.draft_id) {
                input.setAttribute("aria-invalid", "true");
            }
            if (!refresh || response.status === 410) check.hidden = !file;
            error.textContent = result.errors.join(" ");
            return;
        }
        draft.value = result.draft_id;
        revision.value = result.revision;
        recognition.textContent = result.status + ".";
        nutrition.innerHTML = result.nutrition_html;
        if (massFields) massFields.innerHTML = result.mass_fields_html;
        summary.innerHTML = result.summary_html;
        if (!refresh) {
            photo.src = result.annotated_image;
            filename.textContent = file.name;
        }
        preview.hidden = false;
        check.textContent = "Повторить анализ";
        check.hidden = !file;
        if (save) save.disabled = false;
    } catch {
        if (controller.signal.aborted) return;
        status.textContent = "";
        error.textContent = refresh
            ? "Не удалось обновить КБЖУ. Попробуйте ещё раз."
            : "Не удалось проверить фото. Попробуйте ещё раз.";
        if (!refresh) check.hidden = false;
    } finally {
        if (!controller.signal.aborted) {
            for (const field of fields) field.readOnly = false;
        }
    }
}

input.addEventListener("change", () => checkPhoto());

zone.addEventListener("dragover", (event) => {
    event.preventDefault();
    zone.classList.add("dragging");
});

zone.addEventListener("dragleave", (event) => {
    if (!zone.contains(event.relatedTarget)) {
        zone.classList.remove("dragging");
    }
});

zone.addEventListener("drop", (event) => {
    event.preventDefault();
    zone.classList.remove("dragging");
    const [file] = event.dataTransfer.files;
    if (file) {
        const selected = new DataTransfer();
        selected.items.add(file);
        input.files = selected.files;
        checkPhoto();
    }
});
