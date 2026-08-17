const { chromium } = require('playwright');
const path = require('path');
(async () => {
  const b = await chromium.launch();
  const p = await b.newPage();
  const f = process.argv[2] || 's01.html';
  await p.goto('file://' + path.join(__dirname, 'slides', f).replace(/\\/g,'/'));
  const r = await p.evaluate(() => {
    const px2pt = 72/96;
    const out = [];
    document.querySelectorAll('.title h1,.subtitle p,.chip p,.authors p,.affil p,.pub p,.title,.subtitle,.chip,.authors,.affil').forEach(el=>{
      const b = el.getBoundingClientRect();
      out.push(`${el.className||el.tagName} L=${(b.left*px2pt).toFixed(0)} T=${(b.top*px2pt).toFixed(0)} R=${(b.right*px2pt).toFixed(0)} B=${(b.bottom*px2pt).toFixed(0)} fs=${getComputedStyle(el).fontSize}`);
    });
    return { bodyW: document.body.offsetWidth, bodyH: document.body.offsetHeight, dpr: window.devicePixelRatio, out };
  });
  console.log(JSON.stringify(r, null, 1));
  await b.close();
})();
