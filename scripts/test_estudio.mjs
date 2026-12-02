import assert from "node:assert/strict";
import test from "node:test";
import {editVisuals, linkCombeiroTracks, minimumVisualDuration, visualRanges} from "../static/studio/project.js";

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
