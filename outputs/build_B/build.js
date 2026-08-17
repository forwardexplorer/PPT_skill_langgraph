const pptxgen = require('pptxgenjs');
const path = require('path');
const html2pptx = require('C:/Users/lenovo/.claude/skills/powerpoint/scripts/html2pptx.js');

(async () => {
  const pptx = new pptxgen();
  pptx.layout = 'LAYOUT_16x9';
  pptx.author = 'GE-VPR';
  pptx.title = 'Robust Global Localization via 3D Geometric-Enhanced VPR';

  const slides = [];
  for (let i = 1; i <= 14; i++) slides.push(`s${String(i).padStart(2,'0')}.html`);

  for (const f of slides) {
    const abs = path.join(__dirname, 'slides', f);
    console.log('rendering', f);
    await html2pptx(abs, pptx, { tmpDir: path.join(__dirname, 'tmp') });
  }

  const out = 'D:/LLM_study/PPT_skill_langgraph/outputs/B_test.pptx';
  await pptx.writeFile({ fileName: out });
  console.log('WROTE', out);
})().catch(e => { console.error('BUILD ERROR:\n', e.message || e); process.exit(1); });
