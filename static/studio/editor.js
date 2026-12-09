import {setupSceneReview} from "./scene-review.js";

const root = document.querySelector("#reel-studio");
const byId = id => document.getElementById(id);

async function startStudio() {
    const [model, renderer, collectionAd] = await Promise.all([
        import(root.dataset.model), import(root.dataset.renderer), import(root.dataset.collectionAd),
    ]);
    const store = await model.openStudioStorage(root.dataset.user);
    const brand = new Image();
    brand.src = root.dataset.brand;
    const studioArtwork = Promise.allSettled([
        brand.decode(), document.fonts.load('800 32px "Belletti Barlow"'),
        document.fonts.load('800 32px "Belletti DM"'),
    ]);
    const canvas = byId("preview-canvas");
    const frame = byId("frame");
    const inspector = byId("inspector-content");
    const projectSelect = byId("project-select");
    const mediaInput = byId("media-input");
    const replaceInput = byId("replace-visual-input");
    const adDialog = byId("collection-ad-dialog");
    const reviewDialog = byId("scene-review-dialog");
    const overlayBox = byId("selection-box");
    const tracks = byId("tracks");
    const types = {visuals: "Imagem / vídeo", titles: "Título", captions: "Legenda", audio: "Áudio"};
    const assetKinds = {image: "Foto", video: "Vídeo", audio: "Áudio"};
    const assets = new Map();
    const history = [];
    const future = [];
    let projects = await store.projects();
    let project;
    let selection = null;
    let cursor = 0;
    let boxes = [];
    let playing = false;
    let startedAt = 0;
    let playRequest;
    let drag = null;
    let busy = false;
    let dirty = false;
    let saveTimeout;
    let saving = null;
    let exporting = null;
    let downloadUrl;
    let lastVisualId = null;
    let replaceTarget;
    const audioPreviews = new Map();
    const openSceneReview = setupSceneReview(reviewDialog, model, renderer, (projectId, clipId, apply) => {
        if (project.id !== projectId) return;
        const clip = project.visuals.find(item => item.id === clipId);
        if (clip) update(() => apply(clip));
    });

    function showNotice(message) {
        const notice = byId("notice");
        notice.textContent = message;
        notice.hidden = !message;
    }

    function saveState(text) {
        byId("save-state").textContent = text;
    }

    function setBusy(value) {
        busy = value;
        projectSelect.disabled = value;
        byId("new-project").disabled = value;
        byId("import-media").disabled = value;
        byId("open-collection-ad").disabled = value;
        byId("open-combeiro").disabled = value;
        updateControls();
    }

    function remember(previous) {
        history.push(previous);
        if (history.length > 50) history.shift();
        future.length = 0;
    }

    function scheduleSave() {
        dirty = true;
        saveState("Salvando…");
        clearTimeout(saveTimeout);
        saveTimeout = setTimeout(() => void flushSave().catch(() => {}), 250);
    }

    function flushSave() {
        clearTimeout(saveTimeout);
        if (saving) return saving;
        saving = (async () => {
            try {
                while (dirty) {
                    dirty = false;
                    const saved = await store.save(structuredClone(project));
                    project.revision = saved.revision;
                    projects = [...projects.filter(item => item.id !== saved.id), saved];
                }
                saveState("Salvo neste navegador");
                renderProjectSelect();
            } catch (error) {
                dirty = true;
                saveState("Alterações por salvar");
                showNotice(error?.message || "Não foi possível salvar o projeto neste navegador.");
                throw error;
            }
        })().finally(() => { saving = null; });
        return saving;
    }

    function update(change, options = {}) {
        if (busy || exporting) return;
        stopPlayback();
        const previous = structuredClone(project);
        change();
        remember(previous);
        scheduleSave();
        renderWorkspace(options.focus ?? true);
    }

    function goHistory(from, to) {
        if (!from.length || busy || exporting) return;
        stopPlayback();
        to.push(structuredClone(project));
        const revision = project.revision;
        project = {...from.pop(), revision};
        scheduleSave();
        renderWorkspace();
    }

    function renderProjectSelect() {
        projectSelect.replaceChildren();
        for (const item of [...projects].sort((a, b) => a.title.localeCompare(b.title, "pt-BR"))) {
            projectSelect.add(new Option(item.id === project.id ? project.title : item.title, item.id));
        }
        projectSelect.value = project.id;
    }

    function mediaKind(file) {
        if (file.type.startsWith("image/") || /\.(png|jpe?g|webp|gif|avif|bmp|heic)$/i.test(file.name)) return "image";
        if (file.type.startsWith("audio/") || /\.(m4a|wav|mp3|flac|ogg|aac|aiff|opus)$/i.test(file.name)) return "audio";
        if (file.type.startsWith("video/") || /\.(mov|mp4|webm|mkv|m4v)$/i.test(file.name)) return "video";
        throw new Error(`Formato não reconhecido: ${file.name}.`);
    }

    function waitForMetadata(element) {
        return new Promise((resolve, reject) => {
            const timer = setTimeout(() => finish(reject), 8000);
            function finish(callback) {
                clearTimeout(timer);
                element.onloadedmetadata = null;
                element.onerror = null;
                callback();
            }
            element.onloadedmetadata = () => finish(resolve);
            element.onerror = () => finish(reject);
        });
    }

    async function loadAsset(file, info) {
        if (!file) throw new Error("Arquivo indisponível.");
        const kind = info?.kind ?? mediaKind(file);
        const id = info?.id ?? crypto.randomUUID();
        const url = URL.createObjectURL(file);
        const element = kind === "image" ? new Image() : document.createElement(kind === "video" ? "video" : "audio");
        try {
            if (kind === "image") {
                element.src = url;
                await element.decode();
                if (element.naturalWidth * element.naturalHeight > 70_000_000) throw new Error("Imagem muito grande.");
            } else {
                if (kind === "video") element.playsInline = true;
                element.preload = "auto";
                const ready = waitForMetadata(element);
                element.src = url;
                await ready;
                if (!Number.isFinite(element.duration) || element.duration < .04 ||
                    (kind === "video" && !element.videoWidth)) throw new Error("Duração inválida.");
                for (const event of ["loadeddata", "seeked"]) {
                    element.addEventListener(event, () => { if (!playing && project) paint(); });
                }
            }
            const duration = kind === "image" ? 3 : model.time(element.duration);
            return {id, name: info?.name ?? file.name, kind, duration, url, element, file};
        } catch {
            URL.revokeObjectURL(url);
            throw new Error(`Não foi possível abrir “${file.name}”. Experimente MP4 (H.264), JPG/PNG ou MP3/WAV.`);
        }
    }

    function releaseAll() {
        for (const asset of assets.values()) {
            asset.element.pause?.();
            asset.element.removeAttribute("src");
            asset.element.load?.();
            URL.revokeObjectURL(asset.url);
        }
        assets.clear();
        for (const element of audioPreviews.values()) {
            element.pause();
            element.removeAttribute("src");
            element.load();
        }
        audioPreviews.clear();
        lastVisualId = null;
    }

    async function loadProject(id) {
        setBusy(true);
        try {
            if (project) await flushSave();
            stopPlayback();
            const target = projects.find(item => item.id === id) ?? model.draft();
            if (target.id === project?.id) return;
            releaseAll();
            project = structuredClone(target);
            model.linkCombeiroTracks(project);
            history.length = 0;
            future.length = 0;
            selection = null;
            cursor = 0;
            await studioArtwork;
            const loaded = await Promise.allSettled(project.assets.map(async (info) => {
                const file = await store.get(info.id);
                assets.set(info.id, await loadAsset(file, info));
            }));
            const missing = loaded.some(result => result.status === "rejected");
            showNotice(missing ? "Há arquivos indisponíveis neste projeto. Importe-os novamente ou remova os clipes afetados." : "");
            if (!target.revision) {
                scheduleSave();
                await flushSave();
            } else {
                saveState("Salvo neste navegador");
            }
            renderProjectSelect();
            renderWorkspace();
        } finally {
            setBusy(false);
        }
    }

    function placeAsset(asset) {
        if (asset.kind === "audio") {
            const pictureEnd = model.duration(project);
            const start = cursor >= (pictureEnd || model.LIMIT_SECONDS) - .04 ? 0 : cursor;
            const length = Math.min(asset.duration, (pictureEnd || model.LIMIT_SECONDS) - start);
            if (length < .04) return;
            const clip = {id: crypto.randomUUID(), asset: asset.id, in: 0, out: model.time(length), start,
                volume: .8, muted: false, fadeIn: 0, fadeOut: 0};
            project.audio.push(clip);
            selection = {type: "audio", id: clip.id};
            return;
        }
        const start = model.duration(project);
        const limit = model.LIMIT_SECONDS - start;
        if (limit < .04) return;
        const clip = {
            id: crypto.randomUUID(), asset: asset.id, in: 0, out: model.time(Math.min(asset.duration, limit)),
            x: 0, y: 0, zoom: 1, fit: asset.kind === "image" ? "contain" : "cover", motion: "none",
            volume: 1, muted: false,
        };
        project.visuals.push(clip);
        selection = {type: "visuals", id: clip.id};
        cursor = start;
    }

    async function importFiles(files) {
        if (!files.length || busy || exporting) return;
        setBusy(true);
        stopPlayback();
        showNotice("Importando arquivos…");
        const previous = structuredClone(project);
        const rejected = [];
        let added = 0;
        try {
            for (const file of files) {
                if (project.assets.length >= model.MAX_ASSETS) {
                    rejected.push("O projeto atingiu o limite de 64 arquivos.");
                    break;
                }
                if (file.size > model.MAX_FILE_BYTES || file.size === 0) {
                    rejected.push(`“${file.name}” deve ter entre 1 byte e 200 MB.`);
                    continue;
                }
                let asset;
                try {
                    asset = await loadAsset(file);
                    await store.put(asset.id, file);
                    assets.set(asset.id, asset);
                    const {id, name, kind, duration} = asset;
                    project.assets.push({id, name, kind, duration});
                    placeAsset(asset);
                    added += 1;
                } catch (error) {
                    if (asset) URL.revokeObjectURL(asset.url);
                    rejected.push(error?.name === "QuotaExceededError" ? "O armazenamento deste navegador está cheio." :
                        (error?.message || `Não foi possível salvar “${file.name}”.`));
                }
            }
            if (added) {
                remember(previous);
                scheduleSave();
                renderWorkspace();
            }
            showNotice(rejected.join(" "));
        } finally {
            setBusy(false);
        }
    }

    async function readAdVisual(file, photoOnly = false) {
        if (!file?.size || file.size > model.MAX_FILE_BYTES) {
            throw new Error("Escolha um arquivo com até 200 MB.");
        }
        const kind = mediaKind(file);
        if (kind === "audio" || (photoOnly && kind !== "image")) {
            throw new Error(photoOnly ? "Escolha uma foto JPG ou PNG para a sobreposição." : "Escolha uma foto ou um vídeo.");
        }
        const asset = await loadAsset(file);
        if (asset.duration >= .1) return asset;
        URL.revokeObjectURL(asset.url);
        throw new Error("Escolha um vídeo com pelo menos 0,1 segundo.");
    }

    function chooseReplacement(target) {
        replaceTarget = {projectId: project.id, target};
        replaceInput.accept = target === "detail" ? "image/*" : "image/*,video/*,.mov,.mp4,.webm";
        replaceInput.click();
    }

    async function replaceMedia(file, target) {
        if (busy || exporting) return;
        const clip = project.visuals.find(item => item.id === target);
        if (!clip && (target !== "detail" || !project.collectionAd)) return;
        if (project.assets.length >= model.MAX_ASSETS) throw new Error("O projeto atingiu o limite de 64 arquivos.");
        setBusy(true);
        stopPlayback();
        let asset;
        try {
            asset = await readAdVisual(file, target === "detail");
            await store.put(asset.id, file);
        } catch (error) {
            if (asset) URL.revokeObjectURL(asset.url);
            throw error;
        } finally {
            setBusy(false);
        }
        assets.set(asset.id, asset);
        const {id, kind, name, duration} = asset;
        update(() => {
            project.assets.push({id, kind, name, duration});
            if (clip) collectionAd.replaceShot(model, project, clip, asset);
            else {
                project.collectionAd.detail = id;
                const proof = model.visualRanges(project).find(range => range.clip.collectionScene === "proof");
                if (proof) cursor = Math.min(proof.start + .5, (proof.start + proof.end) / 2);
            }
        });
        showNotice("");
    }

    function button(label, action, {className = "", title = "", disabled = false} = {}) {
        const element = document.createElement("button");
        element.type = "button";
        element.className = className;
        element.textContent = label;
        element.title = title;
        element.disabled = disabled;
        element.addEventListener("click", action);
        return element;
    }

    function renderAssets() {
        const library = project.assets.filter(info => !info.system);
        byId("media-count").textContent = `${library.length} ${library.length === 1 ? "arquivo" : "arquivos"}`;
        byId("assets").replaceChildren(...library.map(info => {
            const asset = assets.get(info.id);
            const row = document.createElement("li");
            row.className = "asset";
            const thumb = document.createElement(info.kind === "image" && asset ? "img" : "span");
            thumb.className = "thumb";
            if (thumb.tagName === "IMG") {
                thumb.src = asset.url;
                thumb.alt = "";
            } else {
                thumb.setAttribute("aria-hidden", "true");
                thumb.textContent = info.kind === "audio" ? "♪" : "▶︎";
            }
            const text = document.createElement("div");
            text.className = "asset-text";
            const name = document.createElement("div");
            name.className = "asset-name";
            name.textContent = info.name;
            name.title = info.name;
            const details = document.createElement("div");
            details.className = "small";
            details.textContent = asset ? `${assetKinds[asset.kind]} · ${model.displayTime(asset.duration)}` : "Indisponível";
            text.append(name, details);
            const add = button("+", () => update(() => placeAsset(asset)),
                {title: `Adicionar ${info.name} à linha do tempo`, disabled: !asset});
            add.setAttribute("aria-label", add.title);
            row.append(thumb, text, add);
            return row;
        }));
    }

    function selected() {
        return selection && project[selection.type].find(item => item.id === selection.id);
    }

    function field(label, value, {type = "text", min, max, step, choices, onChange, key, live} = {}) {
        const wrapper = document.createElement("label");
        wrapper.className = type === "checkbox" ? "checkbox" : "form-field";
        const caption = document.createElement("span");
        caption.textContent = label;
        const input = document.createElement(choices ? "select" : type === "textarea" ? "textarea" : "input");
        if (input.tagName === "INPUT") input.type = type;
        if (choices) {
            input.setAttribute("aria-label", label);
            for (const [name, text] of choices) input.add(new Option(text, name));
        }
        if (key) input.dataset.field = key;
        if (type === "checkbox") input.checked = value;
        else input.value = value;
        if (min != null) input.min = min;
        if (max != null) input.max = max;
        if (step != null) input.step = step;
        if (typeof value === "string" && !choices) input.maxLength = type === "textarea" ? model.MAX_TEXT : 70;
        if (live) {
            let baseline;
            input.addEventListener("input", () => {
                if (busy || exporting) return;
                if (!baseline) baseline = structuredClone(project);
                live(input.value);
                scheduleSave();
                renderTimeline();
                paint();
            });
            input.addEventListener("change", () => {
                if (baseline) remember(baseline);
                baseline = null;
                updateControls();
            });
        } else {
            input.addEventListener("change", () => {
                if (type === "number" && (input.value === "" || !Number.isFinite(input.valueAsNumber))) {
                    input.value = value;
                    return;
                }
                onChange(type === "checkbox" ? input.checked : type === "number" ? input.valueAsNumber : input.value);
            });
        }
        wrapper.append(...(type === "checkbox" ? [input, caption] : [caption, input]));
        return wrapper;
    }

    function fields(...children) {
        const row = document.createElement("div");
        row.className = "fields";
        row.append(...children);
        return row;
    }

    function number(label, item, key, min, max, step = .01, scale = 1, defaultValue = item[key]) {
        return field(label, model.time((item[key] ?? defaultValue) * scale), {
            type: "number", min, max, step, key,
            onChange: value => update(() => {
                const change = () => { item[key] = model.time(model.clamp(value, min, max) / scale); };
                if ((key === "in" || key === "out") && project.visuals.includes(item)) model.editVisuals(project, change);
                else change();
                if (key === "in" || key === "out") {
                    if ("fadeIn" in item) {
                        item.fadeIn = Math.min(item.fadeIn, item.out - item.in);
                        item.fadeOut = Math.min(item.fadeOut, item.out - item.in);
                    }
                }
                if (key === "start" || key === "end") {
                    if (cursor < item.start || cursor >= item.end) cursor = item.start + .02;
                }
            }),
        });
    }

    function menu(label, item, key, choices) {
        return field(label, item[key], {choices, onChange: value => update(() => { item[key] = value; })});
    }

    function color(label, item, key) {
        return field(label, item[key], {type: "color", onChange: value => update(() => { item[key] = value; })});
    }

    function moveVisual(clip, delta) {
        const i = project.visuals.indexOf(clip);
        const next = i + delta;
        if (next < 0 || next >= project.visuals.length) return;
        update(() => {
            model.editVisuals(project, () => {
                [project.visuals[i], project.visuals[next]] = [project.visuals[next], project.visuals[i]];
            });
            cursor = model.visualRanges(project)[next].start;
        });
    }

    function renderInspector() {
        const item = selected();
        const type = item ? selection.type : null;
        byId("inspector-type").textContent = types[type] ?? "";
        inspector.replaceChildren();
        if (!item) {
            inspector.append(
                field("Nome do projeto", project.title, {onChange: value => update(() => { project.title = value.trim() || "Novo Reel"; })}),
                color("Fundo do quadro", project, "background"),
            );
            if (project.collectionAd) {
                inspector.append(button("Escolher foto sobreposta", () => chooseReplacement("detail")));
                if (project.collectionAd.detail) {
                    inspector.append(button("Remover foto sobreposta", () => update(() => { project.collectionAd.detail = null; })));
                }
            }
            const paragraph = document.createElement("p");
            paragraph.className = "inspector-help";
            paragraph.textContent = "Selecione um clipe na linha do tempo para editar. Os rascunhos e a mídia são salvos neste navegador.";
            inspector.append(paragraph);
            return;
        }
        if (type === "titles" || type === "captions") {
            const isTitle = type === "titles";
            inspector.append(
                field(isTitle ? "Texto do título" : "Texto da legenda", item.text, {type: "textarea", key: "text",
                    live: value => { item.text = value.slice(0, model.MAX_TEXT); }}),
                fields(number("Início (s)", item, "start", 0, item.end - .04), number("Fim (s)", item, "end", item.start + .04, model.LIMIT_SECONDS)),
                fields(number("Horizontal (%)", item, "x", 5, 95, 1, 100), number("Vertical (%)", item, "y", 5, 95, 1, 100)),
                fields(number("Tamanho (%)", item, "size", 2, 17, .5, 100), color("Cor do texto", item, "color")),
                menu("Estilo", item, "style", [["impact", "Impacto"], ["editorial", "Editorial"], ["karaoke", "Karaokê"], ["plain", "Limpo"]]),
                field("Fonte", item.font ?? "auto", {choices: collectionAd.AD_FONTS, onChange: value => update(() => { item.font = value; })}),
                menu("Entrada", item, "motion", [["none", "Sem animação"], ["pop", "Impacto"], ["slide", "Deslizar"], ["fade", "Aparecer"]]),
            );
            if (item.style === "karaoke") inspector.append(color("Destaque da palavra", item, "accent"));
            const hint = document.createElement("p");
            hint.className = "inspector-help";
            hint.textContent = "Arraste o texto na prévia ou use os campos de posição.";
            inspector.append(hint);
        } else {
            const asset = project.assets.find(asset => asset.id === item.asset);
            const length = asset?.kind === "image" ? model.LIMIT_SECONDS : (asset?.duration ?? item.out);
            const original = type === "visuals";
            const others = original ? model.duration(project) - (item.out - item.in) : 0;
            const maxOut = model.time(Math.min(length, item.in + model.LIMIT_SECONDS - (original ? others : item.start)));
            const minIn = original ? Math.max(0, item.out + others - model.LIMIT_SECONDS) : 0;
            const name = document.createElement("p");
            name.className = "inspector-help";
            name.textContent = asset?.name ?? "Arquivo indisponível";
            inspector.append(name);
            if (original && asset?.kind === "image") {
                const min = Math.min(maxOut, model.minimumVisualDuration(project, item));
                inspector.append(number(item.combeiro ? "Duração da cena (s)" : "Duração da foto (s)", item, "out", min, maxOut));
            } else {
                inspector.append(fields(
                    number(original ? "Corte de entrada (s)" : "Entrada no áudio (s)", item, "in", model.time(minIn), item.out - .04),
                    number(original ? "Corte de saída (s)" : "Saída no áudio (s)", item, "out", item.in + .04, maxOut),
                ));
            }
            if (original) {
                inspector.append(
                    menu("Enquadramento", item, "fit", [["cover", "Preencher"], ["contain", "Mostrar inteiro"]]),
                    fields(number("Posição X (%)", item, "x", -100, 100, 1, 100), number("Posição Y (%)", item, "y", -100, 100, 1, 100)),
                    fields(number("Zoom (%)", item, "zoom", 25, 300, 1, 100),
                        menu("Movimento", item, "motion", [["none", "Fixo"], ["zoom", "Aproximação suave"],
                            ...(item.collectionScene ? [["collection", "Movimento do modelo"]] : [])])),
                );
                if (!item.combeiro) {
                    const loadedAsset = assets.get(item.asset);
                    if (loadedAsset) inspector.append(button("Revisar animação 2D", () => {
                        stopPlayback();
                        openSceneReview({project, clip: item, asset: loadedAsset, assets, brand});
                    }));
                    inspector.append(button("Trocar mídia do clipe", () => chooseReplacement(item.id)),
                        fields(number("Luz (%)", item, "brightness", 50, 150, 1, 100, 1),
                            number("Contraste (%)", item, "contrast", 50, 150, 1, 100, 1)),
                        number("Saturação (%)", item, "saturation", 0, 200, 1, 100, 1),
                    );
                }
            } else {
                const clipLength = model.time(item.out - item.in);
                inspector.append(
                    number("Início na linha do tempo (s)", item, "start", 0, model.time(model.LIMIT_SECONDS - clipLength)),
                    fields(number("Entrada suave (s)", item, "fadeIn", 0, clipLength),
                        number("Saída suave (s)", item, "fadeOut", 0, clipLength)),
                );
            }
            if (!original || asset?.kind === "video") {
                inspector.append(
                    number(original ? "Volume original (%)" : "Volume da trilha (%)", item, "volume", 0, 100, 1, 100),
                    field("Silenciar", item.muted, {type: "checkbox", onChange: value => update(() => { item.muted = value; })}),
                );
            }
        }
        const actions = document.createElement("div");
        actions.className = "inspector-actions";
        if (type === "visuals") {
            const i = project.visuals.indexOf(item);
            actions.append(button("← Mover antes", () => moveVisual(item, -1), {disabled: i === 0}),
                button("Mover depois →", () => moveVisual(item, 1), {disabled: i === project.visuals.length - 1}));
        }
        actions.append(button(item.combeiro ? "Remover cena e faixas vinculadas" : "Remover da trilha", () => update(() => {
            const remove = () => { project[type] = project[type].filter(entry => entry.id !== item.id); };
            if (type === "visuals") model.editVisuals(project, remove);
            else remove();
            selection = null;
        }), {className: "remove"}));
        inspector.append(actions);
    }

    function timelineItem(type, item, start, end, text, total) {
        const marker = button(text, () => {
            selection = {type, id: item.id};
            seek(start + (type === "titles" || type === "captions" ? Math.min(.28, (end - start) / 2) : 0));
            renderTimeline();
            renderInspector();
        }, {title: `${text} · ${model.displayTime(start)} — ${model.displayTime(end)}`});
        marker.className = `track-item ${({titles: "title", captions: "caption", audio: "audio"})[type] ?? "visual"}`;
        marker.style.left = `${100 * start / total}%`;
        marker.style.width = `${100 * (end - start) / total}%`;
        const active = selection?.id === item.id;
        marker.classList.toggle("selected", active);
        marker.setAttribute("aria-pressed", active);
        return marker;
    }

    function renderLane(lane, entries, type, total) {
        const ends = [];
        const markers = entries.sort((a, b) => a.start - b.start).map(({clip, start, end, text}) => {
            let row = ends.findIndex(value => value <= start + .0001);
            if (row < 0) row = ends.length;
            ends[row] = end;
            const marker = timelineItem(type, clip, start, end, text, total);
            marker.style.setProperty("--row", row);
            return marker;
        });
        const rows = Math.max(1, ends.length);
        byId(`${lane}-lane`).style.setProperty("--rows", rows);
        byId(`${lane}-label`).style.setProperty("--rows", rows);
        byId(`${lane}-lane`).replaceChildren(...markers);
    }

    function renderTimeline() {
        const total = Math.max(5, Math.ceil(model.editDuration(project)));
        const ruler = byId("ruler");
        tracks.style.width = `${total * 70}px`;
        const step = total > 65 ? 5 : total > 23 ? 2 : 1;
        const marks = [];
        for (let tick = 0; tick < total; tick += step) {
            const mark = document.createElement("span");
            mark.style.left = `${100 * tick / total}%`;
            mark.textContent = model.displayTime(tick).slice(0, 5);
            marks.push(mark);
        }
        ruler.replaceChildren(...marks);
        const map = new Map(project.assets.map(asset => [asset.id, asset.name]));
        renderLane("video", model.visualRanges(project).map(range =>
            ({...range, text: range.clip.title || map.get(range.clip.asset) || "Clipe"})), "visuals", total);
        renderLane("audio", project.audio.map(clip =>
            ({clip, start: clip.start, end: model.audioEnd(clip), text: map.get(clip.asset) || "Áudio"})), "audio", total);
        for (const [type, lane] of [["titles", "title"], ["captions", "caption"]]) {
            renderLane(lane, project[type].map(clip =>
                ({clip, start: clip.start, end: clip.end, text: clip.text || types[type]})), type, total);
        }
        updatePosition();
    }

    function updatePosition() {
        const length = model.editDuration(project);
        const total = Math.max(5, Math.ceil(length));
        byId("playhead").style.left = `${100 * cursor / total}%`;
        byId("position").textContent = `${model.displayTime(cursor)} / ${model.displayTime(length)}`;
        const slider = byId("seek");
        slider.max = length;
        slider.value = cursor;
        const range = model.activeVisual(project, cursor);
        byId("split-video").disabled = !range || project.assets.find(asset => asset.id === range.clip.asset)?.kind !== "video"
            || cursor - range.start < .04 || range.end - cursor < .04;
    }

    function updateControls() {
        if (!project) return;
        byId("undo").disabled = !history.length || busy;
        byId("redo").disabled = !future.length || busy;
        byId("export-video").disabled = !model.duration(project) || busy || !!exporting;
        byId("export-srt").disabled = !project.captions.some(cue => cue.text.trim());
        byId("play").disabled = !model.editDuration(project);
        byId("play").textContent = playing ? "Pausar" : "Reproduzir";
        byId("open-collection-ad").disabled = busy || Boolean(exporting);
    }

    function renderWorkspace(renderFields = true) {
        cursor = model.clamp(cursor, 0, model.editDuration(project));
        if (!selected()) selection = null;
        if (renderFields) renderInspector();
        renderAssets();
        renderTimeline();
        updateControls();
        seekMedia();
        paint();
    }

    function mediaTime(element, target, threshold) {
        if (Math.abs(element.currentTime - target) > threshold && !element.seeking) {
            element.currentTime = Math.max(0, Math.min(target, element.duration - .002));
        }
    }

    function seekMedia() {
        const range = model.activeVisual(project, cursor);
        const used = new Set();
        if (range) {
            const asset = assets.get(range.clip.asset);
            if (asset?.kind === "video") {
                const element = asset.element;
                used.add(element);
                mediaTime(element, range.clip.in + cursor - range.start, playing && lastVisualId === range.clip.id ? .21 : .012);
                element.volume = range.clip.muted ? 0 : range.clip.volume;
                if (playing && element.paused) element.play().catch(() => {});
            }
        }
        for (const asset of assets.values()) {
            if (asset.kind === "video" && !used.has(asset.element)) asset.element.pause();
        }
        lastVisualId = range?.clip.id ?? null;
    }

    function syncAudio() {
        for (const clip of project.audio) {
            const asset = assets.get(clip.asset);
            if (!asset) continue;
            let element = audioPreviews.get(clip.id);
            const length = clip.out - clip.in;
            const elapsed = cursor - clip.start;
            if (playing && elapsed >= 0 && elapsed < length) {
                if (!element) {
                    element = new Audio(asset.url);
                    audioPreviews.set(clip.id, element);
                }
                if (element.readyState > 0) mediaTime(element, clip.in + elapsed, .16);
                element.volume = model.audioGain(clip, elapsed);
                if (element.paused) element.play().catch(() => {});
            } else {
                element?.pause();
            }
        }
        for (const [id, element] of audioPreviews) {
            if (project.audio.some(item => item.id === id)) continue;
            element.pause();
            element.removeAttribute("src");
            element.load();
            audioPreviews.delete(id);
        }
    }

    function paint() {
        const timestamp = Math.max(0, Math.min(cursor, model.editDuration(project) - .001));
        const range = model.activeVisual(project, timestamp);
        const asset = range && assets.get(range.clip.asset);
        const source = asset && (asset.kind === "image" || asset.element.readyState >= 2) ? asset.element : null;
        boxes = renderer.drawFrame(canvas, project, timestamp, range?.clip, source, timestamp - (range?.start ?? 0), assets, brand);
        const selectionBounds = boxes.find(box => box.id === selection?.id);
        overlayBox.hidden = !selectionBounds || playing;
        if (selectionBounds) {
            const {left, top, width, height} = selectionBounds;
            Object.assign(overlayBox.style, {left: `${100 * left}%`, top: `${100 * top}%`,
                width: `${100 * width}%`, height: `${100 * height}%`});
        }
        byId("empty-preview").hidden = !!project.visuals.length || !!boxes.length;
    }

    function stopPlayback() {
        if (!playing) return;
        playing = false;
        cancelAnimationFrame(playRequest);
        for (const asset of assets.values()) asset.element.pause?.();
        for (const element of audioPreviews.values()) element.pause();
        updateControls();
    }

    function seek(value) {
        stopPlayback();
        cursor = model.time(model.clamp(value, 0, model.editDuration(project)));
        updatePosition();
        seekMedia();
        paint();
    }

    function play() {
        if (playing) {
            stopPlayback();
            paint();
            return;
        }
        const length = model.editDuration(project);
        if (!length) return;
        if (cursor >= length - .02) cursor = 0;
        playing = true;
        startedAt = performance.now() - cursor * 1000;
        updateControls();
        function step(now) {
            cursor = Math.min((now - startedAt) / 1000, length);
            seekMedia();
            syncAudio();
            updatePosition();
            paint();
            if (cursor < length) playRequest = requestAnimationFrame(step);
            else stopPlayback();
        }
        step(performance.now());
    }

    function addText(kind) {
        if (project[kind].length >= 300) {
            showNotice("A trilha atingiu 300 caixas de texto.");
            return;
        }
        const type = kind === "titles" ? "title" : "caption";
        const total = model.duration(project) || model.LIMIT_SECONDS;
        const start = Math.min(cursor, Math.max(0, total - .6));
        const end = Math.min(total, model.time(start + (type === "title" ? 3 : 2)));
        update(() => {
            const text = model.textLayer(type, start, end, type === "title" ? "Seu título" : "Sua legenda");
            project[kind].push(text);
            selection = {type: kind, id: text.id};
            cursor = start + Math.min(.28, (end - start) / 2);
        });
        const input = inspector.querySelector("textarea");
        input?.focus();
        input?.select();
    }

    function splitVisual() {
        const range = model.activeVisual(project, cursor);
        if (!range || byId("split-video").disabled) return;
        update(() => {
            const clip = range.clip;
            const split = model.time(clip.in + cursor - range.start);
            const next = {...clip, id: crypto.randomUUID(), in: split};
            clip.out = split;
            project.visuals.splice(project.visuals.indexOf(clip) + 1, 0, next);
            if (clip.collectionScene) {
                for (const title of project.titles.filter(item => item.scene === clip.id && item.end > cursor)) {
                    if (title.start >= cursor) title.scene = next.id;
                    else if (title.end - cursor >= .04 && cursor - title.start >= .04) {
                        project.titles.push({...title, id: crypto.randomUUID(), scene: next.id, start: cursor, motion: "none"});
                        title.end = cursor;
                    }
                }
            }
            selection = {type: "visuals", id: next.id};
        });
    }

    function download(blob, name) {
        const url = URL.createObjectURL(blob);
        const link = document.createElement("a");
        link.href = url;
        link.download = name;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 2000);
    }

    function filename(extension) {
        const base = project.title.trim().replace(/[\\/:*?"<>|\u0000-\u001f]/g, "-").slice(0, 70);
        return `${base || "Belletti Reel"}.${extension}`;
    }

    async function exportVideo() {
        if (exporting || byId("export-video").disabled) return;
        stopPlayback();
        const dialog = byId("export-dialog");
        const status = byId("export-status");
        const bar = byId("export-progress");
        const cancel = byId("cancel-export");
        const close = byId("close-export");
        const link = byId("download-video");
        if (downloadUrl) URL.revokeObjectURL(downloadUrl);
        exporting = new AbortController();
        updateControls();
        cancel.hidden = false;
        cancel.disabled = false;
        close.hidden = true;
        link.hidden = true;
        bar.value = 0;
        status.textContent = "Preparando exportação…";
        dialog.showModal();
        try {
            const blob = await renderer.exportReel({
                project: structuredClone(project), model, assets, brand, engineUrl: root.dataset.mediaEngine,
                aacUrl: root.dataset.aacEngine, signal: exporting.signal,
                progress(value, message) {
                    bar.value = value;
                    if (!exporting.signal.aborted) status.textContent = message;
                },
            });
            exporting.signal.throwIfAborted();
            downloadUrl = URL.createObjectURL(blob);
            link.href = downloadUrl;
            link.download = filename("mp4");
            link.hidden = false;
            status.textContent = "MP4 pronto. Baixe para revisar ou publicar.";
            bar.value = 1;
        } catch (error) {
            status.textContent = exporting.signal.aborted ? "Exportação cancelada." :
                (error?.message || "A exportação falhou. Confira os formatos dos arquivos.");
        } finally {
            exporting = null;
            cancel.hidden = true;
            close.hidden = false;
            updateControls();
        }
    }

    function abortExport() {
        if (!exporting) return;
        exporting.abort();
        byId("cancel-export").disabled = true;
        byId("export-status").textContent = "Cancelando…";
    }

    function handleFailure(error) {
        showNotice(error?.message || "Não foi possível abrir o projeto.");
        if (project) renderProjectSelect();
    }

    byId("new-project").addEventListener("click", () => void loadProject(null).catch(handleFailure));
    projectSelect.addEventListener("change", () => void loadProject(projectSelect.value).catch(handleFailure));
    byId("project-settings").addEventListener("click", () => {
        selection = null;
        renderWorkspace();
    });
    byId("undo").addEventListener("click", () => goHistory(history, future));
    byId("redo").addEventListener("click", () => goHistory(future, history));
    byId("import-media").addEventListener("click", () => mediaInput.click());
    mediaInput.addEventListener("change", () => {
        const files = Array.from(mediaInput.files);
        mediaInput.value = "";
        void importFiles(files).catch(handleFailure);
    });
    replaceInput.addEventListener("change", () => {
        const file = replaceInput.files[0];
        replaceInput.value = "";
        if (file && replaceTarget?.projectId === project.id) {
            void replaceMedia(file, replaceTarget.target).catch(handleFailure);
        }
        replaceTarget = null;
    });
    const dropTarget = byId("import-media");
    dropTarget.addEventListener("dragover", event => {
        event.preventDefault();
        dropTarget.classList.add("is-over");
    });
    dropTarget.addEventListener("dragleave", () => dropTarget.classList.remove("is-over"));
    dropTarget.addEventListener("drop", event => {
        event.preventDefault();
        dropTarget.classList.remove("is-over");
        void importFiles(Array.from(event.dataTransfer.files)).catch(handleFailure);
    });
    byId("safe-guides").addEventListener("change", event => { byId("guides").hidden = !event.target.checked; });
    byId("go-start").addEventListener("click", () => seek(0));
    byId("play").addEventListener("click", play);
    byId("seek").addEventListener("input", event => seek(Number(event.target.value)));
    byId("add-title").addEventListener("click", () => addText("titles"));
    byId("add-caption").addEventListener("click", () => addText("captions"));
    byId("split-video").addEventListener("click", splitVisual);
    tracks.addEventListener("click", event => {
        if (event.target.closest("button")) return;
        const rect = tracks.getBoundingClientRect();
        seek((event.clientX - rect.left) / rect.width * Math.max(5, Math.ceil(model.editDuration(project))));
    });
    byId("import-srt").addEventListener("click", () => byId("srt-input").click());
    byId("srt-input").addEventListener("change", async event => {
        const file = event.target.files[0];
        event.target.value = "";
        if (!file) return;
        if (file.size > 1024 * 1024) {
            showNotice("Selecione um SRT de até 1 MB.");
            return;
        }
        const target = project.id;
        try {
            const {cues, skipped} = model.parseSrt(await file.text());
            if (target !== project.id) return;
            const slots = 300 - project.captions.length;
            const accepted = cues.slice(0, slots);
            if (accepted.length) update(() => { project.captions.push(...accepted); });
            const omitted = skipped + cues.length - accepted.length;
            showNotice(accepted.length
                ? `${accepted.length} legendas importadas.${omitted ? ` ${omitted} fora dos limites ou inválidas.` : ""}`
                : "Nenhum trecho SRT válido pôde ser importado.");
            byId("import-srt").closest("details").open = false;
        } catch (error) {
            handleFailure(error);
        }
    });
    byId("export-srt").addEventListener("click", () => {
        download(new Blob([model.makeSrt(project.captions)], {type: "text/plain;charset=utf-8"}), filename("srt"));
        byId("export-srt").closest("details").open = false;
    });
    byId("export-video").addEventListener("click", () => void exportVideo());
    byId("cancel-export").addEventListener("click", abortExport);
    byId("export-dialog").addEventListener("cancel", event => {
        if (exporting) {
            event.preventDefault();
            abortExport();
        }
    });
    frame.addEventListener("pointerdown", event => {
        if (busy || exporting || playing || drag || event.button !== 0) return;
        const rect = frame.getBoundingClientRect();
        const x = (event.clientX - rect.left) / rect.width;
        const y = (event.clientY - rect.top) / rect.height;
        const box = boxes.slice().reverse().find(b => x >= b.left - .02 && x <= b.left + b.width + .02 &&
            y >= b.top - .018 && y <= b.top + b.height + .018);
        if (!box) return;
        selection = {type: box.kind === "title" ? "titles" : "captions", id: box.id};
        const layer = selected();
        drag = {pointer: event.pointerId, dx: x - layer.x, dy: y - layer.y, layer, type: selection.type, previous: structuredClone(project)};
        frame.setPointerCapture(event.pointerId);
        frame.style.cursor = "grabbing";
        renderInspector();
        renderTimeline();
        paint();
        event.preventDefault();
    });
    frame.addEventListener("pointermove", event => {
        if (drag?.pointer !== event.pointerId) return;
        const rect = frame.getBoundingClientRect();
        drag.layer.x = model.time(model.clamp((event.clientX - rect.left) / rect.width - drag.dx, .05, .95));
        drag.layer.y = model.time(model.clamp((event.clientY - rect.top) / rect.height - drag.dy, .05, .95));
        for (const key of ["x", "y"]) {
            inspector.querySelector(`[data-field="${key}"]`).value = Math.round(drag.layer[key] * 100);
        }
        paint();
    });
    function endDrag(event) {
        if (drag?.pointer !== event.pointerId) return;
        const old = drag.previous[drag.type].find(item => item.id === drag.layer.id);
        if (drag.layer.x !== old.x || drag.layer.y !== old.y) {
            remember(drag.previous);
            scheduleSave();
        }
        drag = null;
        frame.style.cursor = "";
        updateControls();
    }
    frame.addEventListener("pointerup", endDrag);
    frame.addEventListener("pointercancel", endDrag);
    document.addEventListener("keydown", event => {
        if (!project || exporting || busy || reviewDialog.open || event.target.closest?.("input,textarea,select")) return;
        if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "z") {
            event.preventDefault();
            if (event.shiftKey) goHistory(future, history);
            else goHistory(history, future);
        } else if (event.target.closest?.("button,summary,a")) {
            return;
        } else if (event.code === "Space") {
            event.preventDefault();
            play();
        } else if (event.key === "ArrowLeft" || event.key === "ArrowRight") {
            event.preventDefault();
            seek(cursor + (event.key === "ArrowRight" ? 1 : -1) * (event.shiftKey ? 1 : 1 / model.FPS));
        }
    });
    document.addEventListener("visibilitychange", () => {
        if (document.hidden && project) void flushSave().catch(() => {});
    });

    byId("open-collection-ad").addEventListener("click", () => {
        stopPlayback();
        byId("collection-ad-status").textContent = "";
        adDialog.showModal();
    });
    byId("collection-ad-close").addEventListener("click", () => adDialog.close());
    adDialog.addEventListener("cancel", event => { if (busy) event.preventDefault(); });
    adDialog.querySelector("form").addEventListener("submit", async event => {
        event.preventDefault();
        if (busy || exporting) return;
        const status = byId("collection-ad-status");
        const submit = byId("collection-ad-build");
        const close = byId("collection-ad-close");
        const media = collectionAd.SCENES.map(scene => byId(`ad-shot-${scene.id}`).files[0]);
        const texts = collectionAd.SCENES.map(scene => byId(`ad-text-${scene.id}`).value.trim());
        if (!media.some(Boolean) || texts.some(text => !text)) {
            status.textContent = "Adicione pelo menos uma mídia e preencha o texto das três cenas.";
            return;
        }
        const options = {name: byId("collection-ad-name").value, font: byId("collection-ad-font").value, texts};
        const detailFile = byId("ad-detail-photo").files[0];
        setBusy(true);
        submit.disabled = close.disabled = true;
        status.textContent = "Preparando a mídia…";
        const staging = [];
        try {
            const load = async (file, photoOnly = false) => {
                if (!file) return null;
                const asset = await readAdVisual(file, photoOnly);
                staging.push(asset);
                return asset;
            };
            const shots = [];
            for (const file of media) shots.push(await load(file));
            const detail = await load(detailFile, true);
            await flushSave();
            const created = collectionAd.createCollectionAd(model, {...options, shots, detail});
            const saved = await store.create(created, staging.map(asset => [asset.id, asset.file]));
            projects.push(saved);
            await loadProject(saved.id);
            adDialog.close();
            event.target.reset();
        } catch (error) {
            status.textContent = error?.name === "QuotaExceededError"
                ? "O armazenamento deste navegador está cheio." : error.message;
        } finally {
            for (const asset of staging) URL.revokeObjectURL(asset.url);
            submit.disabled = close.disabled = false;
            setBusy(false);
        }
    });

    const combeiroButton = byId("open-combeiro");
    let openCombeiro;
    combeiroButton.addEventListener("click", async () => {
        combeiroButton.disabled = true;
        try {
            if (!openCombeiro) {
                const {setupCombeiro} = await import(root.dataset.combeiro);
                openCombeiro = setupCombeiro(model, root, {
                    isBusy: () => busy || Boolean(exporting),
                    async save({project: episode, files}) {
                        setBusy(true);
                        stopPlayback();
                        try {
                            await flushSave();
                            const saved = await store.create(episode, files);
                            projects.push(saved);
                            await loadProject(saved.id);
                        } finally {
                            setBusy(false);
                        }
                    },
                });
            }
            if (!busy && !exporting) openCombeiro();
        } catch (error) {
            handleFailure(error);
        } finally {
            combeiroButton.disabled = busy;
        }
    });
    projects.sort((a, b) => (b.savedAt ?? "").localeCompare(a.savedAt ?? ""));
    await loadProject(projects[0]?.id);
}

startStudio().catch(error => {
    const notice = byId("notice");
    notice.textContent = error?.message || "O estúdio não pôde ser iniciado.";
    notice.hidden = false;
});
