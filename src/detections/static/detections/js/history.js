"use strict";

const exportForm = document.querySelector("#diary-export");
const exportMessage = document.querySelector("#export-message");
const choices = [...document.querySelectorAll('input[form="diary-export"]')];

exportForm.addEventListener("submit", (event) => {
    if (!choices.some((choice) => choice.checked)) {
        event.preventDefault();
        exportMessage.textContent = "Выберите хотя бы одну запись из дневника.";
        choices[0].focus();
    }
});

for (const choice of choices) {
    choice.addEventListener("change", () => {
        exportMessage.textContent = "";
    });
}
