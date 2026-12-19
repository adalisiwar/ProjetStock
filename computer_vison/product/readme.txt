Détection de Produits avec YOLOv8
📌 Description

Cette partie  implémente un modèle de détection d’objets pour détecter  les produits dans des images.
Le modèle est basé sur YOLOv8m et a été entraîné sur un dataset prétraité provenant de Kaggle.

📂 Dataset

Source : SKU110K Annotations - Kaggle

Nettoyage effectué :

Suppression des images corrompues et floues

Vérification des correspondances image/label

Structure (format YOLO) :


dataset/
├── train/
│   ├── images/    # 5021 images
│   └── labels/    # 5021 labels
├── val/
│   ├── images/    # 366 images
│   └── labels/    # 366 labels
└── test/
    ├── images/    # 1771 images
    └── labels/    # 1771 labels

⚙️ Entraînement

Modèle utilisé : yolov8m.pt

Hyperparamètres :

imgsz = 640

batch = 12

epochs = 100

lr0 = 0.0005

device = 0 (GPU)


📊 Résultats (évaluation)
| Métrique   | Valeur  |
| ---------- | ------- |
| Précision  | **97%** |
| Rappel     | **94%** |
| mAP\@50    | **92%** |
| mAP\@50-95 | **70%** |


Les résultats démontrent une performance robuste du modèle pour la détection de produits.

🔎 Inférence : Les images après prédiction sont sauvegardées dans :image_after_prediction/


🚀 Comment exécuter le projet

1-Créer et activer un environnement virtuel : python -m venv ai-env , ai-env\Scripts\activate 
2-Installer les dépendances : pip install -r requirements.txt
3-Lancer l’entraînement
4-Exécuter une inférence
