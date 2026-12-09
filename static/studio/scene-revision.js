import {drawProduct3D} from "./product-3d.js";

const backgrounds = {quiet: "Fundo discreto", glass: "Fundo com vidro", neon: "Fundo luminoso"};
const subjects = {cards: "Cartas animadas em sequência", focus: "Mídia em destaque"};
const paces = {gentle: "Movimento suave", dynamic: "Movimento dinâmico"};
const cameras = {orbit: "Câmera em órbita", push: "Câmera em aproximação", lift: "Câmera em elevação"};

const swatches = {
    azul: "#69d6fa", dourado: "#ffca79", roxo: "#b7a1ff",
    verde: "#80e4be", rosa: "#ff9bb1", laranja: "#ffb276",
};

export function reviseScene(instruction, current, preferredMode) {
    const words = instruction.normalize("NFD").replace(/\p{Diacritic}/gu, "").toLowerCase().trim();
    const requested = words.match(/\b(?:2d|3d)\b/g)?.at(-1);
    const mode = requested ?? preferredMode ?? current?.mode ?? "2d";
    const next = {...(current ?? {background: "glass", subject: "focus", pace: "gentle", accent: swatches.azul}), mode};
    const color = words.match(/#[0-9a-f]{6}\b/)?.[0] ?? swatches[words.match(/\b(?:azul|dourado|roxo|verde|rosa|laranja)\b/)?.[0]];
    const options = [
        [/\b(vidro|glass|glassmorphism|glassphormis)\b/, "background", "glass"],
        [/\b(neon|luminos[oa]|brilho)\b/, "background", "neon"],
        [/\b(discret[oa]|limp[oa]|minimalista|simples|sem neon|sem brilho)\b/, "background", "quiet"],
        [/\b(cartas?|baralho|deck)\b/, "subject", "cards"],
        [/\b(sem cartas|sem baralho|so a (foto|imagem|midia)|destaque da (foto|imagem|midia))\b/, "subject", "focus"],
        [/\b(?:suave|pausad[oa]|calm[oa]|lent[oa])s?\b/, "pace", "gentle"],
        [/\b(?:(?:dinamic[oa]|energetic[oa]|rapid[oa])s?|agil|ageis)\b/, "pace", "dynamic"],
    ];
    let recognized = Boolean(requested || color || (current && mode !== (current.mode ?? "2d"))) || /\bvetorial\b/.test(words);
    if (mode === "3d") {
        next.camera = current?.camera ?? "orbit";
        options.push(
            [/\b(orbit\w*|gir\w*|meia volta)\b/, "camera", "orbit"],
            [/\b(aproxim\w*|zoom)\b/, "camera", "push"],
            [/\b(elev\w*|sub[aei]\w*|revel\w*|de cima)\b/, "camera", "lift"],
        );
    } else {
        delete next.camera;
    }
    for (const [pattern, key, value] of options) {
        if (!pattern.test(words)) continue;
        next[key] = value;
        recognized = true;
    }
    if (!recognized) {
        throw new Error("Descreva uma mudança de fundo, cor, ritmo, câmera ou animação das cartas.");
    }
    if (color) next.accent = color;
    if (current && Object.keys(next).every(key => next[key] === (key === "mode" ? current.mode ?? "2d" : current[key]))) {
        throw new Error("A cena já usa esses ajustes. Peça outra mudança para comparar.");
    }
    return next;
}

export function describeScene({mode, background, subject, pace, accent, camera}) {
    return [mode === "3d" ? "3D" : "2D", cameras[camera], backgrounds[background],
        subjects[subject], paces[pace], `Destaque ${accent}`].filter(Boolean).join(" · ");
}

export const sceneCheckpoints = duration => [.14, .50, .88].map(fraction => duration * fraction);

export function applySceneRevision(clip, design) {
    clip.previousSceneRevision = clip.sceneRevision ?? null;
    clip.sceneRevision = design;
}

const W = 1080;
const H = 1920;
const rise = (elapsed, delay, length) => 1 - (1 - Math.max(0, Math.min(1, (elapsed - delay) / length))) ** 3;

function rectangle(ctx, x, y, w, h, radius, fill, stroke) {
    ctx.beginPath();
    ctx.roundRect(x, y, w, h, radius);
    ctx.fillStyle = fill;
    ctx.fill();
    if (stroke) {
        ctx.strokeStyle = stroke;
        ctx.lineWidth = 2;
        ctx.stroke();
    }
}

function drawBackdrop(ctx, design, elapsed) {
    const {background, accent} = design;
    const studio = ctx.createLinearGradient(0, 0, W, H);
    studio.addColorStop(0, background === "quiet" ? "#16232c" : "#13182b");
    studio.addColorStop(.64, "#10131e");
    studio.addColorStop(1, "#090b12");
    ctx.fillStyle = studio;
    ctx.fillRect(0, 0, W, H);
    if (background === "quiet") return;
    const center = 450 + Math.sin(elapsed * .6) * 120;
    const light = ctx.createRadialGradient(center, 850, 10, center, 850, 685);
    light.addColorStop(0, `${accent}${background === "neon" ? "61" : "32"}`);
    light.addColorStop(1, `${accent}00`);
    ctx.fillStyle = light;
    ctx.fillRect(0, 0, W, H);
    if (background === "glass") {
        rectangle(ctx, 112, 415, 856, 887, 67, "#ffffff09", "#ffffff23");
    }
}

function drawCard(ctx, x, y, angle, progress, accent, direction) {
    const width = 262;
    const height = 390;
    ctx.save();
    ctx.globalAlpha = progress;
    ctx.translate(x - direction * (1 - progress) * 130, y + (1 - progress) * 120);
    ctx.rotate(angle * progress);
    rectangle(ctx, -width / 2, -height / 2, width, height, 26, "#141d2d", `${accent}b0`);
    rectangle(ctx, -width / 2 + 24, -height / 2 + 26, width - 48, height - 52, 18, `${accent}1e`, `${accent}42`);
    ctx.beginPath();
    ctx.moveTo(0, -82);
    ctx.lineTo(65, 0);
    ctx.lineTo(0, 82);
    ctx.lineTo(-65, 0);
    ctx.closePath();
    ctx.fillStyle = `${accent}18`;
    ctx.fill();
    ctx.strokeStyle = `${accent}bd`;
    ctx.stroke();
    ctx.restore();
}

export function drawSceneRevision(ctx, design, source, elapsed, duration, visual) {
    drawBackdrop(ctx, design, elapsed);
    if (design.mode === "3d") {
        drawProduct3D(ctx, design, source, elapsed, duration, visual);
        return;
    }
    const tempo = design.pace === "dynamic" ? .72 : 1;
    const span = Math.min(1, duration / 1.8) * tempo;
    if (design.subject === "cards") {
        drawCard(ctx, 229, 816, -.23, rise(elapsed, .10 * span, .46 * span), design.accent, -1);
        drawCard(ctx, 825, 865, .22, rise(elapsed, .25 * span, .46 * span), design.accent, 1);
    }
    const sw = source?.videoWidth || source?.naturalWidth || source?.width;
    const sh = source?.videoHeight || source?.naturalHeight || source?.height;
    if (!sw || !sh) return;
    const card = design.subject === "cards";
    const progress = rise(elapsed, .02 * span, .38 * span);
    const width = card ? 538 : 790;
    const height = card ? 678 : 710;
    ctx.save();
    ctx.globalAlpha = progress;
    ctx.translate(W / 2, 860 + (1 - progress) * 54);
    const scale = .94 + progress * .06;
    ctx.scale(scale, scale);
    rectangle(ctx, -width / 2 - 6, -height / 2 - 6, width + 12, height + 12, 31, "#0b1119", `${design.accent}c8`);
    ctx.beginPath();
    ctx.roundRect(-width / 2, -height / 2, width, height, 26);
    ctx.clip();
    const cover = visual.fit === "cover";
    const zoom = (cover ? Math.max(width / sw, height / sh) : Math.min(width / sw, height / sh)) * visual.zoom;
    const {brightness = 1, contrast = 1, saturation = 1} = visual;
    if (brightness !== 1 || contrast !== 1 || saturation !== 1) {
        ctx.filter = `brightness(${brightness}) contrast(${contrast}) saturate(${saturation})`;
    }
    ctx.drawImage(source, -sw * zoom / 2 + visual.x * width, -sh * zoom / 2 + visual.y * height, sw * zoom, sh * zoom);
    ctx.restore();
}
