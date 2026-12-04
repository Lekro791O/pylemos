const heatmap = document.querySelector(".heatmap");
const dayLabel = document.getElementById("calendar-day-label");
const days = [...heatmap.querySelectorAll(".heatmap-day")];
const defaultLabel = dayLabel.textContent;
const currentDay = days.find((day) => day.hasAttribute("aria-current"));
let activeDay = currentDay || days[0];

for (const day of days) {
    day.tabIndex = day === activeDay ? 0 : -1;
}

if (currentDay) {
    const scroller = heatmap.parentElement;
    const inset = (scroller.clientWidth - currentDay.offsetWidth) / 2;
    scroller.scrollLeft = currentDay.offsetLeft - inset;
}

function showDay(day) {
    dayLabel.textContent = day.getAttribute("aria-label");
}

heatmap.addEventListener("focusin", ({ target }) => {
    if (!target.matches(".heatmap-day")) return;

    activeDay.tabIndex = -1;
    activeDay = target;
    activeDay.tabIndex = 0;
    showDay(activeDay);
});

heatmap.addEventListener("pointerover", ({ target }) => {
    if (target.matches(".heatmap-day")) showDay(target);
});

function restoreLabel() {
    dayLabel.textContent = defaultLabel;
    if (document.activeElement === activeDay) showDay(activeDay);
}

heatmap.addEventListener("pointerleave", restoreLabel);
heatmap.addEventListener("focusout", ({ relatedTarget }) => {
    if (!heatmap.contains(relatedTarget)) dayLabel.textContent = defaultLabel;
});

heatmap.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey || event.shiftKey) return;

    const index = days.indexOf(event.target);
    if (index < 0) return;

    const offsets = { ArrowUp: -1, ArrowDown: 1, ArrowLeft: -7, ArrowRight: 7 };
    let next;
    if (event.key === "Home") next = 0;
    else if (event.key === "End") next = days.length - 1;
    else if (Object.hasOwn(offsets, event.key)) next = index + offsets[event.key];
    else return;

    event.preventDefault();
    days[next]?.focus();
});
