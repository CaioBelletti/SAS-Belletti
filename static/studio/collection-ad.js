export const SCENES = [
    {id: "hook", label: "Abertura", length: 3, y: .26, motion: "pop"},
    {id: "proof", label: "Coleção", length: 4.3, y: .25, motion: "slide"},
    {id: "contact", label: "Chamada final", length: 3.3, y: .54, motion: "slide"},
];

export const AD_FONTS = [
    ["barlow", "Barlow Condensed"], ["dm", "DM Sans"], ["auto", "Padrão do Estúdio"],
];

export function createCollectionAd(model, {name, texts, font, shots, detail}) {
    const fallback = shots.find(Boolean);
    if (!fallback) throw new Error("Adicione pelo menos uma foto ou um vídeo da coleção.");
    const project = model.draft();
    project.title = name.trim() || "Compramos Coleções";
    project.collectionAd = {detail: detail?.id ?? null};
    const media = [ ...shots.filter(Boolean), ...(detail ? [detail] : []) ];
    project.assets = [...new Map(media.map(asset => [asset.id, asset])).values()].map(({id, kind, name, duration}) => (
        {id, kind, name, duration}
    ));
    let start = 0;
    for (const [index, scene] of SCENES.entries()) {
        const asset = shots[index] ?? fallback;
        const length = asset.kind === "image" ? scene.length : Math.min(asset.duration, scene.length);
        const inPoint = asset.kind === "video" && !shots[index]
            ? model.time(Math.max(0, (asset.duration - length) * index / (SCENES.length - 1))) : 0;
        const clip = {
            id: crypto.randomUUID(), asset: asset.id, in: inPoint, out: model.time(inPoint + length),
            x: 0, y: 0, fit: "cover", zoom: 1, motion: "collection", volume: 1, muted: true,
            brightness: 1, contrast: 1, saturation: 1, collectionScene: scene.id,
        };
        project.visuals.push(clip);
        const end = model.time(start + length);
        project.titles.push({
            ...model.textLayer("title", start, end, texts[index]),
            x: .455, y: scene.y, size: scene.id === "contact" ? .092 : .105, limit: .68,
            style: "impact", font, motion: scene.motion, color: "#fff6e3", accent: "#ffcc73",
            scene: clip.id, adPlate: scene.id,
        });
        start = end;
    }
    return project;
}

export function replaceShot(model, project, clip, asset) {
    const length = clip.out - clip.in;
    model.editVisuals(project, () => {
        clip.asset = asset.id;
        clip.in = 0;
        clip.out = model.time(asset.kind === "image" ? length : Math.min(length, asset.duration));
    });
}

export function adMotion(scene, progress) {
    const eased = 1 - (1 - progress) ** 3;
    if (scene === "hook") return 1 + .085 * eased;
    if (scene === "proof") return 1 + .045 * eased;
    return 1.055 - .055 * eased;
}

export function drawAdFurniture(ctx, assets, brand, visual, detailId, elapsed, revised = false) {
    if (brand?.naturalWidth) {
        const h = 92;
        const w = h * brand.naturalWidth / brand.naturalHeight;
        const top = revised ? 140 : 266;
        ctx.beginPath();
        ctx.roundRect(105, top, w + 29, h + 20, 24);
        ctx.fillStyle = "#0e1c2da8";
        ctx.fill();
        ctx.drawImage(brand, 119, top + 10, w, h);
    }
    const detail = visual.collectionScene === "proof" && assets?.get(detailId)?.element;
    if (!detail?.naturalWidth) return;
    const entry = 1 - (1 - Math.min(1, Math.max(0, (elapsed - .12) / .46))) ** 3;
    if (!entry) return;
    ctx.save();
    ctx.globalAlpha = entry;
    ctx.translate((revised ? 824 : 713) + (1 - entry) * 102, revised ? 1080 : 881);
    ctx.rotate((7 * (1 - entry) - 3) * Math.PI / 180);
    const w = revised ? 178 : 272;
    const h = revised ? 236 : 362;
    ctx.beginPath();
    ctx.roundRect(-w / 2, -h / 2, w, h, 23);
    ctx.strokeStyle = "#b8e8fa";
    ctx.lineWidth = 4;
    ctx.stroke();
    ctx.clip();
    const scale = Math.max(w / detail.naturalWidth, h / detail.naturalHeight);
    ctx.drawImage(detail, -detail.naturalWidth * scale / 2, -detail.naturalHeight * scale / 2,
        detail.naturalWidth * scale, detail.naturalHeight * scale);
    ctx.restore();
}
