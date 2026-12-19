// Builds Presentation_VisShop_AI.pptx (16:9, French).
// Run: NODE_PATH=<dir with pptxgenjs> node build_deck.js
const path = require("path");
const fs = require("fs");
const pptxgen = require("pptxgenjs");
const { applyTheme } = require(process.env.PPTX_SKILL_DIR + "/scripts/apply_theme.js");

const ROOT = path.resolve(__dirname, "..", "..");
const IMG = (f) => path.join(ROOT, "audit", "report_pdf", "img", f);
const LOCAL = (f) => path.join(__dirname, f);
const DIMS = JSON.parse(fs.readFileSync(path.join(__dirname, "dims.json"), "utf8"));
const OUT = process.env.DECK_OUT || path.join(ROOT, "audit", "Presentation_VisShop_AI.pptx");

const THEME = {
  name: "VisShop Shelf",
  headFontFace: "Cambria",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "1A1D2E", lt1: "FFFFFF", dk2: "151A33", lt2: "F1F2F7",
    accent1: "F26B3A", // orange: empty-space polygons
    accent2: "4F46E5", // indigo: dashboard
    accent3: "1F9D6B", // green: products / "after"
    accent4: "D9434B", // red: "before"
    accent5: "7A8299", // slate: secondary text
    accent6: "F2B33D", // amber
    hlink: "4F46E5", folHlink: "6B21A8",
  },
};
const HEX = THEME.colors;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE"; // 13.333 x 7.5 in
pres.title = "Rapport d'avancement — VisShop AI";
pres.subject = "Détection des espaces vides en rayon";
pres.author = "Siwar Adali";
pres.company = "VisShop AI";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };
const C = pres.SchemeColor;
const W = 13.333, H = 7.5, MX = 0.6;

// ---------- layouts ----------
const footer = (dark) => [
  { text: { text: "VisShop AI · Rapport d'avancement · novembre 2026",
            options: { x: MX, y: 7.02, w: 8, h: 0.3, fontSize: 10, color: dark ? C.background2 : C.accent5, margin: 0 } } },
];
pres.defineSlideMaster({
  title: "DARK_TITLE",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: MX, y: 1.7, w: 6.0, h: 0.4, fontSize: 13, bold: true, color: C.accent1, charSpacing: 3, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: MX, y: 2.2, w: 6.0, h: 2.1, fontSize: 40, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "subtitle", type: "body", x: MX, y: 4.4, w: 6.0, h: 0.9, fontSize: 18, color: C.background2, valign: "top", margin: 0 }, text: "" } },
    { placeholder: { options: { name: "meta", type: "body", x: MX, y: 5.9, w: 6.0, h: 0.6, fontSize: 14, color: C.accent5, margin: 0 }, text: "" } },
  ],
});
pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: C.background1 },
  margin: [0.5, MX, 0.6, MX],
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: MX, y: 0.38, w: 9, h: 0.3, fontSize: 12, bold: true, color: C.accent1, charSpacing: 2, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: MX, y: 0.68, w: W - 2 * MX, h: 0.75, fontSize: 32, bold: true, color: C.text1, valign: "top", align: "left", margin: 0 }, text: "" } },
    ...footer(false),
  ],
  slideNumber: { x: W - MX - 0.6, y: 7.02, w: 0.6, h: 0.3, fontSize: 10, color: C.accent5, align: "right" },
});
pres.defineSlideMaster({
  title: "DARK_CONTENT",
  background: { color: C.text2 },
  objects: [
    { placeholder: { options: { name: "kicker", type: "body", x: MX, y: 0.38, w: 9, h: 0.3, fontSize: 12, bold: true, color: C.accent1, charSpacing: 2, margin: 0 }, text: "" } },
    { placeholder: { options: { name: "title", type: "title", x: MX, y: 0.68, w: W - 2 * MX, h: 0.75, fontSize: 32, bold: true, color: C.background1, valign: "top", align: "left", margin: 0 }, text: "" } },
    ...footer(true),
  ],
  slideNumber: { x: W - MX - 0.6, y: 7.02, w: 0.6, h: 0.3, fontSize: 10, color: C.background2, align: "right" },
});

// ---------- helpers ----------
const shadow = () => ({ type: "outer", color: HEX.dk1, opacity: 0.18, blur: 10, offset: 2, angle: 90 });
let objId = 0;
const oid = (n) => `${n}_${++objId}`;

function content(section, kicker, title, master = "CONTENT") {
  const s = pres.addSlide({ masterName: master, sectionTitle: section });
  s.addText(kicker.toUpperCase(), { placeholder: "kicker" });
  s.addText(title, { placeholder: "title" });
  return s;
}

/** Image fitted (contain) and centred in a box, on a shadowed frame, with an orange "Fig." tag. */
function figure(s, file, box, opts = {}) {
  const [iw, ih] = DIMS[path.basename(file)];
  const scale = Math.min(box.w / iw, box.h / ih);
  const w = iw * scale, h = ih * scale;
  const x = box.x + (box.w - w) / 2, y = box.y + (opts.alignTop ? 0 : (box.h - h) / 2);
  s.addShape(pres.shapes.RECTANGLE, { x, y, w, h, fill: { color: C.background1 }, line: { color: C.background2, width: 0.75 }, shadow: shadow(), objectName: oid("frame") });
  s.addImage({ path: file, x, y, w, h, altText: opts.alt || "", objectName: oid("img") });
  if (opts.tag) {
    s.addText(opts.tag, { x: x + 0.12, y: y - 0.17, w: 0.85, h: 0.3, shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.15,
      fill: { color: C.accent1 }, color: C.background1, fontSize: 10, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: oid("tag") });
  }
  return { x, y, w, h };
}

function caption(s, text, x, y, w, h = 0.5, extra = {}) {
  s.addText(text, { x, y, w, h, fontSize: 11, color: C.accent5, valign: "top", margin: 0, isTextBox: true, objectName: oid("caption"), ...extra });
}

function badge(s, n, x, y, d = 0.5, fill = C.accent1) {
  s.addText(String(n), { x, y, w: d, h: d, shape: pres.shapes.OVAL, fill: { color: fill }, color: C.background1, fontSize: 16, bold: true,
    align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: oid("badge") });
}

function card(s, x, y, w, h, fill = C.background2) {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, fill: { color: fill }, line: { color: fill, width: 0 }, objectName: oid("card") });
}

// =====================================================================
// 1. Title
// =====================================================================
pres.addSection({ title: "Introduction" });
{
  const s = pres.addSlide({ masterName: "DARK_TITLE", sectionTitle: "Introduction" });
  // right half: annotated shelf photo, cropped to fill
  s.addImage({ path: IMG("F02.jpg"), x: 7.25, y: 0, w: W - 7.25, h: H, sizing: { type: "cover", w: W - 7.25, h: H }, altText: "Rayon yaourts annoté : polygones orange sur chaque vide", objectName: "cover_img" });
  s.addText("VISSHOP AI · RAPPORT D'AVANCEMENT", { placeholder: "kicker" });
  s.addText("Détection des espaces vides en rayon", { placeholder: "title" });
  s.addText("Annotation, modèles, tableau de bord et alertes", { placeholder: "subtitle" });
  s.addText("Siwar Adali · Novembre 2026", { placeholder: "meta" });
  s.addNotes("[0:00 → 0:20 · 20 s]\nBonjour à tous. Je vous présente l'avancement de la détection des espaces vides en rayon : les données, le choix du modèle, les corrections du tableau de bord et des alertes, puis la suite.");
}

// =====================================================================
// 2. Key figures
// =====================================================================
{
  const s = content("Introduction", "L'essentiel", "Quatre résultats à retenir");
  const stats = [
    { v: "0,654", l: "mAP50-95 masque du modèle retenu", d: "contre 0,381 pour l'ancien YOLOv8s", c: C.accent1 },
    { v: "26 → 16", l: "vides affichés sur l'image de référence", d: "16 vides annotés sur cette image", c: C.accent2 },
    { v: "20 %", l: "seuil unique d'alerte par section", d: "au lieu de 50/60 % ou d'un nombre de produits", c: C.accent3 },
    { v: "58", l: "tests automatisés du backend", d: "contre 41, dont un test de non-régression", c: C.accent4 },
  ];
  const cw = (W - 2 * MX - 3 * 0.3) / 4;
  stats.forEach((st, i) => {
    const x = MX + i * (cw + 0.3), y = 1.9;
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: cw, h: 3.0, rectRadius: 0.12, fill: { color: C.background1 }, line: { color: C.background2, width: 1 }, shadow: shadow(), objectName: oid("stat_card") });
    s.addText(st.v, { x: x + 0.3, y: y + 0.35, w: cw - 0.6, h: 1.0, fontSize: 44, bold: true, color: st.c, margin: 0, isTextBox: true, fit: "shrink", objectName: oid("stat_value") });
    s.addText(st.l, { x: x + 0.3, y: y + 1.45, w: cw - 0.6, h: 0.75, fontSize: 15, bold: true, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: oid("stat_label") });
    s.addText(st.d, { x: x + 0.3, y: y + 2.2, w: cw - 0.6, h: 0.6, fontSize: 12, color: C.accent5, valign: "top", margin: 0, isTextBox: true, objectName: oid("stat_detail") });
  });
  card(s, MX, 5.35, W - 2 * MX, 1.15);
  s.addText([
    { text: "Le gain vient des données ré-annotées et du modèle RF-DETR. ", options: { bold: true } },
    { text: "Le correctif du tableau de bord est écrit et testé, mais pas encore commité ni déployé." },
  ], { x: MX + 0.35, y: 5.35, w: W - 2 * MX - 0.7, h: 1.15, fontSize: 16, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: "takeaway" });
  s.addNotes("[0:20 → 1:00 · 40 s]\nQuatre chiffres à retenir.\n- 0,654 de mAP masque sur un test sans fuite, contre 0,381 pour l'ancien YOLO : presque deux fois mieux.\n- 26 vides fragmentés affichés avant, 16 maintenant, le nombre exact annoté.\n- Une seule règle d'alerte : 20 % par section.\n- 58 tests backend au lieu de 41.\nLe correctif est testé, mais pas encore déployé.");
}

// =====================================================================
// 3. Pipeline
// =====================================================================
{
  const s = content("Introduction", "Contexte", "Une chaîne en quatre étapes, de l'image à l'alerte");
  const steps = [
    { t: "Vides", d: "Segmentation des espaces vides, classe unique empty" },
    { t: "Sections", d: "Rangées détectées, ou plan de zones dessiné par caméra" },
    { t: "Produits", d: "Boîtes produits retirées de la surface vide" },
    { t: "Alerte", d: "Taux de vide par section, Telegram et WhatsApp (n8n)" },
  ];
  const bw = 2.6, gap = (W - 2 * MX - 4 * bw) / 3, y = 2.0;
  steps.forEach((st, i) => {
    const x = MX + i * (bw + gap);
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w: bw, h: 2.6, rectRadius: 0.12, fill: { color: C.background2 }, line: { color: C.background2, width: 0 }, objectName: oid("step") });
    badge(s, i + 1, x + 0.3, y + 0.3, 0.6);
    s.addText(st.t, { x: x + 0.3, y: y + 1.05, w: bw - 0.6, h: 0.45, fontSize: 20, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: oid("step_title") });
    s.addText(st.d, { x: x + 0.3, y: y + 1.55, w: bw - 0.6, h: 0.95, fontSize: 14, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: oid("step_desc") });
    if (i < 3) {
      s.addShape(pres.shapes.RIGHT_ARROW, { x: x + bw + gap / 2 - 0.22, y: y + 1.1, w: 0.44, h: 0.4, fill: { color: C.accent1 }, line: { color: C.accent1, width: 0 }, objectName: oid("arrow") });
    }
  });
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: MX, y: 5.2, w: W - 2 * MX, h: 1.2, rectRadius: 0.12, fill: { color: C.text2 }, line: { color: C.text2, width: 0 }, objectName: "rule_banner" });
  s.addText([
    { text: "Règle métier de la direction  ", options: { bold: true, color: C.accent1 } },
    { text: "alerte dès qu'une section d'étagère atteint environ 20 % de manque", options: { color: C.background1 } },
  ], { x: MX + 0.4, y: 5.2, w: W - 2 * MX - 0.8, h: 1.2, fontSize: 18, valign: "middle", margin: 0, isTextBox: true, objectName: "rule_text" });
  s.addNotes("[1:00 → 1:30 · 30 s]\nLe système fait quatre étapes : il segmente les vides, découpe le rayon en sections, retire les produits de la surface vide, puis calcule un taux par section et alerte sur Telegram et WhatsApp. Le tout suit la règle de la direction : alerte à partir de 20 % de manque.");
}

// =====================================================================
// 4. Annotation rule
// =====================================================================
pres.addSection({ title: "Données" });
{
  const s = content("Données", "Annotation", "Une règle d'annotation en cinq conditions");
  const rules = [
    ["Fond visible", "le fond du rayon est visible sur toute la profondeur"],
    ["Pas de stock en profondeur", "aucun produit de la même colonne plus loin"],
    ["Largeur suffisante", "au moins la largeur d'un produit voisin"],
    ["Aucun produit dedans", "le polygone s'arrête aux bords des produits"],
    ["Aucune structure", "rail de prix, montant, séparateur et sol exclus"],
  ];
  rules.forEach(([t, d], i) => {
    const y = 1.75 + i * 0.98;
    badge(s, i + 1, MX, y + 0.05, 0.55);
    s.addText(t, { x: MX + 0.8, y, w: 5.2, h: 0.38, fontSize: 17, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: oid("rule_title") });
    s.addText(d, { x: MX + 0.8, y: y + 0.38, w: 5.2, h: 0.4, fontSize: 14, color: C.accent5, margin: 0, isTextBox: true, objectName: oid("rule_desc") });
  });
  const f = figure(s, IMG("F07.jpg"), { x: 6.85, y: 1.7, w: 5.9, h: 4.4 }, { tag: "Fig. 7", alt: "Rupture totale des niveaux supérieurs, polygone contournant une cliente" });
  caption(s, "Rupture totale : chaque niveau visible est annoté en entier ; le polygone contourne la cliente qui masque le rayon.", f.x, f.y + f.h + 0.12, f.w, 0.55);
  s.addNotes("[1:30 → 2:00 · 30 s]\nPremier chantier : les données. On annotait comme vides du sol, de l'espace au-dessus des produits ou des trous trop étroits. J'ai écrit une règle en cinq conditions : fond visible, pas de produit plus loin, largeur d'au moins un produit, aucun produit dedans, pas de rail ni de montant.");
}

// =====================================================================
// 5. Annotation gallery
// =====================================================================
{
  const s = content("Données", "Exemples d'annotation", "Des scènes variées, une même règle");
  const items = [
    ["F01.jpg", "Fig. 1", "Vitrine réfrigérée : un polygone par niveau, produits restants exclus"],
    ["F02.jpg", "Fig. 2", "Rayon de face : vides arrêtés aux produits et au rail de prix"],
    ["F03.jpg", "Fig. 3", "Gondole sodas : les vides épousent les bouteilles restantes"],
    ["F05.jpg", "Fig. 5", "Vidéosurveillance : rails et montants laissés hors des polygones"],
    ["F08.jpg", "Fig. 8", "Allées fréquentées : silhouettes des clients découpées"],
    ["F09.jpg", "Fig. 9", "Vue générale : présentoirs vides annotés un par un"],
  ];
  const cw = (W - 2 * MX - 2 * 0.3) / 3, ih = 2.0;
  items.forEach(([file, tag, cap], i) => {
    const col = i % 3, row = Math.floor(i / 3);
    const x = MX + col * (cw + 0.3), y = 1.65 + row * 2.68;
    const f = figure(s, IMG(file), { x, y, w: cw, h: ih }, { tag, alt: cap });
    caption(s, cap, x, y + ih + 0.08, cw, 0.42);
  });
  s.addNotes("[2:00 → 2:15 · 15 s]\nLa même règle s'applique à des scènes très différentes : vitrines, rayons de face, caméras de surveillance, vues générales.");
}

// =====================================================================
// 6. Dataset
// =====================================================================
{
  const s = content("Données", "Dataset", "1054 images revues, 52 doublons écartés du test");
  s.addChart(pres.charts.BAR, [{ name: "Images", labels: ["Négatives", "Positives", "Exclues", "Doublons retirés"], values: [501, 353, 148, 52] }], {
    x: MX, y: 1.65, w: 6.2, h: 3.6, barDir: "bar", catAxisOrientation: "maxMin",
    chartColors: [HEX.accent5, HEX.accent1, HEX.accent6, HEX.accent4],
    showValue: true, dataLabelPosition: "outEnd", dataLabelFontSize: 12, dataLabelColor: HEX.dk1, dataLabelFontFace: "+mn-lt",
    catAxisLabelFontSize: 13, catAxisLabelColor: HEX.dk1, catAxisLabelFontFace: "+mn-lt",
    valAxisHidden: true, valGridLine: { style: "none" }, catGridLine: { style: "none" }, catAxisLineShow: false,
    showLegend: false, showTitle: true, title: "Bilan de la revue (registre du 01/11)", titleFontSize: 14, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    barGapWidthPct: 60,
  });
  const rows = [
    [{ text: "Dataset v2 (28/11)", options: { bold: true, color: C.background1, fill: { color: C.text2 } } },
     { text: "Images", options: { bold: true, color: C.background1, fill: { color: C.text2 }, align: "right" } },
     { text: "Positives", options: { bold: true, color: C.background1, fill: { color: C.text2 }, align: "right" } },
     { text: "Polygones", options: { bold: true, color: C.background1, fill: { color: C.text2 }, align: "right" } }],
    ...[["Train", "484", "340", "1934"], ["Valid", "138", "97", "475"], ["Test", "69", "45", "214"]].map((r, i) =>
      r.map((v, j) => ({ text: v, options: { align: j ? "right" : "left", fill: { color: i % 2 ? C.background2 : C.background1 } } }))),
  ];
  s.addTable(rows, { x: 7.2, y: 1.75, w: 5.53, colW: [1.93, 1.2, 1.2, 1.2], fontSize: 14, color: C.text1, border: { type: "solid", pt: 0.75, color: HEX.lt2 }, rowH: 0.42, margin: 0.06, objectName: "split_table" });
  const f = figure(s, IMG("F12.jpg"), { x: 7.2, y: 3.75, w: 5.53, h: 2.1 }, { tag: "Fig. 12", alt: "Contrôle de fuite pHash dans le notebook" });
  caption(s, "Contrôle pHash ≤ 6 du notebook : 0 doublon. Le contrôle étendu de l'audit (rotations, miroir, nom de source) signale encore 4 images de test.", 7.2, f.y + f.h + 0.1, 5.53, 0.55);
  caption(s, "Le dossier v2 compte 691 images, comme le dataset Roboflow empty_11-1 qui entraîne le modèle retenu. Les résultats sont donnés sur les 65 images de test propres.", MX, 5.5, 6.2, 0.8, { fontSize: 13, color: C.text1 });
  s.addNotes("[2:15 → 2:45 · 30 s]\nJ'ai revu les 1054 images une par une et retiré 52 images de test qui copiaient des images d'entraînement : nos anciens scores étaient gonflés. Tous les résultats qui suivent portent sur 65 images de test propres.");
}

// =====================================================================
// 7. Model comparison
// =====================================================================
pres.addSection({ title: "Modèles" });
{
  const s = content("Modèles", "Comparaison à code égal", "RF-DETR 11-1-3 arrive en tête des 9 modèles");
  const models = [
    ["RF-DETR 11-1-3", 0.654], ["YOLOv8s v8s_640_baseline (v2)", 0.578], ["YOLO11s y11s_640_ctx (v2)", 0.570],
    ["RF-DETR 11-1-2", 0.562], ["YOLOv8s v5_retour_v8s (ancien)", 0.525], ["YOLO11s y11s_960_ctx (v2)", 0.522],
    ["YOLO11s yolo11s-seg (ancien)", 0.518], ["YOLO11s training_v2 (v2)", 0.470], ["YOLOv8s void_space_run3 (ancien)", 0.381],
  ];
  s.addChart(pres.charts.BAR, [{ name: "mAP50-95 masque", labels: models.map((m) => `${m[0]}   ${m[1].toFixed(3).replace(".", ",")}`), values: models.map((m) => m[1]) }], {
    x: MX, y: 1.6, w: 7.9, h: 4.9, barDir: "bar", catAxisOrientation: "maxMin",
    chartColors: [HEX.accent1, ...Array(7).fill(HEX.accent5), HEX.accent4],
    showValue: false,
    catAxisLabelFontSize: 12, catAxisLabelColor: HEX.dk1, catAxisLabelFontFace: "+mn-lt", catAxisLineShow: false,
    valAxisHidden: true, valAxisMinVal: 0, valAxisMaxVal: 0.75, valGridLine: { style: "none" }, catGridLine: { style: "none" },
    showLegend: false, showTitle: true, title: "mAP50-95 masque · test propre (65 images)", titleFontSize: 14, titleColor: HEX.dk1, titleFontFace: "+mn-lt",
    barGapWidthPct: 45,
  });
  const callouts = [
    ["+7,6 pts", "sur le meilleur YOLO (0,654 contre 0,578)", C.accent1],
    ["0,525 → 0,578", "même YOLOv8s, ancien dataset puis données v2", C.accent3],
    ["689 ms", "par image sur CPU, contre 166 ms pour le meilleur YOLO", C.accent2],
  ];
  callouts.forEach(([v, d, c], i) => {
    const y = 1.75 + i * 1.6;
    card(s, 8.9, y, W - MX - 8.9, 1.4);
    s.addText(v, { x: 9.15, y: y + 0.15, w: W - MX - 9.4, h: 0.6, fontSize: 28, bold: true, color: c, margin: 0, isTextBox: true, objectName: oid("callout_value") });
    s.addText(d, { x: 9.15, y: y + 0.75, w: W - MX - 9.4, h: 0.55, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: oid("callout_desc") });
  });
  s.addNotes("[2:45 → 3:25 · 40 s]\nNeuf modèles, même script, même test. RF-DETR arrive en tête avec 0,654, soit 7,6 points de plus que le meilleur YOLO. À architecture égale, les nouvelles données font déjà gagner 5 points. Contrepartie : 0,7 s par image sur CPU, ce qui suffit pour une analyse toutes les 10 secondes.");
}

// =====================================================================
// 8. Roboflow training
// =====================================================================
{
  const s = content("Modèles", "Entraînement sur Roboflow", "Un modèle entraîné sur 691 images ré-annotées");
  const f = figure(s, IMG("F14.jpg"), { x: MX, y: 1.65, w: 7.3, h: 4.35 }, { tag: "Fig. 14", alt: "Courbes d'entraînement et mAP50 par classe sur Roboflow" });
  caption(s, "Pertes Dice, classe et localisation sur une soixantaine d'époques ; mAP50 de 90,0 % pour la classe empty en validation.", f.x, f.y + f.h + 0.1, f.w, 0.5);
  const kpis = [["89,6 %", "mAP@50"], ["89,7 %", "Précision"], ["84,4 %", "Rappel"], ["87,0 %", "F1"]];
  const kx = 8.35, kw = (W - MX - kx - 0.3) / 2;
  kpis.forEach(([v, l], i) => {
    const x = kx + (i % 2) * (kw + 0.3), y = 1.7 + Math.floor(i / 2) * 1.45;
    card(s, x, y, kw, 1.25);
    s.addText(v, { x: x + 0.2, y: y + 0.15, w: kw - 0.4, h: 0.6, fontSize: 28, bold: true, color: C.accent2, margin: 0, isTextBox: true, objectName: oid("kpi_value") });
    s.addText(l, { x: x + 0.2, y: y + 0.75, w: kw - 0.4, h: 0.35, fontSize: 14, color: C.text1, margin: 0, isTextBox: true, objectName: oid("kpi_label") });
  });
  s.addText([
    { text: "Validation Roboflow, ", options: { bold: true } },
    { text: "non comparable au test du slide précédent. Dataset du 22/11/2026, entraînement à partir de 11-1-2, 0,94 crédit." },
  ], { x: kx, y: 4.7, w: W - MX - kx, h: 0.85, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "kpi_note" });
  s.addText([
    { text: "6,64 crédits ", options: { bold: true, color: C.accent1 } },
    { text: "sur le cycle 01/11 – 01/12 : 4,2 dataset, 1,66 entraînement, 0,78 déploiement." },
  ], { x: kx, y: 5.6, w: W - MX - kx, h: 0.8, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: "cost_note" });
  s.addNotes("[3:25 → 3:45 · 20 s]\nSur Roboflow, le modèle est entraîné sur 691 images et affiche environ 90 % en validation. Ce chiffre ne se compare pas au précédent. Coût du mois : 6,64 crédits.");
}

// =====================================================================
// 9. Qualitative tests
// =====================================================================
{
  const s = content("Modèles", "Tests qualitatifs", "Des détections nettes sur des images jamais vues");
  const items = [
    ["F17.jpg", "Fig. 17", "Image web de céréales, seuil 50 % : 3 vides à 96, 95 et 94 %"],
    ["F18.jpg", "Fig. 18", "Allée presque vide, seuil 50 % : 16 vides, confiances de 84 à 96 %"],
    ["F23.jpg", "Fig. 23", "Gondole sodas : confiances de 0,91 à 0,96, contours proches de l'annotation"],
    ["F21.jpg", "Fig. 21", "Photo en magasin : deux vides sur un rayon presque plein"],
  ];
  const cw = (W - 2 * MX - 0.4) / 2, ih = 2.1;
  items.forEach(([file, tag, cap], i) => {
    const col = i % 2, row = Math.floor(i / 2);
    const x = MX + col * (cw + 0.4), y = 1.65 + row * 2.8;
    figure(s, IMG(file), { x, y, w: cw, h: ih }, { tag, alt: cap });
    caption(s, cap, x, y + ih + 0.08, cw, 0.4, { align: "center" });
  });
  s.addNotes("[3:45 → 4:05 · 20 s]\nSur des images jamais vues, les détections sont nettes : 3 vides à plus de 94 % sur une image web, un vide par niveau sur une allée vide, et aucune fausse alerte sur le sol en magasin.");
}

// =====================================================================
// 10. Dashboard audit: 26 -> 16
// =====================================================================
pres.addSection({ title: "Produit" });
{
  const s = content("Produit", "Audit du tableau de bord", "De 26 vides fragmentés à 16 vides propres");
  const bw = (W - 2 * MX - 0.4) / 2;
  const before = figure(s, LOCAL("avant_26_vides.jpg"), { x: MX, y: 1.65, w: bw, h: 3.3 }, { alt: "Avant : 26 polygones fragmentés" });
  const after = figure(s, LOCAL("apres_16_vides.jpg"), { x: MX + bw + 0.4, y: 1.65, w: bw, h: 3.3 }, { alt: "Après : 16 polygones propres" });
  [[before, "AVANT · 26 vides", C.accent4], [after, "APRÈS · 16 vides", C.accent3]].forEach(([f, t, c]) => {
    s.addText(t, { x: f.x + 0.15, y: f.y + 0.15, w: 2.2, h: 0.36, shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.15, fill: { color: c }, color: C.background1,
      fontSize: 12, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: oid("state_tag") });
  });
  const causes = [
    ["Ancien modèle", "11-1-2 au lieu de 11-1-3, imposé aussi par le .env"],
    ["Seuil 0,10", "10 détections de plus, dont 5 minuscules ; désormais 0,5"],
    ["Contours bruts", "jusqu'à 493 sommets ; désormais 11 en médiane"],
  ];
  const cw = (W - 2 * MX - 2 * 0.3) / 3;
  causes.forEach(([t, d], i) => {
    const x = MX + i * (cw + 0.3), y = 5.25;
    card(s, x, y, cw, 1.4);
    badge(s, i + 1, x + 0.25, y + 0.25, 0.45, C.accent4);
    s.addText(t, { x: x + 0.85, y: y + 0.22, w: cw - 1.05, h: 0.45, fontSize: 16, bold: true, color: C.text1, valign: "middle", margin: 0, isTextBox: true, objectName: oid("cause_title") });
    s.addText(d, { x: x + 0.25, y: y + 0.78, w: cw - 0.5, h: 0.55, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: oid("cause_desc") });
  });
  s.addNotes("[4:05 → 4:50 · 45 s]\nPourtant, le tableau de bord affichait 26 contours irréguliers. Trois causes :\n1. l'ancienne version du modèle, imposée aussi par le .env ;\n2. un seuil à 0,10 au lieu de 0,50, avec 10 détections en trop ;\n3. des contours bruts, jusqu'à 493 points.\nAprès correctif : 16 vides propres, et un masque inutilisable s'affiche en jaune au lieu d'être perdu.");
}

// =====================================================================
// 11. Dashboard features
// =====================================================================
{
  const s = content("Produit", "Tableau de bord", "Image, vidéo ou caméra, lues calque par calque");
  const f = figure(s, IMG("F28.jpg"), { x: MX, y: 1.65, w: 6.6, h: 4.5 }, { tag: "Fig. 28", alt: "Panneau Video and detection, tous calques actifs" });
  caption(s, "Tous les calques actifs : 20 produits (vert), 3 rangées d'étagère, 6 vides (rouge).", f.x, f.y + f.h + 0.1, f.w, 0.4);
  const feats = [
    ["Sources multiples", "photo, vidéo complète (1 image toutes les 10 s) ou flux caméra"],
    ["Plans de zones", "polygones nommés par caméra, rattachés à une allée"],
    ["Calcul par section", "surface vide moins les boîtes produits, rapportée à la section"],
    ["Paramétrage", "seuils, Telegram, webhook n8n, anti-doublon, rétention"],
    ["Historique", "liste, lecture et suppression des alertes"],
  ];
  const x0 = 7.65;
  feats.forEach(([t, d], i) => {
    const y = 1.7 + i * 0.96;
    badge(s, i + 1, x0, y + 0.05, 0.48, C.accent2);
    s.addText(t, { x: x0 + 0.7, y, w: W - MX - x0 - 0.7, h: 0.36, fontSize: 16, bold: true, color: C.text1, margin: 0, isTextBox: true, objectName: oid("feat_title") });
    s.addText(d, { x: x0 + 0.7, y: y + 0.36, w: W - MX - x0 - 0.7, h: 0.5, fontSize: 13, color: C.accent5, valign: "top", margin: 0, isTextBox: true, objectName: oid("feat_desc") });
  });
  s.addNotes("[4:50 → 5:15 · 25 s]\nLe tableau de bord accepte photo, vidéo ou caméra. En vidéo, il analyse une image toutes les 10 secondes et prend la médiane. On dessine les zones par caméra et on affiche les calques séparément.");
}

// =====================================================================
// 12. Alerts
// =====================================================================
{
  const s = content("Produit", "Alertes Telegram et WhatsApp", "Une seule règle : 20 % de vide par section");
  const y = 1.7, h = 3.25, bw1 = 6.45, bw2 = W - 2 * MX - bw1 - 0.4;
  const panes = [
    { x: MX, bw: bw1, tag: "AVANT · 14/11", c: C.accent4, lines: [
      "orange drinks: empty 53.3% | 1 gap(s) | products 12",
      "drinks stack: empty 54.2% | 1 gap(s) | products 2",
      "wine: empty 53.1% | 1 gap(s) | products 12",
      "lemon juice: empty 49.5% | 1 gap(s) | products 12",
    ] },
    { x: MX + bw1 + 0.4, bw: bw2, tag: "APRÈS · CORRECTIF", c: C.accent3, lines: [
      "Restock needed",
      "Store: Visshop · Aisle: Drinks aisle",
      "Section Orangina: 51% empty",
      "Section Lemon juice: 52% empty",
      "Section shelf 1: 52% empty",
    ] },
  ];
  panes.forEach((p) => {
    s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: p.x, y, w: p.bw, h, rectRadius: 0.12, fill: { color: C.text2 }, line: { color: C.text2, width: 0 }, shadow: shadow(), objectName: oid("msg_card") });
    s.addText(p.tag, { x: p.x + 0.3, y: y + 0.25, w: 2.6, h: 0.36, shape: pres.shapes.ROUNDED_RECTANGLE, rectRadius: 0.15, fill: { color: p.c }, color: C.background1,
      fontSize: 12, bold: true, align: "center", valign: "middle", margin: 0, isTextBox: true, objectName: oid("msg_tag") });
    s.addText(p.lines.map((l, i) => ({ text: l, options: { breakLine: i < p.lines.length - 1 } })), {
      x: p.x + 0.3, y: y + 0.8, w: p.bw - 0.5, h: h - 1.0, fontFace: "Courier New", fontSize: 13, color: C.background1, valign: "top", paraSpaceAfter: 6, margin: 0, isTextBox: true, objectName: oid("msg_text") });
  });
  const why = [
    ["Noms de zones", "saisis à la main dans le plan de caméra, pas déduits de l'image"],
    ["≈ 50 % partout", "chaque zone couvrait une baie vide et une baie pleine"],
    ["Warning / Alert", "seuils 50/60 % ou « 2 produits » au lieu de la règle des 20 %"],
  ];
  const cw = (W - 2 * MX - 2 * 0.3) / 3;
  why.forEach(([t, d], i) => {
    const x = MX + i * (cw + 0.3), yy = 5.25;
    card(s, x, yy, cw, 1.4);
    s.addText(t, { x: x + 0.25, y: yy + 0.2, w: cw - 0.5, h: 0.4, fontSize: 16, bold: true, color: C.accent4, margin: 0, isTextBox: true, objectName: oid("why_title") });
    s.addText(d, { x: x + 0.25, y: yy + 0.65, w: cw - 0.5, h: 0.65, fontSize: 13, color: C.text1, valign: "top", margin: 0, isTextBox: true, objectName: oid("why_desc") });
  });
  s.addNotes("[5:15 → 5:55 · 40 s]\nÀ gauche, une vraie alerte du 14 novembre : des noms de zones saisis à la main, des taux autour de 50 % parce que chaque zone mêlait une baie pleine et une vide, et d'anciens seuils. À droite, le nouveau message : 20 %, taux arrondis, uniquement les sections concernées, avec magasin, allée et section.");
}

// =====================================================================
// 13. Before / after
// =====================================================================
pres.addSection({ title: "Bilan" });
{
  const s = content("Bilan", "Optimisations", "Ce qui a changé par rapport à l'existant");
  const head = (t) => ({ text: t, options: { bold: true, color: C.background1, fill: { color: C.text2 } } });
  const data = [
    ["Annotation", "Sans règle commune (sol, profondeur, interstices)", "Règle v2, polygones SAM2.1 vérifiés, registre", "0,525 → 0,578 (même YOLOv8s)"],
    ["Modèle de vides", "YOLOv8s-seg void_space_run3", "RF-DETR-Seg-Medium 11-1-3", "0,381 → 0,654 mAP50-95"],
    ["Évaluation", "Chiffres de chaque outil, tests différents", "Un script commun : même test, mAP, latence, planche visuelle", "9 modèles comparés à l'identique"],
    ["Affichage", "Ancien modèle, seuil 0,10, contours bruts", "Seuil 0,5, surface minimale, sans doublon", "26 → 16 vides ; 132 → 11 sommets"],
    ["Alertes", "50/60 % ou nombre de produits", "20 % par section, taux entier, magasin/allée/section", "Conforme à la règle"],
    ["Fiabilité", "41 tests ; un masque invalide bloquait l'analyse", "58 tests ; détection gardée en boîte et signalée", "Aucune perte silencieuse"],
  ];
  const rows = [[head("Domaine"), head("Avant"), head("Maintenant"), head("Effet")],
    ...data.map((r, i) => r.map((v, j) => ({ text: v, options: { bold: j === 0 || j === 3, color: j === 3 ? C.accent1 : C.text1, fill: { color: i % 2 ? C.background2 : C.background1 } } })))];
  s.addTable(rows, { x: MX, y: 1.65, w: W - 2 * MX, colW: [1.9, 3.4, 3.9, 2.93], fontSize: 13, border: { type: "solid", pt: 0.75, color: HEX.lt2 }, rowH: 0.7, valign: "middle", margin: 0.08, objectName: "before_after_table" });
  s.addNotes("[5:55 → 6:20 · 25 s]\nEn résumé : une règle d'annotation claire, un meilleur modèle, une évaluation identique pour tous, un affichage propre et des alertes conformes. Le gain vient surtout des données et du choix du modèle.");
}

// =====================================================================
// 14. Next steps (dark)
// =====================================================================
{
  const s = content("Bilan", "Prochaines étapes", "Sécuriser, déployer, puis mesurer le reste", "DARK_CONTENT");
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: MX, y: 1.7, w: 4.9, h: 4.85, rectRadius: 0.12, fill: { color: "232A4D" }, line: { color: "232A4D", width: 0 }, objectName: "risk_panel" });
  s.addText("Points d'attention", { x: MX + 0.35, y: 1.95, w: 4.2, h: 0.45, fontSize: 18, bold: true, color: C.accent1, margin: 0, isTextBox: true, objectName: "risk_title" });
  const risks = [
    ".env du backend suivi par git et présent sur GitHub",
    "Correctif non commité, migration 0011 non appliquée",
    "Produits : aucun mAP mesuré faute de test annoté",
    "Sections automatiques fausses en perspective",
    "Mode serveur d'inférence testé seulement en simulation",
  ];
  s.addText(risks.map((r, i) => ({ text: r, options: { bullet: true, breakLine: i < risks.length - 1 } })), {
    x: MX + 0.35, y: 2.6, w: 4.25, h: 3.8, fontSize: 15, color: C.background1, valign: "top", paraSpaceAfter: 14, margin: 0, isTextBox: true, objectName: "risk_list" });
  const steps = [
    "Régénérer les clés du .env et le retirer du suivi git",
    "Corriger ROBOFLOW_EMPTY_MODEL_ID (encore 11-1-2)",
    "Relire, commiter le correctif et appliquer la migration 0011",
    "Valider le serveur d'inférence local sur les 69 images de test",
    "Redessiner le plan de la caméra boissons, une zone par baie et par niveau",
    "Construire les sections à partir des polygones de rangées",
  ];
  steps.forEach((t, i) => {
    const y = 1.75 + i * 0.8;
    badge(s, i + 1, 6.0, y, 0.5);
    s.addText(t, { x: 6.7, y, w: W - MX - 6.7, h: 0.5, fontSize: 15, color: C.background1, valign: "middle", margin: 0, isTextBox: true, objectName: oid("step_text") });
  });
  s.addText("Merci · questions ?", { x: 6.0, y: 6.35, w: W - MX - 6.0, h: 0.45, fontSize: 16, bold: true, color: C.accent1, margin: 0, isTextBox: true, objectName: "thanks" });
  s.addNotes("[6:20 → 7:00 · 40 s]\nUrgent : le fichier .env est sur GitHub, il faut régénérer les clés. Ensuite : déployer le correctif, valider le serveur local, redessiner le plan de la caméra boissons, et mesurer les produits et les sections. Merci, je suis prêt pour vos questions.");
}

(async () => {
  await pres.writeFile({ fileName: OUT });
  await applyTheme(OUT, THEME);
  console.log("written", OUT);
})();
