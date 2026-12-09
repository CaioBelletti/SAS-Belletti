const textures = new WeakMap();
const WIDTH = 512;
const HEIGHT = 640;

function textureFor(ctx, source, visual) {
    const sw = source?.videoWidth || source?.naturalWidth || source?.width;
    const sh = source?.videoHeight || source?.naturalHeight || source?.height;
    if (!sw || !sh) return null;
    let texture = textures.get(ctx);
    if (!texture) {
        texture = ctx.canvas.ownerDocument.createElement("canvas");
        texture.width = WIDTH;
        texture.height = HEIGHT;
        textures.set(ctx, texture);
    }
    const paint = texture.getContext("2d", {alpha: false});
    paint.fillStyle = "#0e1623";
    paint.fillRect(0, 0, WIDTH, HEIGHT);
    const ratios = [WIDTH / sw, HEIGHT / sh];
    const zoom = (visual.fit === "cover" ? Math.max(...ratios) : Math.min(...ratios)) * visual.zoom;
    const {brightness = 1, contrast = 1, saturation = 1} = visual;
    paint.filter = `brightness(${brightness}) contrast(${contrast}) saturate(${saturation})`;
    paint.drawImage(source, (WIDTH - sw * zoom) / 2 + visual.x * WIDTH,
        (HEIGHT - sh * zoom) / 2 + visual.y * HEIGHT, sw * zoom, sh * zoom);
    paint.filter = "none";
    return texture;
}

function path(ctx, points) {
    ctx.beginPath();
    ctx.moveTo(points[0].x, points[0].y);
    for (const point of points.slice(1)) ctx.lineTo(point.x, point.y);
    ctx.closePath();
}

function projection(x, y, depth, yaw, pitch) {
    const cosY = Math.cos(yaw), sinY = Math.sin(yaw), cosX = Math.cos(pitch), sinX = Math.sin(pitch);
    return (px, py, pz = 0) => {
        const rx = px * cosY + pz * sinY;
        const rz = pz * cosY - px * sinY;
        const ry = py * cosX - rz * sinX;
        const z = py * sinX + rz * cosX + depth;
        const scale = 1500 / (1500 - z);
        return {x: x + rx * scale, y: y + ry * scale};
    };
}

function drawTriangle(ctx, texture, startX, startY, stepX, stepY, origin, right, down, triangle) {
    const center = triangle.reduce(({x, y}, point) => ({x: x + point.x / 3, y: y + point.y / 3}), {x: 0, y: 0});
    ctx.save();
    // A fractional overlap covers antialiasing gaps at the shared edges.
    path(ctx, triangle.map(point => ({x: point.x + (point.x - center.x) * .012,
        y: point.y + (point.y - center.y) * .012})));
    ctx.clip();
    ctx.transform((right.x - origin.x) / stepX, (right.y - origin.y) / stepX,
        (down.x - origin.x) / stepY, (down.y - origin.y) / stepY, origin.x, origin.y);
    ctx.drawImage(texture, -startX, -startY);
    ctx.restore();
}

function drawSurface(ctx, texture, project, width, height, z) {
    const cols = 5, rows = 3;
    const dx = WIDTH / cols, dy = HEIGHT / rows;
    const vertex = (col, row) => project((col / cols - .5) * width, (row / rows - .5) * height, z);
    for (let row = 0; row < rows; row += 1) {
        for (let col = 0; col < cols; col += 1) {
            const topLeft = vertex(col, row), topRight = vertex(col + 1, row);
            const bottomLeft = vertex(col, row + 1), bottomRight = vertex(col + 1, row + 1);
            drawTriangle(ctx, texture, col * dx, row * dy, dx, dy, topLeft, topRight, bottomLeft,
                [topLeft, topRight, bottomLeft]);
            drawTriangle(ctx, texture, (col + 1) * dx, (row + 1) * dy, -dx, -dy, bottomRight, bottomLeft, topRight,
                [bottomRight, bottomLeft, topRight]);
        }
    }
}

function drawObject(ctx, {project, width, height, thickness, accent, texture}) {
    const x = width / 2, y = height / 2, z = thickness / 2;
    const corners = depth => [project(-x, -y, depth), project(x, -y, depth), project(x, y, depth), project(-x, y, depth)];
    const back = corners(-z), front = corners(z);
    for (const [index, corner] of front.entries()) {
        const next = (index + 1) % front.length;
        path(ctx, [corner, front[next], back[next], back[index]]);
        ctx.fillStyle = index % 2 ? `${accent}8e` : `${accent}48`;
        ctx.fill();
    }
    path(ctx, front);
    ctx.fillStyle = texture ? "#0a121c" : "#141e2c";
    ctx.fill();
    ctx.save();
    ctx.clip();
    if (texture) drawSurface(ctx, texture, project, width, height, z);
    const sheen = ctx.createLinearGradient(front[0].x, front[0].y, front[2].x, front[2].y);
    sheen.addColorStop(0, `${accent}35`);
    sheen.addColorStop(.45, `${accent}00`);
    sheen.addColorStop(1, "#060f1b3d");
    ctx.fillStyle = sheen;
    ctx.fillRect(0, 0, 1080, 1920);
    ctx.restore();
    path(ctx, front);
    ctx.strokeStyle = `${accent}e0`;
    ctx.lineWidth = 3;
    ctx.stroke();
}

export function drawProduct3D(ctx, design, source, elapsed, duration, visual) {
    const t = Math.max(0, Math.min(1, elapsed / duration));
    const ramp = t * t * (3 - 2 * t);
    const action = design.pace === "dynamic" ? 1.2 : .85;
    const orbit = design.camera === "orbit";
    const lift = design.camera === "lift";
    const yaw = (orbit ? -.50 + ramp * 1 : -.32 + ramp * .27) * action;
    const pitch = lift ? .31 - ramp * .62 : -.08 + ramp * .12;
    const depth = design.camera === "push" ? -220 + ramp * 380 : -25 + Math.sin(t * Math.PI) * 150;
    const centerY = lift ? 1030 - ramp * 220 : 945 - Math.sin(t * Math.PI) * 30;
    const {accent} = design;

    ctx.save();
    ctx.translate(540, 1370);
    ctx.scale(1, .27);
    const shadow = ctx.createRadialGradient(0, 0, 35, 0, 0, 425);
    shadow.addColorStop(0, "#03070ec9");
    shadow.addColorStop(.62, `${accent}30`);
    shadow.addColorStop(1, `${accent}00`);
    ctx.fillStyle = shadow;
    ctx.fillRect(-425, -425, 850, 850);
    ctx.restore();

    if (design.subject === "cards") {
        for (const side of [-1, 1]) {
            const entrance = Math.min(1, t / (side < 0 ? .17 : .28));
            const x = 540 + side * (230 + entrance * 105);
            ctx.save();
            ctx.globalAlpha = entrance * .86;
            drawObject(ctx, {project: projection(x, centerY + 81, depth - 185, yaw - side * .42, pitch),
                width: 260, height: 375, thickness: 16, accent});
            ctx.restore();
        }
    }
    drawObject(ctx, {project: projection(540, centerY, depth, yaw, pitch),
        width: 536, height: 670, thickness: 29, accent, texture: textureFor(ctx, source, visual)});
}
