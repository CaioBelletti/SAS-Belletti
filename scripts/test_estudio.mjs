import assert from "node:assert/strict";
import test from "node:test";
import {editVisuals, linkCombeiroTracks, minimumVisualDuration, visualRanges} from "../static/studio/project.js";
import * as model from "../static/studio/project.js";
import {createCollectionAd, replaceShot} from "../static/studio/collection-ad.js";
import {applySceneRevision, describeScene, reviseScene, sceneCheckpoints} from "../static/studio/scene-revision.js";

function pilot() {
    return {
        combeiro: {},
        visuals: [
            {id: "A", in: 0, out: 5, combeiro: {voice: "a"}},
            {id: "B", in: 0, out: 3, combeiro: {voice: "b"}},
        ],
        audio: [
            {id: "a", start: 0, in: 0, out: 4.2},
            {id: "b", start: 5, in: 0, out: 2.6},
            {id: "music", start: 0, in: 0, out: 8},
        ],
        titles: [{id: "ta", start: 0, end: 5, glass: true}, {id: "overlay", start: 0, end: 3}],
        captions: [{id: "ca", start: .15, end: 4.3, glass: true}, {id: "cb", start: 5.17, end: 7.1, glass: true}],
    };
}

test("existing episodes keep narration and editable captions attached when scenes move", () => {
    const project = pilot();
    editVisuals(project, () => { project.visuals.reverse(); });
    assert.deepEqual(visualRanges(project).map(x => x.start), [0, 3]);
    assert.deepEqual(project.audio.map(x => [x.id, x.start]), [["a", 3], ["b", 0], ["music", 0]]);
    assert.deepEqual(project.captions.map(x => [x.start, x.end]), [[3.15, 7.3], [.17, 2.1]]);
    assert.deepEqual(project.titles.map(x => [x.start, x.end]), [[3, 8], [0, 3]]);
});

test("adjusting a scene duration preserves the speech and offsets subsequent tracks", () => {
    const project = pilot();
    linkCombeiroTracks(project);
    assert.equal(minimumVisualDuration(project, project.visuals[0]), 4.3);
    editVisuals(project, () => { project.visuals[0].out = 6; });
    assert.equal(project.audio[1].start, 6);
    assert.equal(project.titles[0].end, 6);
    assert.equal(project.captions[1].start, 6.17);
});

test("removing a scene removes its own tracks while preserving independent media", () => {
    const project = pilot();
    editVisuals(project, () => { project.visuals.shift(); });
    assert.deepEqual(project.audio.map(x => [x.id, x.start]), [["b", 0], ["music", 0]]);
    assert.deepEqual(project.captions.map(x => x.id), ["cb"]);
    assert.deepEqual(project.titles.map(x => x.id), ["overlay"]);
});

test("the collection ad reuses missing shots while keeping titles individually editable", () => {
    const video = {id: "take", name: "coleção.mp4", kind: "video", duration: 12};
    const detail = {id: "detail", name: "carta.jpg", kind: "image", duration: 3};
    const project = createCollectionAd(model, {
        name: "Anúncio", shots: [video, null, null], detail, font: "dm", texts: ["Guarda cartas?", "Avaliamos", "No Direct"],
    });
    assert.equal(project.assets.length, 2);
    assert.equal(project.collectionAd.detail, "detail");
    assert.deepEqual(project.visuals.map(clip => clip.collectionScene), ["hook", "proof", "contact"]);
    assert.deepEqual(project.visuals.map(clip => clip.in), [0, 3.85, 8.7]);
    assert.deepEqual(project.titles.map(item => [item.text, item.font]), [
        ["Guarda cartas?", "dm"], ["Avaliamos", "dm"], ["No Direct", "dm"],
    ]);
    assert.deepEqual(project.titles.map(item => item.scene), project.visuals.map(clip => clip.id));
});

test("replacing an ad clip with shorter media retains its look and retimes linked titles", () => {
    const image = {id: "photo", name: "cartas.jpg", kind: "image", duration: 3};
    const project = createCollectionAd(model, {
        name: "", shots: [image], font: "barlow", texts: ["Abertura", "Coleção", "Direct"],
    });
    const proof = project.visuals[1];
    proof.brightness = 1.25;
    project.titles[1].start = 4.2;
    replaceShot(model, project, proof, {id: "quick", kind: "video", duration: .9});
    assert.deepEqual([proof.asset, proof.out, proof.brightness], ["quick", .9, 1.25]);
    assert.deepEqual(project.titles.map(t => [t.start, t.end]), [[0, 3], [3.86, 3.9], [3.9, 7.2]]);
    editVisuals(project, () => { project.visuals.splice(1, 1); });
    assert.deepEqual(project.titles.map(t => t.text), ["Abertura", "Direct"]);
});

test("a visual revision preserves media, timing, narration, captions and other scenes", () => {
    const project = pilot();
    const original = structuredClone(project);
    const scene = project.visuals[0];
    const design = reviseScene("Anime as cartas separadamente com fundo discreto e dourado");
    applySceneRevision(scene, design);
    assert.deepEqual(design, {background: "quiet", subject: "cards", pace: "gentle", accent: "#ffca79", mode: "2d"});
    const next = reviseScene("Use movimentos mais dinâmicos", scene.sceneRevision);
    assert.deepEqual(next, {...design, pace: "dynamic"});
    applySceneRevision(scene, next);
    assert.deepEqual(scene.previousSceneRevision, design);
    assert.deepEqual(visualRanges(project).map(({start, end}) => [start, end]), [[0, 5], [5, 8]]);
    const {sceneRevision, previousSceneRevision, ...unchanged} = scene;
    assert.deepEqual({...project, visuals: [unchanged, project.visuals[1]]}, original);
});

test("visual revisions reject unsupported instructions and distinguish quiet from neon", () => {
    assert.throws(() => reviseScene("Troque a locução"), /fundo, cor, ritmo/);
    const clean = reviseScene("Fundo discreto sem neon e sem cartas");
    assert.equal(clean.background, "quiet");
    assert.equal(clean.subject, "focus");
    assert.throws(() => reviseScene("Fundo discreto", clean), /já usa/);
});

test("the 3D treatment is editable, preserves the earlier design and has three preview times", () => {
    const old = {background: "quiet", subject: "cards", pace: "gentle", accent: "#ffca79"};
    const first = reviseScene("Refaça em 3D com uma órbita", old);
    assert.deepEqual(first, {...old, mode: "3d", camera: "orbit"});
    const lift = reviseScene("Eleve a câmera", first);
    assert.deepEqual(lift, {...first, camera: "lift"});
    assert.match(describeScene(lift), /Câmera em elevação/);
    const flat = reviseScene("Volte para 2D", lift);
    assert.deepEqual(flat, {...old, mode: "2d"});
    assert.deepEqual(sceneCheckpoints(5).map(model.time), [.7, 2.5, 4.4]);
});
