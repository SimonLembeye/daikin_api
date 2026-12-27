// Courbes de l'historique, sans bibliothèque externe.
const LINES = [
    {key: "depart", name: "Départ d'eau", css: "hot"},
    {key: "ballon", name: "Ballon", css: "tank"},
    {key: "consigne", name: "Consigne du ballon", css: "target"},
    {key: "exterieur", name: "Extérieur", css: "outside"},
];
const BARS = [
    {key: "ballon", name: "Eau chaude", css: "tank"},
    {key: "chauffage", name: "Chauffage", css: "hot"},
];
const HEIGHT = 300;
const PAD = {left: 48, right: 14, top: 14, bottom: 30};

const $ = (id) => document.getElementById(id);
const number = (value, digits = 1) => value.toLocaleString("fr-FR", {maximumFractionDigits: digits});
// L'heure affichée est celle de la maison, où que soit le téléphone
const date = (seconds, options) =>
    new Intl.DateTimeFormat("fr-FR", {timeZone: "Europe/Paris", ...options}).format(new Date(seconds * 1000));
const clock = (seconds) => date(seconds, {hour: "2-digit", minute: "2-digit"});

const state = {period: "jour", back: 0, data: null, request: 0};

const titles = {
    heure: (d) => `${date(d.debut, {weekday: "short", day: "numeric", month: "long"})}, ${clock(d.debut)} – ${clock(d.fin)}`,
    jour: (d) => date(d.debut, {weekday: "long", day: "numeric", month: "long", year: "numeric"}),
    semaine: (d) => `${date(d.debut, {day: "numeric", month: "short"})} – ${date(d.fin - 7200, {day: "numeric", month: "short", year: "numeric"})}`,
    mois: (d) => date(d.debut, {month: "long", year: "numeric"}),
    annee: (d) => date(d.debut, {year: "numeric"}),
};

const legend = (series) =>
    series.map((s) => `<span><i class="key key-${s.css}"></i>${s.name}</span>`).join("");

const scale = (low, high) => {
    const step = [1, 2, 5, 10, 20, 50, 100, 200, 500, 1000].find((s) => (high - low) / s <= 6) || 2000;
    return {step, low: Math.floor(low / step) * step, high: Math.max(Math.ceil(high / step), Math.floor(low / step) + 1) * step};
};

const grid = (axis, y, width, unit) => {
    let svg = "";
    for (let value = axis.low; value <= axis.high; value += axis.step) {
        svg += `<line class="chart-grid" x1="${PAD.left}" x2="${width - PAD.right}" y1="${y(value)}" y2="${y(value)}"/>`;
        svg += `<text x="${PAD.left - 8}" y="${y(value) + 4}" text-anchor="end">${value}${unit}</text>`;
    }
    return svg;
};

// Repères de l'axe du temps : [secondes, texte]
const ticks = (data, narrow) => {
    const list = [];
    const day = 86400;
    if (data.periode === "heure") {
        for (let t = data.debut; t <= data.fin; t += narrow ? 1200 : 600) list.push([t, clock(t)]);
    } else if (data.periode === "jour") {
        for (let t = data.debut; t <= data.fin; t += (narrow ? 6 : 3) * 3600) list.push([t, date(t, {hour: "numeric"})]);
    } else if (data.periode === "semaine") {
        for (let t = data.debut + day / 2; t < data.fin; t += day) list.push([t, date(t, narrow ? {weekday: "short"} : {weekday: "short", day: "numeric"})]);
    } else if (data.periode === "mois") {
        for (let t = data.debut + day / 2; t < data.fin; t += (narrow ? 7 : 3) * day) list.push([t, date(t, {day: "numeric"})]);
    } else {
        const month = (data.fin - data.debut) / 12;
        for (let i = 0; i < 12; i += narrow ? 3 : 1) list.push([data.debut + (i + 0.5) * month, date(data.debut + (i + 0.5) * month, {month: "short"})]);
    }
    return list;
};

const attachTip = (box, find) => {
    const tip = box.querySelector(".chart-tip");
    const cursor = box.querySelector(".chart-cursor");
    box.onpointermove = (event) => {
        const found = find(event.clientX - box.getBoundingClientRect().left);
        if (!found) return;
        cursor.setAttribute("x1", found.x);
        cursor.setAttribute("x2", found.x);
        cursor.setAttribute("visibility", "visible");
        tip.innerHTML = found.html;
        tip.hidden = false;
        const side = found.x + 14 + tip.offsetWidth > box.clientWidth ? found.x - 14 - tip.offsetWidth : found.x + 14;
        tip.style.left = Math.max(side, 0) + "px";
        tip.style.top = PAD.top + "px";
    };
    box.onpointerleave = () => {
        tip.hidden = true;
        cursor.setAttribute("visibility", "hidden");
    };
};

const frame = (box, width, svg) => {
    box.innerHTML = `<svg width="${width}" height="${HEIGHT}">${svg}` +
        `<line class="chart-cursor" visibility="hidden" y1="${PAD.top}" y2="${HEIGHT - PAD.bottom}"/></svg><div class="chart-tip" hidden></div>`;
};

const empty = (box, text) => {
    box.innerHTML = `<p class="chart-empty">${text}</p>`;
    box.onpointermove = box.onpointerleave = null;
};

const drawTemperatures = (data) => {
    const box = $("temperature-chart");
    const points = data.points;
    $("temperature-legend").innerHTML = points.length ? legend(LINES) : "";
    if (!points.length) return empty(box, "Pas encore de mesure sur cette période.");
    const width = box.clientWidth;
    const values = points.flatMap((p) => LINES.map((l) => p[l.key])).filter((v) => v !== null);
    const axis = scale(Math.min(...values), Math.max(...values));
    const x = (t) => PAD.left + ((t - data.debut) / (data.fin - data.debut)) * (width - PAD.left - PAD.right);
    const y = (v) => PAD.top + ((axis.high - v) / (axis.high - axis.low)) * (HEIGHT - PAD.top - PAD.bottom);
    const middle = data.finesse > 300 ? data.finesse / 2 : 0;
    let svg = grid(axis, y, width, " °C");
    ticks(data, width < 500).forEach(([t, text]) => svg += `<text x="${x(t)}" y="${HEIGHT - 8}" text-anchor="middle">${text}</text>`);
    LINES.forEach((line) => {
        // La courbe s'interrompt quand il manque des mesures, au lieu de relier les deux bords du trou
        let path = "", last = null;
        points.forEach((p) => {
            if (p[line.key] === null) return;
            const joined = last !== null && p.t - last <= data.finesse * 3;
            // Un point isolé reste visible grâce aux bouts arrondis du trait
            path += `${joined ? "L" : "M"}${x(p.t + middle)},${y(p[line.key])}` + (joined ? "" : "h0.01");
            last = p.t;
        });
        svg += `<path class="line line-${line.css}" d="${path}"/>`;
    });
    frame(box, width, svg);
    const when = (t) => data.periode === "annee" ? date(t, {day: "numeric", month: "long"})
        : data.periode === "heure" || data.periode === "jour" ? clock(t)
        : `${date(t, {weekday: "short", day: "numeric", month: "short"})}, ${clock(t)}`;
    attachTip(box, (px) => {
        const p = points.reduce((a, b) => Math.abs(x(b.t + middle) - px) < Math.abs(x(a.t + middle) - px) ? b : a);
        const rows = LINES.filter((l) => p[l.key] !== null).map((l) => `<i class="key key-${l.css}"></i>${l.name} : <b>${number(p[l.key])} °C</b>`);
        return {x: x(p.t + middle), html: [when(p.t), ...rows].join("<br>")};
    });
};

const drawEnergy = (data) => {
    const box = $("energy-chart");
    $("energy-card").hidden = !data.pas;
    if (!data.pas) return;
    const rows = data.consommations;
    $("energy-legend").innerHTML = rows.length ? legend(BARS) : "";
    const sum = (key) => rows.reduce((total, row) => total + (row[key] || 0), 0);
    $("energy-total").textContent = rows.length ? `Eau chaude ${number(sum("ballon"))} kWh, chauffage ${number(sum("chauffage"))} kWh` : "";
    if (!rows.length) return empty(box, "Pas encore de consommation sur cette période.");
    const width = box.clientWidth;
    // Rang de la barre, calculé sur le texte de la date (heure locale de la pompe)
    const days = Math.round((data.fin - data.debut) / 86400);
    const first = Date.UTC(...date(data.debut, {year: "numeric", month: "2-digit", day: "2-digit"}).split("/").reverse().map((v, i) => v - (i === 1 ? 1 : 0)));
    const slot = {
        "2h": [12, (d) => +d.slice(11, 13) / 2],
        jour: [days, (d) => Math.round((Date.parse(d.slice(0, 10) + "T00:00:00Z") - first) / 86400000)],
        mois: [12, (d) => +d.slice(5, 7) - 1],
    }[data.pas];
    const axis = scale(0, Math.max(...rows.map((r) => (r.ballon || 0) + (r.chauffage || 0)), 1));
    const space = (width - PAD.left - PAD.right) / slot[0];
    const thick = Math.min(space * 0.7, 36);
    const center = (row) => PAD.left + (slot[1](row.debut) + 0.5) * space;
    const y = (v) => PAD.top + ((axis.high - v) / (axis.high - axis.low)) * (HEIGHT - PAD.top - PAD.bottom);
    let svg = grid(axis, y, width, "");
    const x = (t) => PAD.left + ((t - data.debut) / (data.fin - data.debut)) * (width - PAD.left - PAD.right);
    ticks(data, width < 500).forEach(([t, text]) => svg += `<text x="${x(t)}" y="${HEIGHT - 8}" text-anchor="middle">${text}</text>`);
    rows.forEach((row) => {
        let base = 0;
        BARS.filter((b) => row[b.key]).forEach((b) => {
            const tall = y(base) - y(base + row[b.key]) - (base ? 2 : 0);
            if (tall > 0) svg += `<rect class="bar-${b.css}" x="${center(row) - thick / 2}" y="${y(base + row[b.key])}" width="${thick}" height="${tall}" rx="2"/>`;
            base += row[b.key];
        });
    });
    frame(box, width, svg);
    const when = (d) => data.pas === "2h" ? `${+d.slice(11, 13)} h – ${+d.slice(11, 13) + 2} h`
        : data.pas === "mois" ? date(Date.parse(d.slice(0, 10) + "T12:00:00Z") / 1000, {month: "long", year: "numeric"})
        : date(Date.parse(d.slice(0, 10) + "T12:00:00Z") / 1000, {weekday: "long", day: "numeric", month: "long"});
    attachTip(box, (px) => {
        const row = rows.reduce((a, b) => Math.abs(center(b) - px) < Math.abs(center(a) - px) ? b : a);
        const lines = BARS.filter((b) => row[b.key] !== undefined).map((b) => `<i class="key key-${b.css}"></i>${b.name} : <b>${number(row[b.key])} kWh</b>`);
        return {x: center(row), html: [when(row.debut), ...lines].join("<br>")};
    });
};

const drawTables = (data) => {
    const rows = [...LINES, {key: "decalage", name: "Décalage du chauffage"}];
    $("summary").innerHTML = data.bilan
        ? "<tr><th></th><th>Min.</th><th>Moy.</th><th>Max.</th></tr>" + rows.map((r) =>
            `<tr><th>${r.name}</th>` + ["min", "moy", "max"].map((k) => {
                const value = data.bilan[`${r.key}_${k}`];
                return `<td>${value === null ? "–" : number(value)}</td>`;
            }).join("") + "</tr>").join("")
        : "<tr><td>Pas encore de mesure sur cette période.</td></tr>";
    const list = $("events");
    list.textContent = data.journal.length ? "" : "Aucun changement sur cette période.";
    data.journal.forEach((e) => {
        const item = document.createElement("li");
        const when = document.createElement("span");
        when.textContent = date(e.instant, {day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit"});
        item.append(when, e.texte);
        list.append(item);
    });
};

const draw = () => {
    if (!state.data) return;
    drawTemperatures(state.data);
    drawEnergy(state.data);
};

const load = async () => {
    const request = ++state.request;
    document.querySelectorAll("[data-period]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.period === state.period));
    $("next").disabled = state.back === 0;
    try {
        const response = await fetch(`/historique/donnees?periode=${state.period}&recul=${state.back}`);
        if (!response.ok) throw new Error(`HTTP ${response.status}`);
        const data = await response.json();
        // Une réponse plus ancienne ne doit pas remplacer la période demandée entre-temps
        if (request !== state.request) return;
        state.data = data;
        $("history-error").hidden = true;
        $("period-title").textContent = titles[data.periode](data);
        $("last").textContent = data.derniere
            ? `Dernière mesure le ${date(data.derniere, {day: "numeric", month: "long"})} à ${clock(data.derniere)}`
            : "Aucune mesure enregistrée pour l'instant";
        draw();
        drawTables(data);
    } catch (error) {
        console.log(error);
        if (request !== state.request) return;
        $("history-error").textContent = "L'historique n'a pas pu être chargé. Rechargez la page.";
        $("history-error").hidden = false;
    }
};

document.querySelectorAll("[data-period]").forEach((button) => {
    button.onclick = () => {
        state.period = button.dataset.period;
        state.back = 0;
        load();
    };
});
$("previous").onclick = () => { state.back++; load(); };
$("next").onclick = () => { state.back--; load(); };
window.addEventListener("resize", draw);
setInterval(() => { if (state.back === 0) load(); }, 300000);
load();
