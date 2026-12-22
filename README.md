# Govee Plafonniers 0.2.0

Nouvelle intégration Home Assistant pour H60A4. Une entrée de configuration et une entité `light` par plafonnier. Aucun démarrage d’effet à l’installation ou au redémarrage.

La version 0.2.0 ajoute l’effet **Anneau palette · Pochette** et le service administrateur `govee_ceiling.start_palette_animation`. Une palette de 2 à 5 couleurs hexadécimales est répartie sur les 19 segments et glisse autour de l’anneau; le panneau reste sur la couleur normale capturée au lancement. Les deux effets tricolores existants sont conservés.

- Marche/arrêt, luminosité, couleur globale et température de blanc en mode normal : ces commandes sont déléguées à la lampe Govee Lights Local sélectionnée.
- En mode palette, les couleurs des segments sont celles fournies au service; elles ne nécessitent ni cloud Govee ni changement de l’entité source.
- Un effet tourne jusqu’à l’arrêt, le choix d’une couleur ou d’un autre effet. La luminosité peut être changée sans quitter l’effet. Pas de restauration automatique de l’état précédent. En cas d’arrêt inattendu le dernier motif peut rester affiché; imposer une couleur fixe depuis la lampe ou utiliser la commande Govee Lights Local.
- `govee_ceiling.start_synchronized` (administrateur) : sélectionner au moins deux entités de cette intégration et l’effet. Les flux démarrent sur une même horloge côté HA, mais l’affichage réel ne fait pas l’objet d’un accusé de réception.
- `govee_ceiling.start_palette_animation` (administrateur) : une ou plusieurs entités, 2–5 couleurs (`palette_hex`) et luminosité optionnelle. Les flux démarrent sur la même horloge HA.
- Le transport des effets fonctionne en UDP local, sans cloud ni dépendance envers le code de Govee Ring. Govee Lights Local reste requis pour le contrôle normal et l’état. Le mode effet est un état supposé. Ne pas lancer le pilote expérimental, un script Ring ou un effet Govee Home en même temps sur un appareil testé; ces commandes historiques ne partagent pas le verrou de la nouvelle intégration.

Exemple de service :

```yaml
action: govee_ceiling.start_palette_animation
data:
  entity_ids:
    - light.salon_govee_plafonnier_salon
  palette_hex:
    - "#D6CEC3"
    - "#999881"
    - "#2C7180"
  brightness: 51
```

Les couleurs de cet exemple sont illustratives. Pour les évolutions prévues — palettes par segment de l’anneau et du panneau, puis configuration graphique — voir la [roadmap](PLAN.md). Les tests utilisent Core 2026.12.2 isolé, des états source simulés et un échange UDP sur la boucle locale, sans contacter les plafonniers.
