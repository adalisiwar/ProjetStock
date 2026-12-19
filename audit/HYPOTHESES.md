# Hypothèses et points non vérifiés

## Vérifié
- Écart 26 → 16 reproduit sur l'image `962ebf89…` avec le vrai code du backend (prédictions RF-DETR locales rejouées) ; après correctif, 16 polygones (test de non-régression `test_regression_dashboard_image_gives_one_polygon_per_gap`).
- Les poids `11-1-2` et `11-1-3` diffèrent (fichiers ONNX différents, dataset Roboflow v2 contre v3).
- Le `.env` force `ROBOFLOW_EMPTY_MODEL_ID` sur 11-1-2 : observé par le comportement des tests, sans lire le fichier.
- Alerte du 14/11 : noms et % reproduits à partir de la base et du layout enregistrés.
- 55 tests backend OK ; `makemigrations --check` OK ; `tsc --noEmit` frontend OK.

## Hypothèses (à confirmer)
1. **API hébergée et inférence locale donnent le même résultat** pour un même modèle et un même seuil. La reproduction utilise l'inférence locale ; je n'ai pas appelé `detect.roboflow.com`, faute de clé dans l'environnement. Le nombre 26 correspond exactement à ce que montrait le tableau de bord, ce qui va dans ce sens.
2. **Seuil appliqué au taux arrondi** : 19.5 % s'affiche « 20 % » et déclenche l'alerte. Choisi pour que le message ne montre jamais « 20 % » sans alerte. Si la règle du CEO est « strictement ≥ 20.0 % brut », il suffit de changer `_section_severity`.
3. **Une seule gravité** (`alert` à partir de 20 %, sinon rien). La règle ne mentionne pas de second niveau. L'ancienne gravité `warning` n'est plus produite, mais elle reste dans le modèle et dans l'UI pour l'historique.
4. **Repli sur la boîte englobante** pour une détection confiante dont le masque est inutilisable : la boîte surestime la surface vide. J'ai préféré surestimer et signaler plutôt que perdre la détection. Une détection sans masque ni boîte exploitables est écartée, mais journalisée et comptée dans `emptyModel.invalid_masks`. Je n'ai observé aucun cas réel sur les images testées : le comportement n'est couvert que par des tests unitaires.
5. **Simplification d'affichage** (tolérance de 1 pixel du masque 432 px, écart de surface ≤ 5 %, sinon on garde le contour brut). La surface utilisée pour le % est calculée sur le contour non simplifié.
6. **Migration 0011** : seule une config encore à l'ancien défaut exact (0.1) passe à 0.5 ; une valeur réglée par un opérateur est conservée. La migration n'est **pas appliquée** à `db.sqlite3` : à lancer avec `manage.py migrate`.
7. **Dédoublonnage à IoU 0.7** : valeur usuelle, non optimisée. Aucun doublon sur l'image de référence.

## Non vérifié / bloqué
- **Mode serveur (`ROBOFLOW_EMPTY_BACKEND=server`, ou `auto` avec `ROBOFLOW_INFERENCE_SERVER_URL`)** : il appelle `POST {url}/infer/instance_segmentation` (l'API v1 du serveur d'inférence, celle qu'utilise `inference_sdk.infer`). Il n'est couvert que par des tests simulés : Docker Desktop n'était pas démarré, aucun serveur n'a donc répondu sur 9001. Je n'ai pas vérifié si le serveur exige la clé en en-tête (`api_key_transport="header"`) : elle est envoyée dans le corps JSON.
- **Le workflow Roboflow `…-logic` n'est pas utilisé** : les chiffres de référence viennent du modèle seul, et le contenu du « logic » est inconnu.
- **`inference` n'est pas installé dans le venv du backend.** Avec `ROBOFLOW_EMPTY_BACKEND=auto` (défaut), le backend se replie sur l'API hébergée avec le modèle 11-1-3 (clé requise). L'inférence locale demande d'installer `inference` (lourd : onnxruntime, transformers…) : **non fait, en attente de ton accord**. Il est déjà présent dans le `.venv` racine ; le modèle 11-1-3 est en cache dans `C:\tmp\cache` et se charge hors ligne en environ 50 s au premier appel.
- **mAP produits impossible pour l'instant** : aucun jeu de test produit annoté sur le disque (SKU-110K test absent, dataset `data2` du modèle `3_models` resté sur la machine GPU). Seuls la latence CPU et un contrôle visuel ont été faits.
- **Étagères** : le seul jeu annoté (`shelf segmentation.v1i`, 12 images, dont 3 fuites) annote des *niveaux* (`shelf`), alors que le modèle déployé segmente des *bords* (`row`). Son mAP n'y est pas interprétable. Aucun jeu annoté en `row` disponible.
- **Fuite du test de référence des vides** : 4 des 69 images du test `void space in shelf v2` ont la même photo source qu'une image de train, ou sont des photos consécutives (`leak_void_space_in_shelf_v2.csv`). Les chiffres sont donc recalculés aussi sur les 65 images propres. On ne sait pas si le train Roboflow du RF-DETR (dataset v3) contient ces images de test : l'export Roboflow n'a pas été comparé.
- Écart de version : Ultralytics 8.3.177 dans le backend contre 8.4.161 pour l'évaluation ; les nombres de détections sont identiques sur l'image rejouée, mais ce n'est pas vérifié au-delà.
- Les zones du layout de l'image boissons ont été renommées après l'alerte du 14/11 ; on suppose que la géométrie, elle, n'a pas changé (les % rejoués correspondent à 1 point près).
- Le `.env` n'a pas été lu (refusé) : son contenu exact (quelles clés) n'est pas vérifié.
