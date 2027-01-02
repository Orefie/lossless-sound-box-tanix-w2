# Installer LOSSLESS SOUND BOX

Pour box TV Tanix W2 (Amlogic S905W2, Wi-Fi W1).

## 1. Préparer la clé

- Prendre une clé USB d'au moins 8 Go. **Tout son contenu sera effacé.**
- Écrire `LOSSLESS-SOUND-BOX-1.4.1.img.xz` dessus avec balenaEtcher ou Rufus (mode image DD), sans le décompresser.
- Si Windows propose de formater la clé, répondre **Annuler**.

## 2. Démarrer sur la clé

- Débrancher la box. Brancher la clé, le **câble réseau**, et un écran si possible.
- **Box encore sous Android** : appuyer sur le bouton au fond de la prise jack avec une allumette (rien de métallique), rebrancher l'alimentation sans lâcher, puis relâcher quand la box démarre.
- **Box déjà sous LOSSLESS SOUND BOX** : rebrancher, sans toucher au bouton.
- La façade fait défiler l'adresse de la box, puis « CodE » et 4 chiffres. L'écran les affiche aussi.

## 3. Ouvrir la page

- Sur un téléphone du même réseau, ouvrir `http://` suivi de l'adresse, et taper le code.
- La box se contrôle elle-même. Une ligne marquée ✕ arrête l'installation, sans rien modifier.

<p><img src="code.png" width="250" alt="Écran : code"> <img src="controle.png" width="250" alt="Écran : controle"></p>

## 4. Faire ses choix

- **Serveur** pour une première box, **Lecteur** pour jouer la musique d'une autre, **Système seul** pour un Debian nu.
- Si le son sort par **HDMI**, une question de plus demande qui règle le volume. « L'ampli ou la télé » envoie le son à pleine puissance : **baisser d'abord le volume de l'appareil**.

<p><img src="role.png" width="250" alt="Écran : role"> <img src="nom.png" width="250" alt="Écran : nom"> <img src="sortie.png" width="250" alt="Écran : sortie"></p>

## 5. Installer

- **Point de non-retour** : le bouton bleu, appuyé deux fois, efface toute la mémoire interne.
- Compter environ 2 minutes. **Ne débrancher ni la box, ni la clé, ni le réseau.**
- À la fin : « Éteindre la box », attendre 10 secondes, débrancher, **retirer la clé**, rebrancher.

<p><img src="pret.png" width="250" alt="Écran : pret"> <img src="avance.png" width="250" alt="Écran : avance"> <img src="fini.png" width="250" alt="Écran : fini"></p>

## 6. Première connexion

- Une minute après, ouvrir `http://` et l'adresse de la box, puis les **Paramètres**.
- Identifiant `admin`, mot de passe `lossless`. La box en demande aussitôt un nouveau.
- Musique sur un NAS : Paramètres, Musique, remplir le partage, puis « Analyser la musique ». Sur une clé USB : la brancher suffit.

<p><img src="connexion.png" width="250" alt="Écran : connexion"> <img src="motdepasse.png" width="250" alt="Écran : motdepasse"> <img src="nas.png" width="250" alt="Écran : nas"></p>

## En cas de souci

| Ce qu'on voit | Que faire |
|---|---|
| La façade affiche « CAbL » | pas de réseau : vérifier le câble |
| Android démarre au lieu de la clé | recommencer avec le bouton du jack |
| « L'installation s'est arrêtée » | garder la clé branchée, lire le message, puis « Revenir aux choix » |
| La box ne démarre plus | rebrancher la clé et réinstaller : le programme de démarrage de la box n'est jamais modifié |
| Mot de passe oublié | bouton du jack pendant 15 s, jusqu'à « PASS » : retour à `lossless` |

Captures faites avec des valeurs d'exemple.
