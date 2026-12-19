# Modèles de VisShop AI

Ce dossier contient tous les modèles dont l'application a besoin. Les fichiers `.pt` ne sont pas versionnés dans git (`*.pt` est dans `.gitignore`) : il faut transmettre ce dossier entier, à côté du code.

| Fichier | Rôle | Utilisé par (`dashboard/views.py`) |
|---|---|---|
| `empty_yolo11s-seg_640_v7.pt` | Espaces vides (segmentation, classe `empty`), YOLO11s-seg entraîné en local sur le dataset v7, 640 px, seuil 0.5 | `EMPTY_YOLO_MODEL_PATH` (détecteur par défaut) |
| `empty_yolo11s-seg_640_v7.json` | Fiche du modèle précédent : entraînement et métriques (F1 ≈ 80 % sur le test propre) | documentation seulement, non lu par le code |
| `detect_products_sku110k_yolov8m.pt` | Produits (détection), YOLOv8m entraîné sur SKU-110K | `PRODUCT_MODEL_PATH` |
| `detect_product_empty_space.pt` | Ancien détecteur de produits (YOLO11n), plus rapide mais avec un moins bon rappel | `LEGACY_PRODUCT_MODEL_PATH` (secours si le précédent manque) |
| `segment_shelf_rows.pt` | Bords et rails d'étagères (segmentation, classe `row`), YOLO11n-seg | `SHELF_MODEL_PATH` |

## Installation

- **Emplacement par défaut** : `computer_vison/3_models/`, à la racine du projet. Aucun réglage n'est nécessaire.
- **Autre emplacement** : ajouter dans `dashboard/dashboard-visshop/vishop_backend/.env` la ligne suivante, puis redémarrer Django :

  ```
  VISSHOP_MODELS_DIR=D:/chemin/vers/3_models
  ```

## Origine des modèles

- **Espaces vides** : notebook `computer_vison/empty_space/training_v3/train_local_empty_seg.ipynb`.
- **Produits** : copie de `computer_vison/product/sku110k_yolov8m_final/weights/best.pt`, entraîné avec `computer_vison/product/train.py`.
- **Choix des modèles produits et étagères** : `audit/MODEL_SELECTION.md`.

Le mode Roboflow (`EMPTY_DETECTOR=roboflow`) n'utilise aucun fichier de ce dossier : le modèle RF-DETR est appelé par son identifiant Roboflow.
