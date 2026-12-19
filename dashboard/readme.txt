Visshop AI — Dashboard (Frontend)

**Objectif**

Interface simple pour :

1-Analyser une image d’étagère via le backend.

2-Afficher l’image annotée et des KPI (étagères, produits, % rempli, % vide).

2-Suivre l’état par étagère (graphique + tableau).

4-Gérer l’historique des alertes et régler les paramètres.

**Technologies utilisées**

1-Frontend :

React + Vite + TypeScript

Recharts (graphiques)

axios (requêtes HTTP)

lucide-react (icônes UI)

2-Backend (attendu par le frontend) :

Django

Django REST Framework (API)

django-cors-headers

(optionnel) python-dotenv

***Ce que le dashboard fournit***

Upload d’une image → appel /analyse/.

Affichage de l’image annotée renvoyée par le backend.

KPI : total étagères, total produits, % Rempli, % Vide.

Graphique empilé Rempli/Vide par étagère.

Tableau par étagère (ID, produits, % vide, statut).

Panneau Alerts : lister, marquer lu, supprimer, clear.

Panneau Settings : seuils (warning/alert), rétention (jours), confiances (empty/product/shelf), options de dessin, nom & timezone.

***Dépendances***

Frontend (npm) : react, vite, typescript, recharts, axios, lucide-react
Backend (pip) : Django, djangorestframework, django-cors-headers (et python-dotenv si besoin)

Usage / Mode d’emploi
1) Backend

Exposer l’API sur http://localhost:8000/api/

Endpoints minimum :

POST /api/analyse/ (multipart: file=@image.jpg) → renvoie image_url, stats, shelves, alerts

GET /api/settings/ et PUT /api/settings/

GET /api/alerts/, POST /api/alerts/mark_all, POST /api/alerts/mark {id}, DELETE /api/alerts/<id>, DELETE /api/alerts/

2) Frontend

Créer frontend/.env :

VITE_API_BASE=http://localhost:8000


Installer & lancer :

cd "C:\Users\siwar\Desktop\ProjetStock\dashboard\dashboard-visshop\vishop_backend"
.\venv\Scripts\Activate.ps1
python manage.py migrate
python manage.py runserver 8000


cd "C:\Users\siwar\Desktop\ProjetStock\dashboard\dashboard-visshop\vishop-frontend"
npm run dev

