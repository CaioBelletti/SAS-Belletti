const COLORS = {
    azul: ["#091226", "#183f87", "#8fceff"],
    violeta: ["#151026", "#502780", "#e4b8ff"],
    rosa: ["#170e25", "#6b275b", "#ffb6e9"],
    verde: ["#0b1b24", "#12585a", "#b0ffdf"],
    abertura: ["#151126", "#362963", "#ffd69a"],
};

function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, r);
}

function glass(ctx, x, y, w, h, radius = 33) {
    const gradient = ctx.createLinearGradient(x, y, x + w * .4, y + h);
    gradient.addColorStop(0, "#ccd3ff39");
    gradient.addColorStop(.29, "#2f3d605c");
    gradient.addColorStop(1, "#0d1028a0");
    roundRect(ctx, x, y, w, h, radius);
    ctx.fillStyle = gradient;
    ctx.fill();
    ctx.strokeStyle = "#d0d4ff55";
    ctx.lineWidth = 2;
    ctx.stroke();
}

function word(ctx, text, x, y, font, color) {
    ctx.font = font;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillStyle = color;
    ctx.fillText(text, x, y);
}

const plates = new Map();

function backdrop(color) {
    if (plates.has(color)) return plates.get(color);
    const canvas = document.createElement("canvas");
    canvas.width = 1080;
    canvas.height = 1920;
    const ctx = canvas.getContext("2d");
    const [base, glow, accent] = COLORS[color] ?? COLORS.azul;
    ctx.fillStyle = base;
    ctx.fillRect(0, 0, 1080, 1920);
    for (const [x, y, r, tint] of [[175, 730, 800, glow], [1030, 1390, 645, accent + "30"]]) {
        const gradient = ctx.createRadialGradient(x, y, 0, x, y, r);
        gradient.addColorStop(0, tint);
        gradient.addColorStop(1, tint.slice(0, 7) + "00");
        ctx.fillStyle = gradient;
        ctx.fillRect(0, 0, 1080, 1920);
    }
    ctx.save();
    ctx.filter = "blur(10px)";
    for (const [x, y, radius] of [[-105, 1020, 355], [1060, 440, 382], [1000, 1310, 365]]) {
        ctx.beginPath();
        ctx.ellipse(x, y, radius, radius * 1.29, 0, 0, Math.PI * 2);
        ctx.strokeStyle = accent + "28";
        ctx.lineWidth = 16;
        ctx.stroke();
    }
    ctx.restore();
    plates.set(color, canvas);
    return canvas;
}

function card(ctx, source, clip, elapsed) {
    const [width, height] = [source.naturalWidth, source.naturalHeight];
    const stack = clip.combeiro.layout === "stack";
    const center = stack ? 288 : 533;
    glass(ctx, stack ? 88 : 194, 506, stack ? 403 : 678, 750, 42);
    const progress = Math.min(1, Math.max(0, elapsed / .69));
    const remaining = clip.motion === "none" ? 0 : (1 - progress) ** 3;
    const scale = Math.min((stack ? 345 : 519) / width, 700 / height) * clip.zoom * (1 - remaining * .13);
    const w = width * scale;
    const h = height * scale;
    ctx.save();
    ctx.translate(center + clip.x * 1080, 869 + clip.y * 1920 + 46 * remaining);
    ctx.rotate(.075 * remaining);
    ctx.shadowColor = "#000a";
    ctx.shadowBlur = 20;
    roundRect(ctx, -w / 2 - 6, -h / 2 - 6, w + 12, h + 12, 16);
    ctx.fillStyle = "#0b0d1b";
    ctx.fill();
    ctx.shadowBlur = 0;
    roundRect(ctx, -w / 2, -h / 2, w, h, 11);
    ctx.clip();
    ctx.drawImage(source, -w / 2, -h / 2, w, h);
    ctx.restore();
}

function avatar(ctx, source, project, clip, timestamp, elapsed) {
    const {mouth, voice} = clip.combeiro;
    const track = project.audio.find(audio => audio.id === voice);
    const at = track && !track.muted && track.volume > 0 ? timestamp - track.start : -1;
    const active = at >= 0 && at < (track?.out ?? 0) - (track?.in ?? 0);
    const index = (at + (track?.in ?? 0)) * 30;
    const first = Math.floor(index);
    const mix = index - first;
    const a = active ? (mouth[first * 2] ?? 0) * (1 - mix) + (mouth[(first + 1) * 2] ?? 0) * mix : 0;
    const o = active ? (mouth[first * 2 + 1] ?? 0) * (1 - mix) + (mouth[(first + 1) * 2 + 1] ?? 0) * mix : 0;
    const blinkTime = (elapsed + .55) % 2.86;
    const blink = Math.max(0, 1 - Math.abs(blinkTime - 1.91) / .105) ** 1.2;
    const w = 868 * clip.zoom;
    const h = w * 700 / 480;
    const x = (1080 - w) / 2 + clip.x * 1080;
    const y = 393 + clip.y * 1920;
    const pose = (id, opacity) => {
        ctx.globalAlpha = opacity;
        ctx.drawImage(source, id % 4 * 480, Math.floor(id / 4) * 700, 480, 700, x, y, w, h);
    };

    // Use a single flat composite for the portrait so identical feathered edges
    // retain the same opacity in every pose. Only the mouth and eyes are blended.
    ctx.save();
    pose(0, 1);
    const opening = Math.max(a, o);
    if (opening > .015) {
        const rounded = o > a * .76;
        const level = Math.min(3, Math.max(1, Math.ceil(opening * 3)));
        ctx.save();
        ctx.beginPath();
        ctx.ellipse(x + w * .5, y + h * .465, w * .25, h * .135, 0, 0, Math.PI * 2);
        ctx.clip();
        pose(rounded ? 3 + level : level, Math.min(1, opening * 1.75));
        ctx.restore();
    }
    if (blink > 0) {
        ctx.save();
        ctx.beginPath();
        ctx.ellipse(x + w * .5, y + h * .31, w * .27, h * .075, 0, 0, Math.PI * 2);
        ctx.clip();
        pose(7, blink);
        ctx.restore();
    }
    ctx.restore();
}

function exile(ctx, accent, elapsed, timing) {
    glass(ctx, 121, 519, 809, 790, 45);
    const stage = elapsed - timing;
    if (stage >= 1.10) {
        word(ctx, "0", 527, 835, "800 320px system-ui", "#fff6f1");
        word(ctx, "CARTAS NO GRIMÓRIO", 527, 1127, "750 31px system-ui", accent);
        return;
    }
    ctx.strokeStyle = accent + "6a";
    ctx.lineWidth = 3;
    for (let i = 0; i < 4; i += 1) {
        ctx.beginPath();
        ctx.ellipse(688, 864, 92 + 23 * i, 126 + 28 * i, 0, 0, Math.PI * 2);
        ctx.stroke();
    }
    for (let i = 0; i < 8; i += 1) {
        const p = Math.min(1, Math.max(0, (stage - i * .045) / .73));
        if (p >= 1) continue;
        const progress = 1 - (1 - p) ** 3;
        const w = 180 - progress * 84;
        roundRect(ctx, 254 + i * 6 + 348 * progress, 768 - i * 7 - 93 * Math.sin(Math.PI * p), w, w * 1.38, 18);
        ctx.fillStyle = "#293457";
        ctx.fill();
        ctx.strokeStyle = accent;
        ctx.stroke();
    }
    word(ctx, "GRIMÓRIO", 331, 1169, "650 25px system-ui", accent);
    word(ctx, "EXÍLIO", 715, 1169, "650 25px system-ui", accent);
}

function result(ctx, accent) {
    for (const [x, label] of [[128, "DEVOÇÃO AO AZUL"], [621, "CARTAS NO GRIMÓRIO"]]) {
        glass(ctx, x, 623, 315, 446);
        word(ctx, label, x + 157, 702, "650 22px system-ui", accent);
        word(ctx, "0", x + 157, 861, "800 184px system-ui", "#fff7ef");
    }
    word(ctx, "≥", 533, 851, "700 93px system-ui", accent);
}

export function drawCombeiro(ctx, project, clip, source, elapsed, timestamp, assets) {
    const {layout, color, action} = clip.combeiro;
    const accent = (COLORS[color] ?? COLORS.azul)[2];
    ctx.drawImage(backdrop(color), 0, 0);
    if (layout === "host") {
        avatar(ctx, source, project, clip, timestamp, elapsed);
        const symbols = Array.from(clip.combeiro.mana ?? "");
        for (const [i, symbol] of symbols.entries()) {
            const icon = assets?.get(project.combeiro?.mana?.[symbol])?.element;
            const phase = elapsed - clip.combeiro.manaAt - .10 * i;
            if (!icon || phase < 0) continue;
            const x = 532 + (i - (symbols.length - 1) / 2) * 78;
            ctx.drawImage(icon, x - 29, 1350 + 13 * (1 - Math.min(1, phase / .34)), 58, 58);
        }
    }
    if (layout === "card" || layout === "stack") card(ctx, source, clip, elapsed);
    if (layout === "exile") exile(ctx, accent, elapsed, action);
    if (layout === "result") result(ctx, accent);
    if (layout === "summary") glass(ctx, 120, 475, 820, 813, 45);
    const identity = assets?.get(project.combeiro?.brand)?.element;
    if (identity) {
        if (layout === "host") ctx.drawImage(identity, 65, 27, 145, 182, 65, 27, 145, 182);
        ctx.drawImage(identity, 80, 1605, 102, 105, 80, 1605, 102, 105);
    }
    glass(ctx, 579, 72, 378, 95, 26);
    word(ctx, "DICA DO COMBEIRO", 768, 101, "800 30px system-ui", "#fff8ed");
    word(ctx, "TODA SEXTA-FEIRA", 768, 140, "650 21px system-ui", accent);
}
