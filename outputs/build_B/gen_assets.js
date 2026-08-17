// Asset generation: gradients, icons, and a custom GE-VPR scene schematic
const React = require('react');
const ReactDOMServer = require('react-dom/server');
const sharp = require('sharp');
const path = require('path');
const fa = require('react-icons/fa');
const md = require('react-icons/md');

const OUT = path.join(__dirname, 'assets');

// ---------- palette ----------
const NAVY = '1F3864';
const BLUE = '1A56DB';
const TEAL = '17A2B8';
const RED  = 'D64545';
const GREEN= '2E9E5B';
const ORANGE='E8833A';
const GREY = '6B7280';

async function svg2png(svg, file, width) {
  let img = sharp(Buffer.from(svg));
  if (width) img = img.resize({ width });
  await img.png().toFile(path.join(OUT, file));
  console.log('  ', file);
}

async function icon(Comp, color, file, size = 256) {
  const svg = ReactDOMServer.renderToStaticMarkup(
    React.createElement(Comp, { color: '#' + color, size })
  );
  await sharp(Buffer.from(svg)).png().toFile(path.join(OUT, file));
  console.log('  icon', file);
}

// ---------- gradient backgrounds ----------
async function gradient(file, c1, c2, w = 1440, h = 810, angle = true) {
  const coords = angle
    ? 'x1="0%" y1="0%" x2="100%" y2="100%"'
    : 'x1="0%" y1="0%" x2="0%" y2="100%"';
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${w}" height="${h}">
    <defs><linearGradient id="g" ${coords}>
      <stop offset="0%" stop-color="#${c1}"/>
      <stop offset="100%" stop-color="#${c2}"/>
    </linearGradient></defs>
    <rect width="100%" height="100%" fill="url(#g)"/></svg>`;
  await sharp(Buffer.from(svg)).png().toFile(path.join(OUT, file));
  console.log('  grad', file);
}

// ---------- custom GE-VPR scene schematic ----------
function sceneSchematic() {
  // 1600 x 720 pipeline diagram
  const W = 1600, H = 720;
  const car = ReactDOMServer.renderToStaticMarkup(
    React.createElement(fa.FaCarSide, { color: '#fff', size: 46 }));
  const cam = ReactDOMServer.renderToStaticMarkup(
    React.createElement(md.MdVideocam, { color: '#fff', size: 40 }));
  const sat = ReactDOMServer.renderToStaticMarkup(
    React.createElement(md.MdSatelliteAlt, { color: '#fff', size: 40 }));
  const db = ReactDOMServer.renderToStaticMarkup(
    React.createElement(fa.FaDatabase, { color: '#fff', size: 38 }));
  const pin = ReactDOMServer.renderToStaticMarkup(
    React.createElement(md.MdLocationOn, { color: '#fff', size: 44 }));

  const box = (x, y, w, h, fill, r = 16) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="${fill}"/>`;
  const stroke = (x, y, w, h, col, r = 16) =>
    `<rect x="${x}" y="${y}" width="${w}" height="${h}" rx="${r}" fill="none" stroke="${col}" stroke-width="3"/>`;
  const txt = (x, y, s, col, sz = 26, weight = 700, anchor = 'middle') =>
    `<text x="${x}" y="${y}" font-family="Arial" font-size="${sz}" font-weight="${weight}" fill="${col}" text-anchor="${anchor}">${s}</text>`;
  const arrow = (x1, y1, x2, y2, col = '#1A56DB') =>
    `<line x1="${x1}" y1="${y1}" x2="${x2}" y2="${y2}" stroke="${col}" stroke-width="5" marker-end="url(#ah)"/>`;

  // dashed point cloud dots
  let dots = '';
  const seed = [[0,0],[18,8],[36,-4],[54,10],[72,2],[90,-8],[24,26],[60,30],[42,18],[80,22],[12,-14],[100,12]];
  seed.forEach(([dx,dy],i)=>{ dots += `<circle cx="${1180+dx}" cy="${250+dy}" r="4" fill="#${i%2?TEAL:BLUE}"/>`; });

  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}" viewBox="0 0 ${W} ${H}">
  <defs>
    <marker id="ah" markerWidth="12" markerHeight="12" refX="9" refY="5" orient="auto">
      <path d="M0,0 L10,5 L0,10 z" fill="#1A56DB"/>
    </marker>
    <marker id="ahg" markerWidth="12" markerHeight="12" refX="9" refY="5" orient="auto">
      <path d="M0,0 L10,5 L0,10 z" fill="#${GREEN}"/>
    </marker>
    <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0%" stop-color="#dbeafe"/><stop offset="100%" stop-color="#eef2ff"/>
    </linearGradient>
  </defs>
  <rect width="${W}" height="${H}" fill="url(#sky)"/>

  <!-- ===== INPUT: urban scene with vehicle ===== -->
  ${box(40, 120, 250, 300, '#ffffff')}
  ${stroke(40, 120, 250, 300, '#'+NAVY)}
  ${txt(165, 108, 'Urban Driving Scene', '#'+NAVY, 24)}
  <!-- road -->
  <rect x="60" y="330" width="210" height="70" rx="6" fill="#9ca3af"/>
  <line x1="70" y1="365" x2="255" y2="365" stroke="#fff" stroke-width="4" stroke-dasharray="18 14"/>
  <!-- buildings -->
  <rect x="70" y="180" width="55" height="140" fill="#94a3b8"/>
  <rect x="135" y="160" width="50" height="160" fill="#7c8aa0"/>
  <rect x="195" y="200" width="60" height="120" fill="#94a3b8"/>
  <rect x="80" y="195" width="14" height="16" fill="#fde68a"/><rect x="104" y="195" width="14" height="16" fill="#fde68a"/>
  <rect x="146" y="180" width="12" height="14" fill="#fde68a"/><rect x="210" y="215" width="14" height="16" fill="#fde68a"/>
  <!-- vehicle -->
  <g transform="translate(120,352)">${box(-8,-8,72,44,'#'+BLUE,10)}<g transform="translate(5,-2)">${car}</g></g>
  <g transform="translate(150,300)">${box(-6,-6,52,40,'#'+NAVY,8)}<g transform="translate(0,0)">${cam}</g></g>
  <g transform="translate(226,250)" opacity="0.5">${box(-4,-4,44,38,'#'+GREY,8)}${sat}</g>
  <line x1="230" y1="256" x2="262" y2="232" stroke="#${RED}" stroke-width="4"/>
  <line x1="262" y1="256" x2="230" y2="232" stroke="#${RED}" stroke-width="4"/>
  ${txt(198, 232, 'GPS denied', '#'+RED, 17, 700)}

  ${arrow(300, 270, 360, 270)}

  <!-- ===== TWO BRANCHES ===== -->
  <!-- 2D branch -->
  ${box(370, 60, 300, 190, '#eff6ff')}
  ${stroke(370, 60, 300, 190, '#'+BLUE)}
  ${txt(520, 48, '2D Appearance Branch', '#'+BLUE, 24)}
  ${box(392, 90, 120, 74, '#ffffff', 10)}${stroke(392,90,120,74,'#cbd5e1',10)}
  ${txt(452, 118, '2D Image', '#334155', 18, 700)}${txt(452, 142, 'RGB frame', '#64748b', 15, 400)}
  ${arrow(516, 127, 540, 127)}
  ${box(544, 90, 108, 74, '#'+BLUE, 10)}
  ${txt(598, 118, 'DINOv2', '#ffffff', 18)}${txt(598, 142, '+ GeM', '#dbeafe', 15, 400)}
  ${txt(520, 210, 'color · texture · semantics', '#475569', 17, 400)}
  ${txt(520, 234, 'raw 2D descriptor', '#1A56DB', 17, 700)}

  <!-- 3D branch -->
  ${box(370, 300, 300, 300, '#ecfeff')}
  ${stroke(370, 300, 300, 300, '#'+TEAL)}
  ${txt(520, 290, '3D Geometry Branch', '#'+TEAL, 24)}
  ${box(392, 320, 118, 70, '#ffffff', 10)}${stroke(392,320,118,70,'#cbd5e1',10)}
  ${txt(451, 348, 'Dense', '#334155', 17, 700)}${txt(451, 370, 'SLAM', '#334155', 17, 700)}
  ${arrow(514, 355, 540, 355, '#'+TEAL)}
  ${box(544, 320, 108, 70, '#'+TEAL, 10)}
  ${txt(598, 348, '3D point', '#ffffff', 17)}${txt(598, 370, 'cloud', '#ffffff', 17)}
  ${box(392, 410, 260, 80, '#ffffff', 10)}${stroke(392,410,260,80,'#cbd5e1',10)}
  ${txt(522, 436, 'Sparse 3D Conv + VSA', '#334155', 17, 700)}
  ${txt(522, 460, 'keypoint structural features', '#64748b', 15, 400)}
  ${box(392, 506, 260, 76, '#'+NAVY, 10)}
  ${txt(522, 534, '2D-3D Hybrid Fusion', '#ffffff', 18)}
  ${txt(522, 558, 'geometry + semantics (attention)', '#c7d2fe', 14, 400)}

  <!-- branch outputs into refinement -->
  ${arrow(672, 127, 760, 240)}
  ${arrow(672, 544, 760, 330, '#'+TEAL)}

  <!-- ===== REFINEMENT / DESCRIPTOR ===== -->
  ${box(760, 210, 250, 150, '#fff7ed')}
  ${stroke(760, 210, 250, 150, '#'+ORANGE)}
  ${txt(885, 198, 'Descriptor Refinement', '#'+ORANGE, 22)}
  ${txt(885, 246, 'NetVLAD modifier (K≪64)', '#7c2d12', 16, 700)}
  ${txt(885, 276, 'fine-tune raw 2D descriptor', '#9a3412', 15, 400)}
  ${txt(885, 306, 'PCA fusion', '#9a3412', 15, 400)}
  ${txt(885, 336, 'GE global descriptor', '#'+RED, 17, 700)}

  ${arrow(1010, 285, 1070, 285)}

  <!-- point cloud viz -->
  ${dots}
  ${txt(1230, 210, '3D-enhanced', '#'+NAVY, 18, 700)}
  ${txt(1230, 320, 'global descriptor', '#'+NAVY, 16, 400)}

  <!-- ===== LOOP CLOSURE / DATABASE ===== -->
  ${box(1070, 380, 220, 130, '#ffffff')}
  ${stroke(1070, 380, 220, 130, '#'+NAVY)}
  <g transform="translate(1150,404)">${box(-6,-6,52,44,'#'+NAVY,8)}${db}</g>
  ${txt(1180, 478, 'Map Database', '#334155', 19, 700)}
  ${txt(1180, 502, 'similarity retrieval', '#64748b', 14, 400)}
  ${arrow(1180, 360, 1180, 380)}

  <!-- ===== OUTPUT localization ===== -->
  ${box(1350, 250, 210, 220, '#ecfdf5')}
  ${stroke(1350, 250, 210, 220, '#'+GREEN)}
  <g transform="translate(1432,286)">${box(-6,-6,50,50,'#'+GREEN,10)}${pin}</g>
  ${txt(1455, 372, 'Loop Closure', '#065f46', 19, 700)}
  ${txt(1455, 398, 'Detection', '#065f46', 19, 700)}
  ${txt(1455, 430, 'Drift-free global', '#047857', 15, 400)}
  ${txt(1455, 452, 'localization', '#047857', 15, 400)}
  ${arrow(1290, 445, 1350, 400, '#'+GREEN)}

  <!-- robustness banner -->
  ${box(1060, 545, 500, 58, '#'+NAVY, 12)}
  ${txt(1310, 581, 'Robust to viewpoint / illumination / weather variations', '#ffffff', 19, 700)}
  </svg>`;
  return { svg, W, H };
}

(async () => {
  console.log('Generating assets...');
  // gradients
  await gradient('bg_cover.png', NAVY, BLUE, 1440, 810, true);
  await gradient('bg_section.png', '1E3A5F', BLUE, 1440, 810, true);
  await gradient('bg_thanks.png', NAVY, TEAL, 1440, 810, true);
  await gradient('band_navy.png', NAVY, BLUE, 1440, 120, true);

  // icons
  await icon(fa.FaCarSide, BLUE, 'ic_car.png');
  await icon(md.MdSatelliteAlt, GREY, 'ic_gps.png');
  await icon(fa.FaRoad, BLUE, 'ic_road.png');
  await icon(fa.FaEye, TEAL, 'ic_eye.png');
  await icon(fa.FaCube, TEAL, 'ic_cube.png');
  await icon(fa.FaCubes, NAVY, 'ic_cubes.png');
  await icon(md.MdVideocam, BLUE, 'ic_cam.png');
  await icon(fa.FaDatabase, BLUE, 'ic_db.png');
  await icon(fa.FaSyncAlt, ORANGE, 'ic_sync.png');
  await icon(fa.FaMapMarkerAlt, GREEN, 'ic_pin.png');
  await icon(fa.FaCloudSunRain, GREY, 'ic_weather.png');
  await icon(fa.FaMoon, NAVY, 'ic_moon.png');
  await icon(fa.FaProjectDiagram, BLUE, 'ic_net.png');
  await icon(fa.FaLayerGroup, TEAL, 'ic_layers.png');
  await icon(fa.FaCheckCircle, GREEN, 'ic_check.png');
  await icon(fa.FaExclamationTriangle, RED, 'ic_warn.png');
  await icon(fa.FaChartLine, BLUE, 'ic_chart.png');
  await icon(fa.FaBullseye, RED, 'ic_target.png');
  await icon(fa.FaLightbulb, ORANGE, 'ic_bulb.png');
  await icon(fa.FaBook, NAVY, 'ic_book.png');
  await icon(fa.FaCogs, BLUE, 'ic_cogs.png');
  await icon(fa.FaFlask, TEAL, 'ic_flask.png');
  await icon(fa.FaTable, NAVY, 'ic_table.png');
  await icon(md.MdViewInAr, TEAL, 'ic_ar.png');

  // scene schematic
  const { svg } = sceneSchematic();
  await svg2png(svg, 'scene_schematic.png');

  console.log('Done.');
})().catch(e => { console.error(e); process.exit(1); });
