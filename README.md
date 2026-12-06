# AuxiliaireDeViePlanning

Synchronise les prestations de Famille Services (Ximi/Xelya) et d'Azaé avec
leurs agendas Google Calendar distincts. La commande récupère les plannings
mensuels, vérifie leur format, puis compare et réactualise les événements.

## Prérequis

- Python 3.11 ou plus récent
- `pass` et une clé GPG initialisée
- Un compte pour chaque planning sélectionné (Ximi ou compte usager Azaé)
- Un compte de service Google par planning avec l'API Google Calendar activée
- Chaque agenda partagé avec son compte de service en lui accordant le droit
  de modifier les événements

## Installation

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e '.[dev]'
```

La commande `planning-aux` est installée dans `.venv/bin/`.

### RPM et planification mensuelle

Le [guide RPM](docs/installation-rpm.md) explique comment construire le paquet
avec [le spec](packaging/planning-aux.spec), puis l'installer avec `dnf`.
Le RPM active pour le compte configuré un minuteur utilisateur systemd : le
dernier jour du mois à 18 h (Paris), il réactualise **tous les plannings du mois
suivant**, avec rattrapage après un arrêt.

Les secrets restent dans `pass`. L'exécution automatique exige un accès GPG
sans interaction ; une clé protégée non déverrouillée provoque une erreur
journalisée, sans affaiblir sa protection.

## Configuration des secrets

Initialiser `pass` si ce n'est pas déjà fait :

```bash
gpg --full-generate-key
pass init <identifiant-de-la-cle-gpg>
```

Enregistrer le mot de passe Ximi et le login dans des entrées séparées :

```bash
pass insert Service/FamilleService
pass insert Service/FamilleService/login
```

L'entrée du mot de passe doit commencer par le mot de passe lui-même.

Enregistrer également l'identifiant de l'agenda Google cible :

```bash
pass insert AuxiliaireDeViePlanning/calendar_id
```

Le compte de service doit avoir le droit de modifier les événements de cet
agenda. L'identifiant peut aussi être passé avec `--calendar-id`.

Pour Google Calendar, importer depuis le JSON du compte de service les champs
utilisés sous `AuxiliaireDeViePlanning/<nom-du-champ>` :

```text
type
private_key_id
private_key
client_email
client_id
token_uri
```

Chaque entrée contient la valeur correspondante ; `private_key` peut être
multiligne. Le programme lit ces entrées directement et ne recrée pas de JSON.
Ne versionnez jamais le JSON d'origine, une clé privée ou les exports de planning.

### Azaé

La connexion utilise [l'espace Azaé](https://extranet.a2micile.com/azae/login).
Stocker le mot de passe et le login dans des entrées séparées :

```bash
pass insert Service/Azae
pass insert Service/Azae/login
pass insert AuxiliaireDeViePlanning/DeuxiemeSociete/calendar_id
```

Les champs Google listés ci-dessus sont stockés pour Azaé sous
`AuxiliaireDeViePlanning/DeuxiemeSociete/<nom-du-champ>`. Cette branche est
indépendante de celle de Famille Services ; aucun déplacement des anciennes
entrées n'est nécessaire.

## Utilisation

Synchroniser **les deux plannings** pour le mois courant :

```bash
.venv/bin/planning-aux
```

Choisir un planning et un mois :

```bash
.venv/bin/planning-aux --planning azae --month 2026-12
.venv/bin/planning-aux --planning famille-service --month 2026-12
```

`--planning` accepte `tous`, `famille-service` ou `azae`. Le défaut est `tous`.
`--month AAAA-MM` s'applique à tous les plannings sélectionnés ; par défaut,
le mois courant en `Europe/Paris` est utilisé. Famille Services exige que le mois
soit proposé par son sélecteur ; Azaé utilise une requête mensuelle à son API.
Pour préciser un autre agenda ou un autre fichier de log :

```bash
.venv/bin/planning-aux \
  --planning azae \
  --month 2026-12 \
  --calendar-id <identifiant-agenda> \
  --log-file /chemin/vers/planning_aux.log
```

Sans `--calendar-id`, chaque identifiant est lu dans sa branche `pass`.
`--calendar-id` nécessite la sélection d'un seul planning : il ne change pas
le compte de service utilisé. Les deux sources ne peuvent pas partager le même
identifiant d'agenda.

Les rendez-vous sont créés aux heures du planning dans le fuseau
`Europe/Paris`. Le titre contient l'intervenant ; les prestations de doublure
sont marquées « Doublure ». Une prestation sans intervenant est affichée comme
« Prestation à pourvoir ».

La réactualisation compare la date, l'heure, la durée et l'intervenant : un
rendez-vous identique reste inchangé, un rendez-vous manquant est créé et un
rendez-vous absent du planning est supprimé. Un changement de créneau ou
d'intervenant entraîne donc une création et une suppression. Le marqueur
« Doublure » et l'identifiant Ximi ne font pas partie des critères d'égalité.

**Chaque agenda doit être réservé à la société correspondante** : les rendez-vous
du mois absents de son planning sont supprimés même s'ils ont été créés manuellement. Le
mois d'un rendez-vous est celui de son début en `Europe/Paris`. Les occurrences
récurrentes sont comparées individuellement.

Les rendez-vous Google doivent utiliser le format de titre décrit ci-dessus et
avoir des horaires précis. Si un titre ou un horaire ne peut pas être
interprété, ou si deux rendez-vous identiques sont trouvés d'un côté ou de
l'autre, la synchronisation s'arrête sans modification. Toutes les créations
sont effectuées avant les suppressions ; une erreur pendant les écritures peut
laisser une synchronisation partielle, à relancer après correction. La
suppression est refusée par Google si l'événement a changé depuis sa lecture.

Tous les plannings et agendas sélectionnés sont validés avant la première
écriture. Une erreur de lecture ou de format dans une source empêche donc les
modifications sur les deux agendas. Une erreur pendant les écritures peut
néanmoins laisser certains agendas déjà réactualisés.

Pour Azaé, les prestations annulées (`validated=true`, `effective=false`) sont
exclues du planning à synchroniser. Les prestations réalisées sont conservées.
Le compte usager à bénéficiaire unique, le type de planning `0` et le produit
`MAD-Direct 5.5% 2024` sont actuellement reconnus ; un autre contexte ou un nouveau
type déclenche une alerte, plutôt qu'une interprétation silencieuse.

## Formats inattendus et journal

Si une information du site ou de l'agenda n'est pas reconnue (par exemple,
structure du tableau, date, durée, identifiant de prestation, produit ou titre),
la synchronisation s'arrête avant toute écriture dans Google Calendar. Le
diagnostic est écrit dans :

```text
~/.local/state/planning-aux/planning_aux.log
```

Une fenêtre indique le chemin du journal. Sans interface graphique, le message
est affiché dans le terminal. Le fichier de journal est créé avec des
permissions privées.

## Tests

```bash
.venv/bin/python -m pytest
```

Les tests utilisent des réponses HTTP simulées et des données synthétiques ;
ils n'effectuent pas de connexion à Famille Services ou Azaé ni d'écriture dans Google
Calendar.

## Documentation technique

Le [guide d'implémentation](docs/implementation.md) décrit les composants, la
connexion, l'analyse du planning et l'algorithme de réactualisation. Le
[document de conception](docs/conception.md) conserve les choix et les étapes
du projet.

## Données privées

Les pages HTML ou réponses API capturées depuis les sociétés peuvent contenir des noms,
horaires, jetons de formulaire ou autres données de session. Conservez-les
localement et ne les publiez pas. Les secrets Google et Ximi doivent rester dans
`pass`, jamais dans le dépôt.
