const LAYOUTS = [
    ["host", "Apresentador"], ["card", "Carta em destaque"], ["stack", "Pilha"],
    ["summary", "Painel de explicação"], ["exile", "Grimório vazio"], ["result", "Condição do Oráculo"],
];
const COLORS = [["abertura", "Azul e dourado"], ["azul", "Azul"], ["violeta", "Violeta"], ["rosa", "Rosa"], ["verde", "Verde"]];
const MAX_SCENES = 9;
const MAX_CHARACTERS = 1900;
const MAX_SCENE_CHARACTERS = 420;
const MAX_MEDIA = 20 * 1024 * 1024;

function element(tag, value, text) {
    const node = document.createElement(tag);
    if (value != null) node.value = value;
    if (text != null) node.textContent = text;
    return node;
}

function select(choices, value) {
    const node = element("select");
    for (const [key, label] of choices) node.add(new Option(label, key, false, key === value));
    return node;
}

function field(label, input) {
    const node = element("label");
    node.append(element("span", null, label), input);
    return node;
}

function text(value, maxLength, rows = 0) {
    const node = element(rows ? "textarea" : "input", value);
    node.maxLength = maxLength;
    if (rows) node.rows = rows;
    return node;
}

function fileInput(accept) {
    const node = element("input");
    node.type = "file";
    node.accept = accept;
    return node;
}

function makeScene(container, data) {
    const group = element("details");
    group.className = "episode-scene";
    group.open = container.children.length === 0;
    const heading = element("summary", null, data.headline?.replaceAll("\n", " ") || "Nova cena");
    const layout = select(LAYOUTS, data.layout ?? "card");
    const color = select(COLORS, data.color ?? "azul");
    const headline = text(data.headline ?? "", 90, 2);
    const script = text(data.script ?? "", MAX_SCENE_CHARACTERS, 3);
    const detail = text(data.detail ?? "", 160, 2);
    const mana = text(data.mana ?? "", 8);
    mana.placeholder = "UUB";
    const image = fileInput("image/*");
    const audio = fileInput("audio/*,.m4a,.wav,.mp3");
    const imageLabel = field("Imagem da carta (JPG, PNG ou WebP)", image);
    const manaLabel = field("Mana no gancho (W U B R G C)", mana);
    const remove = element("button", null, "Remover cena");
    remove.type = "button";
    remove.addEventListener("click", () => group.remove());
    const update = () => {
        imageLabel.hidden = !["card", "stack"].includes(layout.value);
        manaLabel.hidden = layout.value !== "host";
        heading.textContent = headline.value.trim().replaceAll("\n", " ") || "Nova cena";
    };
    update();
    layout.addEventListener("change", update);
    headline.addEventListener("input", update);
    group.append(heading, field("Layout", layout), field("Cor", color), field("Título da cena", headline),
        field("Roteiro da cena", script), field("Texto complementar", detail), imageLabel, manaLabel,
        field("Gravação opcional (MP3, M4A ou WAV)", audio), remove);
    group.read = () => ({
        layout: layout.value, color: color.value, headline: headline.value.trim(),
        script: script.value.trim(), detail: detail.value.trim(), mana: manaLabel.hidden ? "" : mana.value.toUpperCase().replace(/\s/g, ""),
        image: imageLabel.hidden ? null : image.files[0] ?? data.image, audio: audio.files[0],
    });
    container.append(group);
}

function checkedScenes(scenes) {
    if (!scenes.length) throw new Error("Adicione pelo menos uma cena.");
    if (scenes.some(scene => !scene.script.trim())) throw new Error("Preencha o roteiro de todas as cenas.");
    if (scenes.reduce((total, scene) => total + scene.script.length, 0) > MAX_CHARACTERS) {
        throw new Error("O roteiro completo deve ter até 1.900 caracteres.");
    }
    if (scenes.some(scene => !/^[WUBRGC]{0,8}$/.test(scene.mana))) {
        throw new Error("No campo de mana, use os códigos W, U, B, R, G ou C.");
    }
    if (scenes.some(scene => ["card", "stack"].includes(scene.layout) && !scene.image)) {
        throw new Error("Selecione uma imagem para cada cena de carta ou pilha.");
    }
    if (scenes.some(scene => [scene.image, scene.audio].some(file =>
        file instanceof File && (file.size < 1 || file.size > MAX_MEDIA)))) {
        throw new Error("Cada imagem ou gravação precisa ter até 20 MB.");
    }
    return scenes;
}

function timeAudio(file) {
    return new Promise((resolve, reject) => {
        const audio = new Audio();
        const url = URL.createObjectURL(file);
        const timer = setTimeout(() => finish(false), 6000);
        function finish(ok) {
            clearTimeout(timer);
            const duration = audio.duration;
            audio.onloadedmetadata = audio.onerror = null;
            audio.removeAttribute("src");
            audio.load();
            URL.revokeObjectURL(url);
            if (ok && Number.isFinite(duration) && duration >= .10 && duration <= 120) resolve(duration);
            else reject(new Error(`A gravação “${file.name}” precisa ter entre 0,1 e 120 segundos.`));
        }
        audio.onloadedmetadata = () => finish(true);
        audio.onerror = () => finish(false);
        audio.preload = "metadata";
        audio.src = url;
    });
}

async function mouthFrames(file, duration) {
    const audio = new OfflineAudioContext(1, 1, 16000);
    const pcm = (await audio.decodeAudioData(await file.arrayBuffer())).getChannelData(0);
    const total = Math.ceil(duration * 30) + 1;
    const features = [];
    let max = .04;
    for (let i = 0; i < total; i += 1) {
        const end = Math.min(pcm.length, Math.round((i / 30 + .025) * 16000));
        const start = Math.max(1, end - 640);
        let power = 0;
        let edges = 0;
        for (let n = start; n < end; n += 1) {
            power += pcm[n] ** 2;
            if (pcm[n] * pcm[n - 1] < 0) edges += 1;
        }
        const rms = Math.sqrt(power / 640);
        features.push([rms, edges / 640]);
        max = Math.max(max, rms);
    }
    return features.flatMap(([rms, crossings], i) => {
        const previous = features[Math.max(0, i - 1)][0];
        const envelope = rms * .83 + previous * .17;
        const opening = Math.min(1, Math.max(0, (envelope / max - .044) * 2.4));
        const rounded = Math.max(0, Math.min(.85, (.14 - crossings) * 7));
        return [Number((opening * (1 - rounded)).toFixed(3)), Number((opening * rounded).toFixed(3))];
    });
}

async function fetchFile(url, name) {
    const response = await fetch(url);
    if (!response.ok) throw new Error(`O arquivo “${name}” do modelo está indisponível.`);
    const blob = await response.blob();
    return new File([blob], name, {type: blob.type});
}

function mp3(recording, name) {
    const bytes = Uint8Array.from(atob(recording.audio), char => char.charCodeAt(0));
    return new File([bytes], name, {type: "audio/mpeg"});
}

function captionLines(script) {
    return script.split(/\n+/).flatMap(row => {
        const groups = [];
        let line = "";
        for (const word of row.trim().split(/\s+/)) {
            if (line && (line.length + word.length > 42 || line.split(" ").length >= 7)) {
                groups.push(line);
                line = "";
            }
            line = line ? `${line} ${word}` : word;
        }
        if (line) groups.push(line);
        return groups;
    });
}

function captions(model, scene, start, duration, words) {
    const lines = captionLines(scene.script);
    const keep = lines.reduce((n, line) => n + line.split(" ").length, 0) === words?.length;
    const characters = lines.join(" ").length;
    let offset = 0;
    let letters = 0;
    return lines.map(line => {
        const tokens = line.split(" ").length;
        const current = keep ? words.slice(offset, offset + tokens) : null;
        const first = current ? Math.max(0, current[0].start + .015) : duration * letters / characters;
        letters += line.length + 1;
        const last = current ? Math.min(
            duration, current.at(-1).end + .23, (words[offset + tokens]?.start ?? duration) + .012,
        ) : Math.min(duration, duration * letters / characters);
        offset += tokens;
        const layer = model.textLayer("caption", model.time(start + first), model.time(start + Math.max(last, first + .034)), line);
        return {...layer, y: .808, size: .05, sentenceCase: true, glass: true, wordText: line,
            wordTimes: current?.map(word => word.start + .040 - first)};
    });
}

async function assemble(model, urls, title, scenes) {
    const project = {...model.draft(), title, combeiro: {linkedTracks: true}};
    const files = new Map();
    const media = new Map();
    const register = (file, kind, name, duration, system = false) => {
        const id = crypto.randomUUID();
        project.assets.push({id, name, kind, duration, system});
        files.set(id, file);
        return id;
    };
    async function builtIn(asset, name, filename) {
        if (!media.has(asset)) {
            media.set(asset, fetchFile(urls[asset], filename)
                .then(file => register(file, "image", name, 4, !["oraculo", "consulta"].includes(asset))));
        }
        return media.get(asset);
    }

    project.combeiro.brand = await builtIn("brand", "Identidade Belletti", "identidade.webp");
    project.combeiro.mana = {};
    const symbols = new Set(scenes.flatMap(scene => Array.from(scene.mana)));
    for (const symbol of symbols) {
        project.combeiro.mana[symbol] = await builtIn(symbol, `Símbolo de mana ${symbol}`, `${symbol}.png`);
    }
    let start = 0;
    for (const [i, scene] of scenes.entries()) {
        const name = scene.headline.replace(/\s+/g, " ") || `Cena ${i + 1}`;
        const recorded = scene.audio || mp3(scene.recording, `Narração ${i + 1}.mp3`);
        const duration = await timeAudio(recorded);
        const words = scene.recording?.words;
        const spoken = model.time(words?.length ? Math.min(duration, words.at(-1).end + .14) : duration);
        const length = model.time(Math.ceil((spoken + (scene.gap ?? .30)) * model.FPS) / model.FPS);
        const end = model.time(start + length);
        if (end > model.LIMIT_SECONDS) throw new Error("O episódio passa de 120 segundos. Encurte o roteiro ou a gravação.");
        const sceneId = crypto.randomUUID();
        const audioId = register(recorded, "audio", `Narração · ${name}`, duration);
        const voice = {id: crypto.randomUUID(), scene: sceneId, asset: audioId, in: 0, out: spoken, start,
            volume: 1, muted: false, fadeIn: .012, fadeOut: .055};
        project.audio.push(voice);
        const host = scene.layout === "host";
        let visual = project.combeiro.brand;
        if (host) {
            visual = await builtIn("portrait", "Apresentador Belletti", "apresentador.webp");
        } else if (typeof scene.image === "string" && scene.image) {
            visual = await builtIn(scene.image, name, `${scene.image}.webp`);
        } else if (scene.image instanceof File) {
            const bitmap = await createImageBitmap(scene.image);
            try {
                if (bitmap.width * bitmap.height > 70_000_000) {
                    throw new Error(`A imagem da cena ${i + 1} é grande demais.`);
                }
            } finally {
                bitmap.close();
            }
            visual = register(scene.image, "image", name, 4);
        }
        const match = word => words?.find(item => item.text.toLocaleLowerCase("pt-BR") === word);
        const mouth = host ? await mouthFrames(recorded, duration) : [];
        project.visuals.push({id: sceneId, asset: visual, title: name, in: 0, out: length,
            x: 0, y: 0, zoom: 1, fit: "contain", motion: host ? "none" : "zoom", volume: 0, muted: true,
            combeiro: {layout: scene.layout, color: scene.color, mouth, voice: voice.id, mana: scene.mana,
                action: match("exila")?.start ?? Math.min(1.2, length / 3),
                manaAt: (match("três")?.start ?? length * .67) - .38}});
        if (scene.headline) {
            const layer = model.textLayer("title", start, end, scene.headline);
            project.titles.push({...layer, scene: sceneId, y: host ? .196 : .184, size: host ? .088 : .067,
                style: "plain", motion: "none", glass: host, color: host ? "#ffd797" : "#fff8ef"});
        }
        if (scene.detail && length >= .40) {
            const entries = scene.layout === "stack" ? scene.detail.split(/\n+/, 2) : [scene.detail];
            for (const [j, detail] of entries.entries()) {
                const point = scene.layout === "stack" ? .45 + .14 * j : scene.layout === "summary" ? .46 : .70;
                const cue = model.textLayer("title", Math.min(end - .04, start + .24 + j * .16), end, detail);
                project.titles.push({...cue, scene: sceneId, style: "plain", motion: "slide", x: scene.layout === "stack" ? .72 : .49,
                    y: point, size: .037, limit: scene.layout === "stack" ? .37 : .76, glass: true});
            }
        }
        project.captions.push(...captions(model, scene, start, spoken, words).map(layer => ({...layer, scene: sceneId})));
        start = end;
    }
    return {project, files};
}

export function setupCombeiro(model, root, {save, isBusy}) {
    const dialog = document.getElementById("combeiro-dialog");
    const form = dialog.querySelector("form");
    const status = document.getElementById("combeiro-status");
    const scenes = document.getElementById("combeiro-scenes");
    const title = document.getElementById("combeiro-name");
    const pace = document.getElementById("combeiro-pace");
    const urls = JSON.parse(document.getElementById("combeiro-assets").textContent);
    let generating = false;

    async function generate(example) {
        if (generating || isBusy()) return;
        generating = true;
        for (const button of form.querySelectorAll("button")) button.disabled = true;
        status.textContent = example ? "Abrindo o episódio do Oráculo…" : "Preparando suas cenas…";
        try {
            let list;
            if (example) {
                const response = await fetch(urls.demo);
                if (!response.ok) throw new Error("O episódio de exemplo está temporariamente indisponível.");
                list = checkedScenes(await response.json());
            } else {
                list = checkedScenes(Array.from(scenes.children, group => group.read()));
                const synthesis = list.filter(scene => !scene.audio);
                if (synthesis.length) {
                    status.textContent = "Gerando a narração em português…";
                    const response = await fetch(root.dataset.narration, {
                        method: "POST", headers: {"Content-Type": "application/json",
                            "X-CSRFToken": form.elements.csrfmiddlewaretoken.value},
                        body: JSON.stringify({scenes: synthesis.map(scene => scene.script.replace(/\n+/g, " ")), pace: pace.value}),
                        signal: AbortSignal.timeout(26000),
                    });
                    const body = await response.json().catch(() => null);
                    if (!response.ok || body?.recordings?.length !== synthesis.length) {
                        throw new Error(body?.error || "A narração não pôde ser gerada. Tente novamente ou envie uma gravação.");
                    }
                    synthesis.forEach((scene, i) => { scene.recording = body.recordings[i]; });
                }
            }
            status.textContent = "Montando a linha do tempo…";
            const episode = await assemble(model, urls, example ? "Dica do Combeiro · Oráculo de Tassa" :
                title.value.trim() || "Dica do Combeiro", list);
            await save(episode);
            dialog.close();
        } catch (error) {
            status.textContent = error.name === "QuotaExceededError" ? "O armazenamento deste navegador está cheio."
                : error.name === "TimeoutError" ? "A voz demorou demais. Tente novamente ou use áudio gravado."
                : error.message || "O episódio não pôde ser montado.";
        } finally {
            generating = false;
            for (const button of form.querySelectorAll("button")) button.disabled = false;
        }
    }

    document.getElementById("combeiro-example").addEventListener("click", () => void generate(true));
    document.getElementById("combeiro-add").addEventListener("click", () => {
        if (scenes.children.length >= MAX_SCENES) {
            status.textContent = "O episódio pode ter até nove cenas.";
            return;
        }
        makeScene(scenes, {});
        scenes.lastElementChild.open = true;
        scenes.lastElementChild.querySelector("summary").focus();
    });
    document.getElementById("combeiro-close").addEventListener("click", () => dialog.close());
    dialog.addEventListener("cancel", event => { if (generating) event.preventDefault(); });
    form.addEventListener("submit", event => {
        event.preventDefault();
        void generate(false);
    });
    makeScene(scenes, {layout: "host", color: "abertura"});
    makeScene(scenes, {layout: "card", color: "azul"});
    makeScene(scenes, {layout: "host", color: "abertura"});
    return () => {
        status.textContent = "";
        dialog.showModal();
    };
}
