# Surveillance du contrat électrique

Depuis la version 1.4.0, Legrand Energy compare les contrats électriques complets reçus lors du rafraîchissement horaire existant de l'API privée Home + Control, sans requête cloud supplémentaire. La première observation valide initialise silencieusement la référence. Un changement confirmé est mémorisé par logement et entrée d'intégration avant l'émission de l'événement `legrand_energy_contract_changed`. Le capteur Révision du contrat expose le dernier identifiant de changement et les anciennes/nouvelles valeurs. Un passage normal HP/HC ne modifie pas cet identifiant.

Le capteur Plages heures creuses représente les sept jours de la semaine (lundi en premier, 24:00 pour la fin de journée), selon le calendrier fourni par Home + Control. Il ne s'agit pas d'une lecture indépendante de Linky ou d'Enedis. Les contrats personnalisés peuvent nécessiter une mise à jour manuelle dans Home + Control. Les calendriers saisonniers et les dates d'effet futures ne sont pas établis.

## Configurer les notifications (facultatif)

1. Importez le [blueprint français](blueprints/contract_monitoring_fr.yaml) depuis Paramètres → Automatisations et scènes → Blueprints → Importer un blueprint. La [version anglaise](blueprints/contract_monitoring.yaml) est également disponible.
2. Créez un assistant Texte dédié depuis Paramètres → Appareils et services → Entrées (Helpers). Longueur maximale : au moins 32 caractères. Ne configurez pas de valeur initiale, afin que HA restaure la dernière valeur. Si aucune valeur valide n'est disponible, affectez une seule fois `initial` via Outils de développement → Actions, avec `input_text.set_value`.
3. Créez une automatisation depuis le blueprint et sélectionnez le capteur Révision du contrat de l'EcoMeter et l'assistant Texte dédié.
4. Activez les notifications persistantes Home Assistant et/ou les notifications mobiles ou actions personnalisées.
5. Pour Companion, ajoutez l'action de notification de votre téléphone, avec `{{ contract_title }}` comme titre et `{{ contract_message }}` comme message. Ajoutez d'autres actions si plusieurs téléphones doivent être notifiés.

Le blueprint compare le dernier changement au helper au démarrage, à chaque changement d'état et toutes les cinq minutes, localement. Il mémorise le changement après succès des actions. Les notifications persistantes utilisent un identifiant déterministe ; une interruption entre l'envoi et la mémorisation peut entraîner un nouvel envoi mobile. Plusieurs changements intermédiaires peuvent être manqués lorsque l'automatisation est désactivée.

### Aperçu du blueprint français

<p align="center"><a href="contract-blueprint-fr.png"><img src="contract-blueprint-fr.png" alt="Champs de configuration du blueprint français" width="360"></a></p>

*Aperçu reconstitué à partir de captures de l'éditeur mobile. Sélectionnez votre capteur et votre helper avant d'enregistrer.*

## Questions fréquentes

**Le blueprint est-il obligatoire ?** Non. Les capteurs et la carte fonctionnent sans automatisation. La surveillance native reste active. La première observation est silencieuse et les passages HP/HC ne sont pas des modifications du contrat.

**Les horaires diffèrent de Linky ou d'Enedis ?** Vérifiez d'abord le contrat dans Home + Control. Legrand Energy restitue le calendrier reçu, sans lecture indépendante du compteur ou du distributeur. Une modification côté fournisseur ne peut être détectée qu'après réception d'un contrat complet modifié ; le rafraîchissement normal est horaire. La gestion de calendriers saisonniers et de dates d'effet futures n'est pas vérifiée.

**La révision reste à `initial` ?** La référence est établie, sans changement ultérieur détecté. Une réponse incomplète ou une erreur temporaire ne doit pas générer de révision. Consultez le statut de la réponse et la dernière vérification du capteur.

**Je ne reçois pas de notification ?** Vérifiez l'activation de l'automatisation, le capteur du bon EcoMeter, le helper et les canaux choisis. Exécuter les actions en l'absence de changement non acquitté ne doit rien envoyer. Pour tester uniquement la livraison, envoyez un message explicitement marqué TEST depuis Outils de développement → Actions, sans toucher au contrat, à la révision ni au helper. Un appel de service réussi ne garantit pas la réception sur le téléphone. Ne réinitialisez pas le helper pour provoquer une notification.

**Comment changer de langue ?** Importez l'autre version et changez le blueprint de l'automatisation existante en conservant le capteur, le helper et les actions. Si le sélecteur n'est pas proposé dans l'éditeur, modifiez uniquement `use_blueprint.path` dans le YAML de l'automatisation. N'activez pas deux automatisations pour le même capteur et helper. Les mises à jour HACS ne remplacent pas automatiquement les blueprints importés : réimportez le YAML si nécessaire.

**Pourquoi certains coûts sont indisponibles après un changement ?** La date d'observation n'est pas la date d'effet officielle du fournisseur. Les mesures historiques ne sont pas recalculées avec le nouveau tarif. Les coûts et répartitions natifs sont utilisés lorsqu'ils sont complets ; sinon les calculs concernés peuvent être indisponibles. L'énergie native et l'historique Recorder sont préservés.

**Que joindre à une issue GitHub ?** Versions de HA, de l'intégration et de la carte, langue du blueprint, description et heure locale du problème, comparaison avec Home + Control et traces ou diagnostics anonymisés. Ne publiez aucun secret, identifiant de compte ou donnée personnelle.

## Périmètre de validation

Les tests automatisés couvrent la comparaison des contrats, la restauration après redémarrage, les réponses incomplètes, la préservation des mesures historiques et les deux blueprints. Chez le mainteneur, la bêta 2 a chargé correctement après redémarrage, avec référence et helper conservés, tarif HC affiché et absence d'alerte au démarrage et lors des contrôles périodiques. Les deux canaux de notification ont accepté un message simulé, sans modification réelle du contrat. Le mainteneur a confirmé que le test de notification était OK. Ce test de livraison ne constitue pas un changement réel du contrat. Un changement réel de contrat, une transition tarifaire hors redémarrage et les calendriers saisonniers restent à vérifier indépendamment.

[English guide](contract-monitoring.md).
