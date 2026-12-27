// Courbe de la météo du jour, avec le créneau de chauffe. Sans bibliothèque externe.
const box = document.getElementById("chart");

const degrees = (value) => value.toFixed(1).replace(".", ",") + " °C";

const draw = () => {
    const points = RESUME.points;
    const width = box.clientWidth;
    const height = 280;
    const left = 44, right = 16, top = 34, bottom = 30;
    const values = points.map((p) => p.temperature);
    const span = Math.max(...values) - Math.min(...values);
    const step = span > 12 ? 5 : span > 5 ? 2 : 1;
    const low = Math.floor(Math.min(...values) / step) * step;
    const high = Math.max(Math.ceil(Math.max(...values) / step) * step, low + step);
    const x = (hour) => left + (hour / 24) * (width - left - right);
    const y = (value) => top + ((high - value) / (high - low)) * (height - top - bottom);

    let svg = `<rect class="chart-slot" x="${x(RESUME.debut)}" y="${top}" width="${x(RESUME.fin) - x(RESUME.debut)}" height="${height - top - bottom}"/>`;
    svg += `<text class="chart-strong" x="${(x(RESUME.debut) + x(RESUME.fin)) / 2}" y="16" text-anchor="middle">Chauffe ${RESUME.creneau}</text>`;
    for (let value = low; value <= high; value += step) {
        svg += `<line class="chart-grid" x1="${left}" x2="${width - right}" y1="${y(value)}" y2="${y(value)}"/>`;
        svg += `<text x="${left - 8}" y="${y(value) + 4}" text-anchor="end">${value} °C</text>`;
    }
    for (let hour = 0; hour <= 24; hour += width < 500 ? 6 : 3) {
        svg += `<text x="${x(hour)}" y="${height - 8}" text-anchor="middle">${hour} h</text>`;
    }
    const now = x(RESUME.maintenant);
    const side = RESUME.maintenant > 5 ? "end" : "start";
    svg += `<line class="chart-now" x1="${now}" x2="${now}" y1="${top}" y2="${height - bottom}"/>`;
    svg += `<text x="${now + (side === "end" ? -6 : 6)}" y="${height - bottom - 8}" text-anchor="${side}">maintenant</text>`;
    svg += `<polyline class="chart-line" points="${points.map((p) => `${x(p.heure)},${y(p.temperature)}`).join(" ")}"/>`;
    svg += `<g id="chart-hover" visibility="hidden"><line class="chart-cursor" y1="${top}" y2="${height - bottom}"/><circle class="chart-dot" r="5"/></g>`;
    box.innerHTML = `<svg width="${width}" height="${height}">${svg}</svg><div class="chart-tip" hidden></div>`;

    const hover = document.getElementById("chart-hover");
    const tip = box.querySelector(".chart-tip");
    box.onpointermove = (event) => {
        const hour = ((event.clientX - box.getBoundingClientRect().left - left) / (width - left - right)) * 24;
        const point = points.reduce((a, b) => (Math.abs(b.heure - hour) < Math.abs(a.heure - hour) ? b : a));
        const px = x(point.heure), py = y(point.temperature);
        hover.setAttribute("visibility", "visible");
        hover.querySelector("line").setAttribute("x1", px);
        hover.querySelector("line").setAttribute("x2", px);
        hover.querySelector("circle").setAttribute("cx", px);
        hover.querySelector("circle").setAttribute("cy", py);
        tip.hidden = false;
        tip.textContent = `${point.heure} h : ${degrees(point.temperature)}`;
        tip.style.left = Math.min(Math.max(px - tip.offsetWidth / 2, 0), width - tip.offsetWidth) + "px";
        tip.style.top = (py > 90 ? py - 46 : py + 14) + "px";
    };
    box.onpointerleave = () => {
        hover.setAttribute("visibility", "hidden");
        tip.hidden = true;
    };
};

if (box) {
    draw();
    window.addEventListener("resize", draw);
}

const pilotError = document.getElementById("pilot-error");

// Envoie une demande au serveur, puis recharge la page pour montrer le nouvel état
const send = async (action, values = {}) => {
    const buttons = document.querySelectorAll("button");
    pilotError.hidden = true;
    buttons.forEach((button) => button.disabled = true);
    let message = "La demande n'a pas pu être confirmée. Rechargez la page pour vérifier l'état.";
    try {
        const response = await fetch("/eau-chaude/" + action, {method: "POST", body: new URLSearchParams(values)});
        if (response.status === 400) message = (await response.json()).error;
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        location.reload();
    } catch (error) {
        console.log(error);
        pilotError.textContent = message;
        pilotError.hidden = false;
        pilotError.scrollIntoView({block: "center"});
        buttons.forEach((button) => button.disabled = false);
    }
};

document.querySelectorAll("[data-action]").forEach((button) => {
    button.onclick = () => send(button.dataset.action);
});

document.querySelectorAll("[data-periode]").forEach((form) => {
    const input = form.querySelector("input");
    form.querySelectorAll("[data-step]").forEach((button) => {
        button.onclick = () => button.dataset.step > 0 ? input.stepUp() : input.stepDown();
    });
    form.onsubmit = (event) => {
        event.preventDefault();
        send("consigne", {periode: form.dataset.periode, valeur: input.value});
    };
});
