# Sélection des modèles (sans réentraînement)

Toutes les mesures viennent du même code (`audit/scripts/eval_models.py`) : mAP COCO agnostique à la classe (pycocotools, maxDets 1000), seuil d'évaluation 0.01, latence CPU médiane et p95 sur 30 images après 3 images de chauffe, au seuil de déploiement. Le détail est dans `model_selection.csv` et les planches visuelles dans `audit/model_selection/`. Le contrôle de fuite train/test (`audit/scripts/leak_check.py`) combine le nom de source avant `_jpg.rf.` et un pHash ≤ 8 sur 4 rotations × miroir.

## Vides (`empty`) : RF-DETR-Seg-Medium `empty_11-1-3` (confirmé)

Test `void space in shelf v2`. Le contrôle a trouvé **4 fuites sur 69 images** ; les résultats ci-dessous portent sur les 65 images propres.

| Modèle | mAP50-95 masque | mAP50 masque | mAP50-95 box | CPU médiane |
|---|---:|---:|---:|---:|
| **RF-DETR 11-1-3** | **0.654** | **0.887** | **0.623** | 689 ms |
| YOLOv8s-seg `training_v2/v8s_640_baseline` | 0.578 | 0.818 | 0.597 | 166 ms |
| YOLO11s-seg `training_v2/y11s_640_ctx` | 0.570 | 0.800 | 0.582 | 149 ms |
| RF-DETR 11-1-2 (ancien backend) | 0.562 | 0.805 | 0.540 | 532 ms |
| YOLOv8s-seg `v5_retour_v8s` | 0.525 | 0.751 | 0.559 | 209 ms |

Sur les 69 images, mon code retrouve la référence annoncée (0.648 / 0.892, contre 0.650 / 0.892). Si la latence devient bloquante (plus de 0.5 s par image sur CPU), le repli est `v8s_640_baseline`. Il est meilleur que le « meilleur YOLO » cité jusqu'ici (0.547 / 0.753).

## Produits : `sku110k_yolov8m` (provisoire, mAP non mesurable)

Aucun jeu de test produit annoté n'est disponible localement : le mAP ne peut pas être mesuré à code égal.

| Modèle | CPU médiane | Détections médianes / image (69 images de rayon) | Contrôle visuel |
|---|---:|---:|---|
| `3_models/detect_product_empty_space` (YOLO11n, actuel) | 74 ms | 58 | Rate les produits isolés : 1 sur le rayon vide 962ebf89 (d'où « 1 product »), 33 sur la vue CCTV |
| **`product/sku110k_yolov8m_final`** | 350 ms | 88 | 6 sur 962ebf89, 88 sur la vue CCTV ; regroupe parfois les packs |

Recommandation : `sku110k_yolov8m`, pour son meilleur rappel. C'est le rappel qui compte ici, car les boîtes produits sont soustraites de la surface vide et servent au comptage par section. Son coût est d'environ 4,7× en latence. **À confirmer par un mAP** dès qu'un test produit est disponible : le test SKU-110K, ou le split test de `data2`.

## Étagères : garder `3_models/segment_shelf_rows` (provisoire), mais la construction des zones doit changer

Test `shelf segmentation v1i`. Le contrôle a trouvé **3 fuites sur 12 images** (photos consécutives) ; résultats sur les 9 images propres.

| Modèle | Ce qu'il segmente | mAP50-95 masque | CPU médiane | Hors domaine (nos images) |
|---|---|---:|---:|---|
| `segment_shelf_rows` (YOLO11n-seg, `row`) | bords et rails de prix | 0.00 (classe différente, non interprétable) | 79 ms | Bords nets sur rayons pleins (18 sur l'image boissons), partiels sur rayons vides (2 sur ~5), aucun sur la vue CCTV |
| `shelf/runs/segment/train` (YOLOv8n-seg, `shelf`) | surface d'un niveau | 0.706 (en domaine, même magasin) | 73 ms | **S'effondre sur rayons vides** (962ebf89) et sur la vue CCTV |

Je garde `segment_shelf_rows` parce que l'autre modèle échoue sur les rayons vides, c'est-à-dire précisément le cas utile. Aucun des deux n'est fiable seul :
- La vraie cause de « 1 seule *Shelf area* » est `_shelf_zones_from_rows`, qui convertit les bords en bandes horizontales à partir de leurs boîtes englobantes. Cela ne fonctionne pas en perspective. Il faut construire les zones à partir des polygones de bords (entre deux bords consécutifs), pas de leurs boîtes.
- Pour les caméras fixes, le chemin fiable reste `ShelfLayout`, avec **une zone par baie × niveau**.

Aucun jeu annoté en `row` n'est disponible : la qualité de ce modèle n'est pas mesurée.
