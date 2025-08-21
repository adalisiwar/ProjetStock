##### Visshop AI — Dashboard (Frontend)

##### 

##### \*\*Objectif\*\*

##### 

##### Interface simple pour :

##### 

##### 1-Analyser une image d’étagère via le backend.

##### 

##### 2-Afficher l’image annotée et des KPI (étagères, produits, % rempli, % vide).

##### 

##### 2-Suivre l’état par étagère (graphique + tableau).

##### 

##### 4-Gérer l’historique des alertes et régler les paramètres.

##### 

##### \*\*Technologies utilisées\*\*

##### 

##### 1-Frontend :

##### 

##### React + Vite + TypeScript

##### 

##### Recharts (graphiques)

##### 

##### axios (requêtes HTTP)

##### 

##### lucide-react (icônes UI)

##### 

##### 2-Backend (attendu par le frontend) :

##### 

##### Django

##### 

##### Django REST Framework (API)

##### 

##### django-cors-headers

##### 

##### (optionnel) python-dotenv

##### 

##### \*\*\*Ce que le dashboard fournit\*\*\*

##### 

##### Upload d’une image → appel /analyse/.

##### 

##### Affichage de l’image annotée renvoyée par le backend.

##### 

##### KPI : total étagères, total produits, % Rempli, % Vide.

##### 

##### Graphique empilé Rempli/Vide par étagère.

##### 

##### Tableau par étagère (ID, produits, % vide, statut).

##### 

##### Panneau Alerts : lister, marquer lu, supprimer, clear.

##### 

##### Panneau Settings : seuils (warning/alert), rétention (jours), confiances (empty/product/shelf), options de dessin, nom \& timezone.

##### 

##### \*\*\*Dépendances\*\*\*

##### 

##### Frontend (npm) : react, vite, typescript, recharts, axios, lucide-react

##### Backend (pip) : Django, djangorestframework, django-cors-headers (et python-dotenv si besoin)

##### 

##### Usage / Mode d’emploi

##### 1\) Backend

##### 

##### Exposer l’API sur http://localhost:8000/api/

##### 

##### Endpoints minimum :

##### 

##### POST /api/analyse/ (multipart: file=@image.jpg) → renvoie image\_url, stats, shelves, alerts

##### 

##### GET /api/settings/ et PUT /api/settings/

##### 

##### GET /api/alerts/, POST /api/alerts/mark\_all, POST /api/alerts/mark {id}, DELETE /api/alerts/<id>, DELETE /api/alerts/

##### 

##### 2\) Frontend

##### 

##### Créer frontend/.env :

##### 

##### VITE\_API\_BASE=http://localhost:8000

##### 

##### 

##### Installer \& lancer :

##### 

##### cd frontend

##### npm install

##### npm run dev

##### \# http://localhost:5173

##### 

##### 

##### 🔔 Configuration des alertes Telegram : 

##### Pour recevoir les alertes directement dans Telegram, il faut créer un bot et configurer son accès :

##### 

##### Créer un bot Telegram

##### 

##### Ouvrez Telegram et démarrez une conversation avec @BotFather

##### .

##### 

##### Tapez la commande /newbot.

##### 

##### Donnez un nom et un identifiant à votre bot.

##### 

##### BotFather vous fournira un BOT\_TOKEN (exemple : 123456:ABC-...). Conservez-le précieusement.

##### 

##### Obtenir le CHAT\_ID

##### 

##### Envoyez un premier message à votre nouveau bot.

##### 

##### Dans votre navigateur, ouvrez l’URL :

##### 

##### https://api.telegram.org/bot<VOTRE\_BOT\_TOKEN>/getUpdates

##### 

##### 

##### Dans la réponse JSON, cherchez la valeur chat.id. C’est votre CHAT\_ID.

##### 

##### (Astuce : si vous ajoutez le bot dans un groupe, le chat.id correspondra à celui du groupe.)

##### 

##### Configurer le fichier .env

##### Ajoutez les variables suivantes :

##### 

##### TELEGRAM\_BOT\_TOKEN=VotreTokenIci

##### TELEGRAM\_CHAT\_ID=VotreChatIdIci

##### 

##### 

##### Redémarrer l’application

##### Après avoir mis à jour le .env, relancez le serveur Django.

##### Désormais, chaque alerte sera envoyée automatiquement sur le compte ou le groupe Telegram configuré.

