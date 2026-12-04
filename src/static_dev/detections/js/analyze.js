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
const estimatedMass = form.querySelector("[data-estimated-mass]");
const nutritionStatus = form.querySelector("[data-nutrition-status]");
const summary = form.querySelector("[data-detection-summary]");
const initialRecognition = recognition.textContent;
const initialMass = "Масса не определена";

let pending;

input.classList.add("sr-only");
choose.hidden = false;
check.hidden = true;
if (save) save.disabled = true;

form.addEventListener("submit", (event) => {
    if (event.submitter === check) {
        event.preventDefault();
        checkPhoto();
    }
});

async function checkPhoto() {
    const [file] = input.files;
    pending?.abort();
    const controller = new AbortController();
    pending = controller;
    preview.hidden = true;
    photo.removeAttribute("src");
    summary.replaceChildren();
    check.hidden = true;
    error.textContent = "";
    recognition.textContent = initialRecognition;
    estimatedMass.textContent = initialMass;
    nutritionStatus.textContent = "";
    input.removeAttribute("aria-invalid");
    status.textContent = file ? "Проверяем фото…" : "";
    if (save) {
        save.disabled = true;
    }
    if (!file) {
        return;
    }

    const body = new FormData();
    body.set("csrfmiddlewaretoken", form.elements.csrfmiddlewaretoken.value);
    body.set("photo", file);
    try {
        const response = await fetch(form.action, {
            method: "POST",
            body,
            headers: { Accept: "application/json" },
            signal: controller.signal,
        });
        const result = await response.json();
        if (controller.signal.aborted) {
            return;
        }
        status.textContent = "";
        if (!response.ok) {
            if (response.status === 400) {
                input.setAttribute("aria-invalid", "true");
            } else {
                recognition.textContent = result.status + ".";
                check.hidden = false;
            }
            error.textContent = result.errors.join(" ");
            return;
        }
        recognition.textContent = result.status + ".";
        estimatedMass.textContent = result.mass_status;
        nutritionStatus.textContent = result.nutrition_status;
        summary.innerHTML = result.summary_html;
        photo.src = result.annotated_image;
        filename.textContent = file.name;
        preview.hidden = false;
        if (save) {
            save.disabled = false;
        }
    } catch {
        if (!controller.signal.aborted) {
            status.textContent = "";
            error.textContent = "Не удалось проверить фото. Попробуйте ещё раз.";
            check.hidden = false;
        }
    }
}

input.addEventListener("change", checkPhoto);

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
