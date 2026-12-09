# Implémentation de la synchronisation

Ce document décrit le fonctionnement actuel de la commande `planning-aux`.
Pour l'installation et les exemples d'utilisation, voir le
[README](../README.md).

## Composants

| Fichier | Responsabilité |
|---|---|
| [`cli.py`](../src/planning_aux/cli.py) | Arguments, journal, comparaison et orchestration |
| [`secrets.py`](../src/planning_aux/secrets.py) | Lecture des entrées `pass` |
| [`auth.py`](../src/planning_aux/auth.py) | Connexion et déconnexion Ximi/Xelya |
| [`planning.py`](../src/planning_aux/planning.py) | Sélection du mois et extraction des interventions |
| [`azae.py`](../src/planning_aux/azae.py) | Connexion, lecture et conversion du planning Azaé |
| [`calendar.py`](../src/planning_aux/calendar.py) | Client officiel Google Calendar |
| [`monthly.py`](../src/planning_aux/monthly.py) | Mois visé par l'échéance mensuelle ou son rattrapage |

Le point d'entrée déclaré dans [`pyproject.toml`](../pyproject.toml) est
`planning_aux.cli:main`. La commande s'exécute une fois. Le
[RPM](installation-rpm.md) ajoute une planification mensuelle utilisateur
systemd ; l'installation Python seule ne l'active pas.

## Configuration et secrets

La commande accepte `--planning`, `--month AAAA-MM`, `--calendar-id` et
`--log-file`. Le mois par défaut est le mois courant à Paris. Sans `--planning`,
les deux sources sont traitées ; `famille-service` et `azae` sélectionnent une
source, `tous` sélectionne les deux. `--calendar-id` n'est autorisé que pour
une source sélectionnée.

L'agenda Famille Services est lu sous `AuxiliaireDeViePlanning/calendar_id`.
Le login Ximi provient de `Service/FamilleService/login` et le mot de passe de
la première ligne de `Service/FamilleService`.

Le client Google reconstruit en mémoire les informations du compte de service
à partir des entrées `AuxiliaireDeViePlanning/type`, `private_key_id`,
`private_key`, `client_email`, `client_id` et `token_uri`. La clé privée
multiligne est conservée telle quelle. Le type et l'URL de jeton sont vérifiés.
La portée OAuth utilisée est `calendar.events`.

Pour Azaé, le login est lu sous `Service/Azae/login`, le mot de passe sous
`Service/Azae`, et les champs du compte Google ainsi que `calendar_id` sous
`AuxiliaireDeViePlanning/DeuxiemeSociete`. `CalendarClient` accepte un
`credentials_prefix` pour lire la bonne branche sans modifier les anciens
secrets. Deux sources configurées avec le même identifiant d'agenda sont refusées.

## Récupération du planning Famille Services

1. `authenticated_session` ouvre un client HTTPX avec cookies, puis suit le
   parcours d'authentification SSO. Il vérifie notamment l'origine de la page,
   le tenant et la destination d'autorisation. Une double authentification n'est
   pas prise en charge.
2. `fetch_planning_html` ouvre la page des interventions et recherche le mois
   demandé dans les options mensuelles du formulaire. Il soumet le filtre avec
   son jeton CSRF, puis vérifie que le site confirme le mois sélectionné. Un
   mois que le site ne propose pas est refusé.
3. `parse_interventions` recherche les colonnes attendues et ignore les
   cellules réservées à l'affichage mobile. Chaque ligne produit une
   `Intervention` : identifiant numérique Ximi, intervenant facultatif, début,
   durée et indicateur de doublure. Les identifiants absents ou répétés, les
   dates et durées invalides et les produits non reconnus sont signalés.
4. À la sortie de la session, le programme soumet le formulaire de déconnexion
   avec un jeton CSRF frais. Il vérifie ensuite qu'une page protégée redirige
   vers la connexion, puis ferme le client.

Le planning est entièrement récupéré et analysé, et la déconnexion vérifiée,
avant l'accès à Google Calendar. Une table reconnue mais vide représente un
planning vide ; elle n'est pas assimilée à une erreur.

## Récupération du planning Azaé

L'espace [Azaé](https://extranet.a2micile.com/azae/login) est une application
JavaScript. Le programme utilise les mêmes appels que sa page de planning :

1. `POST /api/login` sur `prod-back.ext.a2micile.com` avec l'email et le mot
   de passe lus dans `pass`.
2. Validation du compte `Usager`, de l'agence et du matricule. Un contexte
   multi-bénéficiaire est refusé pour ne pas synchroniser un planning partiel.
3. `POST /api/get_liste_heures` avec le type `Usager`, le code agence,
   le matricule et les bornes mensuelles inclusives (du premier au dernier
   jour du mois). Aucune requête de validation,
   modification ou annulation de prestation n'est envoyée.
4. Conversion de la liste JSON en objets `Intervention`, puis `GET /api/logout`
   à la sortie du contexte, même en cas d'erreur d'interprétation. Un retour
   différent de HTTP 200 à la déconnexion est signalé.

Le jeton Bearer reste dans le client HTTPX temporaire, jamais dans `pass` ou
un fichier. Le champ `beneficiaire` fourni à un compte usager donne le nom de
l'intervenant ; le programme conserve le nom fourni par l'API, sans
l'abréviation effectuée à l'affichage par le site. Les heures sans fuseau au
format `AAAA-MM-JJ HH:MM:SS` sont interprétées à Paris.

Le parseur accepte les lignes de type de planning `0`, de produit
`MAD-Direct 5.5% 2024` et de statut `not_started`, `in_progress`, `completed`
ou `error`. Il vérifie les identifiants, les dates, les durées et les états
booléens de validation. Une prestation `validated=true` et `effective=false`
est annulée et exclue ; une prestation réalisée reste présente. Les états
inconnus sont signalés avant toute écriture Google. Une liste vide valide
représente un mois vide.

## Lecture de Google Calendar

`CalendarClient.list_events` demande les événements qui chevauchent les bornes
du mois à Paris, avec `singleEvents=True` pour développer les récurrences.
Toutes les pages sont lues ; une réponse ou un jeton de pagination invalide
interrompt le traitement. Les événements supprimés ne sont pas demandés.

La comparaison ne retient que les événements dont le **début** appartient au
mois demandé en `Europe/Paris`. Une occurrence commencée le mois précédent,
même si elle déborde sur le mois demandé, n'est pas supprimée.

Chaque événement retenu doit avoir un identifiant, un ETag, un début et une fin
horaires avec décalage de fuseau, ainsi qu'un titre reconnu :

- `Prestation — <intervenant>` ;
- `Prestation à pourvoir` si aucun intervenant n'est affecté ;
- l'un de ces titres suivi de ` — Doublure`.

Les événements sur une journée et les titres inconnus interrompent la
réactualisation : le programme ne peut pas les comparer sans ambiguïté.

## Comparaison et écritures

La fonction `_prepare_refresh` construit deux ensembles de clés composées du début
et de la fin en UTC et du nom de l'intervenant. Cela revient à comparer la
date, l'heure de début, la durée et l'intervenant. Le nom est comparé
exactement ; l'ID source et le marqueur de doublure ne font pas partie de la clé.
Ainsi, un changement limité à la doublure ne modifie pas un événement existant.

Les horaires des deux sociétés sont interprétés en `Europe/Paris`. Une heure
locale inexistante ou ambiguë lors d'un changement d'heure, une durée non
positive, une prestation hors du mois, ou deux clés identiques d'un même côté
interrompent le traitement avant toute écriture.

Une fois les deux ensembles validés :

| Présence de la clé | Action |
|---|---|
| Planning et agenda | Aucun changement |
| Planning uniquement | Création d'un événement horaire |
| Agenda uniquement | Suppression de l'événement |

`_prepare_refresh` produit un `RefreshPlan` sans écriture. La commande prépare
les comparaisons de **toutes** les sources sélectionnées dans un `ExitStack`,
puis appelle `_apply_refresh` pour chacune. Une lecture ou validation échouée
empêche toute écriture et ferme les clients Google déjà ouverts. Le bilan et
les erreurs du journal indiquent le planning concerné.

Dans chaque agenda, les créations précèdent les suppressions. Les nouveaux événements reçoivent un
identifiant Google et conservent l'ID source dans la propriété privée
`planningAuxSourceId` ; cette propriété ne limite pas les suppressions.
Chaque agenda doit donc être **réservé à sa société**, y compris lorsque son
contenu a été ajouté manuellement. Un planning vide valide entraîne la
suppression de tous les événements comparables du mois.

La suppression envoie l'ETag récupéré avec l'en-tête `If-Match` : Google refuse
la suppression si l'événement a changé depuis sa lecture. Les opérations ne sont
pas une transaction : si une création échoue, aucune suppression n'est lancée,
mais des créations précédentes peuvent avoir réussi ; si une suppression échoue,
des écritures précédentes peuvent déjà avoir réussi. Après correction, une
nouvelle exécution recalcule les différences. Une erreur d'écriture sur la
deuxième source ne revient pas sur les écritures déjà effectuées sur la première.

`upsert_intervention_event` reste disponible comme méthode bas niveau historique
fondée sur l'ID Ximi, mais la commande de réactualisation ne l'utilise pas.

## Erreurs et vérification

Une `UnknownPlanningInfo` déclenche une entrée dans le journal et une fenêtre
indiquant son chemin ; sans interface graphique, le message est écrit sur
`stderr`. Le journal par défaut est
`~/.local/state/planning-aux/planning_aux.log`, créé avec les permissions
`0600`. Les erreurs techniques prises en charge sont signalées sur `stderr`
et journalisées. La commande renvoie `0` en cas de succès, `2` pour une
information inconnue et `1` pour les erreurs techniques prises en charge.

Les [tests](../tests/) utilisent des données synthétiques et des services
simulés. Ils couvrent notamment les formats, la pagination, les doublons, les
quatre critères de comparaison, les créations et suppressions, les conflits
d'ETag, la répétition d'une synchronisation, la connexion Azaé, les annulations
et l'isolation des sources et de leurs identifiants Google. Ils n'effectuent pas d'écriture
sur les services réels.
