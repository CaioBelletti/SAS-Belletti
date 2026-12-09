import {applySceneRevision, describeScene, reviseScene, sceneCheckpoints} from "./scene-revision.js";

export function setupSceneReview(dialog, model, renderer, apply) {
    const form = dialog.querySelector("form");
    const instruction = dialog.querySelector("textarea");
    const mode = dialog.querySelector("select");
    const status = dialog.querySelector("[role=status]");
    const [before, after] = dialog.querySelectorAll("canvas");
    const comparison = dialog.querySelector("[data-comparison]");
    const seek = dialog.querySelector("input[type=range]");
    const play = dialog.querySelector("[data-play]");
    const accept = dialog.querySelector("[data-accept]");
    const previous = dialog.querySelector("[data-previous]");
    const checkpoints = dialog.querySelector("[data-checkpoints]");
    let scene, candidate, source, sourceKind, frame, start;

    function paint() {
        if (!scene || !dialog.open) return;
        const {clip, project, assets, brand, range} = scene;
        const elapsed = Math.min(Number(seek.value), range.end - range.start - .001);
        const timestamp = range.start + elapsed;
        if (sourceKind === "video" && (source.readyState < 2 || source.seeking)) return;
        renderer.drawFrame(before, project, timestamp, clip, source, elapsed, assets, brand);
        before.setAttribute("aria-busy", "false");
        if (candidate !== undefined) {
            renderer.drawFrame(after, project, timestamp, {...clip, sceneRevision: candidate}, source, elapsed, assets, brand);
            after.setAttribute("aria-busy", "false");
        }
    }

    function stop() {
        if (frame) cancelAnimationFrame(frame);
        frame = null;
        if (sourceKind === "video") source?.pause();
        play.textContent = "Reproduzir";
    }

    function move(position) {
        seek.value = position;
        if (sourceKind === "video" && source.readyState) {
            const target = Math.min(source.duration, scene.clip.in + Number(seek.value));
            if (Math.abs(source.currentTime - target) > .001) {
                before.setAttribute("aria-busy", "true");
                after.setAttribute("aria-busy", "true");
                source.currentTime = target;
            }
        }
        paint();
    }

    function propose(design, label) {
        stop();
        candidate = design;
        after.setAttribute("aria-busy", "true");
        status.textContent = label;
        comparison.hidden = false;
        checkpoints.hidden = false;
        accept.disabled = false;
        move(Math.min(.46, Number(seek.max) / 2));
    }

    function renderPlaying(now) {
        if (!dialog.open) return stop();
        seek.value = Math.min((now - start) / 1000, Number(seek.max));
        paint();
        if (Number(seek.value) >= Number(seek.max)) return stop();
        frame = requestAnimationFrame(renderPlaying);
    }

    play.addEventListener("click", () => {
        if (frame) return stop();
        if (Number(seek.value) >= Number(seek.max) - .04) move(0);
        start = performance.now() - Number(seek.value) * 1000;
        if (sourceKind === "video") void source.play().catch(() => {});
        play.textContent = "Pausar";
        frame = requestAnimationFrame(renderPlaying);
    });
    seek.addEventListener("input", () => {
        stop();
        move(seek.value);
    });
    for (const [index, button] of Array.from(checkpoints.querySelectorAll("button")).entries()) {
        button.addEventListener("click", () => {
            stop();
            move(sceneCheckpoints(Number(seek.max))[index]);
        });
    }
    form.addEventListener("submit", event => {
        event.preventDefault();
        try {
            const next = reviseScene(instruction.value, scene.clip.sceneRevision, mode.value);
            mode.value = next.mode;
            propose(next, describeScene(next));
        } catch (error) {
            stop();
            candidate = undefined;
            status.textContent = error.message;
            accept.disabled = true;
            comparison.hidden = true;
            checkpoints.hidden = true;
        }
    });
    previous.addEventListener("click", () => propose(scene.clip.previousSceneRevision, "Versão anterior da cena."));
    accept.addEventListener("click", () => {
        if (candidate === undefined) return;
        apply(scene.project.id, scene.clip.id, clip => applySceneRevision(clip, candidate));
        dialog.close();
    });
    dialog.querySelector("[data-close]").addEventListener("click", () => dialog.close());
    dialog.addEventListener("close", () => {
        stop();
        if (sourceKind === "video") {
            source.removeAttribute("src");
            source.load();
        }
        scene = source = candidate = undefined;
    });

    return function open({project, clip, asset, assets, brand}) {
        const range = model.visualRanges(project).find(item => item.clip.id === clip.id);
        scene = {project, clip, range, assets, brand};
        sourceKind = asset.kind;
        source = asset.element;
        before.setAttribute("aria-busy", "true");
        after.setAttribute("aria-busy", "true");
        if (sourceKind === "video") {
            source = document.createElement("video");
            source.muted = true;
            source.preload = "auto";
            source.onloadedmetadata = () => move(seek.value);
            source.onseeked = source.onloadeddata = paint;
            source.src = asset.url;
        }
        form.reset();
        mode.value = clip.sceneRevision?.mode ?? "2d";
        candidate = undefined;
        status.textContent = "";
        comparison.hidden = true;
        checkpoints.hidden = true;
        accept.disabled = true;
        previous.hidden = clip.previousSceneRevision === undefined;
        seek.max = model.time(range.end - range.start);
        dialog.showModal();
        move(Math.min(.46, Number(seek.max) / 2));
    };
}
