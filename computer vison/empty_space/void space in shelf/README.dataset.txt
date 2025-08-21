Dataset – Empty (YOLO format)
 Structure du dataset

Le dataset Empty a été préparé au format YOLO pour la détection d’objets.
Toutes les images ont été annotées avec Roboflow et le dataset a été organisé en trois sous-dossiers : train, val et test.

La structure des dossiers est la suivante :

dataset/
│
├── train/
│   ├── images/   # 1204 images
│   └── labels/   # 1204 fichiers .txt
│
├── val/
│   ├── images/   # 221 images
│   └── labels/   # 221 fichiers .txt
│
└── test/
    ├── images/   # 64 images
    └── labels/   # 64 fichiers .txt


et fichier data.yaml 


conclusion : Le dataset Empty est prêt pour l’entraînement d’un modèle de détection d’objets.