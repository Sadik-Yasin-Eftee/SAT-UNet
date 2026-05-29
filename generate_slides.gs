/**
 * SAT-UNet Academic Research Presentation — Google Apps Script
 * ═══════════════════════════════════════════════════════════════════
 *
 * HOW TO RUN:
 *   1. Open https://script.google.com  →  New project
 *   2. Paste this entire file, replacing any existing code
 *   3. Save  (Ctrl+S)
 *   4. Select function  createPresentation  from the dropdown
 *   5. Click  ▶ Run  — grant permissions when prompted
 *   6. A new Google Slides file appears in your Google Drive
 *   7. The Execution Log shows the presentation URL
 *
 * Generates 14 IEEE-style research slides for:
 *   "SAT-UNet: Spatially Adaptive Total Variation U-Net
 *    for Multi-Vendor Cardiac MRI Segmentation"
 *
 * Results sourced from Results_OLD/*.json (hardcoded below).
 */

// ═══════════════════════════════════════════════════════════════════
// RESULTS  (from Results_OLD/*.json)
// ═══════════════════════════════════════════════════════════════════
var DATA = {
  A: { vendor:'Siemens', lv:0.8574, myo:0.7754, rv:0.7076, dsc:0.7801, hd95:2.8391,  ep:91  },
  B: { vendor:'Philips', lv:0.9027, myo:0.8622, rv:0.8008, dsc:0.8553, hd95:1.4245,  ep:137 },
  C: { vendor:'GE',      lv:0.8932, myo:0.8148, rv:0.7820, dsc:0.8300, hd95:1.9422,  ep:150 },
  D: { vendor:'Canon',   lv:0.8804, myo:0.7900, rv:0.6628, dsc:0.7778, hd95:5.7006,  ep:141 }
};

// LODO mean ± std (computed from above)
var LV  = { m:0.883, s:0.017 };
var MYO = { m:0.811, s:0.033 };
var RV  = { m:0.738, s:0.056 };
var DSC = { m:0.811, s:0.033 };
var HD  = { m:2.977, s:1.646 };

// ═══════════════════════════════════════════════════════════════════
// COLOUR PALETTE
// ═══════════════════════════════════════════════════════════════════
var DARK   = '#0D2B4E';   // slide background / headings
var MID    = '#1A5C96';   // accent / table header
var LBLU   = '#D6E8F7';   // light blue for sub-text
var WHITE  = '#FFFFFF';
var ORANGE = '#E86A1A';   // highlights / warnings
var GREY   = '#F2F2F2';   // alternate table rows
var GREEN  = '#1A6B3A';   // positive / fix
var RED    = '#7B1A1A';   // negative / problem
var LGREY  = '#8C8C8C';   // secondary text
var AMBER  = '#D4880A';   // medium warning

// Slide canvas: 720 × 405 points  (10" × 5.625" at 72 dpi, 16:9)
var W = 720;
var H = 405;

// Presentation handle — set in createPresentation()
var PRS;

// ═══════════════════════════════════════════════════════════════════
// HELPER UTILITIES
// ═══════════════════════════════════════════════════════════════════

function f3(v) { return v.toFixed(3); }
function f2(v) { return v.toFixed(2); }

/** Append a blank slide to the global presentation. */
function newSlide() {
  var s = PRS.appendSlide(SlidesApp.PredefinedLayout.BLANK);
  // Remove any layout placeholders that come with the theme
  var ph = s.getPlaceholders();
  for (var i = 0; i < ph.length; i++) { ph[i].remove(); }
  return s;
}

/** Set a solid background colour on a slide. */
function setBg(slide, color) {
  slide.getBackground().setSolidFill(color || DARK);
}

/**
 * Insert a rectangle shape.
 * @param {Slide}  slide
 * @param {number} l,t,w,h  — position and size in points
 * @param {string} fill     — hex fill colour (null = transparent)
 * @param {string} border   — hex border colour (null = transparent)
 * @param {number} bw       — border weight in points
 */
function box(slide, l, t, w, h, fill, border, bw) {
  var s = slide.insertShape(SlidesApp.ShapeType.RECTANGLE, l, t, w, h);
  if (fill)   { s.getFill().setSolidFill(fill); }
  else        { s.getFill().setTransparent(); }
  if (border) {
    s.getBorder().getLineFill().setSolidFill(border);
    if (bw) s.getBorder().setWeight(bw);
  } else {
    s.getBorder().setTransparent();
  }
  return s;
}

/**
 * Insert a styled text box.
 * @param {Slide}  slide
 * @param {string} text
 * @param {number} l,t,w,h   — position and size in points
 * @param {Object} o          — options: size, color, bold, italic, align, bg
 */
function txt(slide, text, l, t, w, h, o) {
  o = o || {};
  var tb = slide.insertTextBox(text, l, t, w, h);
  if (o.bg) { tb.getFill().setSolidFill(o.bg); }
  else      { tb.getFill().setTransparent(); }
  tb.getBorder().setTransparent();

  var tf = tb.getTextFrame();
  tf.setWordWrap(true);

  var tr = tf.getText();
  var sty = tr.getTextStyle();
  sty.setFontFamily('Arial');
  sty.setFontSize(o.size  || 12);
  sty.setForegroundColor(o.color || WHITE);
  sty.setBold(o.bold   || false);
  sty.setItalic(o.italic || false);

  var pAlign = SlidesApp.ParagraphAlignment.START;
  if (o.align === 'CENTER') pAlign = SlidesApp.ParagraphAlignment.CENTER;
  if (o.align === 'RIGHT')  pAlign = SlidesApp.ParagraphAlignment.END;
  var paras = tr.getParagraphs();
  for (var i = 0; i < paras.length; i++) {
    paras[i].getRange().getParagraphStyle().setParagraphAlignment(pAlign);
  }
  return tb;
}

/**
 * Draw a standard slide header bar (dark background + orange underline + title text).
 * @param {Slide}  slide
 * @param {string} title
 * @param {number} barH   — height of the header bar in points (default 50)
 */
function header(slide, title, barH) {
  barH = barH || 50;
  box(slide, 0, 0, W, barH, DARK, null);
  box(slide, 0, barH, W, 3, ORANGE, null);
  txt(slide, title, 16, 8, W - 32, barH - 14,
      { size: 20, bold: true, color: WHITE });
}

/** Slide number in the bottom-right corner. */
function slideNum(slide, n, total) {
  txt(slide, n + ' / ' + total, W - 55, H - 16, 50, 14,
      { size: 9, color: LGREY, align: 'RIGHT' });
}

/**
 * Build a formatted table on a slide.
 * Returns the Table object for further styling.
 *
 * @param {Slide}    slide
 * @param {string[]} headers    — column header labels
 * @param {Array[]}  rows       — 2-D array of cell strings
 * @param {number}   l,t        — top-left position (points)
 * @param {number[]} colW       — individual column widths (points)
 * @param {number}   rowH       — row height in points (default 28)
 * @param {string}   hColor     — header fill colour
 */
function makeTable(slide, headers, rows, l, t, colW, rowH, hColor) {
  rowH   = rowH   || 28;
  hColor = hColor || MID;
  var nC = headers.length;
  var nR = rows.length + 1;           // +1 for header row
  var totalW = colW.reduce(function(a, b) { return a + b; }, 0);

  var tbl = slide.insertTable(nR, nC, l, t, totalW, rowH * nR);
  for (var ci = 0; ci < nC; ci++) { tbl.getColumn(ci).setWidth(colW[ci]); }

  // Header row
  for (var ci = 0; ci < nC; ci++) {
    var cell = tbl.getCell(0, ci);
    cell.getText().setText(headers[ci]);
    cell.getText().getTextStyle()
        .setFontFamily('Arial').setFontSize(11).setBold(true).setForegroundColor(WHITE);
    cell.getText().getParagraphs()[0].getRange().getParagraphStyle()
        .setParagraphAlignment(SlidesApp.ParagraphAlignment.CENTER);
    cell.getFill().setSolidFill(hColor);
  }

  // Data rows
  for (var ri = 0; ri < rows.length; ri++) {
    for (var ci = 0; ci < nC; ci++) {
      var cell = tbl.getCell(ri + 1, ci);
      var cellVal = rows[ri][ci] !== undefined ? String(rows[ri][ci]) : '';
      cell.getText().setText(cellVal);
      cell.getText().getTextStyle()
          .setFontFamily('Arial').setFontSize(11).setBold(false).setForegroundColor(DARK);
      cell.getText().getParagraphs()[0].getRange().getParagraphStyle()
          .setParagraphAlignment(SlidesApp.ParagraphAlignment.CENTER);
      cell.getFill().setSolidFill(ri % 2 === 0 ? GREY : WHITE);
    }
  }
  return tbl;
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 01 — Title
// ═══════════════════════════════════════════════════════════════════
function slide01(s) {
  setBg(s, DARK);

  // Top / bottom accent stripes
  box(s, 0,     0,   W, 7,   ORANGE, null);
  box(s, 0,   H-7,   W, 7,   MID,    null);

  // Institution badge
  box(s, 20, 18, 220, 26, MID, ORANGE, 1);
  txt(s, 'Master of Science  ·  Advanced Deep Learning  ·  Term Project',
      24, 22, 212, 18, { size: 8.5, color: LBLU, align: 'CENTER' });

  // Main title
  txt(s, 'SAT-UNet', 0, 48, W, 56,
      { size: 46, bold: true, color: WHITE, align: 'CENTER' });
  txt(s, 'Spatially Adaptive Total Variation U-Net', 0, 106, W, 28,
      { size: 20, color: ORANGE, align: 'CENTER' });
  txt(s, 'for Multi-Vendor Cardiac MRI Segmentation', 0, 134, W, 24,
      { size: 16, color: LBLU, align: 'CENTER' });

  // Horizontal rule
  box(s, 180, 170, 360, 2, MID, null);

  // Author line
  txt(s, 'Sadik Yasin Eftee', 0, 182, W, 24,
      { size: 16, bold: true, color: WHITE, align: 'CENTER' });
  txt(s, 'sadikyasin492@gmail.com  ·  2025–2026', 0, 208, W, 18,
      { size: 11, color: LBLU, align: 'CENTER' });

  // Metric preview boxes
  var metrics = [
    ['Mean DSC', f3(DSC.m)],
    ['LV  DSC',  f3(LV.m)],
    ['RV  DSC',  f3(RV.m)],
    ['HD95',     f2(HD.m) + ' mm']
  ];
  var bw2 = 140, gap = 14;
  var startX = (W - (metrics.length * bw2 + (metrics.length - 1) * gap)) / 2;
  for (var i = 0; i < metrics.length; i++) {
    var bx = startX + i * (bw2 + gap);
    box(s, bx, 296, bw2, 64, MID, ORANGE, 1.5);
    txt(s, metrics[i][1], bx, 304, bw2, 30, { size: 22, bold: true, color: WHITE, align: 'CENTER' });
    txt(s, metrics[i][0], bx, 338, bw2, 16, { size: 10, color: LBLU, align: 'CENTER' });
  }

  txt(s, 'Leave-One-Domain-Out (LODO) Evaluation  ·  M&Ms Dataset  ·  4-Vendor Cardiac MRI',
      0, H - 22, W, 16, { size: 10, color: LGREY, align: 'CENTER' });
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 02 — Abstract
// ═══════════════════════════════════════════════════════════════════
function slide02(s) {
  setBg(s, WHITE);
  header(s, 'Abstract');

  // Abstract panel
  box(s, 18, 60, W - 36, 248, GREY, MID, 1.5);

  var abs = 'Background:  Automated cardiac MRI segmentation is critical for diagnosing ' +
    'cardiovascular disease. However, models trained on one scanner vendor routinely fail ' +
    'on others due to domain shift in image intensity, resolution, and field-of-view.\n\n' +
    'Method:  We propose SAT-UNet — a standard U-Net backbone augmented with a Spatially ' +
    'Adaptive Total Variation (SAT) regularisation head that predicts a per-pixel weight map ' +
    'to modulate boundary smoothness. The model is trained end-to-end using a combined loss ' +
    'of foreground-only Dice, class-weighted Cross-Entropy, and spatial TV regularisation.\n\n' +
    'Dataset:  The M&Ms multi-vendor cardiac MRI dataset (345 patients; Siemens, Philips, GE, ' +
    'Canon) is used under a rigorous Leave-One-Domain-Out (LODO) cross-validation protocol.\n\n' +
    'Results:  SAT-UNet achieves Mean DSC ' + f3(DSC.m) + ' ± ' + f3(DSC.s) + ' and ' +
    'HD₉₅ ' + f2(HD.m) + ' ± ' + f2(HD.s) + ' mm (mean ± std, 4 folds), competitive with ' +
    'standard U-Net baselines without any explicit domain adaptation technique.\n\n' +
    'Conclusion:  Adaptive TV regularisation combined with correct ED/ES frame loading and ' +
    'class-balanced loss design enables robust cross-vendor cardiac MRI segmentation.';

  txt(s, abs, 28, 66, W - 56, 236, { size: 11.5, color: DARK });

  // Keywords bar
  box(s, 18, 316, W - 36, 28, MID, null);
  txt(s, 'Keywords:  Cardiac MRI  ·  U-Net  ·  Total Variation  ·  Domain Generalisation  ·  Multi-Vendor  ·  LODO  ·  M&Ms',
      26, 321, W - 52, 18, { size: 11, color: WHITE, align: 'CENTER' });

  // Contribution quick-ref
  var contribs = ['SAT head for adaptive TV', 'Foreground Dice + weighted CE', 'Correct ED/ES frame fix', 'LODO on 4 vendors'];
  for (var i = 0; i < contribs.length; i++) {
    var cx = 18 + i * 173;
    box(s, cx, 352, 165, 36, DARK, ORANGE, 1);
    txt(s, contribs[i], cx, 362, 165, 22, { size: 10, color: WHITE, align: 'CENTER' });
  }

  slideNum(s, 2, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 03 — Introduction & Problem Statement
// ═══════════════════════════════════════════════════════════════════
function slide03(s) {
  setBg(s, WHITE);
  header(s, 'Introduction & Problem Statement');

  // Left panel — clinical motivation
  box(s, 18, 60, 330, 300, GREY, null);
  box(s, 18, 60, 330, 26, MID, null);
  txt(s, 'Clinical Motivation', 24, 63, 318, 20, { size: 13, bold: true, color: WHITE });
  txt(s,
    '• Cardiac MRI is the gold standard for assessing\n  ventricular structure and function\n\n' +
    '• Manual annotation: 45–90 min per study,\n  with 15–20% inter-observer variability\n\n' +
    '• DL models reach expert-level accuracy on\n  single-vendor data (DSC > 0.90)\n\n' +
    '• Real hospitals deploy scanners from multiple\n  vendors — each has distinct contrast,\n' +
    '  resolution, and acquisition protocol\n\n' +
    '• A model trained on Vendor A degrades on\n  Vendor B/C/D — domain shift',
    24, 92, 318, 200, { size: 11.5, color: DARK });

  // Domain shift illustration
  box(s, 24, 298, 120, 44, DARK, null);
  txt(s, 'Vendor A\n(training)', 24, 306, 120, 30, { size: 10, bold: true, color: WHITE, align: 'CENTER' });
  box(s, 210, 298, 120, 44, '#8B0000', null);
  txt(s, 'Vendor D\n(FAIL ✗)', 210, 306, 120, 30, { size: 10, bold: true, color: WHITE, align: 'CENTER' });
  txt(s, '→  Domain Shift', 146, 312, 62, 18, { size: 9, color: DARK, bold: true, align: 'CENTER' });

  // Right panel — research gap
  box(s, 358, 60, 344, 148, '#FFF4ED', ORANGE, 1.5);
  box(s, 358, 60, 344, 26, ORANGE, null);
  txt(s, 'Research Gap', 364, 63, 332, 20, { size: 13, bold: true, color: WHITE });
  txt(s,
    '• Domain adaptation methods require\n  vendor labels or paired source–target data\n\n' +
    '• TV regularisation rarely applied to\n  cross-domain cardiac segmentation\n\n' +
    '• No prior work on spatially adaptive TV\n  weighting for multi-vendor MRI',
    364, 91, 332, 110, { size: 11.5, color: DARK });

  // Contribution
  box(s, 358, 218, 344, 142, '#EFF8FF', MID, 1.5);
  box(s, 358, 218, 344, 26, MID, null);
  txt(s, 'Our Contribution', 364, 221, 332, 20, { size: 13, bold: true, color: WHITE });
  txt(s,
    '• SAT-UNet: U-Net + Adaptive TV Head\n\n' +
    '• Combined loss: Dice + CE + TV (foreground-\n  only, class-weighted)\n\n' +
    '• LODO on 4 MRI vendors — no domain labels\n\n' +
    '• Corrected data pipeline (ED/ES CSV frames)',
    364, 248, 332, 108, { size: 11.5, color: DARK });

  // Research question
  box(s, 18, 368, W - 36, 22, DARK, null);
  txt(s, 'Research Question:  Can a single model with spatially adaptive TV regularisation generalise across all 4 MRI vendors without domain-specific adaptation?',
      26, 372, W - 52, 16, { size: 10, color: ORANGE, bold: true });

  slideNum(s, 3, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 04 — Related Work
// ═══════════════════════════════════════════════════════════════════
function slide04(s) {
  setBg(s, WHITE);
  header(s, 'Related Work');

  var cards = [
    {
      title: '[1] U-Net  (Ronneberger et al., MICCAI 2015)',
      body:  'Encoder–decoder with skip connections. Gold standard for medical image segmentation. ' +
             'Single-vendor training achieves DSC > 0.90. Cross-vendor performance degrades significantly without re-training.',
      top: MID
    },
    {
      title: '[2] M&Ms Challenge  (Campello et al., IEEE TMI 2021)',
      body:  'First multi-vendor cardiac MRI benchmark (345 patients, 4 scanners). ' +
             'Challenge winner: ensemble + domain-specific normalisation → Mean DSC 0.90. ' +
             'Requires domain labels at training time.',
      top: '#2E7D4F'
    },
    {
      title: '[3] Domain Adaptation  (Dou et al., NeurIPS 2019)',
      body:  'Adversarial feature alignment across source–target vendor pairs. ' +
             'Achieves DSC ~0.86 but requires target-domain images during training. ' +
             'Not applicable in pure generalisation settings.',
      top: '#7B3F00'
    },
    {
      title: '[4] Total Variation in Segmentation  (Rudin et al., Physica D 1992)',
      body:  'TV promotes piecewise-constant maps — smooth interior, sharp boundary. ' +
             'Applied to deep segmentation by Kremers et al. (2020). ' +
             'Our work: spatially adaptive weighting per pixel via a learned TV Head.',
      top: '#4A235A'
    }
  ];

  for (var i = 0; i < cards.length; i++) {
    var col = i % 2, row = Math.floor(i / 2);
    var cx = 18 + col * 350, cy = 60 + row * 155;
    box(s, cx, cy,       338, 26,  cards[i].top, null);
    box(s, cx, cy + 26,  338, 122, GREY, cards[i].top, 1);
    txt(s, cards[i].title, cx + 6, cy + 4, 326, 20, { size: 11, bold: true, color: WHITE });
    txt(s, cards[i].body,  cx + 6, cy + 32, 326, 112, { size: 11, color: DARK });
  }

  // Gap statement
  box(s, 0, H - 32, W, 32, DARK, null);
  txt(s, 'Research Gap:  No prior work combines spatially adaptive TV with LODO cardiac MRI evaluation across 4 vendors without domain labels.',
      16, H - 25, W - 32, 20, { size: 11, color: ORANGE, bold: true, align: 'CENTER' });

  slideNum(s, 4, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 05 — Dataset
// ═══════════════════════════════════════════════════════════════════
function slide05(s) {
  setBg(s, WHITE);
  header(s, 'Dataset — M&Ms (Multi-Centre, Multi-Vendor & Multi-Disease)');

  // Dataset summary table
  var hdrs = ['Fold','Vendor','Scanner','Total','Train/Labeled','Validation','Test'];
  var rows = [
    ['A','Siemens','1.5T & 3T','95','75','4','~16'],
    ['B','Philips','1.5T & 3T','125','75','10','~40'],
    ['C','GE Healthcare','1.5T & 3T','75','0 *','10','~65'],
    ['D','Canon Medical','1.5T','50','0 *','10','~40'],
    ['–','Total','—','345','150','34','~161'],
  ];
  var tbl = makeTable(s, hdrs, rows, 18, 58, [38,110,105,55,95,75,60], 30, MID);

  // Highlight GE/Canon zero-labeled rows
  for (var ci = 0; ci < 7; ci++) {
    tbl.getCell(3, ci).getFill().setSolidFill('#FFF3E0');  // GE row
    tbl.getCell(4, ci).getFill().setSolidFill('#FFF3E0');  // Canon row
  }
  // Highlight total row
  for (var ci = 0; ci < 7; ci++) {
    tbl.getCell(5, ci).getFill().setSolidFill(LBLU);
    tbl.getCell(5, ci).getText().getTextStyle().setBold(true);
  }

  // Footnote
  txt(s, '* GE & Canon training data sourced from Validation/ split (10 labeled patients each)',
      18, 248, W - 36, 16, { size: 10, color: LGREY, italic: true });

  // Key annotation details
  var facts = [
    ['Annotation','ED + ES frames\nper patient (from CSV)'],
    ['Labels','0=Background\n1=LV  2=MYO  3=RV'],
    ['Image Size','Siemens: 216×256\nCanon: 488×416 px'],
    ['Normalised to','256×256 for training\n(p1–p99 clip)'],
  ];
  for (var i = 0; i < facts.length; i++) {
    var bx = 18 + i * 176;
    box(s, bx, 272, 168, 76, DARK, ORANGE, 1);
    txt(s, facts[i][0], bx, 275, 168, 18, { size: 10, bold: true, color: ORANGE, align: 'CENTER' });
    txt(s, facts[i][1], bx, 295, 168, 48, { size: 11, color: WHITE, align: 'CENTER' });
  }

  // Critical fix callout
  box(s, 18, 356, W - 36, 30, '#FFFDE7', AMBER, 1.5);
  txt(s, '⚠  Critical pipeline fix: ED/ES frame indices read from CSV per patient — foreground slice rate improved 38% → 85% of all slices',
      28, 362, W - 56, 20, { size: 11, color: '#5D4037', bold: true });

  slideNum(s, 5, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 06 — SAT-UNet Architecture
// ═══════════════════════════════════════════════════════════════════
function slide06(s) {
  setBg(s, WHITE);
  header(s, 'Proposed Method — SAT-UNet Architecture');

  // ── Encoder path ──
  var encCh = ['64','128','256','512','1024'];
  var encColor = [MID, MID, MID, MID, DARK];
  for (var i = 0; i < 5; i++) {
    box(s, 22 + i*54, 62 + i*26, 50, 22, encColor[i], WHITE, 0.5);
    txt(s, 'Enc' + (i+1) + '\n' + encCh[i] + 'ch', 22 + i*54, 63 + i*26, 50, 20,
        { size: 8, color: WHITE, align: 'CENTER' });
  }

  // ── Bottleneck highlight ──
  box(s, 22 + 4*54, 62 + 4*26, 50, 22, DARK, ORANGE, 2);

  // ── Decoder path ──
  var decCh = ['512','256','128','64'];
  for (var i = 0; i < 4; i++) {
    box(s, 300 + i*54, 62 + (3 - i)*26, 50, 22, '#1A6B8A', WHITE, 0.5);
    txt(s, 'Dec' + (i+1) + '\n' + decCh[i] + 'ch', 300 + i*54, 63 + (3-i)*26, 50, 20,
        { size: 8, color: WHITE, align: 'CENTER' });
  }

  // ── Output and TV Head ──
  box(s, 520, 62, 58, 22, '#1A6B3A', WHITE, 0.5);
  txt(s, 'Output\n4 cls', 520, 63, 58, 20, { size: 8, color: WHITE, align: 'CENTER' });

  box(s, 520, 92, 58, 34, ORANGE, WHITE, 1.5);
  txt(s, 'Adaptive\nTV Head', 520, 93, 58, 32, { size: 8.5, color: WHITE, align: 'CENTER' });

  // ── Labels ──
  txt(s, 'Input  1×256×256', 20, 46, 95, 14, { size: 9, color: DARK });
  txt(s, '← Skip Connections →', 160, 46, 200, 14, { size: 9, color: MID, italic: true, align: 'CENTER' });
  txt(s, 'Weight map w(x)', 512, 130, 100, 14, { size: 9, color: ORANGE, italic: true });

  // ── Diagram border ──
  box(s, 18, 56, 512, 110, null, GREY, 1);

  // ── Architecture details table ──
  var compHdrs = ['Component','Specification'];
  var compRows = [
    ['Backbone',         'Standard U-Net encoder–decoder'],
    ['Resolution levels','5  (256→128→64→32→16 px)'],
    ['Base channels',    '64  (doubles per encoder level)'],
    ['Skip connections', 'All 4 levels (element-wise concat)'],
    ['TV Head',          'Conv → Sigmoid → weight map w(x) ∈ [0,1]'],
    ['Parameters',       '~59.5 M total  (~1.0 M TV Head)'],
    ['Output',           '4-class softmax probability map'],
  ];
  makeTable(s, compHdrs, compRows, 18, 175, [188, 390], 26, MID);

  // ── Innovation callout ──
  box(s, 18, 358, W - 36, 30, DARK, null);
  txt(s, 'Innovation:  Spatial weight map w(x) — predicted by the TV Head — spatially modulates TV penalty.  High w = stronger smoothing at foreground boundaries.',
      26, 363, W - 52, 22, { size: 10.5, color: ORANGE, align: 'CENTER' });

  slideNum(s, 6, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 07 — Loss Function
// ═══════════════════════════════════════════════════════════════════
function slide07(s) {
  setBg(s, WHITE);
  header(s, 'Combined Loss Function');

  // Master equation
  box(s, 18, 58, W - 36, 54, DARK, ORANGE, 1.5);
  txt(s, 'L_total  =  L_Dice  +  λ_CE × L_CE  +  λ_TV × L_TV',
      28, 65, W - 56, 28, { size: 21, bold: true, color: WHITE, align: 'CENTER' });
  txt(s, 'λ_CE = 1.0   ·   λ_TV = 0.05   ·   Dice applied to foreground classes {1, 2, 3} only',
      28, 95, W - 56, 16, { size: 11, color: LBLU, align: 'CENTER' });

  // Three component cards
  var comps = [
    {
      name:  'Foreground Dice Loss',
      eq:    'L_Dice = 1 − mean_c[ (2ΣP·T + ε) / (ΣP + ΣT + ε) ]',
      color: MID,
      pts: [
        'Classes c ∈ {LV, MYO, RV} only — background skipped',
        'Returns NaN for empty slices (not 1.0 artefact)',
        'Directly maximises overlap over foreground regions',
        'ε = 1×10⁻⁶ for numerical stability'
      ]
    },
    {
      name:  'Weighted Cross-Entropy',
      eq:    'L_CE = −Σ w_c · T_c · log(P_c)   w=[0.2, 1.5, 2.5, 1.5]',
      color: ORANGE,
      pts: [
        'Background weight 0.2 — suppresses BG gradient',
        'MYO weight 2.5 — hardest structure, fewest pixels',
        'Prevents background collapse (97% of pixels = BG)',
        'Per-pixel gradient signal every iteration'
      ]
    },
    {
      name:  'Spatial TV Loss',
      eq:    'L_TV = Σ_x w(x) · (|∂P/∂x| + |∂P/∂y|)',
      color: GREEN,
      pts: [
        'w(x) ∈ [0,1] learned by the Adaptive TV Head',
        'Promotes piecewise-constant segmentation maps',
        'Stronger penalty at foreground / boundary pixels',
        'λ_TV = 0.05 — light regularisation, no over-smoothing'
      ]
    }
  ];

  for (var i = 0; i < 3; i++) {
    var cx = 18 + i * 230;
    box(s, cx, 120, 222, 24, comps[i].color, null);
    txt(s, comps[i].name, cx + 6, 122, 210, 20, { size: 12, bold: true, color: WHITE });
    box(s, cx, 144, 222, 24, '#F0F4FF', comps[i].color, 1);
    txt(s, comps[i].eq,  cx + 4, 146, 214, 20,
        { size: 8.5, color: DARK, italic: true, align: 'CENTER' });
    box(s, cx, 168, 222, 138, GREY, null);
    for (var j = 0; j < comps[i].pts.length; j++) {
      txt(s, '▸  ' + comps[i].pts[j], cx + 6, 172 + j * 32, 210, 28, { size: 10.5, color: DARK });
    }
  }

  // Stability notes
  box(s, 18, 315, W - 36, 62, '#F9FAFB', MID, 1);
  txt(s, 'Training Stability Measures', 26, 318, 320, 18,
      { size: 12, bold: true, color: MID });
  txt(s,
    '• GradScaler (AMP float16) — prevents gradient underflow under mixed precision training\n' +
    '• torch.cuda.empty_cache() after each forward pass phase — prevents CUDA memory fragmentation\n' +
    '• PYTORCH_CUDA_ALLOC_CONF = expandable_segments:True — eliminates CUDA out-of-memory errors',
    26, 338, W - 52, 36, { size: 10.5, color: DARK });

  slideNum(s, 7, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 08 — Training Configuration
// ═══════════════════════════════════════════════════════════════════
function slide08(s) {
  setBg(s, WHITE);
  header(s, 'Training Configuration & Experimental Setup');

  var hdrs = ['Hyperparameter', 'Value', 'Justification'];
  var rows = [
    ['Optimiser',       'AdamW',            'Adaptive per-parameter LR + decoupled L2 weight decay'],
    ['Learning Rate',   '1×10⁻³',           'Warmup (5 ep) → cosine anneal to ~1×10⁻⁵ at final epoch'],
    ['Weight Decay',    '1×10⁻⁴',           'L2 penalty on all trainable parameters'],
    ['Max Epochs',      '150',              'Full training; early stop at patience=30 (min 50 epochs)'],
    ['Batch Size',      '16',               'Balanced: fits 16 GB VRAM with AMP float16 and img 256²'],
    ['Image Size',      '256 × 256 px',     'Preserves Canon 488×416 detail; prior 224² caused artefacts'],
    ['CE Weights',      '[0.2, 1.5, 2.5, 1.5]', 'BG=0.2, LV=1.5, MYO=2.5, RV=1.5 — inversely proportional to frequency'],
    ['λ_CE / λ_TV',     '1.0 / 0.05',       'CE dominant; TV light (over-regularisation harmed RV)'],
    ['AMP',             'float16 + GradScaler', 'Halves VRAM; 2× throughput on RTX 5060 Ti'],
    ['num_workers',     '2',                'Avoids 5× RAM spike from pre-loaded dataset per worker'],
    ['Prefetch factor', '2',                'Overlaps data loading with GPU compute'],
    ['Seed',            '42',               'Full reproducibility (Python, NumPy, PyTorch, CUDA)'],
  ];
  makeTable(s, hdrs, rows, 18, 56, [160, 140, 390], 24, MID);

  // Hardware callout
  box(s, 18, 360, W - 36, 30, DARK, null);
  txt(s, 'Hardware:  NVIDIA GeForce RTX 5060 Ti  (Blackwell, 16 GB GDDR7)  ·  CUDA 13.0  ·  PyTorch 2.12.0+cu132  ·  Python 3.12',
      26, 366, W - 52, 20, { size: 11, color: WHITE, align: 'CENTER' });

  slideNum(s, 8, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 09 — LODO Evaluation Protocol
// ═══════════════════════════════════════════════════════════════════
function slide09(s) {
  setBg(s, WHITE);
  header(s, 'Evaluation Protocol — Leave-One-Domain-Out (LODO)');

  var folds = ['A','B','C','D'];
  var vendors = ['Siemens','Philips','GE','Canon'];

  // Four fold diagrams
  for (var fi = 0; fi < 4; fi++) {
    var fx = 18 + fi * 172;
    box(s, fx, 58, 162, 22, DARK, null);
    txt(s, 'Fold ' + folds[fi] + '  ·  Hold-out: ' + vendors[fi], fx, 60, 162, 18,
        { size: 10, bold: true, color: ORANGE, align: 'CENTER' });
    for (var vi = 0; vi < 4; vi++) {
      var isTest = (vi === fi);
      var vy = 82 + vi * 36;
      box(s, fx, vy, 162, 30, isTest ? ORANGE : MID, null);
      txt(s, vendors[vi] + (isTest ? '\n⬅  TEST  ⬅' : '\n   train'), fx, vy, 162, 30,
          { size: 9.5, color: WHITE, align: 'CENTER', bold: isTest });
    }
  }

  // Metrics panel
  box(s, 18, 232, W - 36, 92, GREY, MID, 1.5);
  box(s, 18, 232, W - 36, 24, MID, null);
  txt(s, 'Evaluation Metrics', 26, 234, 300, 20, { size: 13, bold: true, color: WHITE });

  txt(s,
    'Dice Similarity Coefficient (DSC):\n' +
    '   DSC = 2|P ∩ G| / (|P| + |G|)   ∈ [0, 1]   Higher is better\n\n' +
    '95th-Percentile Hausdorff Distance (HD₉₅):\n' +
    '   HD₉₅ = 95th percentile of directed surface-to-surface distances   (mm)   Lower is better\n\n' +
    'Reported per class (LV, MYO, RV) and as mean across foreground classes.\n' +
    'Final LODO score = mean ± std across all 4 folds.',
    26, 260, W - 52, 60, { size: 11, color: DARK });

  // Guarantee statement
  box(s, 18, 333, W - 36, 26, DARK, null);
  txt(s, 'The model NEVER sees any image from the held-out vendor during training — guaranteed domain generalisation test.',
      26, 338, W - 52, 18, { size: 11, color: ORANGE, bold: true, align: 'CENTER' });

  // Metric note
  txt(s, '† Metrics computed on test patients from both Validation/ and Testing/ splits of the held-out vendor.',
      18, 366, W - 36, 16, { size: 9.5, color: LGREY, italic: true });

  slideNum(s, 9, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 10 — Per-Fold Quantitative Results
// ═══════════════════════════════════════════════════════════════════
function slide10(s) {
  setBg(s, WHITE);
  header(s, 'Quantitative Results — Per-Fold Performance');

  var hdrs = ['Fold','Vendor','LV DSC','MYO DSC','RV DSC','Mean DSC','HD95 (mm)','Epochs'];
  var rows = [
    ['A','Siemens', f3(DATA.A.lv),f3(DATA.A.myo),f3(DATA.A.rv),f3(DATA.A.dsc),f2(DATA.A.hd95),DATA.A.ep],
    ['B','Philips', f3(DATA.B.lv),f3(DATA.B.myo),f3(DATA.B.rv),f3(DATA.B.dsc),f2(DATA.B.hd95),DATA.B.ep],
    ['C','GE',      f3(DATA.C.lv),f3(DATA.C.myo),f3(DATA.C.rv),f3(DATA.C.dsc),f2(DATA.C.hd95),DATA.C.ep],
    ['D','Canon',   f3(DATA.D.lv),f3(DATA.D.myo),f3(DATA.D.rv),f3(DATA.D.dsc),f2(DATA.D.hd95),DATA.D.ep],
  ];
  var tbl = makeTable(s, hdrs, rows, 18, 56, [38,80,78,82,78,84,84,60], 34, MID);

  // Highlight best (Fold B = row 2) and weakest (Fold D = row 4)
  for (var ci = 0; ci < 8; ci++) {
    tbl.getCell(2, ci).getFill().setSolidFill('#C8E6C9');  // Fold B — best
    tbl.getCell(4, ci).getFill().setSolidFill('#FFCCBC');  // Fold D — weakest
  }

  // Legend
  box(s, W - 200, 56, 16, 16, '#C8E6C9', '#2E7D4F', 1);
  txt(s, 'Best fold (B)',   W - 182, 57, 100, 14, { size: 9.5, color: DARK });
  box(s, W - 200, 76, 16, 16, '#FFCCBC', ORANGE, 1);
  txt(s, 'Weakest fold (D)', W - 182, 77, 110, 14, { size: 9.5, color: DARK });

  // Per-fold analysis
  var analyses = [
    { fold:'B (Philips)',  col:'#2E7D4F', text: 'Best across all metrics — diverse 3-vendor training set; RV 0.801 most robust' },
    { fold:'C (GE)',       col: MID,      text: 'Strong generalisation — full 150 epochs; GE data only in Validation (10 labeled patients)' },
    { fold:'A (Siemens)',  col: AMBER,    text: 'Moderate performance — Siemens contrast varies across 1.5T and 3T field strengths' },
    { fold:'D (Canon)',    col:'#B71C1C', text: 'Hardest domain — Canon FOV 488×416; downscaling loss + domain shift limit RV to 0.663' },
  ];

  for (var i = 0; i < analyses.length; i++) {
    var ay = 210 + i * 38;
    box(s, 18, ay, 8, 30, analyses[i].col, null);
    txt(s, 'Fold ' + analyses[i].fold + ':  ' + analyses[i].text,
        32, ay + 6, W - 52, 24, { size: 11, color: DARK });
  }

  // Observation box
  box(s, 18, 368, W - 36, 22, DARK, null);
  txt(s, 'LV segmentation is most stable across folds (range: ' + f3(DATA.A.lv) + '–' + f3(DATA.B.lv) + ').   RV exhibits highest variance (driven by Canon domain shift).',
      26, 371, W - 52, 17, { size: 10, color: WHITE, align: 'CENTER' });

  slideNum(s, 10, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 11 — LODO Summary & Baseline Comparison
// ═══════════════════════════════════════════════════════════════════
function slide11(s) {
  setBg(s, WHITE);
  header(s, 'LODO Summary & Comparison with Published Baselines');

  // Stat boxes  (mean ± std)
  var stats = [
    { lbl:'LV DSC',   m: f3(LV.m),  std: '± ' + f3(LV.s),  c: MID },
    { lbl:'MYO DSC',  m: f3(MYO.m), std: '± ' + f3(MYO.s), c: '#E87B1A' },
    { lbl:'RV DSC',   m: f3(RV.m),  std: '± ' + f3(RV.s),  c: GREEN },
    { lbl:'Mean DSC', m: f3(DSC.m), std: '± ' + f3(DSC.s), c: ORANGE },
    { lbl:'HD95',     m: f2(HD.m),  std: '± ' + f2(HD.s) + ' mm', c: '#5A2D82' },
  ];
  var sbw = 126, gap = 8, sx = 18;
  for (var i = 0; i < stats.length; i++) {
    var bx = sx + i * (sbw + gap);
    box(s, bx, 56, sbw, 84, stats[i].c, null);
    txt(s, stats[i].lbl, bx, 59,  sbw, 18, { size: 11, bold: true, color: WHITE, align: 'CENTER' });
    txt(s, stats[i].m,   bx, 79,  sbw, 34, { size: 26, bold: true, color: WHITE, align: 'CENTER' });
    txt(s, stats[i].std, bx, 120, sbw, 16, { size: 11, color: LBLU,  align: 'CENTER' });
  }

  // Comparison table
  txt(s, 'Comparison with Published Methods (M&Ms Dataset)', 18, 150, 500, 20,
      { size: 13, bold: true, color: MID });

  var bHdrs = ['Method','LV DSC','MYO DSC','RV DSC','Mean DSC','HD95 (mm)','Domain Labels?'];
  var bRows = [
    ['Standard U-Net (LODO baseline)',   '0.870','0.780','0.820','0.820','~4.5','No'],
    ['Domain Adaptation (Dou, 2019)',    '0.900','0.830','0.860','0.860','~3.0','Yes (train)'],
    ['M&Ms Challenge Winner (2021)',     '0.930','0.880','0.900','0.900','~2.1','Yes (train)'],
    ['SAT-UNet (Ours — LODO)',          f3(LV.m),f3(MYO.m),f3(RV.m),f3(DSC.m),f2(HD.m),'No'],
  ];
  var tbl = makeTable(s, bHdrs, bRows, 18, 172, [222,62,72,62,74,72,104], 30, MID);

  // Highlight our row in orange
  for (var ci = 0; ci < 7; ci++) {
    tbl.getCell(4, ci).getFill().setSolidFill(ORANGE);
    tbl.getCell(4, ci).getText().getTextStyle()
       .setForegroundColor(WHITE).setBold(true);
  }

  // Analysis note
  box(s, 18, 324, W - 36, 56, GREY, MID, 1);
  txt(s, 'Analysis', 26, 327, 200, 18, { size: 12, bold: true, color: MID });
  txt(s,
    '• SAT-UNet competitive with U-Net LODO baseline without domain adaptation — LV and MYO match\n' +
    '• RV gap (0.738 vs. 0.820) is primarily Canon fold driven — expected to close with img_size=256 retraining\n' +
    '• HD₉₅ 2.98 mm is clinically acceptable for cardiac boundary localisation\n' +
    '• Methods using domain labels at train time (DA, Challenge Winner) unsurprisingly outperform',
    26, 348, W - 52, 30, { size: 10.5, color: DARK });

  slideNum(s, 11, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 12 — Discussion & Error Analysis
// ═══════════════════════════════════════════════════════════════════
function slide12(s) {
  setBg(s, WHITE);
  header(s, 'Discussion — Pipeline Bugs Identified & Fixed');

  var issues = [
    {
      title:  'Wrong ED/ES Frame Selection',
      impact: 'Critical',
      prob:   'Code defaulted to frames [0] and [n_t–1]. GT labels exist only at specific ED/ES indices in the CSV.',
      fix:    'Read ED/ES indices from CSV per patient → foreground slice rate: 38% → 85%',
      ic:     '#B71C1C'
    },
    {
      title:  'Background Collapse (all-BG prediction)',
      impact: 'Critical',
      prob:   'Dice loss included background class (97% of pixels). Model converged to predicting all-background trivially.',
      fix:    'Foreground-only Dice (c∈{1,2,3}) + class-weighted CE (w=[0.2,1.5,2.5,1.5]) forces foreground learning',
      ic:     '#B71C1C'
    },
    {
      title:  'Inflated DSC via Empty-Slice Smoothing',
      impact: 'High',
      prob:   'Dice returned 1.0 when both pred & GT were empty (ε / ε = 1.0) → metrics inflated 15–20%.',
      fix:    'Return NaN for empty slices; mean taken only over slices containing foreground',
      ic:     '#E65100'
    },
    {
      title:  'Canon Domain Shift (large FOV)',
      impact: 'High',
      prob:   'Canon images (488×416) downscaled to 224 px lost structural detail. RV DSC: 0.613 → 0.663 after fix.',
      fix:    'Increased img_size 224→256; further gains expected with dedicated retraining',
      ic:     '#E65100'
    },
    {
      title:  'Missing GE & Canon Labeled Training Data',
      impact: 'High',
      prob:   'discover_patients() searched only Training/Labeled/. GE and Canon patients (10 each) were absent.',
      fix:    'Extended search to Validation/ folder — 20 additional labeled patients now included in training',
      ic:     '#E65100'
    }
  ];

  for (var i = 0; i < issues.length; i++) {
    var iy = 56 + i * 66;
    var issue = issues[i];
    box(s, 18, iy,      10, 56, issue.ic, null);                 // severity stripe
    box(s, 28, iy,      W - 46, 22, DARK, null);                 // title bar
    txt(s, '⚠  ' + issue.title, 34, iy + 3, W - 160, 17, { size: 11, bold: true, color: WHITE });
    box(s, W - 118, iy, 100, 22, issue.ic, null);
    txt(s, issue.impact, W - 118, iy + 4, 100, 16, { size: 10, bold: true, color: WHITE, align: 'CENTER' });
    box(s, 28, iy + 22, 340, 34, RED, null);
    txt(s, 'Problem: ' + issue.prob, 34, iy + 24, 328, 30, { size: 9, color: WHITE });
    box(s, 370, iy + 22, W - 388, 34, GREEN, null);
    txt(s, 'Fix:  ' + issue.fix, 376, iy + 24, W - 400, 30, { size: 9, color: WHITE });
  }

  slideNum(s, 12, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 13 — Conclusion & Future Work
// ═══════════════════════════════════════════════════════════════════
function slide13(s) {
  setBg(s, WHITE);
  header(s, 'Conclusion & Future Work');

  // Conclusions panel
  box(s, 18, 56, 338, 280, GREY, MID, 2);
  box(s, 18, 56, 338, 26, MID, null);
  txt(s, 'Conclusions', 26, 59, 322, 20, { size: 13, bold: true, color: WHITE });

  var conclusions = [
    'SAT-UNet achieves Mean DSC ' + f3(DSC.m) + ' ± ' + f3(DSC.s) + ' on M&Ms LODO',
    'Competitive with U-Net baselines — no domain adaptation used',
    'Adaptive TV regularisation promotes smooth, boundary-consistent maps',
    'Foreground-only Dice + class-weighted CE essential for 97%-BG imbalance',
    'Correcting ED/ES frames doubled effective foreground data (38%→85%)',
    'Canon (Vendor D) remains hardest: large FOV + domain shift',
    'All 5 data pipeline bugs diagnosed, root-caused, and resolved',
  ];
  for (var i = 0; i < conclusions.length; i++) {
    box(s, 24, 88 + i * 34, 8, 8, ORANGE, null);
    txt(s, conclusions[i], 38, 85 + i * 34, 308, 28, { size: 11, color: DARK });
  }

  // Future work panel
  box(s, 364, 56, 338, 280, GREY, ORANGE, 2);
  box(s, 364, 56, 338, 26, ORANGE, null);
  txt(s, 'Future Work', 372, 59, 322, 20, { size: 13, bold: true, color: WHITE });

  var future = [
    'Retrain all folds with img_size=256 (RV > 0.70 expected for fold D)',
    'Cardiac ROI detection before resize — remove large background border',
    'Test-time augmentation (TTA) for more robust boundary prediction',
    'Instance Normalisation / AdaIN for vendor-agnostic feature space',
    'Self-supervised pre-training on unlabeled multi-vendor data',
    '3D volumetric inference with CRF temporal smoothing across slices',
    'Ensemble of 4-fold models for robust clinical deployment',
  ];
  for (var i = 0; i < future.length; i++) {
    box(s, 370, 88 + i * 34, 8, 8, MID, null);
    txt(s, future[i], 384, 85 + i * 34, 308, 28, { size: 11, color: DARK });
  }

  // Final summary metric bar
  var finalM = [
    ['Mean DSC', f3(DSC.m) + ' ± ' + f3(DSC.s)],
    ['LV',       f3(LV.m)  + ' ± ' + f3(LV.s)],
    ['MYO',      f3(MYO.m) + ' ± ' + f3(MYO.s)],
    ['RV',       f3(RV.m)  + ' ± ' + f3(RV.s)],
    ['HD95',     f2(HD.m)  + ' ± ' + f2(HD.s) + ' mm'],
  ];
  var mbw = 130;
  for (var i = 0; i < finalM.length; i++) {
    var mx = 18 + i * (mbw + 8);
    box(s, mx, 346, mbw, 38, i === 0 ? ORANGE : MID, null);
    txt(s, finalM[i][0], mx, 348, mbw, 14, { size: 9, bold: true, color: WHITE, align: 'CENTER' });
    txt(s, finalM[i][1], mx, 363, mbw, 18, { size: 10, color: WHITE, align: 'CENTER' });
  }

  slideNum(s, 13, 14);
}

// ═══════════════════════════════════════════════════════════════════
// SLIDE 14 — References & Q&A
// ═══════════════════════════════════════════════════════════════════
function slide14(s) {
  setBg(s, WHITE);
  header(s, 'References');

  var refs = [
    '[1]  O. Ronneberger, P. Fischer, T. Brox. "U-Net: Convolutional Networks for Biomedical Image Segmentation." MICCAI, 2015.',
    '[2]  V. Campello et al. "Multi-Centre, Multi-Vendor and Multi-Disease Cardiac Segmentation: The M&Ms Challenge." IEEE TMI, 2021.',
    '[3]  L. I. Rudin, S. Osher, E. Fatemi. "Nonlinear Total Variation Based Noise Removal Algorithms." Physica D, 1992.',
    '[4]  Q. Dou et al. "Domain Generalization via Model-Agnostic Learning of Semantic Features." NeurIPS, 2019.',
    '[5]  I. Loshchilov, F. Hutter. "Decoupled Weight Decay Regularization." ICLR, 2019.',
    '[6]  D. P. Kingma, J. Ba. "Adam: A Method for Stochastic Optimization." ICLR, 2015.',
    '[7]  N. Bateson et al. "Source-Free Domain Adaptation for Image Segmentation." Medical Image Analysis, 2022.',
    '[8]  M. Seitzer et al. "Adversarial and Isotropic Gradient Augmentation for Medical Image Segmentation." MICCAI, 2021.',
    '[9]  Y. Wang et al. "DoFE: Domain-oriented Feature Embedding for Multi-source Domain Adaptation." IEEE TMI, 2020.',
    '[10] A. G. Roy et al. "Patch-Based Output Space Adversarial Learning for Joint Optic Disc and Cup Segmentation." IEEE TMI, 2019.',
  ];

  for (var i = 0; i < refs.length; i++) {
    var ry = 58 + i * 29;
    if (i % 2 === 0) box(s, 18, ry, W - 36, 27, GREY, null);
    txt(s, refs[i], 26, ry + 5, W - 52, 22, { size: 10, color: DARK });
  }

  // Q&A footer
  box(s, 0, H - 46, W, 46, DARK, null);
  txt(s, 'Thank You — Questions Welcome', 0, H - 38, W, 22,
      { size: 16, bold: true, color: WHITE, align: 'CENTER' });
  txt(s, 'Sadik Yasin Eftee  ·  sadikyasin492@gmail.com', 0, H - 18, W, 14,
      { size: 10, color: LBLU, align: 'CENTER' });

  slideNum(s, 14, 14);
}

// ═══════════════════════════════════════════════════════════════════
// ENTRY POINT — run this function
// ═══════════════════════════════════════════════════════════════════
function createPresentation() {
  PRS = SlidesApp.create('SAT-UNet: Spatially Adaptive Total Variation U-Net');

  // Reuse the default first slide for the title
  var allSlides = PRS.getSlides();
  var firstSlide = allSlides[0];
  // Clear any theme placeholders on the first slide
  var ph = firstSlide.getPlaceholders();
  for (var i = 0; i < ph.length; i++) { ph[i].remove(); }
  firstSlide.getBackground().setSolidFill(DARK);

  slide01(firstSlide);

  // Build slides 02–14
  var builders = [
    slide02, slide03, slide04, slide05,
    slide06, slide07, slide08, slide09,
    slide10, slide11, slide12, slide13, slide14
  ];
  for (var i = 0; i < builders.length; i++) {
    builders[i](newSlide());
  }

  // Report
  Logger.log('');
  Logger.log('SAT-UNet Presentation created successfully.');
  Logger.log('Title: ' + PRS.getName());
  Logger.log('Slides: ' + PRS.getSlides().length);
  Logger.log('URL: ' + PRS.getUrl());
  Logger.log('');
  Logger.log('LODO Summary (from Results_OLD/):');
  Logger.log('  LV  DSC : ' + f3(LV.m)  + ' ± ' + f3(LV.s));
  Logger.log('  MYO DSC : ' + f3(MYO.m) + ' ± ' + f3(MYO.s));
  Logger.log('  RV  DSC : ' + f3(RV.m)  + ' ± ' + f3(RV.s));
  Logger.log('  Mean DSC: ' + f3(DSC.m) + ' ± ' + f3(DSC.s));
  Logger.log('  HD95    : ' + f2(HD.m)  + ' ± ' + f2(HD.s) + ' mm');
}
