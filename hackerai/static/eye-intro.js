(() => {
  const RAMP = " .'`^\",:;Il!i><~+_-?][}{1)(|\\/tfjrxnuvczXYUJCLQ0OZmwqpdbkhao*#MW&8%B@$";
  const HUES = [
    [255, 255, 255], [255, 238, 218], [255, 208, 148], [255, 172, 62],
    [255, 122, 26], [242, 72, 30], [218, 32, 36], [150, 16, 30]
  ];
  const SNIPPETS = [
    "def render_eye(frame): iris = np.sin(theta*64)*0.5+0.5; return pupil[mask] @ lens",
    "for (int i=0;i<N;++i){ v[i]=(x[i]^0xDEADBEEF)&0xFF; if(v[i]>>3) emit(v[i]); }",
    "SELECT id, gaze FROM retina WHERE lux>0.75 ORDER BY saccade DESC LIMIT 1;",
    "const eye = await fetch('/iris?id=0x7F3A').then(r=>r.json()); ctx.drawImage(eye,0,0);",
    "0x4C 0x4F 0x4F 0x4B 0x00 0xFF 0xA3 0x1B 0x7E 0x42 0x99 0xC0 0xDE 0xAD 0xBE 0xEF",
    "01001100 01001111 01001111 01001011 00100001 10101010 01010101 11110000",
    "while(true){ pupil=lerp(pupil,target,0.12); blink-=dt; if(blink<0) close(); }",
    "class Retina: def __init__(self): self.rods=120_000_000; self.cones=6_000_000",
    "#include <stdio.h>  int main(void){ puts(\"I SEE YOU\"); return 0; }",
    "import torch; x = torch.randn(3,224,224).cuda(); y = model(x).softmax(-1)",
    "fn main() -> Result<(), Box<dyn Error>> { let eye = Eye::new(); eye.open()?; Ok(()) }",
    "<div class=\"iris\" style=\"background:#ff7a18;border-radius:50%\"></div>",
    "git commit -m 'add iris' && git push origin main  # 3f9a1c2..b7e04d8",
    "{\"pupil\":0.34,\"iris\":[255,140,30],\"gaze\":[0.12,-0.04],\"blink\":false}"
  ];

  let animationFrame = null;
  let resizeHandler = null;
  let pointerHandler = null;

  function clamp(value, min = 0, max = 1) {
    return Math.min(max, Math.max(min, value));
  }

  function smooth(edge0, edge1, value) {
    const t = clamp((value - edge0) / (edge1 - edge0));
    return t * t * (3 - 2 * t);
  }

  function seededRandom(seed) {
    let state = seed >>> 0;
    return () => {
      state = (state * 1664525 + 1013904223) >>> 0;
      return state / 4294967296;
    };
  }

  function lidShape(u) {
    const upperU = u < -0.15 ? (u + 0.15) / 0.85 : (u + 0.15) / 1.15;
    const lowerU = u < 0.1 ? (u - 0.1) / 1.1 : (u - 0.1) / 0.9;
    return {
      upper: Math.pow(Math.max(0, 1 - upperU * upperU), 0.85),
      lower: Math.pow(Math.max(0, 1 - lowerU * lowerU), 0.9),
      tilt: -0.05 * u
    };
  }

  function startEyeIntro() {
    const canvas = document.getElementById('eyeCanvas');
    const context = canvas && canvas.getContext('2d', { alpha: false });
    if (!canvas || !context) return;

    const reducedMotion = window.matchMedia
      && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const random = seededRandom(11);
    const colorCache = new Map();
    const stream = (SNIPPETS.join('   ') + '   ').repeat(8);
    const startTime = performance.now();
    let width = 0;
    let height = 0;
    let pixelRatio = 1;
    let columns = 0;
    let rows = 0;
    let cellWidth = 0;
    let cellHeight = 0;
    let fontSize = 0;
    let eyeRadius = 0;
    let uValues = [];
    let vValues = [];
    let jitter = [];
    let streamChance = [];
    let rowBase = [];
    let rowSpeed = [];
    let lastFrame = 0;
    let lastUpdate = 0;
    let mouseX = 0;
    let mouseY = 0;
    let mouseActiveUntil = 0;
    let targetX = 0;
    let targetY = 0;
    let gazeX = 0;
    let gazeY = 0;
    let saccadeIn = 1.5;
    let blinkIn = 2.5;
    let blinkProgress = null;
    let openness = 1;

    function resize() {
      width = window.innerWidth;
      height = window.innerHeight;
      pixelRatio = Math.min(window.devicePixelRatio || 1, 1.25);
      canvas.width = Math.round(width * pixelRatio);
      canvas.height = Math.round(height * pixelRatio);
      context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

      columns = Math.max(40, Math.min(180, Math.ceil(width / 10)));
      rows = Math.max(36, Math.min(82, Math.ceil(height / 12)));
      cellWidth = width / columns;
      cellHeight = height / rows;
      fontSize = Math.max(7, Math.min(cellWidth * 1.05, cellHeight * 0.95));
      eyeRadius = Math.min(0.37 * width, 0.68 * height);
      context.font = `700 ${fontSize}px Consolas, "Courier New", monospace`;
      context.textAlign = 'center';
      context.textBaseline = 'middle';

      uValues = new Array(columns);
      for (let column = 0; column < columns; column++) {
        uValues[column] = ((column + 0.5) * cellWidth - width / 2) / eyeRadius;
      }
      vValues = new Array(rows);
      for (let row = 0; row < rows; row++) {
        vValues[row] = ((row + 0.5) * cellHeight - height / 2) / eyeRadius;
      }
      const count = columns * rows;
      jitter = Array.from({ length: count }, () => random() * 2 - 1);
      streamChance = Array.from({ length: count }, () => random());
      rowBase = Array.from({ length: rows }, () => Math.floor(random() * stream.length));
      rowSpeed = Array.from({ length: rows }, (_, row) => (row % 2 ? -1 : 1) * (5 + random() * 33));
      colorCache.clear();
    }

    function colorFor(hue, level) {
      const h = Math.round(clamp(hue, 0, HUES.length - 1));
      const l = Math.round(clamp(level, 0, 25));
      const key = h * 26 + l;
      let color = colorCache.get(key);
      if (!color) {
        const scale = l / 25;
        const rgb = HUES[h].map(channel => Math.round(channel * scale));
        color = `rgb(${rgb[0]},${rgb[1]},${rgb[2]})`;
        colorCache.set(key, color);
      }
      return color;
    }

    function update(delta) {
      const now = performance.now() / 1000;
      if (now < mouseActiveUntil) {
        targetX = clamp((mouseX / width - 0.5) * 0.52, -0.26, 0.26);
        targetY = clamp((mouseY / height - 0.5) * 0.2, -0.09, 0.09);
      } else {
        saccadeIn -= delta;
        if (saccadeIn <= 0) {
          targetX = random() * 0.44 - 0.22;
          targetY = random() * 0.13 - 0.07;
          saccadeIn = 1.2 + random() * 2.4;
        }
      }
      const follow = 1 - Math.exp(-delta * 9);
      gazeX += (targetX - gazeX) * follow;
      gazeY += (targetY - gazeY) * follow;

      if (blinkProgress === null) {
        blinkIn -= delta;
        if (blinkIn <= 0) blinkProgress = 0;
      } else {
        blinkProgress += delta / 0.3;
        if (blinkProgress >= 1) {
          blinkProgress = null;
          blinkIn = random() < 0.18 ? 0.22 : 2.5 + random() * 3.5;
        }
      }
      openness = blinkProgress === null ? 1 : 1 - Math.sin(Math.PI * Math.pow(blinkProgress, 0.75));

      for (let index = 0; index < jitter.length; index++) {
        if (random() < 0.08) jitter[index] = random() * 2 - 1;
      }
    }

    function renderFrame(time) {
      context.fillStyle = '#010203';
      context.fillRect(0, 0, width, height);

      const gx = gazeX + 0.004 * Math.sin(time * 1.9);
      const gy = gazeY + 0.003 * Math.sin(time * 2.3 + 1);
      const opening = openness;
      const irisRadius = 0.285;
      const pupilRadius = 0.36 + 0.05 * Math.sin(time * 0.9) + 0.025 * Math.sin(time * 2.7 + 1);
      const scanRow = (time * 14) % (rows + 30) - 15;

      for (let row = 0; row < rows; row++) {
        const v = vValues[row];
        const upperCurve = [];
        const lowerCurve = [];
        for (let column = 0; column < columns; column++) {
          const u = uValues[column];
          const absU = Math.abs(u);
          const { upper, lower, tilt } = lidShape(u);
          const upperBase = -0.34 * upper + tilt;
          const lowerBase = 0.21 * lower + tilt;
          const upperY = upperBase + 0.35 * gy * upper;
          const upperEffective = upperY + (lowerBase * 0.9 - upperY) * (1 - opening);
          const lowerEffective = lowerBase + 0.02 * gy * lower - 0.03 * (1 - opening) * lower;
          const dTop = v - upperEffective;
          const dBottom = lowerEffective - v;
          const insideDistance = Math.min(dTop, dBottom);
          const inside = smooth(0, 0.014, insideDistance);
          const outsideDistance = Math.max(-insideDistance, 0);
          const ends = 1 - smooth(0.98, 1.14, absU);

          const ex = u - 0.55 * gx;
          const vein = clamp((Math.sin(u * 73 + Math.sin(v * 34)) * Math.cos(v * 61) - 0.91) * 4)
            * (0.2 + 0.8 * smooth(0.35, 0.95, absU));
          let sclera = 0.9 - 0.62 * Math.pow(Math.abs(ex), 2)
            - 0.25 * clamp(Math.abs(v) - 0.12);
          sclera *= 1 - 0.25 * vein;
          let scleraHue = 0.3 + 2 * smooth(0.6, 1, absU);
          scleraHue = scleraHue * (1 - vein) + 6 * vein;

          const dx = (u - gx) / (1 - 0.3 * Math.abs(gx));
          const dy = v - gy;
          const radius = Math.hypot(dx, dy) / irisRadius;
          const radial = clamp((radius - pupilRadius) / (1 - pupilRadius));
          const angle = Math.atan2(dy, dx);
          const fiberNoise = 0.5 + 0.23 * Math.sin(angle * 31 + Math.sin(angle * 6))
            + 0.17 * Math.sin(radius * 188 + angle * 9)
            + 0.1 * Math.sin(angle * 83 + radial * 26 + time * 0.04);
          const texture = clamp(0.45 + 0.31 * Math.sin(angle * 17 + radial * 23 + time * 0.025)
            + 0.19 * Math.cos(angle * 43 - radial * 13) + 0.08 * Math.sin(angle * 91 + radial * 7));
          const ring = Math.exp(-Math.pow((radial - 0.33) / 0.07, 2));
          let irisLight = (0.24 + 0.85 * texture) * (1.18 - 0.35 * radial) + 0.34 * ring;
          irisLight *= 0.35 + 0.65 * smooth(0, 0.1, radial);
          irisLight *= 1 - 0.72 * smooth(0.78, 1, radial);
          irisLight *= 0.78 + 0.4 * clamp(0.5 + 0.5 * dy / irisRadius);
          irisLight *= 1 + 0.07 * Math.sin(radial * 18 - time * 2.5);
          const irisHue = 2.6 + 2.8 * radial + 1.5 * (fiberNoise - 0.5) - 1.3 * ring;
          const irisMask = 1 - smooth(0.95, 1.02, radius);
          const pupilMask = 1 - smooth(pupilRadius - 0.025, pupilRadius + 0.025, radius);

          let eyeLight = sclera * (1 - irisMask) + irisLight * irisMask;
          let eyeHue = scleraHue * (1 - irisMask) + irisHue * irisMask;
          eyeLight *= 1 - 0.68 * Math.exp(-Math.max(dTop, 0) / 0.08);
          eyeLight *= 1 - 0.25 * Math.exp(-Math.max(dBottom, 0) / 0.05);
          eyeLight = eyeLight * (1 - pupilMask) + 0.1 * pupilMask;
          eyeHue = eyeHue * (1 - pupilMask) + 7 * pupilMask;
          const wet = Math.exp(-Math.pow((dBottom - 0.03) / 0.012, 2)) * 0.45;
          eyeLight += wet;
          eyeHue = eyeHue * (1 - 0.6 * wet) + 0.6 * wet;
          const glintX = gx * 0.45 - 0.115;
          const glintY = gy * 0.45 - 0.13;
          const glint = Math.exp(-(
            Math.pow(Math.abs(u - glintX) / 0.046, 4)
            + Math.pow(Math.abs(v - glintY) / 0.032, 4)
          )) * (1.4 + 0.05 * Math.sin(time * 3)) * irisMask;
          eyeLight += glint;
          eyeHue *= 1 - clamp(glint);

          let skinLight = 0.24 + 0.34 * Math.exp(-outsideDistance / 0.2);
          let skinHue = 0.6 + 2.2 * Math.exp(-outsideDistance / 0.35)
            + 0.8 * jitter[row * columns + column];
          const creaseY = upperBase * 1.4 - 0.07 * Math.pow(upper, 0.6) + 0.25 * 0.35 * gy * upper;
          const lidMask = smooth(creaseY - 0.012, creaseY + 0.012, v)
            * (1 - smooth(upperEffective - 0.004, upperEffective + 0.004, v)) * ends;
          const lidT = clamp((v - creaseY) / Math.max(upperEffective - creaseY, 0.02));
          const lidLight = 0.6 - 0.32 * lidT * lidT
            + 0.14 * Math.exp(-Math.pow((lidT - 0.45) / 0.22, 2));
          skinLight = skinLight * (1 - lidMask) + lidLight * lidMask;
          skinHue = skinHue * (1 - lidMask) + (1.8 + 1.8 * lidT) * lidMask;
          const crease = Math.exp(-Math.pow((v - creaseY) / 0.016, 2)) * ends;
          skinLight = skinLight * (1 - 0.85 * crease)
            + 0.2 * Math.exp(-Math.pow((v - (creaseY - 0.04)) / 0.03, 2)) * ends;

          const browY = -0.6 - 0.09 * (1 - Math.pow((u - 0.25) / 1.15, 2));
          const browThickness = 0.075 * (1 - 0.55 * smooth(0.5, 1.4, u))
            * (1 - smooth(1.15, 1.6, absU));
          const brow = browThickness > 0.012
            ? smooth(1, 0.45, Math.abs(v - browY) / Math.max(browThickness, 0.001)) : 0;
          skinLight = skinLight * (1 - brow) + (0.55 + 0.3 * jitter[row * columns + column]) * brow;
          skinHue = skinHue * (1 - brow) + 4.5 * brow;

          let light = eyeLight * inside + skinLight * (1 - inside);
          let hue = eyeHue * inside + skinHue * (1 - inside);
          const vignette = Math.sqrt(Math.pow(u / Math.max(1, width / (2 * eyeRadius)), 2)
            + Math.pow(v / Math.max(1, height / (2 * eyeRadius)), 2));
          light *= 1 - 0.6 * smooth(0.75, 1.45, vignette);
          light *= 1 + 0.15 * Math.exp(-Math.pow((row - scanRow) / 2.2, 2));

          const index = row * columns + column;
          const streamProbability = 0.93 * (1 - inside) + 0.16 * inside;
          const useStream = streamChance[index] < streamProbability && brow <= 0.4;
          const streamIndex = ((rowBase[row] + column + Math.floor(time * rowSpeed[row])) % stream.length
            + stream.length) % stream.length;
          let glyph = useStream ? stream[streamIndex] : RAMP[Math.floor(clamp(light) * (RAMP.length - 1))];
          const upperLash = Math.abs(dTop) < 0.018 && u > -0.8 && u < 0.99
            && ((Math.floor((u + 0.8) * 50) % 8) === 0);
          const lowerLash = Math.abs(dBottom) < 0.016 && u > -0.6 && u < 0.88
            && ((Math.floor((u + 0.6) * 42) % 9) === 0);
          if (upperLash || lowerLash) {
            glyph = upperLash ? (u > 0 ? '\\' : '/') : '|';
            light = Math.max(light, upperLash ? 0.98 : 0.7);
            hue = upperLash ? 3.6 : 2.5;
          }
          if (brow > 0.4 && !upperLash && !lowerLash) {
            glyph = u < 0.25 ? '/' : '\\';
          }
          if (useStream && glyph === ' ') continue;

          const level = Math.round(Math.pow(clamp(light), 0.85) * 25);
          if (level < 2) continue;
          context.fillStyle = colorFor(hue, level);
          context.fillText(glyph, (column + 0.5) * cellWidth, (row + 0.5) * cellHeight);
        }
      }
    }

    function render(now) {
      const elapsed = (now - startTime) / 1000;
      if (reducedMotion) {
        renderFrame(elapsed);
        return;
      }
      if (now - lastFrame >= 1000 / 30) {
        const delta = lastUpdate ? Math.min(0.05, (now - lastUpdate) / 1000) : 1 / 30;
        lastFrame = now;
        lastUpdate = now;
        update(delta);
        renderFrame(elapsed);
      }
      animationFrame = requestAnimationFrame(render);
    }

    resize();
    resizeHandler = resize;
    pointerHandler = event => {
      mouseX = event.clientX;
      mouseY = event.clientY;
      mouseActiveUntil = performance.now() / 1000 + 4;
    };
    window.addEventListener('resize', resizeHandler);
    window.addEventListener('pointermove', pointerHandler, { passive: true });
    if (reducedMotion) {
      renderFrame(3.4);
    } else {
      animationFrame = requestAnimationFrame(render);
    }
  }

  function stopEyeIntro() {
    if (animationFrame !== null) {
      cancelAnimationFrame(animationFrame);
      animationFrame = null;
    }
    if (resizeHandler !== null) {
      window.removeEventListener('resize', resizeHandler);
      resizeHandler = null;
    }
    if (pointerHandler !== null) {
      window.removeEventListener('pointermove', pointerHandler);
      pointerHandler = null;
    }
  }

  window.startEyeIntro = startEyeIntro;
  window.stopEyeIntro = stopEyeIntro;
})();
