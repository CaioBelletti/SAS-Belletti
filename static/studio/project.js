export const LIMIT_SECONDS = 120;
export const MAX_ASSETS = 64;
export const MAX_FILE_BYTES = 200 * 1024 * 1024;
export const FPS = 30;
export const MAX_TEXT = 180;

export function clamp(value, min, max) {
    return Math.min(max, Math.max(min, value));
}

export function time(value) {
    return Number(Number(value).toFixed(3));
}

export function draft() {
    return {
        id: crypto.randomUUID(), revision: 0, title: "Novo Reel", background: "#15121c",
        visuals: [], audio: [], titles: [], captions: [], assets: [],
    };
}

export function visualRanges(project) {
    let start = 0;
    return project.visuals.map((clip) => {
        const end = time(start + clip.out - clip.in);
        const range = {clip, start, end};
        start = end;
        return range;
    });
}

export function duration(project) {
    const last = visualRanges(project).at(-1);
    return last?.end ?? 0;
}

export function editDuration(project) {
    return Math.max(duration(project), ...project.audio.map(audioEnd), ...project.titles.map(x => x.end),
        ...project.captions.map(x => x.end), 0);
}

export function activeVisual(project, timestamp) {
    return visualRanges(project).find(range => timestamp >= range.start && timestamp < range.end);
}

export function audioEnd(clip) {
    return time(clip.start + clip.out - clip.in);
}

export function audioGain(clip, elapsed) {
    const length = clip.out - clip.in;
    if (elapsed < 0 || elapsed >= length) return 0;
    return (clip.muted ? 0 : clip.volume) * Math.max(0, Math.min(
        1, clip.fadeIn ? elapsed / clip.fadeIn : 1, clip.fadeOut ? (length - elapsed) / clip.fadeOut : 1,
    ));
}

export function textLayer(kind, start, end, text = "") {
    return {
        id: crypto.randomUUID(), kind, text, start, end,
        x: .5, y: kind === "title" ? .20 : .75, size: kind === "title" ? .088 : .055,
        color: "#fff1e6", accent: "#ffd174", style: kind === "title" ? "impact" : "karaoke",
        motion: kind === "title" ? "pop" : "none",
    };
}

function parseTimestamp(value) {
    const match = value.trim().match(/^(\d{1,2}):(\d{2}):(\d{2})[,.](\d{1,3})$/);
    if (!match || +match[2] > 59 || +match[3] > 59) return NaN;
    return +match[1] * 3600 + +match[2] * 60 + +match[3] + Number(match[4].padEnd(3, "0")) / 1000;
}

export function parseSrt(raw) {
    const cues = [];
    let skipped = 0;
    const blocks = raw.replace(/^\uFEFF/, "").replace(/\r/g, "").trim().split(/\n[\t ]*\n+/);
    for (const block of blocks) {
        const lines = block.split("\n");
        const index = lines.findIndex(line => line.includes("-->"));
        const [first, last] = index < 0 ? [] : lines[index].split("-->");
        const start = first ? parseTimestamp(first) : NaN;
        const end = last ? Math.min(parseTimestamp(last.trim().split(/\s/)[0]), LIMIT_SECONDS) : NaN;
        const text = index < 0 ? "" : lines.slice(index + 1).join("\n").replace(/<\/?(?:i|b|u)>/gi, "").trim();
        if (!text || !Number.isFinite(start) || !Number.isFinite(end) || end - start < .03 || cues.length >= 300) {
            skipped += 1;
            continue;
        }
        cues.push(textLayer("caption", start, end, text.slice(0, MAX_TEXT)));
    }
    return {cues: cues.sort((a, b) => a.start - b.start), skipped};
}

function srtTime(seconds) {
    const ms = Math.round(seconds * 1000);
    const pad = (n, digits = 2) => String(n).padStart(digits, "0");
    return `${pad(Math.floor(ms / 3600000))}:${pad(Math.floor(ms / 60000) % 60)}:${pad(Math.floor(ms / 1000) % 60)},${pad(ms % 1000, 3)}`;
}

export function makeSrt(captions) {
    return captions.filter(cue => cue.text.trim()).slice().sort((a, b) => a.start - b.start)
        .map((cue, i) => `${i + 1}\n${srtTime(cue.start)} --> ${srtTime(cue.end)}\n${cue.text.trim()}\n`)
        .join("\n");
}

export function displayTime(value) {
    const tenths = Math.floor(value * 10 + .00001);
    return `${String(Math.floor(tenths / 600)).padStart(2, "0")}:${String(Math.floor(tenths / 10) % 60).padStart(2, "0")}.${tenths % 10}`;
}

function transactionDone(transaction) {
    return new Promise((resolve, reject) => {
        transaction.oncomplete = resolve;
        transaction.onabort = () => reject(transaction.error ?? new Error("Operação cancelada."));
        transaction.onerror = () => reject(transaction.error);
    });
}

function requested(request) {
    return new Promise((resolve, reject) => {
        request.onsuccess = () => resolve(request.result);
        request.onerror = () => reject(request.error);
    });
}

export async function openStudioStorage(user) {
    if (!globalThis.indexedDB || !globalThis.crypto?.randomUUID) {
        throw new Error("O editor precisa de armazenamento local e de uma conexão segura.");
    }
    const opening = indexedDB.open(`belletti-studio-${user}`, 1);
    opening.onupgradeneeded = () => {
        opening.result.createObjectStore("projects", {keyPath: "id"});
        opening.result.createObjectStore("files");
    };
    const db = await requested(opening);
    return {
        projects: () => requested(db.transaction("projects").objectStore("projects").getAll()),
        get: id => requested(db.transaction("files").objectStore("files").get(id)),
        async put(id, file) {
            const tx = db.transaction("files", "readwrite");
            const done = transactionDone(tx);
            tx.objectStore("files").put(file, id);
            await done;
        },
        async create(project, files) {
            const tx = db.transaction(["projects", "files"], "readwrite");
            const done = transactionDone(tx);
            const saved = {...project, revision: 1, savedAt: new Date().toISOString()};
            tx.objectStore("projects").add(saved);
            for (const [id, file] of files) tx.objectStore("files").add(file, id);
            await done;
            return saved;
        },
        async save(project) {
            const tx = db.transaction("projects", "readwrite");
            const done = transactionDone(tx);
            const store = tx.objectStore("projects");
            const next = {...project, revision: project.revision + 1, savedAt: new Date().toISOString()};
            let conflict = false;
            const current = store.get(project.id);
            current.onsuccess = () => {
                if ((current.result?.revision ?? 0) !== project.revision) {
                    conflict = true;
                    tx.abort();
                } else {
                    store.put(next);
                }
            };
            try {
                await done;
                return next;
            } catch (error) {
                if (conflict) throw new Error("Este projeto foi salvo em outra aba. Reabra o editor para continuar.");
                throw error;
            }
        },
    };
}
