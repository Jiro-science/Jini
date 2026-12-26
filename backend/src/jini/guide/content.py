"""Mode d'emploi, visite guidée et notice d'information (SPEC §4.9, §11.2, D47, #23).

Un seul guide, découpé par fonctionnalité : chaque section est associée à une permission, et une
personne ne voit que les sections de ses droits. Les rôles cumulés donnent un ensemble de
permissions : chaque section apparaît au plus une fois. La visite guidée de la première connexion
reprend quatre sections dans l'ordre de `TOUR_ORDER`, les premières que la personne peut voir.

La notice d'information est **provisoire** (D47, sans avocat) ; sa version change à chaque
modification du texte, et chacun la relit alors à sa connexion suivante.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from jini.identity.permissions import Permission

P = Permission


@dataclass(frozen=True)
class Section:
    id: str
    permission: Permission
    title: str
    # Page de Jini à laquelle la section se rapporte (l'aide « ? » de cette page l'ouvre).
    path: str
    # Les étapes, dans l'ordre, écrites pour quelqu'un qui découvre Jini : une action par étape.
    body: tuple[str, ...]
    # Phrase de la visite guidée ; None : la section n'est pas une étape de la visite.
    tour: str | None = None
    # Rubrique du mode d'emploi (THEMES), réponse en une phrase, et ce qu'il est bon de savoir.
    theme: str = "start"
    summary: str = ""
    tips: tuple[str, ...] = ()


# Rubriques, dans l'ordre d'affichage.
THEMES: tuple[tuple[str, str], ...] = (
    ("start", "Pour commencer"),
    ("work", "Au quotidien"),
    ("money", "L'argent de l'entreprise"),
    ("capital", "Le capital et les associés"),
    ("company", "La vie de l'entreprise"),
)

GUIDE: tuple[Section, ...] = (
    Section(
        "messagerie",
        P.MESSAGING_USE,
        "Écrire à mes collègues",
        "/messagerie",
        (
            "Ouvrez « Messagerie », puis le crayon : nouveau message ou nouvelle équipe. Un canal "
            "se crée dans son équipe, avec « Nouveau canal ».",
            "Ajoutez une personne pour lui écrire en privé, ou plusieurs pour créer un groupe.",
            "Écrivez votre message, puis « Envoyer ». Le trombone joint une photo ou un document.",
            "Pour répondre, réagir, corriger ou supprimer, ouvrez les trois points du message. "
            "Au téléphone, glissez un message vers la droite pour y répondre.",
            "Pour être prévenu sur votre téléphone : « … » en haut de la liste, « Préférences de "
            "la messagerie », puis « Me prévenir sur cet appareil ».",
        ),
        tour=(
            "« Messagerie » remplace WhatsApp pour le travail : messages privés, groupes, et des "
            "équipes avec leurs canaux."
        ),
        theme="work",
        summary="Des messages privés, des groupes et des équipes avec leurs canaux, dans Jini.",
        tips=(
            "Seuls les participants lisent une conversation. Ni le Président ni un fondateur "
            "n'ouvre une conversation dont il n'est pas membre.",
            "« Discussions » montre vos dernières conversations, « Équipes » range les canaux, et "
            "« Activité » garde 30 jours de mentions, de réponses et de réactions.",
            "La recherche trouve une personne, une discussion ou un message. « Écrire », à côté "
            "d'une personne, ouvre votre conversation.",
            "Touchez une photo ou un nom : la carte montre la fonction, le pôle et ce que vous "
            "avez en commun.",
            "« Nouvelle équipe » réunit des personnes autour d'un sujet. Vous "
            "en êtes propriétaire et pouvez en nommer d'autres.",
            "Une équipe peut être automatique : tous les employés, tous les associés, tout le "
            "monde ou un pôle. On y entre et on en sort alors selon sa fonction, sans rien faire ; "
            "la direction choisit cette règle, et un responsable pour son propre pôle. Personne "
            "n'en exclut le Président.",
            "Deux équipes peuvent porter le même nom, mais pas deux canaux d'une même équipe.",
            "Un canal privé n'est lu que par les personnes choisies. Les propriétaires de l'équipe "
            "en voient le nom et peuvent le fermer, sans lire ses messages.",
            "Fermer un canal ou une équipe n'efface rien : tout se lit encore, et peut rouvrir.",
            "Les trois points d'un canal règlent ce qui vous prévient, ou le masquent pour vous "
            "seul.",
            "@canal et @équipe préviennent tout le monde, @tous dans un groupe. À garder pour ce "
            "qui concerne vraiment tout le monde.",
            "L'onglet « Documents » d'une conversation réunit les fichiers qui y sont envoyés.",
            "Sur ordinateur, choisissez en haut : « Plein écran », « Panneau » à côté d'une page "
            "de Jini, ou « Fenêtre » à part. Jini retient votre choix.",
            "Votre photo ouvre ce qui n'est qu'à vous : statut, messages enregistrés, envois à "
            "venir et conversations quittées.",
            "« Préférences de la messagerie », dans « … », règle la touche Entrée, la densité et "
            "la liste. Vos choix vous suivent sur tous vos appareils.",
            "« … » marque aussi tout comme lu, et réduit les sections de la liste.",
            "Un groupe peut rester sans nom : il s'affiche avec les prénoms.",
            "« Ajouter des personnes », dans une conversation à deux, crée un nouveau groupe. Vous "
            "choisissez d'y montrer ou non vos messages d'avant ; l'autre personne le voit.",
            "Écrivez @ puis un nom pour appeler quelqu'un.",
            "Absent ou en déplacement ? « Mon statut » l'affiche à côté de votre nom, puis "
            "s'efface seul.",
            "Une dépense, un document ou un objectif se partage depuis sa fiche : « Partager dans "
            "la messagerie ». Seules les personnes qui le voient déjà dans Jini en lisent le "
            "contenu.",
            "Le canal de votre pôle montre aussi les documents du coffre-fort et, pour son "
            "responsable, le budget du mois et les dépenses à valider.",
            "« Garder pour plus tard » range un message dans « Enregistrés », que personne d'autre "
            "ne voit.",
            "« Mise en forme » paraît quand vous écrivez : gras, italique, liste, citation. "
            "Ctrl+B et Ctrl+I "
            "marchent aussi. Sur ordinateur, Entrée envoie et Maj+Entrée va à la "
            "ligne ; au téléphone, Entrée va à la ligne et le bouton envoie.",
            "« Plus tard » prévoit l'envoi d'un texte. Il se change ou "
            "s'annule dans « À venir ». S'il a plus d'une heure de retard, il ne part pas : "
            "vous décidez.",
            "« Me le rappeler », dans les actions d'un message, vous prévient à l'heure choisie.",
            "Un message d'un canal se transfère ; un message privé ou de groupe ne sort pas de sa "
            "conversation.",
            "Le bouton « ! Normal » marque un message Important ou Urgent. Une conversation réglée "
            "sur « Rien » reste silencieuse.",
            "Dans un canal, vous êtes prévenu seulement si on vous mentionne ou si on vous répond.",
            "« Répondre » cite le message choisi. Au téléphone, glissez-le vers la droite, ou "
            "gardez le doigt dessus pour voir toutes les actions ; sur ordinateur, faites un clic "
            "droit.",
            "Le trombone joint une photo, un document, ou un document déjà dans Jini. Sur "
            "ordinateur, vous pouvez aussi glisser un fichier dans la conversation.",
            "Une information pour tous ? Trombone, puis « Bandeau » : elle reste en haut jusqu'au "
            "prochain bandeau. Dans un canal, seuls ses propriétaires en publient.",
            "Une coche : votre message est envoyé. Deux grises : il est arrivé chez tous. Deux "
            "de couleur : tout le monde l'a lu. Son menu dit qui l'a vu, et quand.",
            "Un sondage (trombone) demande un avis rapide : une réponse par personne, visible de "
            "tous. Jusqu'à sa fermeture, touchez un autre choix pour en changer, ou le même pour "
            "retirer votre vote. Seules comptent les personnes qui lisent encore la "
            "conversation. Il ne vaut ni vote, ni décision.",
            "Un message supprimé disparaît tout de suite. Son contenu est effacé après 30 jours.",
            "Une correction garde l'ancien texte 30 jours. Personne ne le voit, sauf la personne "
            "qui traite un signalement de ce message ou d'un message voisin.",
            "Un message déplacé ? « Signaler ce message » le transmet au Président, ou à un "
            "fondateur si le Président est concerné.",
            "Vous avez quitté un groupe, ou on vous en a retiré ? Pendant 30 jours, "
            "« Conversations quittées », sous votre photo, vous laisse relire ce qui s'est écrit "
            "quand vous y étiez, et le signaler.",
            "Téléphone perdu ou volé ? Dans les préférences, « Couper sur tous mes appareils » "
            "arrête les notifications partout ; vous les réactivez ensuite sur ceux que vous "
            "gardez. Demandez aussi au Président de débloquer votre compte : vos sessions se "
            "ferment partout. Vous déconnecter les arrête sur l'appareil utilisé.",
            "Une dépense ou un document officiel se traite dans sa page, pas dans un message.",
        ),
    ),
    Section(
        "a-faire",
        P.OWN_ACCOUNT_READ,
        "Savoir ce que je dois faire",
        "/",
        (
            "Ouvrez l'accueil et regardez le cadre « À faire pour moi ».",
            "Une dépense à valider se décide sur sa ligne, reçu à portée de main. Pour le reste, "
            "le bouton au bout de la ligne ouvre la bonne page.",
            "La cloche, en haut de chaque page, montre la même liste.",
            "Répondez. La ligne disparaît quand c'est fait.",
        ),
        tour=(
            "Commencez chaque visite par « À faire pour moi », sur l'accueil : tout ce qui vous "
            "attend y est."
        ),
        theme="start",
        summary=("L'accueil rassemble tout ce qui attend une réponse de votre part."),
        tips=(
            "Le cadre est vide ? Rien ne vous attend.",
            "Un mail vous prévient aussi. Il contient seulement un lien vers Jini.",
        ),
    ),
    Section(
        "compte",
        P.OWN_ACCOUNT_READ,
        "Me connecter plus facilement",
        "/account",
        (
            "Ouvrez « Mon compte », puis « Ajouter un appareil ».",
            "Choisissez l'appareil à ajouter et suivez les étapes à l'écran.",
            "Pour un téléphone, scannez avec lui le QR code affiché par l'ordinateur.",
        ),
        tour=("Votre compte : vos rôles, vos passkeys et votre dernière connexion."),
        theme="start",
        summary=(
            "Une passkey remplace le mot de passe par votre empreinte, votre visage ou le "
            "code de votre téléphone."
        ),
        tips=(
            "N'enregistrez jamais de passkey sur un ordinateur partagé.",
            "Une passkey suffit. Ajoutez-en une par appareil pour ne jamais rester dehors.",
            "Votre passkey est dans votre compte Google ou iCloud ? Protégez bien ce compte.",
            "Le QR code ne marche pas ? Allumez le Bluetooth des deux appareils.",
            "Une connexion que vous ne reconnaissez pas ? Prévenez tout de suite "
            "l'administrateur technique.",
        ),
    ),
    Section(
        "annuaire",
        P.DIRECTORY_READ,
        "Trouver un collègue",
        "/directory",
        (
            "Ouvrez « Annuaire et organigramme ».",
            "Cherchez un nom, ou choisissez un pôle.",
            "Pour ajouter votre photo, allez dans « Mon compte ».",
        ),
        theme="start",
        summary=("L'organigramme montre qui fait quoi, de la direction jusqu'à chaque personne."),
        tips=(
            "Sur téléphone, touchez « Agrandir » pour lire l'organigramme en le faisant glisser.",
            "La photo est facultative.",
        ),
    ),
    Section(
        "depenses",
        P.EXPENSES_SUBMIT,
        "Enregistrer une dépense",
        "/expenses",
        (
            "Ouvrez « Dépenses », puis « Nouvelle dépense », et choisissez « J'ai déjà payé ».",
            "Indiquez le montant et prenez le reçu en photo.",
            "Dites pour quoi, pourquoi et quand vous avez dépensé.",
            "Vérifiez, puis enregistrez. Vous suivez ensuite la réponse dans la même page.",
        ),
        tour=("Une dépense se saisit depuis le téléphone, photo du reçu comprise."),
        theme="work",
        summary=("Une dépense se saisit dès qu'elle a lieu, depuis votre téléphone."),
        tips=(
            (
                "Vous avez payé de votre poche ? Indiquez une fois comment vous rembourser, "
                "dans « Mon compte »."
            ),
            "Un reçu qui manque vous est rappelé.",
            "Le reçu joint n'est pas le bon ? « Remplacer » ou « Retirer », avant d'envoyer.",
            "Sur ordinateur, vous pouvez aussi déposer le fichier dans le cadre.",
            "Une erreur ? Tant que la dépense n'est pas validée, ouvrez-la, puis « Annuler ma "
            "dépense » en disant pourquoi. Elle reste visible, marquée « Annulée ».",
        ),
    ),
    Section(
        "depenses-demander",
        P.EXPENSES_SUBMIT,
        "Demander une dépense",
        "/expenses#demander",
        (
            "Ouvrez « Nouvelle dépense », puis « Demander une dépense ».",
            "Dites quoi, combien, pourquoi et pour quand, et si c'est un bien qui reste.",
            "Choisissez qui paie : l'entreprise, vous après avoir reçu l'argent, ou vous d'abord.",
            "Envoyez. L'avancement se suit dans « Dépenses », puis « Demandes ».",
        ),
        theme="work",
        summary=("L'accord d'abord, l'achat ensuite. L'argent peut vous être donné avant."),
        tips=(
            "Argent reçu avant ? Envoyez vos reçus après l'achat, puis rendez le reste.",
            "Le prix a monté ? Demandez un surplus depuis la même demande.",
            "Tant que rien n'est payé, vous pouvez l'annuler en disant pourquoi.",
            "Un accord qui ne sert pas finit par expirer ; vous êtes prévenu une semaine avant.",
        ),
    ),
    Section(
        "justificatifs",
        P.FILES_UPLOAD,
        "Retrouver un fichier que j'ai envoyé",
        "/files",
        (
            "Ouvrez « Mon compte », puis « Voir mes fichiers envoyés ».",
            "Cliquez sur un fichier pour l'ouvrir.",
        ),
        theme="work",
        summary=("Tous vos reçus et documents envoyés restent disponibles."),
        tips=(
            "Formats acceptés : PDF, photo, Word et Excel.",
            "Un fichier envoyé ne s'efface pas.",
        ),
    ),
    Section(
        "signatures",
        P.SIGNATURES_USE,
        "Signer un document",
        "/signatures",
        (
            "Ouvrez « Signatures » et choisissez le document.",
            (
                "Lisez-le, puis appuyez sur le bouton du bas : il vous mène à chaque champ à "
                "remplir."
            ),
            "Dessinez votre signature.",
            "Cochez que vous êtes d'accord, puis signez.",
        ),
        tour=("Les documents qui attendent votre signature sont dans « Signatures »."),
        theme="work",
        summary=("Lisez le document, puis signez du doigt ou à la souris."),
        tips=(
            "Vous n'êtes pas d'accord ? Refusez et dites pourquoi.",
            (
                "À chaque étape, le document montre les signatures déjà posées, avec "
                "« EN ATTENTE » une fois que vous avez signé. "
                "Quand tout le monde a signé, chacun reçoit le document et sa preuve par mail."
            ),
        ),
    ),
    Section(
        "signatures-envoi",
        P.SIGNATURES_SEND,
        "Faire signer un document",
        "/signatures",
        (
            "Ouvrez « Signatures », puis « Faire signer », et choisissez le document.",
            "Choisissez les signataires et la date limite.",
            (
                "Choisissez une personne en haut, puis cliquez sur « Signature » pour poser "
                "son emplacement. Glissez-le au bon endroit."
            ),
            "Recommencez pour chaque personne, puis envoyez.",
        ),
        theme="work",
        summary=(
            "Envoyez un PDF, un Word, un Excel ou une photo à signer, même à quelqu'un d'extérieur."
        ),
        tips=(
            "Chaque personne signe une seule fois.",
            "« Pour tous » pose le même champ pour chacun.",
            ("« Moi, avant l'envoi » sert à écrire vous-même quelque chose sur le document."),
            "Une personne extérieure reçoit un lien, puis un code par mail.",
        ),
    ),
    Section(
        "modeles",
        P.TEMPLATES_USE,
        "Créer un contrat ou une attestation",
        "/modeles",
        (
            "Ouvrez « Modèles » et choisissez un modèle.",
            "Remplissez les champs demandés.",
            "Faites-le signer, ou rangez-le dans « Documents ».",
        ),
        theme="work",
        summary=("Jini remplit un modèle Word à votre place et vous donne un PDF."),
        tips=(
            "Pour changer un modèle : téléchargez le Word, modifiez-le, puis renvoyez-le.",
            ("La mention « PROVISOIRE » reste tant que le Président n'a pas validé le modèle."),
        ),
    ),
    Section(
        "coffre-fort",
        P.VAULT_USE,
        "Trouver un document de l'entreprise",
        "/coffre-fort",
        (
            "Ouvrez « Documents ». Cherchez un titre, ou choisissez une catégorie.",
            "Cliquez sur un document pour le lire.",
            "Si une lecture vous est demandée, ouvrez le document, puis cliquez sur « J'ai lu ».",
        ),
        theme="work",
        summary=("Statuts, contrats et assurances sont rangés au même endroit."),
        tips=(
            "Vous ne voyez que les documents qui vous concernent.",
            "Le Président, la finance, les responsables de pôle et la personne qui a ajouté un "
            "document peuvent en demander la lecture, avec une échéance, à qui le voit déjà ; "
            "« Demander une lecture » montre ensuite qui a lu.",
            "Gardez toujours les originaux importants ailleurs.",
        ),
    ),
    Section(
        "fiches-de-paie",
        P.PAYSLIPS_READ_OWN,
        "Voir mes fiches de paie",
        "/fiches-de-paie",
        (
            "Ouvrez « Mes fiches de paie ».",
            "Cliquez sur un mois pour ouvrir la fiche.",
        ),
        theme="work",
        summary=("Vos fiches sont rangées par mois."),
        tips=("Seuls vous, le Président et la finance peuvent les ouvrir.",),
    ),
    Section(
        "depenses-valider",
        P.EXPENSES_VALIDATE,
        "Valider une dépense",
        "/expenses",
        (
            "Ouvrez la dépense depuis le cadre « À faire pour moi » ou la page « Dépenses ».",
            "Regardez le reçu et le motif.",
            "Validez, ou refusez en disant pourquoi.",
            "Plusieurs à la fois ? Cochez-les dans « Dépenses », puis « Valider la sélection ».",
        ),
        tour=("Les dépenses à valider arrivent dans le cadre « À faire pour moi »."),
        theme="money",
        summary=("Vous décidez des dépenses de votre équipe, jamais des vôtres."),
        tips=(
            "Une grosse dépense demande l'accord d'une deuxième personne : elle se valide seule.",
        ),
    ),
    Section(
        "depenses-payer",
        P.EXPENSES_PAY,
        "Payer une dépense validée",
        "/expenses",
        (
            "Ouvrez la dépense validée.",
            "Faites le paiement avec vos moyens habituels.",
            "Notez la date et la référence du paiement.",
        ),
        tour=("Les paiements à faire : chaque dépense validée attend sa date et sa référence."),
        theme="money",
        summary=("Une fois le virement fait, notez-le dans Jini."),
        tips=(
            (
                "Vous seul voyez les coordonnées de remboursement en entier. Chaque "
                "consultation est notée."
            ),
            (
                "Payée au mauvais montant ? Ouvrez-la, puis « Corriger le montant ». Le "
                "Président valide, et l'ancien montant reste dans l'historique."
            ),
        ),
    ),
    Section(
        "depenses-demandes",
        P.EXPENSES_PAY,
        "Payer une demande de dépense",
        "/expenses#demandes",
        (
            "Ouvrez la demande accordée, dans « Dépenses », puis « Demandes ».",
            "Nouveau bénéficiaire ? Relisez ses coordonnées et vérifiez-les d'abord.",
            "Notez chaque paiement : montant, date et moyen.",
            "Quand tout est payé et justifié, clôturez : ce qui reste est libéré.",
        ),
        theme="money",
        summary=("Un acompte, un solde ou plusieurs achats, sur le même accord."),
        tips=(
            "Un bénéficiaire que vous avez saisi se vérifie par quelqu'un d'autre.",
            "Le prix dépasse un peu l'accord ? Dites pourquoi. Beaucoup : demandez un surplus.",
        ),
    ),
    Section(
        "depenses-synthese",
        P.EXPENSES_SUMMARY,
        "Voir ce que l'entreprise dépense",
        "/expenses",
        (
            "Ouvrez « Dépenses ».",
            "Choisissez « Tous les mois » ou « Un seul mois », puis regardez les totaux.",
        ),
        theme="money",
        summary=("Vous voyez les totaux et les dépenses importantes."),
    ),
    Section(
        "recettes",
        P.REVENUES_READ,
        "Suivre les recettes",
        "/revenues",
        (
            "Ouvrez « Recettes ».",
            "« Tous les mois » montre l'évolution ; « Un seul mois » montre le détail du mois.",
        ),
        theme="money",
        summary=("Ce que l'entreprise a encaissé, mois par mois."),
        tips=(
            "Un mois fermé ne change plus. Une correction se note dans le mois en cours.",
            "Une correction à la baisse ne dépasse jamais ce qui reste de la recette.",
            (
                "Une correction garde la catégorie. Mauvaise catégorie ? Corrigez la recette "
                "jusqu'à zéro, puis saisissez-la dans la bonne."
            ),
        ),
    ),
    Section(
        "budgets",
        P.BUDGETS_READ,
        "Suivre le budget d'un pôle",
        "/budgets",
        (
            "Ouvrez « Budgets des pôles ».",
            "Regardez la barre de chaque pôle : elle montre ce qui est utilisé.",
            "« Engagé » est accordé, pas encore payé ; « Reste » en tient compte.",
            "Choisissez un pôle pour ne suivre que lui, sur un mois ou sur tous.",
        ),
        theme="money",
        summary=("Ce que chaque pôle peut dépenser, et ce qu'il a déjà dépensé."),
    ),
    Section(
        "engagements",
        P.COMMITMENTS_LIST,
        "Suivre un loyer ou un abonnement",
        "/engagements",
        (
            "Ouvrez « Engagements récurrents ».",
            "Cliquez sur une ligne pour voir la prochaine échéance.",
            "Si vous en êtes responsable, répondez à « Toujours utile ? ».",
        ),
        theme="money",
        summary=("Jini crée tout seul la dépense à chaque échéance."),
        tips=(
            "Un montant corrigé remplace l'ancien, qui reste dans l'historique.",
            "Une dépense déjà créée ne change pas : la finance est prévenue.",
        ),
    ),
    Section(
        "paie",
        P.PAYROLL_MANAGE,
        "Préparer la paie du mois",
        "/paie",
        (
            "La première fois : créez le contrat de chaque personne.",
            "Chaque mois : ajoutez primes, absences, congés et avances.",
            "Téléchargez le fichier du mois et donnez-le au comptable.",
            "Renvoyez son fichier dans Jini, vérifiez, puis créez les fiches.",
            "Le comptable fait ses fiches lui-même ? Choisissez « Déposer les fiches du mois ».",
            "Vérifiez à qui va chaque fiche, corrigez ou retirez une ligne, puis envoyez.",
        ),
        theme="money",
        summary=(
            "Jini rassemble les informations, le comptable calcule, Jini distribue les fiches."
        ),
        tips=(
            "Jini ne calcule ni cotisation ni impôt.",
            "Une erreur ? Faites une fiche corrigée. L'ancienne reste visible.",
        ),
    ),
    Section(
        "partenaires",
        P.PARTNERS_USE,
        "Suivre les partenaires",
        "/partenaires",
        (
            "Ouvrez « Partenaires » : une ligne par partenaire, avec son statut.",
            "Cliquez sur un partenaire pour voir pourquoi, l'historique et les commentaires.",
            "Le référent change le statut en disant pourquoi ; les autres commentent.",
            "Quand c'est prêt, le référent clique sur « Envoyer à la signature ».",
        ),
        theme="work",
        summary=("De la première prise de contact à la signature, chacun suit où on en est."),
        tips=(
            "La direction crée les fiches et choisit un référent.",
            "Vous voyez les partenaires de votre pôle ;"
            " la direction et les fondateurs voient tout.",
            "« Signé » arrive seul quand tout le monde a signé ; le contrat va dans les documents.",
        ),
    ),
    Section(
        "reinitialisations",
        P.FACTOR_RESETS_USE,
        "Débloquer une personne qui a perdu ses passkeys",
        "/reinitialisations",
        (
            "Vérifiez vous-même que c'est bien elle, en face à face ou en visio.",
            "Ouvrez « Débloquer un compte », cliquez sur « Débloquer quelqu'un » : la"
            " personne, ce qu'elle a perdu et comment vous l'avez vérifiée.",
            "La personne reçoit un mail pour choisir un nouveau mot de passe, puis"
            " enregistre une nouvelle passkey dans « Mon compte ».",
        ),
        theme="work",
        summary=(
            "Le Président ou un fondateur débloque une personne qui a perdu tous ses moyens de"
            " connexion."
        ),
        tips=(
            "Ses sessions sont fermées avant ; tous les fondateurs sont prévenus après.",
            "Personne ne se débloque soi-même.",
            "Son ancien mot de passe ne marche plus : elle en choisit un nouveau avec le lien.",
        ),
    ),
    Section(
        "masse-salariale",
        P.PAYROLL_MASS_READ,
        "Voir la masse salariale",
        "/masse-salariale",
        (
            "Ouvrez « Masse salariale ».",
            "Choisissez le mois : le total, puis une ligne par pôle.",
        ),
        theme="money",
        summary=("Ce que coûtent les salaires de base, au total et par pôle."),
        tips=(
            "Chaque pôle est montré, même avec une seule personne.",
            "Seules la direction, la finance et les fondateurs voient cette page.",
        ),
    ),
    Section(
        "rapport",
        P.MONTHLY_REPORT_READ,
        "Lire le rapport du mois",
        "/rapport-mensuel",
        (
            "Ouvrez « Rapport mensuel ».",
            "« Un seul mois » ouvre le rapport du mois ; « Tous les mois » réunit les mois "
            "clôturés.",
        ),
        theme="money",
        summary=("Recettes, dépenses et évolution, en une page."),
        tips=(
            "Passez sur un mois du graphique pour lire ses montants.",
            "Le rapport du mois en cours peut encore changer.",
        ),
    ),
    Section(
        "prets",
        P.LOANS_READ,
        "Voir les prêts de l'entreprise",
        "/prets",
        (
            "Ouvrez « Prêts à l'entreprise ».",
            "Cliquez sur un prêt pour voir ses remboursements.",
        ),
        theme="money",
        summary=("Ce que l'entreprise doit, à qui, et ce qui est déjà remboursé."),
    ),
    Section(
        "capital",
        P.CAPITAL_READ_OWN,
        "Voir mes actions",
        "/capital",
        (
            "Ouvrez « Capital », puis « Tableau de bord » : la part de chacun est en haut.",
            "Cliquez sur un actionnaire pour voir ses apports, phase par phase, et leurs preuves.",
            (
                "Dans « Registre des mouvements », vérifiez chaque ligne : « Cette ligne est "
                "juste », ou signalez un problème."
            ),
        ),
        tour=("Votre part du capital : vérifiez vos lignes et signalez toute erreur."),
        theme="capital",
        summary=("Combien d'actions vous avez, et la part de chacun."),
        tips=(
            (
                "« Souscrit » : ce que vous avez promis de verser. « Libéré » : ce que vous "
                "avez déjà versé."
            ),
            "Le détail est dans « Ma fiche d'associé ».",
        ),
    ),
    Section(
        "capital-registre",
        P.CAPITAL_READ,
        "Comprendre le registre du capital",
        "/capital/registre",
        (
            "Ouvrez « Capital », puis « Registre des mouvements ».",
            "Cliquez sur une ligne pour voir qui, combien et pourquoi.",
        ),
        theme="capital",
        summary=("La liste de tout ce qui a changé dans le capital, depuis le début."),
        tips=(
            "Rien ne s'efface. Une erreur se corrige par une nouvelle ligne.",
            (
                "Une ligne compte après sa validation et quelques jours laissés aux "
                "fondateurs pour s'opposer."
            ),
        ),
    ),
    Section(
        "capital-valider",
        P.CAPITAL_VALIDATE,
        "Proposer ou valider un mouvement",
        "/capital/registre",
        (
            "Ouvrez le mouvement dans « Registre des mouvements ».",
            "Vérifiez les noms, le nombre d'actions et le montant.",
            "Validez, ou refusez en disant pourquoi.",
        ),
        tour=("Les mouvements du capital à proposer ou à valider vous attendent ici."),
        theme="capital",
        summary=("La finance propose, une autre personne valide."),
        tips=(
            (
                "Un versement s'inscrit dans « Nouveau mouvement », type « Versement "
                "(libération) », avec l'avis de virement en justificatif."
            ),
            (
                "Avec un prix par action, Jini calcule le montant. Sans prix (don, prix inconnu), "
                "vous le saisissez."
            ),
            "Personne ne valide sa propre opération.",
            "Si personne ne peut valider, les fondateurs sont prévenus.",
        ),
    ),
    Section(
        "capital-opposition",
        P.CAPITAL_OPPOSE,
        "S'opposer à un mouvement",
        "/capital/registre",
        (
            "Ouvrez le mouvement, depuis « À faire pour moi » ou « Registre des mouvements ».",
            "Cliquez sur « S'opposer » et dites pourquoi.",
        ),
        theme="capital",
        summary=("Un fondateur a quelques jours pour bloquer un mouvement validé."),
        tips=(
            "Le mouvement est suspendu jusqu'à une décision.",
            (
                "Si la décision lève l'opposition, un nouveau délai s'ouvre : les fondateurs sont "
                "prévenus et peuvent encore s'opposer."
            ),
        ),
    ),
    Section(
        "cession",
        P.CAPITAL_PROPOSE,
        "Céder des actions",
        "/capital/registre",
        (
            "Ouvrez « Registre des mouvements », puis « Céder des actions ».",
            ("Choisissez qui cède, qui reçoit, combien et à quel prix. Jini calcule le total."),
            (
                "Cliquez sur « Faire signer » : l'acte est déjà rempli et les deux personnes "
                "déjà choisies."
            ),
        ),
        theme="capital",
        summary=("Un associé vend ou donne ses actions à un autre."),
        tips=(
            "L'acte peut aussi se créer plus tard, depuis la fiche de la cession.",
            "Si les statuts demandent un accord, Jini vous le dit.",
            "Des actions déjà dans une cession en cours ne peuvent pas être cédées une autre fois.",
        ),
    ),
    Section(
        "statuts",
        P.CAPITAL_READ,
        "Voir les règles des statuts",
        "/statuts",
        (
            "Ouvrez « Paramètres statutaires » : les règles y sont rangées par sujet.",
            ("Pour en changer une, cliquez dessus et choisissez la décision qui l'autorise."),
        ),
        theme="capital",
        summary=("Les règles de vos statuts que Jini applique."),
        tips=("Un changement doit être validé.",),
    ),
    Section(
        "export",
        P.CAPITAL_EXPORT,
        "Exporter le registre du capital",
        "/capital/registre",
        (
            "Ouvrez « Registre des mouvements », « Plus d'actions », puis « Exporter le "
            "registre ».",
            "Choisissez un mot de passe et gardez-le bien.",
        ),
        theme="capital",
        summary=("Un fichier Excel protégé par un mot de passe."),
        tips=("Jini ne garde pas ce mot de passe et n'envoie jamais ce fichier par mail.",),
    ),
    Section(
        "decisions",
        P.DECISIONS_READ,
        "Noter une décision",
        "/decisions",
        (
            "Ouvrez « Décisions » pour lire celles déjà prises.",
            "Pour en ajouter une : « Nouvelle décision », un titre et un résumé.",
            "Ajoutez les participants et les motifs si vous voulez un procès-verbal.",
        ),
        theme="company",
        summary=("Chaque décision importante garde sa trace, avec ses raisons."),
        tips=(
            "C'est aussi une décision qui donne ou retire un rôle à quelqu'un.",
            "Une autre personne doit parfois confirmer.",
        ),
    ),
    Section(
        "objectifs",
        P.OBJECTIVES_USE,
        "Suivre les objectifs",
        "/objectifs",
        (
            "Ouvrez « Objectifs ».",
            "Cliquez sur un objectif pour voir ses étapes.",
        ),
        tour=("Les objectifs de l'entreprise et leur avancement sont dans « Objectifs »."),
        theme="company",
        summary=("Où va l'entreprise, et où elle en est."),
        tips=("Abandonner un objectif demande de dire pourquoi.",),
    ),
    Section(
        "patrimoine",
        P.ASSETS_USE,
        "Voir le matériel",
        "/patrimoine",
        (
            "Ouvrez « Patrimoine ».",
            "Cliquez sur un bien pour voir son état et à qui il est confié.",
        ),
        tour=("Les biens qui vous sont confiés et leur état sont dans « Patrimoine »."),
        theme="company",
        summary=("Véhicules, ordinateurs, terminaux : chaque bien a sa fiche."),
        tips=("Un bien cassé ou vendu se note avec la raison.",),
    ),
    Section(
        "inscription",
        P.SHAREHOLDERS_REGISTER,
        "Inviter quelqu'un dans Jini",
        "/directory",
        (
            "Ouvrez « Annuaire », puis « Inviter par un lien ».",
            "Copiez le lien et envoyez-le.",
            "Quand elle est inscrite, créez une décision qui lui donne son rôle.",
        ),
        theme="company",
        summary=("La personne s'inscrit elle-même avec un lien."),
        tips=("Sans rôle, elle ne voit rien. Le lien ne sert qu'une fois.",),
    ),
    Section(
        "depart",
        P.PEOPLE_OFFBOARD,
        "Gérer un départ",
        "/directory",
        (
            "Ouvrez « Annuaire », puis « Départ d'un collaborateur ».",
            "Choisissez la personne et confiez ses tâches et son matériel à d'autres.",
            "Fermez son compte.",
        ),
        theme="company",
        summary=("Jini liste ce qu'il faut confier à quelqu'un d'autre."),
    ),
    Section(
        "reglages",
        P.SETTINGS_READ,
        "Changer un réglage",
        "/reglages",
        (
            "Ouvrez « Réglages » et cherchez un mot, par exemple « signature ».",
            "Cliquez sur la ligne, changez la valeur et dites pourquoi.",
        ),
        theme="company",
        summary=("Seuils, délais, et qui valide quoi."),
        tips=(
            "Ce qui change rarement est rangé sous « Avancé ». La recherche le trouve aussi.",
            "Seul le Président change un réglage. Chaque changement est noté.",
        ),
    ),
    Section(
        "comptes-aider",
        P.ACCOUNTS_SUPPORT,
        "Inscrire et aider un employé",
        "/directory",
        (
            "Ouvrez « Annuaire et organigramme », puis « Inscrire un employé » : son invitation "
            "part par mail.",
            "Plus bas, « Comptes » montre qui ne s'est jamais connecté.",
            "Ouvrez son compte pour renvoyer l'invitation ou changer son pôle.",
        ),
        theme="company",
        summary=("Faire entrer un employé dans Jini, sans rien voir de son travail."),
        tips=(
            "Le Président et les fondateurs sont prévenus de chaque inscription.",
            "Une passkey perdue ? Le Président ou un fondateur débloque la personne.",
            "Une fonction ou un droit vient toujours d'une décision, jamais d'ici.",
        ),
    ),
    Section(
        "equipes-tenir",
        P.TEAMS_ADMINISTER,
        "Tenir les équipes de la messagerie",
        "/directory",
        (
            "Ouvrez « Annuaire et organigramme », puis descendez à « Équipes de la messagerie ».",
            "Créez une équipe en choisissant son propriétaire, ou ouvrez-en une.",
            "Changez son nom, ses membres ou ses propriétaires, ou fermez-la.",
        ),
        theme="company",
        summary=("Vous tenez les équipes créées à la main, sans lire leurs messages."),
        tips=(
            "Pour lire une équipe, demandez à un de ses propriétaires de vous ajouter.",
            "Les propriétaires sont prévenus quand vous ajoutez quelqu'un.",
        ),
    ),
    Section(
        "reglages-techniques",
        P.SETTINGS_TECHNICAL,
        "Changer un réglage technique",
        "/reglages",
        (
            "Ouvrez « Réglages ».",
            "Cliquez sur la ligne, changez la valeur et dites pourquoi.",
        ),
        theme="company",
        summary=("La taille des fichiers et la durée des liens d'inscription."),
        tips=("Le Président et les fondateurs sont prévenus de chaque changement.",),
    ),
)

# Ordre de la visite : d'abord ce qui attend une action selon le rôle, puis l'essentiel.
TOUR_ORDER: tuple[str, ...] = (
    "a-faire",
    "capital-valider",
    "depenses-payer",
    "depenses-valider",
    "capital",
    "depenses",
    "patrimoine",
    "objectifs",
    "messagerie",
    "compte",
)
TOUR_LENGTH = 4

_BY_ID = {section.id: section for section in GUIDE}


def _addressed(parts: tuple[tuple[str, str], ...], contact: str | None) -> list[tuple[str, str]]:
    return [(title, text.replace("{contact}", contact or CONTACT_UNSET)) for title, text in parts]


def notice(contact: str | None) -> list[tuple[str, str]]:
    """La notice, avec l'adresse dédiée réglée par le Président (porteur, 18/11/2026)."""
    return _addressed(NOTICE, contact)


def notice_summary(contact: str | None) -> list[tuple[str, str]]:
    """L'essentiel, montré à la première connexion ; le texte complet se déplie dessous."""
    return _addressed(NOTICE_SUMMARY, contact)


def sections_for(permissions: Iterable[str]) -> list[Section]:
    """Sections permises, dans l'ordre du guide, chacune une seule fois."""
    granted = set(permissions)
    return [section for section in GUIDE if section.permission in granted]


def tour_for(permissions: Iterable[str]) -> list[Section]:
    """Les étapes de la visite guidée, adaptées au rôle."""
    granted = set(permissions)
    steps = [_BY_ID[key] for key in TOUR_ORDER if _BY_ID[key].permission in granted]
    return steps[:TOUR_LENGTH]


# Notice d'information (SPEC §11.2, D47) : provisoire tant qu'un avocat ne l'a pas relue.
# Version : changée à chaque modification du texte (chacun relit la notice).
NOTICE_VERSION = "2026-12-23-2"
CONTACT_UNSET = "l'adresse dédiée (à définir par le Président)"
NOTICE_PROVISIONAL = True
# Version courte (porteur, 23/12/2026) : mêmes titres que la notice, à tenir d'accord avec elle.
NOTICE_SUMMARY: tuple[tuple[str, str], ...] = (
    ("Qui traite vos données", "TaxiPay SAS, pour gérer l'entreprise."),
    (
        "Quelles données",
        "Votre identité, vos rôles, vos opérations et justificatifs, vos messages, et l'adresse "
        "IP et l'appareil de vos connexions.",
    ),
    (
        "Qui les voit",
        "Chacun selon son rôle. Vos conversations : leurs participants, sauf message signalé ou "
        "échange à deux que l'autre personne partage avec un groupe.",
    ),
    (
        "Où elles sont hébergées",
        "En France. Cloudflare, qui protège le site, peut passer par les États-Unis.",
    ),
    (
        "Combien de temps",
        "Pièces comptables 10 ans, connexions 12 mois, messages sans limite ; un message que vous "
        "supprimez est effacé après 30 jours.",
    ),
    ("Vos droits", "Pour consulter ou corriger vos données, écrivez à {contact}."),
)
NOTICE: tuple[tuple[str, str], ...] = (
    (
        "Qui traite vos données",
        "TaxiPay SAS, pour gérer l'entreprise dans Jini : capital, dépenses, patrimoine, "
        "objectifs et décisions.",
    ),
    (
        "Quelles données",
        "Votre identité et votre adresse mail, vos rôles et votre pôle, les opérations que vous "
        "saisissez ou validez et leurs justificatifs, votre moyen de remboursement si vous "
        "avancez des frais, et, pour la sécurité, l'adresse IP et l'appareil de vos connexions. "
        "Dans la messagerie : vos messages et fichiers, vos réponses aux sondages, ce que vous "
        "avez lu ou gardé, vos envois prévus et vos rappels, et le statut que vous affichez, "
        "sans historique.",
    ),
    (
        "Qui les voit",
        "Chacun ne voit que ce que son rôle permet. Votre moyen de remboursement n'est visible "
        "que par la finance, et chaque consultation est journalisée. Une conversation n'est lue "
        "que par ses participants, un canal ouvert par les membres de son équipe, qui peuvent "
        "compter un associé extérieur invité ; la personne avec qui vous parlez à deux peut "
        "toutefois ouvrir vos échanges passés à un groupe dont vous êtes, et le groupe l'affiche. "
        "Un message signalé est montré, avec quelques messages voisins, "
        "et leur texte d'avant une correction récente, à la personne qui traite le signalement. "
        "« En ligne » n'est jamais enregistré. "
        "Les messages sont chiffrés dans la base ; une personne qui contrôle le serveur en marche "
        "pourrait techniquement les lire.",
    ),
    (
        "Où elles sont hébergées",
        "En France, chez OVHcloud. Cloudflare protège l'accès au site et peut traiter le trafic "
        "aux États-Unis. Netim envoie les mails, Scaleway garde les fichiers. Si vous activez les "
        "notifications, Google, Apple, Mozilla ou Microsoft les transmet à votre appareil sans "
        "pouvoir les lire.",
    ),
    (
        "Combien de temps",
        "Les pièces comptables 10 ans ; le registre du capital et les décisions toute la vie de "
        "la société ; les adresses IP et appareils 12 mois ; les messages sans limite, sauf ceux "
        "que vous supprimez et le texte d'avant une correction, effacés après 30 jours ; le motif "
        "d'un signalement un an après sa clôture ; un appareil qui ne reçoit plus de notifications "
        "30 jours. Un compte désactivé est ensuite "
        "anonymisé, sauf pour les associés et les fondateurs.",
    ),
    (
        "Vos droits",
        "Vous pouvez demander l'accès à vos données et leur rectification en écrivant à "
        "{contact}. Hors messagerie, rien ne s'efface dans Jini : une correction est une "
        "écriture liée, avec son pourquoi.",
    ),
)
