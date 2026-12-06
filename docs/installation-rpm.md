# Construction et installation du RPM (Fedora)

Le [fichier spec](../packaging/planning-aux.spec) construit un paquet Python et
installe un minuteur **utilisateur** systemd. Le compte ciblé doit déjà exister
et posséder les entrées `pass` et la clé GPG ; le paquet ne contient aucun secret.
Le compte est choisi à la construction, pas déduit de l'utilisateur root qui
lance `dnf`.

## Construire

Installer les outils Fedora, puis les dépendances de développement Python :

```bash
sudo dnf install rpm-build pyproject-rpm-macros python3-devel systemd-rpm-macros
.venv/bin/python -m pip install -e '.[dev]'
.venv/bin/python -m build --sdist
```

La construction source utilise le manifeste pour exclure les captures et les
fichiers de clés. Vérifier le contenu de l'archive avant distribution :

```bash
tar -tzf dist/planning_aux-0.1.0.tar.gz
```

Préparer les dossiers RPM et installer les dépendances de construction :

```bash
mkdir -p ~/rpmbuild/{SOURCES,SPECS,BUILD,RPMS,SRPMS}
cp dist/planning_aux-0.1.0.tar.gz ~/rpmbuild/SOURCES/
cp packaging/planning-aux.spec ~/rpmbuild/SPECS/
sudo dnf builddep --define 'planning_user UTILISATEUR' ~/rpmbuild/SPECS/planning-aux.spec
rpmbuild -ba --define 'planning_user UTILISATEUR' ~/rpmbuild/SPECS/planning-aux.spec
```

Remplacer `UTILISATEUR` par le compte Linux qui possède les secrets.
Si `rpmbuild` produit un fichier `.buildreqs.nosrc.rpm` avec le code 11, il a
identifié des dépendances Python dynamiques supplémentaires. Les installer,
puis relancer la construction :

```bash
sudo dnf builddep ~/rpmbuild/SRPMS/planning-aux-0.1.0-1*.buildreqs.nosrc.rpm
rpmbuild -ba --define 'planning_user UTILISATEUR' ~/rpmbuild/SPECS/planning-aux.spec
```

La section `%check` exécute les tests simulés, sans connexion aux services.
Le RPM ne déclare pas de licence libre : le projet n'a pas encore de fichier
de licence, et le spec utilise `LicenseRef-Proprietary`.

## Signer, installer et vérifier

La construction produit un RPM **non signé**. Sur les configurations Fedora
qui exigent une signature, il faut le signer avant l'installation. Le projet
ne choisit ni n'utilise automatiquement votre clé GPG :

```bash
sudo dnf install rpm-sign
rpmsign --define '_openpgp_sign_id IDENTIFIANT_CLE' --addsign \
  ~/rpmbuild/RPMS/noarch/planning-aux-0.1.0-1*.noarch.rpm
gpg --armor --export IDENTIFIANT_CLE > cle-signature-rpm.asc
sudo rpm --import cle-signature-rpm.asc
rpm --checksig ~/rpmbuild/RPMS/noarch/planning-aux-0.1.0-1*.noarch.rpm
```

`IDENTIFIANT_CLE` est l'empreinte de la clé choisie pour signer. Le fichier
exporté contient uniquement sa clé publique. Vérifier que c'est bien votre
clé avant de l'importer dans la base RPM. Aucun export de clé privée n'est
nécessaire.

```bash
sudo dnf install ~/rpmbuild/RPMS/noarch/planning-aux-0.1.0-1*.noarch.rpm
```

L'installation active le minuteur pour le compte configuré et active le
« lingering » systemd : ses services utilisateur peuvent démarrer au boot
même sans session ouverte. Ce changement reste en place après désinstallation,
car d'autres services utilisateur peuvent en dépendre. Aucun secret n'est créé,
déplacé ou déchiffré par l'installation.

Depuis la session du compte configuré :

```bash
planning-aux --help
systemctl --user list-timers planning-aux-monthly.timer
systemctl --user status planning-aux-monthly.timer
journalctl --user -u planning-aux-monthly.service
```

L'installation signale explicitement un échec d'activation. Dans ce cas,
depuis la session du compte configuré :

```bash
systemctl --user daemon-reload
systemctl --user enable --now planning-aux-monthly.timer
```

## Échéance et rattrapage

Le minuteur s'exécute le dernier jour de chaque mois à **18 h, Europe/Paris** :
le 30 septembre il réactualise octobre, le 31 décembre il réactualise janvier.
Il ne réactualise pas quotidiennement le mois courant.

Avec `Persistent=true`, une échéance manquée pendant un arrêt est rattrapée
quand le minuteur redémarre. Le module
[`monthly.py`](../src/planning_aux/monthly.py) choisit le mois correspondant
à la dernière échéance passée : le 1er octobre, le rattrapage vise octobre,
et non novembre. Si plusieurs échéances ont été manquées, seul le mois de
la dernière échéance est traité.

Une erreur réseau ou de lecture de `pass` est journalisée et fait échouer le
service ; elle n'entraîne pas de nouvelle tentative automatique. Le rattrapage
concerne les échéances manquées pendant un arrêt, pas les exécutions échouées.
Ne pas lancer une synchronisation manuelle concurrente à la tâche automatique.

## GPG et exécution sans interaction

La clé GPG doit pouvoir déchiffrer les entrées sans saisie au moment de
l'exécution. Le service utilise `--batch --no-tty --pinentry-mode error` :
si la clé protégée n'est pas déverrouillée dans l'agent GPG, la tâche échoue
explicitement, sans fenêtre de mot de passe ni attente indéfinie.

**Le RPM ne supprime pas la protection de la clé et ne mémorise pas sa phrase
secrète.** Après un redémarrage, un agent GPG dont le cache est vide ne pourra
pas déchiffrer une clé protégée sans intervention. Le rattrapage systemd ne
contourne pas cette limitation. Il faut vérifier que la configuration GPG choisie
permet l'automatisation avant de compter sur la tâche.

Le bilan et les erreurs apparaissent dans le journal systemd ainsi que dans
`~/.local/state/planning-aux/planning_aux.log`. Le service n'affiche pas de
fenêtre graphique. Pour relancer après correction (cela modifie les agendas) :

```bash
systemctl --user start planning-aux-monthly.service
```
