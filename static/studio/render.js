import {drawCombeiro} from "./combeiro-render.js";
import {adMotion, drawAdFurniture} from "./collection-ad.js";
import {drawSceneRevision} from "./scene-revision.js";

const WIDTH = 1080;
const HEIGHT = 1920;

function visibleLayers(project, timestamp) {
    const visible = (layer) => layer.text.trim() && timestamp >= layer.start && timestamp < layer.end;
    const titles = project.titles.filter(visible);
    let caption;
    for (const cue of project.captions) {
        if ((!caption || cue.start >= caption.start) && visible(cue)) caption = cue;
    }
    if (caption) titles.push(caption);
    return titles;
}

function wraps(ctx, text, limit) {
    const lines = [];
    for (const paragraph of text.split("\n")) {
        let current = "";
        for (const word of paragraph.trim().split(/\s+/)) {
            const next = current ? `${current} ${word}` : word;
            if (current && ctx.measureText(next).width > limit) {
                lines.push(current);
                current = word;
            } else {
                current = next;
            }
        }
        lines.push(current);
    }
    return lines;
}

const textLayouts = new WeakMap();

function textLayout(ctx, layer) {
    const key = [layer.text, layer.style, layer.font, layer.sentenceCase, layer.limit, layer.size].join("\0");
    const known = textLayouts.get(layer);
    if (known?.key === key) return known;
    const serif = layer.style === "editorial";
    const font = layer.font === "barlow" ? '800 "Belletti Barlow", sans-serif'
        : layer.font === "dm" ? '800 "Belletti DM", sans-serif'
            : serif ? "italic 700 Georgia, serif" : "800 system-ui, sans-serif";
    const limit = WIDTH * (layer.limit ?? .82);
    let size = WIDTH * layer.size;
    const text = layer.style === "plain" || layer.sentenceCase || serif ? layer.text : layer.text.toLocaleUpperCase("pt-BR");
    const setFont = () => { ctx.font = font.replace(/700|800/, "$& " + size + "px"); };
    setFont();
    let lines = wraps(ctx, text, limit);
    const broadest = Math.max(...lines.map(line => ctx.measureText(line).width));
    const cap = layer.kind === "caption" ? 4 : 5;
    if (broadest > limit || lines.length > cap) {
        size *= Math.min(1, limit / broadest, cap / lines.length);
        setFont();
        lines = wraps(ctx, text, limit);
    }
    const lineHeight = size * 1.18;
    const layoutLines = lines.map((line) => {
        const width = ctx.measureText(line).width;
        const words = [];
        if (layer.style === "karaoke") {
            let prefix = "";
            for (const word of line.split(" ").filter(Boolean)) {
                words.push({text: word, offset: ctx.measureText(prefix).width});
                prefix += word + " ";
            }
        }
        return {text: line, width, words};
    });
    const layout = {
        key, font: ctx.font, size, lines: layoutLines, lineHeight,
        width: Math.max(...layoutLines.map(line => line.width)),
        height: lineHeight * lines.length,
        tokenCount: layoutLines.reduce((total, line) => total + line.words.length, 0),
    };
    textLayouts.set(layer, layout);
    return layout;
}

function overlay(ctx, layer, timestamp) {
    ctx.save();
    const {font, size, lines, lineHeight, width, height, tokenCount} = textLayout(ctx, layer);
    ctx.font = font;
    const x = layer.x * WIDTH;
    const y = layer.y * HEIGHT;
    const elapsed = timestamp - layer.start;
    const entry = Math.min(1, Math.max(.01, elapsed / .27));
    const smooth = 1 - (1 - entry) ** 3;
    const zoom = layer.motion === "pop" ? .70 + smooth * .30 + Math.sin(smooth * Math.PI) * .075 : 1;
    const dy = layer.motion === "slide" ? (1 - smooth) * 48 : 0;
    ctx.translate(x, y + dy);
    ctx.scale(zoom, zoom);
    ctx.globalAlpha = layer.motion === "none" ? 1 : smooth;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    if (layer.adPlate) {
        const left = -width / 2 - 41;
        const top = -height / 2 - 22;
        ctx.beginPath();
        ctx.roundRect(left, top, width + 82, height + 44, 34);
        const light = ctx.createLinearGradient(left, top, -left, -top);
        light.addColorStop(0, "#101d31eb");
        light.addColorStop(1, "#254057cf");
        ctx.fillStyle = light;
        ctx.fill();
        ctx.strokeStyle = "#a6deed70";
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.fillStyle = layer.adPlate === "proof" ? "#8ee9fa" : layer.accent;
        ctx.fillRect(left + 13, top + 19, 5, height + 6);
    } else if (layer.glass) {
        ctx.beginPath();
        ctx.roundRect(-width / 2 - 30, -height / 2 - 15, width + 60, height + 30, 24);
        ctx.fillStyle = "#15172bc9";
        ctx.fill();
        ctx.strokeStyle = "#cfd5fb49";
        ctx.lineWidth = 2;
        ctx.stroke();
    }
    ctx.lineJoin = "round";
    ctx.lineWidth = Math.max(2, size * .075);
    ctx.strokeStyle = "#15101bdc";
    const marks = layer.wordText === layer.text && layer.wordTimes?.length === tokenCount ? layer.wordTimes : null;
    const step = marks
        ? Math.max(0, marks.findLastIndex(mark => mark <= elapsed + .016))
        : Math.floor(elapsed / (layer.end - layer.start) * tokenCount);
    let word = 0;
    for (const [index, line] of lines.entries()) {
        const top = (index - (lines.length - 1) / 2) * lineHeight;
        const left = -line.width / 2;
        ctx.strokeText(line.text, left, top);
        ctx.fillStyle = layer.color;
        ctx.fillText(line.text, left, top);
        for (const token of line.words) {
            if (word === step) {
                ctx.fillStyle = layer.accent;
                ctx.fillText(token.text, left + token.offset, top);
            }
            word += 1;
        }
    }
    ctx.restore();
    return {id: layer.id, kind: layer.kind, left: (x - width / 2 * zoom) / WIDTH,
        top: (y + dy - height / 2 * zoom) / HEIGHT, width: width * zoom / WIDTH, height: height * zoom / HEIGHT};
}

function drawVisual(ctx, visual, source, elapsed) {
    const sw = source.videoWidth || source.naturalWidth || source.width;
    const sh = source.videoHeight || source.naturalHeight || source.height;
    if (!sw || !sh) return;
    const scale = visual.fit === "contain" ? Math.min(WIDTH / sw, HEIGHT / sh) : Math.max(WIDTH / sw, HEIGHT / sh);
    const progress = Math.max(0, Math.min(1, elapsed / (visual.out - visual.in)));
    const motion = visual.motion === "zoom" ? (1 + .11 * progress)
        : visual.motion === "collection" ? adMotion(visual.collectionScene, progress) : 1;
    const w = sw * scale * visual.zoom * motion;
    const h = sh * scale * visual.zoom * motion;
    ctx.save();
    const {brightness = 1, contrast = 1, saturation = 1} = visual;
    if ("filter" in ctx && (brightness !== 1 || contrast !== 1 || saturation !== 1)) {
        ctx.filter = `brightness(${brightness}) contrast(${contrast}) saturate(${saturation})`;
    }
    ctx.drawImage(source, (WIDTH - w) / 2 + visual.x * WIDTH, (HEIGHT - h) / 2 + visual.y * HEIGHT, w, h);
    ctx.restore();
}

export function drawFrame(canvas, project, timestamp, visual, source, elapsed = 0, assets, brand) {
    const ctx = canvas.getContext("2d", {alpha: false});
    ctx.setTransform(canvas.width / WIDTH, 0, 0, canvas.height / HEIGHT, 0, 0);
    ctx.fillStyle = project.background;
    ctx.fillRect(0, 0, WIDTH, HEIGHT);
    if (visual?.sceneRevision) {
        drawSceneRevision(ctx, visual.sceneRevision, source, elapsed, visual.out - visual.in, visual);
    } else if (visual?.combeiro && source) drawCombeiro(ctx, project, visual, source, elapsed, timestamp, assets);
    else if (visual && source) drawVisual(ctx, visual, source, elapsed);
    if (visual?.collectionScene && project.collectionAd) {
        drawAdFurniture(ctx, assets, brand, visual, project.collectionAd.detail, elapsed, Boolean(visual.sceneRevision));
    }
    return visibleLayers(project, timestamp).map(layer => overlay(ctx, layer, timestamp));
}

async function mixAudio(media, length, ranges, project, getMedia, model, signal) {
    const sampleRate = 48000;
    const audio = new OfflineAudioContext(2, Math.round(length * sampleRate), sampleRate);
    const segments = [
        ...ranges.filter(({clip}) => !clip.muted && clip.volume > 0).map(({clip, start}) => ({
            ...clip, start, fadeIn: 0, fadeOut: 0,
        })),
        ...project.audio.filter(clip => clip.volume > 0 && clip.start < length),
    ];
    let hasAudio = false;
    for (const clip of segments) {
        signal.throwIfAborted();
        const input = await getMedia(clip.asset);
        const track = input?.audio;
        if (!track) continue;
        if (!(await track.canDecode())) {
            throw new Error(`Não foi possível decodificar o áudio de “${input.name}”.`);
        }
        const first = input.start + clip.in;
        const last = Math.min(input.start + clip.out, first + length - clip.start);
        const gain = audio.createGain();
        const clipLength = clip.out - clip.in;
        const points = new Set([0, clipLength]);
        if (clip.fadeIn) points.add(clip.fadeIn);
        if (clip.fadeOut) points.add(clipLength - clip.fadeOut);
        if (clip.fadeIn && clip.fadeOut && clip.fadeIn + clip.fadeOut > clipLength) {
            points.add(clipLength * clip.fadeIn / (clip.fadeIn + clip.fadeOut));
        }
        for (const point of [...points].sort((a, b) => a - b)) {
            const edge = point === clipLength && !clip.fadeOut ? point - .00001 : point;
            const value = model.audioGain(clip, edge);
            if (point === 0) gain.gain.setValueAtTime(value, clip.start);
            else gain.gain.linearRampToValueAtTime(value, clip.start + point);
        }
        gain.connect(audio.destination);
        // Start before the trim boundary so a packet crossing it is included.
        const sink = new media.AudioBufferSink(track);
        for await (const sample of sink.buffers(Math.max(input.start, first - .1), last)) {
            signal.throwIfAborted();
            const start = Math.max(first, sample.timestamp);
            const end = Math.min(last, sample.timestamp + sample.duration);
            if (end <= start) continue;
            const source = audio.createBufferSource();
            source.buffer = sample.buffer;
            source.connect(gain);
            source.start(clip.start + start - first, start - sample.timestamp, end - start);
            hasAudio = true;
        }
    }
    if (!hasAudio) return null;
    const buffer = await audio.startRendering();
    // Prevent clipping without changing the balance of overlapping tracks.
    let peak = 0;
    for (let channel = 0; channel < buffer.numberOfChannels; channel += 1) {
        for (const sample of buffer.getChannelData(channel)) peak = Math.max(peak, Math.abs(sample));
    }
    if (peak > .985) {
        for (let channel = 0; channel < buffer.numberOfChannels; channel += 1) {
            const samples = buffer.getChannelData(channel);
            for (let i = 0; i < samples.length; i += 1) samples[i] *= .985 / peak;
        }
    }
    return buffer;
}

export async function exportReel({project, model, assets, brand, engineUrl, aacUrl, signal, progress}) {
    const media = await import(engineUrl);
    const fps = model.FPS;
    if (!(await media.canEncodeVideo("avc", {width: WIDTH, height: HEIGHT, bitrate: 6500000}))) {
        throw new Error("Este navegador não exporta H.264 em 1080p. Abra o estúdio no Chrome ou Edge atualizado.");
    }
    const canvas = document.createElement("canvas");
    canvas.width = WIDTH;
    canvas.height = HEIGHT;
    const ranges = model.visualRanges(project);
    const frames = Math.ceil(model.editDuration(project) * fps - 1e-6);
    const target = new media.BufferTarget();
    const output = new media.Output({format: new media.Mp4OutputFormat({fastStart: "in-memory"}), target});
    const video = new media.CanvasSource(canvas, {codec: "avc", bitrate: 6500000, keyFrameInterval: 2});
    output.addVideoTrack(video, {frameRate: fps});

    const opened = new Map();
    const getMedia = async (id) => {
        const asset = assets.get(id);
        if (!asset) throw new Error("Um arquivo do projeto está indisponível neste navegador.");
        if (asset.kind === "image") return null;
        if (!opened.has(id)) {
            const input = new media.Input({formats: media.ALL_FORMATS, source: new media.BlobSource(asset.file)});
            const record = {input, name: asset.name};
            opened.set(id, record);
            [record.video, record.audio, record.start] = await Promise.all([
                input.getPrimaryVideoTrack(), input.getPrimaryAudioTrack(), input.getFirstTimestamp(),
            ]);
        }
        return opened.get(id);
    };
    try {
        progress(0, "Preparando a mixagem de áudio…");
        const mix = await mixAudio(media, frames / fps, ranges, project, getMedia, model, signal);
        let audio = null;
        if (mix) {
            if (!(await media.canEncodeAudio("aac", {sampleRate: 48000, numberOfChannels: 2, bitrate: 160000}))) {
                const {registerAacEncoder} = await import(aacUrl);
                registerAacEncoder();
            }
            audio = new media.AudioBufferSource({codec: "aac", bitrate: 160000});
            output.addAudioTrack(audio);
        }
        signal.throwIfAborted();
        await output.start();
        if (audio) {
            await audio.add(mix);
            audio.close();
        }
        let frame = 0;
        let lastUpdate = performance.now();
        const writeFrame = async stamp => {
            await video.add(stamp, 1 / fps);
            if (performance.now() - lastUpdate >= 80) {
                lastUpdate = performance.now();
                progress(.10 + .87 * frame / frames, "Renderizando imagem, título e legendas…");
                await new Promise(resolve => setTimeout(resolve, 0));
            }
        };
        for (const {clip, start, end} of ranges) {
            signal.throwIfAborted();
            const asset = assets.get(clip.asset);
            if (!asset) throw new Error("Um arquivo do projeto está indisponível neste navegador.");
            const frameEnd = Math.min(frames, Math.ceil(end * fps - 1e-6));
            let pictures = null;
            if (asset.kind === "video") {
                const input = await getMedia(clip.asset);
                const track = input.video;
                if (!track || !(await track.canDecode())) {
                    throw new Error(`O formato de vídeo de “${asset.name}” não pode ser exportado neste navegador.`);
                }
                const first = await track.getFirstTimestamp();
                const stamps = Array.from({length: frameEnd - frame}, (_, index) =>
                    Math.max(first, input.start + clip.in + (frame + index) / fps - start));
                pictures = new media.CanvasSink(track, {poolSize: 2}).canvasesAtTimestamps(stamps);
            }
            try {
                for (; frame < frameEnd; frame += 1) {
                    signal.throwIfAborted();
                    const stamp = frame / fps;
                    const source = pictures ? (await pictures.next()).value?.canvas : asset.element;
                    if (!source) throw new Error(`Não foi possível ler um quadro de “${asset.name}”.`);
                    drawFrame(canvas, project, stamp, clip, source, stamp - start, assets, brand);
                    await writeFrame(stamp);
                }
            } finally {
                await pictures?.return();
            }
        }
        // Editing can show audio and text beyond the last visual cut. Export
        // that same tail using the project's background and active layers.
        for (; frame < frames; frame += 1) {
            signal.throwIfAborted();
            const stamp = frame / fps;
            drawFrame(canvas, project, stamp);
            await writeFrame(stamp);
        }
        progress(.98, "Finalizando o MP4…");
        video.close();
        signal.throwIfAborted();
        await output.finalize();
        return new Blob([target.buffer], {type: "video/mp4"});
    } catch (error) {
        await output.cancel().catch(() => {});
        throw error;
    } finally {
        for (const {input} of opened.values()) input.dispose();
    }
}
