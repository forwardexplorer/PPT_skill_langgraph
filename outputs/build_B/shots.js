const { chromium } = require('playwright');
const path = require('path');
const sharp = require('sharp');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  await p.setViewportSize({ width: 960, height: 540 });
  const shots = [];
  for (let i = 1; i <= 14; i++) {
    const f = `s${String(i).padStart(2,'0')}.html`;
    await p.goto('file://' + path.join(__dirname, 'slides', f).replace(/\\/g,'/'));
    await p.waitForTimeout(200);
    const dim = await p.evaluate(() => ({ w: document.body.offsetWidth, h: document.body.offsetHeight }));
    const out = path.join(__dirname, 'tmp', `shot_${i}.png`);
    await p.screenshot({ path: out, clip: { x:0, y:0, width:dim.w, height:dim.h } });
    shots.push(out);
  }
  await b.close();
  // montage 4 cols
  const cols = 4, tw = 360, th = 202, pad = 6;
  const rows = Math.ceil(shots.length / cols);
  const W = cols*tw + (cols+1)*pad, H = rows*th + (rows+1)*pad;
  const comps = [];
  for (let i=0;i<shots.length;i++){
    const buf = await sharp(shots[i]).resize(tw, th).toBuffer();
    const c = i % cols, r = Math.floor(i/cols);
    comps.push({ input: buf, left: pad + c*(tw+pad), top: pad + r*(th+pad) });
  }
  await sharp({ create: { width:W, height:H, channels:3, background:'#d9dee8' } })
    .composite(comps).png().toFile(path.join(__dirname, 'grid.png'));
  console.log('grid written');
})();
