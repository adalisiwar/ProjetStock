# Audit du pipeline de détection (VisShop AI)

Date : 28/11/2026 · Branche : `audit/empty-pipeline-fix` (rien n'est commité, aucun fichier supprimé).
Code audité : `dashboard/dashboard-visshop/vishop_backend/dashboard/views.py` (arbre de travail, non commité) et, pour l'alerte du 14/11, le `views.py` du commit `a1f11c9`.

## 1. Où chaque modèle est chargé et appelé

| Étape | Modèle effectivement utilisé | Chargement / appel | Confiance | NMS | Taille d'entrée | Post-traitement |
|---|---|---|---|---|---|---|
| **Vides** (`empty`), avant correctif | RF-DETR-Seg-Medium **`crab-ceebx/empty_11-1-2-rfdetr-seg-medium-t1`**. Défaut codé en dur **et** forcé par `ROBOFLOW_EMPTY_MODEL_ID` dans `.env`. | `_infer_empty_space` : `requests.post("https://detect.roboflow.com/{model_id}")` (API hébergée, pas `get_model`) | `SiteConfig.empty_conf` = **0.10** en base, envoyé à l'API sous la forme `confidence=10` | Aucun (RF-DETR est sans NMS, pas de dédoublonnage côté backend) | 432×432, mode « Stretch to » (`environment.json` du modèle) | Points Roboflow bruts (le plus grand contour du masque), 132 à 493 sommets ; `make_valid` utilisé seulement pour la surface ; pas de surface minimale, pas de dédoublonnage, pas de simplification ; une prédiction sans polygone lève une exception et fait échouer toute l'analyse (HTTP 500) |
| **Vides**, après correctif | RF-DETR-Seg-Medium **`empty_11-1-3`** (référence) | `inference.get_model` en local (poids lus dans `MODEL_CACHE_DIR`), puis repli sur l'API hébergée **avec le même modèle** si `inference` est absent (`ROBOFLOW_EMPTY_BACKEND=auto\|local\|http`) | **0.50** (défaut du modèle + migration 0011) | Dédoublonnage : IoU polygone ≥ 0.7, on garde le plus confiant | 432×432 (inchangé) | Un polygone par détection ; surface < **0.002** × image supprimée ; contour simplifié pour l'affichage (≈ 1 pixel du masque, écart de surface ≤ 5 %) ; masque invalide d'une détection confiante remplacé par sa boîte, signalé (`maskStatus="bbox_fallback"`, log, `emptyModel.invalid_masks`) et dessiné en jaune |
| **Rangées d'étagère** | `computer_vison/3_models/segment_shelf_rows.pt` (YOLO11n-seg, classe `row` = bord ou rail de prix) | `_get_shelf_model()` → `YOLO(..., task="segment").predict(image, conf=…)` | `SiteConfig.shelf_conf` = 0.10 | Ultralytics par défaut (IoU 0.7) | 640 (letterbox, défaut Ultralytics) | `_shelf_zones_from_rows` : dédoublonne les rangées (≥ 80 % de recouvrement), puis construit des **bandes horizontales pleine largeur** entre les *boîtes englobantes* des rangées successives |
| **Zones nommées** (alternative) | `ShelfLayout` dessiné à la main dans l'UI (polygones normalisés + nom libre) | Utilisé si `shelf_layout_id` est envoyé (l'UI l'envoie dès qu'un layout est sélectionné) ou si l'URL caméra correspond à un layout | – | – | – | Les zones remplacent les rangées ; le nom de la zone devient le nom de section dans l'alerte |
| **Produits** | `computer_vison/3_models/detect_product_empty_space.pt` (YOLO11n detect, classes `empty` + `product`, entraîné sur un dataset distant `data2` inconnu) | `_get_product_model()` → `predict(image, conf=…, classes=[product])` | `SiteConfig.product_conf` = 0.25 | Ultralytics par défaut (IoU 0.7) | 640 | Comptés par centroïde dans la zone ; leurs boîtes sont soustraites de la surface vide |
| **% de vide** | – | `_shelf_measurements`, `_empty_percent_for_zone` | – | – | – | `aire(∪(zone ∩ vides) − boîtes produits) / aire(zone) × 100`, arrondi à 2 décimales ; le % global vaut Σ vide / Σ zones |
| **Alerte**, commit `a1f11c9` (celle du 14/11) | – | boucle d'alerte dans `_analyze_single_frame` | – | – | – | `alert` si vide ≥ `alert_empty_pct` (60) **ou** produits ≤ `alert_min_products` (2) ; `warning` si vide ≥ `warn_empty_pct` (50) **ou** produits ≤ `warn_min_products` (10). Message `"<zone>: empty 53.3% \| 1 gap(s) \| products 12"` |
| **Alerte**, arbre de travail avant correctif | – | idem | – | – | – | Seuil unique 20 % sur la valeur brute, taux à 2 décimales, allée affichée seulement avec un layout |
| **Alerte**, après correctif | – | `_section_severity`, `_format_refill_alert_caption` | – | – | – | Taux arrondi à l'entier (demi vers le haut), qui sert **aussi** au seuil ; `alert` si ≥ 20 % ; seules les sections au-dessus du seuil ; légende `Store · Aisle` (Aisle: `not set` si inconnue) puis `Section <nom>: 23% empty` |
| **Envoi** | – | `send_telegram_photo_local` + webhook n8n (WhatsApp) | – | – | – | Photo = image d'origine + polygones de vide ; délai de 90 s par section |
| **Vidéo** | – | `analyze_live_stream` | – | – | – | 1 image toutes les 10 s, mise en correspondance des sections par IoU de boîte, médiane des % |

Versions : le venv du backend a `ultralytics 8.3.177`, sans `inference`. Le `.venv` à la racine a `ultralytics 8.4.161` et `inference 1.8.1`. Les modèles `3_models` ont été entraînés avec 8.4.x.

## 2. Reproduction de l'écart (26 contre 16 vides)

Image : `void space in shelf v2/test/images/962ebf89a614173023274d822ed2154e_jpg.rf.5314efc3….jpg`, 16 polygones de vérité terrain. C'est **exactement** l'image du dernier passage du tableau de bord : distance pHash 0 avec `media/processed/shelf_927866c9_pred.jpg`, alerte en base « Shelf 1 : 22.96 % » du 28/11.

Méthode : `audit/scripts/rfdetr_dump.py` produit, en local, les prédictions au format de l'API ; `audit/scripts/replay_backend.py` les rejoue dans le **vrai** `_analyze_single_frame`, avec l'appel HTTP simulé, `persist_alerts=False` et les médias dans un dossier temporaire.

| Configuration | Prédictions | Polygones dessinés | Minuscules (< 0.2 %) | Sommets (médiane / max) | Polygones auto-intersectants | Zones | Produits | % zone |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Backend actuel (11-1-2, conf 0.10) | **26** | 26 | 5 | 132 / 425 | 3 | 1 | 1 | 23.06 |
| 11-1-2, conf 0.50 | 15 | 15 | 0 | 154 / 425 | 1 | 1 | 1 | 22.75 |
| 11-1-3, conf 0.10 | 21 | 21 | 3 | 154 / 493 | 4 | 1 | 1 | 22.61 |
| Référence (11-1-3, conf 0.50) | **16** | 16 | 0 | 162 / 493 | 3 | 1 | 1 | 22.61 |
| **Après correctif** (11-1-3, 0.50, surface min., simplification) | 16 | **16** | 0 | **11 / 40** | **0** | 1 | 1 | 22.61 |

Images : `audit/repro/962ebf89/replay/*.jpg` (avant) et `audit/repro/962ebf89_after/replay/*.jpg` (après).

### Cause de l'écart

1. **Mauvais modèle.** Le backend appelle `empty_11-1-2` (dataset Roboflow v2, poids différents de 11-1-3). Le `.env` force aussi cette valeur via `ROBOFLOW_EMPTY_MODEL_ID` : changer le défaut du code ne suffit pas.
2. **Seuil 0.10 au lieu de 0.50.** `SiteConfig.empty_conf` vaut 0.1, l'ancien défaut. À ce seuil, 11 détections de plus passent, dont 5 minuscules (le « gribouillis » sur l'étagère du fond).
3. **Contours bruts.** Le masque 432×432 étiré est redimensionné à la taille de l'image et transformé en contour sans simplification : 130 à 490 sommets en escalier. Certains contours s'auto-intersectent, d'où l'aspect irrégulier et fragmenté. La page Roboflow, elle, dessine le masque.
4. **Pas de filtre de surface ni de dédoublonnage**, et une prédiction sans masque fait échouer toute l'analyse au lieu d'être signalée.

### « Une seule *Shelf area* » et « un seul *Product* »

- **Zones** : `segment_shelf_rows` trouve 2 bords (sur environ 5) à conf 0.1. `_shelf_zones_from_rows` raisonne en **boîtes englobantes horizontales** ; en perspective, la boîte d'un bord en diagonale couvre une large bande verticale, si bien que seule la bande au-dessus du premier bord reste (y = 0 à 180 px). Le « % Shelf 1 » porte donc sur le haut de l'image, pas sur un niveau d'étagère.
- **Produits** : le YOLO11n de `3_models` ne trouve qu'**un** produit sur cette image (le SKU-110K YOLOv8m en trouve 6). Son centroïde tombe hors de la zone, d'où « 0 produit » dans l'alerte.

Ces deux points ne sont **pas** corrigés par le patch (voir le rapport de sélection de modèles et les hypothèses).

## 3. Alerte Telegram incohérente (14/11 01:36)

Enregistrements en base (`dashboard_alert`), image `media/processed/shelf_d08833cc_*.jpg` (rayon boissons Pure Leaf / Gatorade / LaCroix) :

| Zone | % | produits | vides | gravité |
|---|---:|---:|---:|---|
| orange drinks | 53.3 | 12 | 1 | warning |
| drinks stack | 54.2 | 2 | 1 | **alert** |
| wine | 53.1 | 12 | 1 | warning |
| lemon juice | 49.5 | 12 | 1 | warning |

- **Origine des noms** : ce sont les noms **saisis à la main** dans le `ShelfLayout` « siwar 01-11/14 » (allée « Drinks aisle »), appliqués parce que l'UI envoie `shelf_layout_id`. Le layout a été renommé depuis (Orangina, Lemon juice, shelf 1…), mais les zones n'ont pas changé. Aucun nom n'est déduit de l'image.
- **Origine des % quasi identiques** : chaque zone du haut s'étend de x = 0.32 à 1.0. Elle couvre donc **deux baies** : la baie centrale entièrement vide et la baie Gatorade pleine (12 bouteilles). Chaque zone contient ainsi un vide (« 1 gap ») et 12 produits, pour environ 50 % de vide. Rejouée aujourd'hui, l'image redonne Orangina 51.2 %, Lemon juice 51.8 % et shelf 1 51.9 %, quel que soit le modèle de vide (`audit/repro/drinks_layout/layout_zones_overlay.jpg`). Le vrai taux est d'environ 100 % pour la baie centrale et 0 % pour la baie Gatorade.
- **Gravités incompatibles avec la règle des 20 %** : l'ancien code utilisait les seuils 50/60 % **ou** un nombre minimal de produits. « drinks stack » passe en `alert` uniquement parce qu'elle compte 2 produits (≤ 2).

Correctif (patch D) : gravité par section selon la règle des 20 % ; taux arrondi à l'entier, utilisé aussi pour le seuil ; seules les sections au-dessus du seuil ; magasin, allée et section toujours présents ; plus de produits ni de « gap » dans le message. **Reste à faire, côté données** : redessiner le layout avec **une zone par baie × niveau** et des noms de catégorie réels. Sinon, une section mêlant une baie vide et une baie pleine restera diluée à environ 50 %.

## 4. Sécurité

- `vishop_backend/.env` est **suivi par git** depuis le premier commit (`3cd18ff`, puis `6612c51`) malgré le `.gitignore`, et il est présent sur `origin/main` (GitHub). Je ne l'ai pas lu, mais il contient au moins `ROBOFLOW_EMPTY_MODEL_ID` et, d'après le code, sans doute `ROBOFLOW_API_KEY`, `TELEGRAM_BOT_TOKEN`, `N8N_WEBHOOK_SECRET`… À faire : régénérer les secrets qu'il contient, `git rm --cached` le fichier, et purger l'historique si le dépôt est ou a été public.
- La clé Roboflow exposée dans un notebook : je n'ai trouvé **aucune clé en clair** dans les `.py`/`.ipynb` actuels ni dans l'historique git de ces fichiers (recherche masquée). Le notebook actuel lit la clé sans l'afficher. La fuite signalée a donc dû se produire ailleurs (sortie de cellule effacée, copie, capture) : il faut **régénérer la clé** Roboflow quoi qu'il en soit.
- Le cache local `C:\tmp\cache\crab-ceebx\*\environment.json`, hors dépôt, contient des liens d'export de dataset Roboflow avec un paramètre `key=`. Ces fichiers ne doivent pas être copiés dans le dépôt.
