# Govee Plafonniers — roadmap

## État actuel — 0.2.0

L’intégration sait lancer une animation de palette sur l’anneau : une liste de **2 à 5 couleurs** est répartie et animée sur ses **19 segments**. Le service peut démarrer plusieurs plafonniers sur une phase commune. Le panneau reste sur la couleur normale capturée au lancement.

La palette n’est pas encore configurable segment par segment, le panneau ne reçoit pas de palette animée et la configuration de l’animation n’a pas encore d’interface dédiée dans l’intégration.

## Étapes prévues

### 1. Palette animée configurable pour l’anneau

Généraliser l’action de palette afin qu’elle accepte jusqu’à **19 couleurs/positions**, pour définir le motif de l’anneau segment par segment, puis l’animer.

**À préciser avant l’implémentation :** le comportement lorsque la liste contient moins de 19 couleurs (répéter la palette, laisser des segments neutres, ou autre règle).

**Validation attendue :** validation des limites et des couleurs; correspondance vérifiée entre les positions demandées et les 19 segments; animation et phase commune testées par UDP loopback, sans plafonnier physique.

### 2. Palette animée configurable pour le panneau

Ajouter le même principe au panneau, avec des couleurs assignables sur **jusqu’à 16 positions**. Cette étape doit laisser l’animation de l’anneau de l’étape 1 indépendante et disponible.

**À préciser avant l’implémentation :** disposition des 16 zones, ainsi que le comportement d’une liste plus courte.

**Validation attendue :** validation jusqu’à 16 positions; tests des trames et du motif du panneau par UDP loopback; aucun changement au mode normal du panneau.

### 3. Animation combinée anneau + panneau

Permettre à une même action de démarrer simultanément les motifs de l’anneau (jusqu’à 19 positions) et du panneau (jusqu’à 16 positions), avec une phase commune. La commande doit rester distincte des modes anneau seul et panneau seul.

**Validation attendue :** tests des trois modes (anneau, panneau, combiné), du démarrage synchronisé sur les deux plafonniers, de l’arrêt et de l’absence de conflit entre segments.

### 4. Configuration graphique dans l’intégration

Ajouter une interface de configuration dans l’intégration pour définir et conserver les options d’animation, plutôt que de devoir construire manuellement les données de l’action.

**Pistes à arbitrer pendant la conception :** sélection du mode (anneau, panneau ou combiné), choix des couleurs/positions, cadence et luminosité; édition et validation adaptées à la limite du matériel.

**Règle de sécurité :** enregistrer ou modifier une configuration graphique ne doit pas démarrer un effet sur un plafonnier. Le démarrage restera une action explicite.

## Principes communs

- Conserver le fonctionnement local UDP et les commandes normales déléguées à Govee Lights Local.
- Garder les effets tricolores existants, sauf décision explicite de remplacement.
- Tester d’abord les trames, limites, cadence et synchronisation hors matériel; vérifier ensuite sur les plafonniers avec accord explicite.
- Versionner les changements et documenter les compatibilités et les possibilités de retour arrière.
