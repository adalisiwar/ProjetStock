📌 Texte متماسك لREADME (Model 3 – Empty Space)
🧩 Modèle 3 : Détection des espaces vides

Pour ce modèle, l’objectif était d’identifier automatiquement les zones vides dans les étagères afin d’optimiser la gestion du stock.

🔹 Dataset

Collecté à partir de plusieurs sources, y compris des images fournies par la startup.

Les annotations ont été réalisées avec Roboflow.

Export sous format YOLO (images + labels).

🔹 Entraînement

Le modèle a été entraîné avec YOLOv8s-seg.pt en utilisant les paramètres suivants :data="void space in shelf.v2i.yolov11/data.yaml",
epochs=100,
imgsz=640,
batch=8,
lr0=0.001,
weight_decay=0.001,
patience=30,
optimizer='Adam',
warmup_epochs=5,
hsv_h=0.015,
hsv_s=0.7,
hsv_v=0.4,
degrees=10,
scale=0.5,
shear=2.0,
flipud=0.2,
fliplr=0.5,
mosaic=1.0,
mixup=0.1,
copy_paste=0.2

🔹 Résultats
Les performances après entraînement et évaluation :

Métrique	Bounding Box (B)	Mask (M)
Précision	~70%	~75%
Rappel	~70%	~70%
mAP50	~70%	~70%
mAP50-95	~40%	~37%
🔹 Inférence

Les résultats des prédictions sont disponibles dans le dossier images after prediction