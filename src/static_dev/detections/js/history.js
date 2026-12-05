"use strict";

const exportForm = document.querySelector("#diary-export");
const exportMessage = document.querySelector("#export-message");
const exportCount = document.querySelector("#export-count");
const choices = [...document.querySelectorAll('input[form="diary-export"]')];

function updateSelection() {
    const count = choices.filter((choice) => choice.checked).length;
    exportCount.textContent = `Выбрано записей — ${count}.`;
    exportMessage.textContent = "";
}

exportForm.addEventListener("submit", (event) => {
    if (!choices.some((choice) => choice.checked)) {
        event.preventDefault();
        exportMessage.textContent = "Выберите хотя бы одну запись из дневника.";
        choices[0].focus();
    }
});

for (const choice of choices) {
    choice.addEventListener("change", updateSelection);
}

for (const link of document.querySelectorAll("[data-diary-navigation] a")) {
    link.addEventListener("click", (event) => {
        if (event.ctrlKey || event.metaKey || event.shiftKey || event.altKey
            || !choices.some((choice) => choice.checked)) {
            return;
        }
        if (!window.confirm("При переходе выбор записей сбросится. Продолжить?")) {
            event.preventDefault();
            return;
        }
        exportForm.reset();
        updateSelection();
    });
}

window.addEventListener("pageshow", updateSelection);
