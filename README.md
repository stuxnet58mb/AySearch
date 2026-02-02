# Telegram fournisseurs → JSON → Discord

Ce projet exporte les messages Telegram (avec votre compte utilisateur), écrit un fichier JSON, puis filtre et envoie des embeds Discord.

## 1) Prérequis
- Python 3.10+
- API Telegram: https://my.telegram.org/apps

## 2) Installation
```
pip install -r requirements.txt
```

## 2.1) Application AySearch (interface sombre)
```
python aysearch_app.py
```
- Configurez vos paramètres dans l’onglet Paramètres.
- Lancez le script depuis le bouton Lancer.
- La console intégrée affiche tous les logs.

### Build Windows (.exe)
```
./build_aysearch.ps1
```
Résultat: `dist/AySearch/AySearch.exe`

## 2.2) Lancer via commande admin (bot)
Permet à un admin du canal de lancer le script avec une commande, et supprime le message de commande.

1) Configurez dans `.env` :
- `BOT_COMMAND` (ex: /run)
- `BOT_COMMAND_CHAT` (ex: @aysearch ou ID du canal)
- `BOT_ADMIN_IDS` (IDs Telegram séparés par virgule)

2) Lancez le runner :
```
python bot_command_runner.py
```

## 3) Variables d’environnement
- `TG_API_ID` et `TG_API_HASH` (obligatoire)
- `TG_SESSION` (optionnel)
- `TG_BOT_TOKEN` et `TG_TARGET_CHAT` (obligatoire pour l’envoi)
- `MAX_MESSAGES_PER_CHAT` (optionnel, défaut 200)
- `INCLUDE_CHATS` (optionnel, liste de noms séparés par virgule)
- `EXCLUDE_CHATS` (optionnel)
- `MIN_KEYWORDS_HIT` (optionnel, défaut 2)
- `DRY_RUN` (optionnel, true/false)
- `USE_AI_FILTER` (true/false)
- `PREDICT_THRESHOLD` (0-1)
- `VALID_PER_CHAT` (nombre d’envois valides par canal)
- `DUPLICATE_WINDOW_DAYS` (anti-dup en jours)

## 4) Export Telegram → JSON
```
python export_telegram.py
```
Sortie: `data/telegram_export.json` et les médias dans `data/media/`.

## 5) Filtrer + Envoyer vers Telegram
```
python filter_and_send.py
```

## 6) Mode "Buy!" (un seul lien + tracking)
Objectif: dans le message Telegram, afficher **un seul lien** `Buy!` qui ouvre une page (Render / Netlify-like) avec **tous les liens de vente** + **compteur de clics** par article.

### 6.1) Lancer le hub en local
1) Dans `.env`:
- `LANDING_BASE_URL=http://localhost:8000/`
- `TRACKING_DB_FILE=data/sent_items.db` (doit correspondre à `SENT_DB_FILE` si vous utilisez `stream_and_send.py`)

2) Lancer le serveur:
```
python -m uvicorn webapp.app:app --host 0.0.0.0 --port 8000
```

### 6.2) Ce que fait le hub
- `/a/{article_id}`: page article avec `SOURCE = ...`, les liens, et une section **More from this source**.
- `/r/{article_id}?u=...`: redirect tracké (compte les clics).

### 6.4) Déployer le hub sur Render (recommandé)
Le fichier [render.yaml](render.yaml) est prêt pour déployer le hub FastAPI.

Étapes rapides:
1) Pousse le repo sur GitHub.
2) Va sur Render → **New** → **Blueprint** → sélectionne le repo.
3) Render va créer le service **aysearch-buy-hub**.

Après déploiement, le lien public Render sera automatiquement utilisé pour `Buy!` via `PUBLIC_BASE_URL`.

### 6.5) Synchroniser les articles vers Render (évite le "Not Found")
Le bot doit pousser les articles au hub Render pour que `/id/choose` existe.

Dans `.env` (sur ta machine qui tourne le bot):
```
HUB_API_URL=https://aysearch-buy-hub.onrender.com
HUB_API_TOKEN=change-me
```

Dans Render (dashboard → Environment):
```
HUB_API_TOKEN=change-me
```

> Note: Render héberge uniquement le hub web. Le script Telegram reste sur ta machine (ou un VPS).

### 6.3) Génération de liens agents (optionnel)
Si un lien Weidian est détecté, le hub essaie de générer des liens type `cnfans`, `acbuy`, `kakobuy`, etc. via:
- `CNFANS_REF`, `ACBUY_U`, `KAKOBUY_AFF`, `OOPBUY_INVITE`, `MULEBUY_REF`

## Notes
- Ce script utilise **votre compte Telegram** (pas un bot), donc il peut lire vos canaux si vous y êtes membre.
- Respectez les CGU Telegram et la confidentialité des canaux.
- Ajustez `KEYWORDS`, `PRICE_REGEX`, `SUPPLIER_LINK_REGEX` dans filter_and_send.py selon vos messages.
# AySearch2
