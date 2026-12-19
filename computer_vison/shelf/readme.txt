Détection et Segmentation des Rayons (Shelf Detection) : 

📌 Description

Cette partie du projet se concentre sur la segmentation des rayons (shelves) à partir d’images de magasins.
Le modèle utilisé est YOLOv8n-seg, permettant de détecter et segmenter automatiquement les emplacements des rayons.


📂 Dataset

Source : Roboflow (dataset exporté en format YOLO)

Préparation :

Téléchargement du dataset au format YOLO depuis Roboflow

Vérification de la cohérence entre les images et leurs annotations

Dataset prêt à être utilisé directement pour l’entraînement

Structure du dataset (format YOLO) :

 dataset_shelf/
├── train/
│   ├── images/
│   └── labels/
├── val/
│   ├── images/
│   └── labels/
└── test/
    ├── images/
    └── labels/
⚙️ Entraînement

Modèle pré-entraîné utilisé : yolov8n-seg.pt

Paramètres principaux (par défaut de YOLOv8, sauf modification) :

Taille d’image : 640

Batch size : 16

Nombre d’époques : 100

Optimisation sur GPU (device=0)

📊 Résultats du modèle (Shelf Segmentation)

Précision (B) : ~97%

Rappel (B) : ~94%

mAP50 (B) : ~97%

mAP50-95 (B) : ~85%

Précision (M) : ~97%

Rappel (M) : ~93%

mAP50 (M) : ~96%

mAP50-95 (M) : ~78%

(B = bounding boxes, M = masks pour segmentation)


🔎 Inférence

Après l’entraînement, des inférences ont été réalisées.
Les résultats (images avec rayons détectés et segmentés) sont enregistrés dans : predict/