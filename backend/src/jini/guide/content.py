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
    body: tuple[str, ...]
    # Phrase de la visite guidée ; None : la section n'est pas une étape de la visite.
    tour: str | None = None


GUIDE: tuple[Section, ...] = (
    Section(
        "a-faire",
        P.OWN_ACCOUNT_READ,
        "À faire pour moi",
        "/",
        (
            "L'accueil liste ce qui attend une action de votre part : une validation, une "
            "vérification de votre ligne du capital, un justificatif à joindre.",
            "Chaque tâche ouvre directement la bonne page. Un mail vous prévient aussi, sans "
            "aucune donnée : il contient seulement un lien vers Jini.",
        ),
        "Commencez chaque visite par « À faire pour moi » : tout ce qui vous attend y est.",
    ),
    Section(
        "compte",
        P.OWN_ACCOUNT_READ,
        "Mon compte et ma connexion",
        "/account",
        (
            "Connectez-vous avec une passkey : l'empreinte ou le code de votre téléphone suffit. "
            "Les rôles sensibles (fondateur, Président, finance) en exigent deux.",
            "Sur un ordinateur partagé, n'enregistrez pas de passkey : utilisez celle de votre "
            "téléphone en scannant le QR code de la page de connexion.",
            "Gardez vos codes de secours en lieu sûr, hors de l'ordinateur.",
            "« Mon compte » montre vos rôles et votre dernière connexion. Une connexion que vous "
            "ne reconnaissez pas se signale aussitôt au Président.",
        ),
        "Votre compte : vos rôles, vos passkeys et votre dernière connexion.",
    ),
    Section(
        "modeles",
        P.TEMPLATES_USE,
        "Créer un document depuis un modèle",
        "/modeles",
        (
            "Choisissez un modèle (contrat, attestation, reçu…), remplissez les champs, et le PDF "
            "est prêt. Vous pouvez ensuite le faire signer ou le ranger dans Documents.",
            "Un modèle est un fichier Word. Pour le changer : téléchargez-le, modifiez-le, puis "
            "envoyez la nouvelle version. Un champ s'écrit {{ nom_du_champ }}, en minuscules.",
            "Tant que le Président n'a pas validé une version, le document porte la mention "
            "« PROVISOIRE, à valider ».",
        ),
    ),
    Section(
        "paie",
        P.PAYROLL_MANAGE,
        "Préparer la paie du mois",
        "/paie",
        (
            "Une seule fois par personne : sa fiche contrat (poste, date d'embauche, salaire de "
            "base). Puis, chaque mois, ses primes, absences, congés et avances.",
            "Téléchargez le fichier du mois et donnez-le au comptable. Il complète le brut, les "
            "retenues et le net. S'il ajoute une colonne, par exemple une cotisation, elle "
            "apparaît sur la fiche.",
            "Renvoyez son fichier : Jini le contrôle, vous montre chaque ligne, puis crée une "
            "fiche par personne. Vous pouvez aussi déposer un PDF déjà fait.",
            "Jini ne calcule ni cotisation ni impôt. Une erreur se corrige par une fiche "
            "rectificative : l'ancienne reste visible.",
        ),
    ),
    Section(
        "fiches-de-paie",
        P.PAYSLIPS_READ_OWN,
        "Mes fiches de paie",
        "/fiches-de-paie",
        (
            "Vos fiches sont rangées par mois. Un mail vous prévient quand une nouvelle arrive.",
            "Seuls vous, le Président et la finance peuvent les ouvrir. Chaque ouverture est "
            "journalisée.",
        ),
    ),
    Section(
        "annuaire",
        P.DIRECTORY_READ,
        "Annuaire et organigramme",
        "/directory",
        (
            "L'organigramme part de la direction et descend par pôle jusqu'à chaque personne.",
            "Votre photo est facultative : ajoutez-la ou retirez-la dans « Mon compte ». Sans "
            "photo, vos initiales s'affichent.",
        ),
    ),
    Section(
        "justificatifs",
        P.FILES_UPLOAD,
        "Justificatifs",
        "/files",
        (
            "Formats acceptés : PDF, JPG, PNG, HEIC, DOCX, XLSX. Sur téléphone, prenez la pièce "
            "en photo directement.",
            "Vous retrouvez vos pièces ; un justificatif ne s'efface jamais.",
        ),
    ),
    Section(
        "capital",
        P.CAPITAL_READ_OWN,
        "Ma part du capital",
        "/capital",
        (
            "La page Capital montre la répartition et vos lignes : actions, montant souscrit, "
            "libéré, reste à libérer.",
            "Vérifiez chacune de vos lignes. Si l'une est fausse, signalez-la avec un pourquoi : "
            "un fondateur la traite et la discussion reste attachée à la ligne.",
            "Votre fiche d'actionnaire, les programmes, les prêts et les dividendes sont dans le "
            "menu.",
        ),
        "Votre part du capital : vérifiez vos lignes et signalez toute erreur.",
    ),
    Section(
        "capital-registre",
        P.CAPITAL_READ,
        "Registre du capital",
        "/capital",
        (
            "Le registre complet est en ajout seul : une erreur se corrige par une écriture liée "
            "avec son pourquoi, jamais par effacement.",
            "Un mouvement n'est effectif qu'après sa validation et la fin du délai d'opposition "
            "des fondateurs.",
        ),
    ),
    Section(
        "capital-valider",
        P.CAPITAL_VALIDATE,
        "Proposer et valider un mouvement",
        "/capital",
        (
            "La finance propose, une autre personne éligible valide : personne ne valide sa "
            "propre opération.",
            "Si personne n'est éligible, l'opération est bloquée et une alerte part ; rien n'est "
            "validé automatiquement.",
        ),
        "Les mouvements du capital à proposer ou valider vous attendent ici.",
    ),
    Section(
        "capital-opposition",
        P.CAPITAL_OPPOSE,
        "S'opposer à un mouvement",
        "/capital",
        (
            "Pendant le délai d'opposition, un fondateur peut s'opposer avec un pourquoi : le "
            "mouvement est alors suspendu.",
        ),
    ),
    Section(
        "statuts",
        P.CAPITAL_READ,
        "Paramètres statutaires",
        "/statuts",
        (
            "Les règles des statuts sont des valeurs saisies ici (délai d'opposition, cessions, "
            "dividendes) ; un changement suit son circuit de validation.",
        ),
    ),
    Section(
        "export",
        P.CAPITAL_EXPORT,
        "Export chiffré du registre",
        "/capital",
        (
            "Le fichier Excel est chiffré par un mot de passe que vous choisissez et que Jini ne "
            "garde pas. Il ne part jamais par mail ; sa conservation vous revient.",
        ),
    ),
    Section(
        "depenses",
        P.EXPENSES_SUBMIT,
        "Saisir une dépense",
        "/expenses",
        (
            "Saisissez la dépense dès qu'elle a lieu, depuis votre téléphone, avec sa photo.",
            "Avance de frais : renseignez une fois votre moyen de remboursement (RIB ou Airtel "
            "Money, Moov Money).",
            "Un justificatif manquant est rappelé après trois puis sept jours.",
        ),
        "Une dépense se saisit depuis le téléphone, photo du justificatif comprise.",
    ),
    Section(
        "depenses-valider",
        P.EXPENSES_VALIDATE,
        "Valider une dépense",
        "/expenses",
        (
            "Vous validez les dépenses de votre périmètre, jamais les vôtres. Un refus exige un "
            "pourquoi.",
            "Au-dessus du seuil de double validation, une seconde personne valide aussi.",
        ),
        "Les dépenses à valider de votre périmètre arrivent dans « À faire pour moi ».",
    ),
    Section(
        "depenses-payer",
        P.EXPENSES_PAY,
        "Payer une dépense approuvée",
        "/expenses",
        (
            "Marquez la dépense payée avec la date et la référence du virement. Le moyen de "
            "remboursement complet n'est visible que par vous, et chaque consultation est "
            "journalisée.",
        ),
        "Les paiements à faire : chaque dépense approuvée attend sa date et sa référence.",
    ),
    Section(
        "depenses-synthese",
        P.EXPENSES_SUMMARY,
        "Dépenses de l'entreprise",
        "/expenses",
        ("Vous voyez les totaux et le détail des dépenses importantes approuvées.",),
    ),
    Section(
        "recettes",
        P.REVENUES_READ,
        "Recettes",
        "/revenues",
        (
            "Les recettes du mois par catégorie. Un mois clos ne change plus : une correction va "
            "dans le mois ouvert.",
        ),
    ),
    Section(
        "engagements",
        P.COMMITMENTS_LIST,
        "Engagements récurrents",
        "/engagements",
        (
            "Loyers, assurances, abonnements : chaque échéance crée la dépense à payer. Le "
            "référent répond régulièrement à « Toujours utile ? ».",
        ),
    ),
    Section(
        "budgets",
        P.BUDGETS_READ,
        "Budgets des pôles",
        "/budgets",
        ("Le budget mensuel de chaque pôle et ce qui en est consommé.",),
    ),
    Section(
        "prets",
        P.LOANS_READ,
        "Prêts à l'entreprise",
        "/prets",
        ("Ce que l'entreprise doit, à qui, ses remboursements et ses intérêts.",),
    ),
    Section(
        "patrimoine",
        P.ASSETS_USE,
        "Patrimoine",
        "/patrimoine",
        (
            "Chaque bien a sa fiche : état, pôle, personne à qui il est confié, historique.",
            "Un bien acheté est confirmé quand sa dépense est approuvée. Un bien hors service ou "
            "vendu exige un pourquoi.",
            "À votre départ, les biens qui vous sont confiés sont réattribués.",
        ),
        "Les biens qui vous sont confiés et leur état sont dans « Patrimoine ».",
    ),
    Section(
        "objectifs",
        P.OBJECTIVES_USE,
        "Objectifs",
        "/objectifs",
        (
            "Chaque objectif a un porteur, des pôles concernés, une priorité et des déclinaisons "
            "qui donnent son avancement.",
            "Un abandon exige un pourquoi ; toutes les modifications restent dans l'historique.",
        ),
        "Les objectifs de l'entreprise et leur avancement sont dans « Objectifs ».",
    ),
    Section(
        "coffre-fort",
        P.VAULT_USE,
        "Coffre-fort documentaire",
        "/coffre-fort",
        (
            "Statuts, pacte, RCCM, contrats, assurances : chaque document a son public (des "
            "rôles, des pôles, des personnes), et vous ne voyez que ceux qui vous concernent.",
            "La finance et le Président ajoutent les documents ; une nouvelle version remplace "
            "l'ancienne, qui reste consultable. Chaque consultation est journalisée.",
            "Une échéance déclenche une alerte avant la date. Jini n'est jamais la seule copie "
            "des documents fondamentaux : gardez les originaux.",
        ),
    ),
    Section(
        "signatures",
        P.SIGNATURES_USE,
        "Signer un document",
        "/signatures",
        (
            "Les documents à signer apparaissent ici. Ouvrez le document : le bouton du bas vous "
            "mène à chaque champ à remplir.",
            "Dessinez votre signature au doigt ou à la souris, cochez le consentement, puis "
            "signez. Jini peut vous demander de vous reconnecter avec votre passkey.",
            "Vous pouvez refuser, avec un motif. Quand tous ont signé, le document et son "
            "certificat de preuve sont scellés et envoyés à chacun.",
            "Un tiers vérifie un document signé avec son code, sur la page « Vérifier ».",
        ),
        "Les documents qui attendent votre signature sont dans « Signatures ».",
    ),
    Section(
        "signatures-envoi",
        P.SIGNATURES_SEND,
        "Envoyer un document à signer",
        "/signatures",
        (
            "Choisissez un document (PDF, Word, Excel ou photo), puis les signataires : personnes "
            "de Jini ou extérieures. Posez ensuite leurs signatures sur la page.",
            "Un signataire extérieur reçoit un lien personnel, puis un code à usage unique par "
            "mail au moment de signer. Vous pouvez annuler une demande en cours, avec un motif.",
            "Champs à remplir : pour un signataire, pour tous, ou pour vous (rempli à l'envoi). "
            "Nom, mail et date sont écrits par Jini ; un montant l'est en chiffres et en lettres.",
            "Glissez un champ pour le déplacer, tirez son coin pour l'agrandir. Une relance part "
            "quelques jours avant l'échéance (réglable).",
        ),
    ),
    Section(
        "inscription",
        P.SHAREHOLDERS_REGISTER,
        "Inviter une personne non listée",
        "/directory",
        (
            "Depuis l'annuaire, créez un lien d'inscription (usage unique, durée réglable) et "
            "envoyez-le à la personne : elle crée son compte avec sa passkey.",
            "Son compte reste en attente, sans accès, jusqu'à une décision qui lui donne son rôle "
            "(associé, fonction) : elle apparaît alors dans la page Décisions.",
        ),
    ),
    Section(
        "cession",
        P.CAPITAL_PROPOSE,
        "Céder des actions",
        "/capital",
        (
            "« Céder des actions » inscrit le mouvement au registre, calcule le prix total et "
            "remplit l'acte de cession. « Faire signer » l'ouvre avec les deux parties déjà "
            "choisies : posez leurs signatures, puis envoyez.",
            "L'acte et l'ordre de mouvement se créent aussi plus tard, depuis la fiche de la "
            "cession.",
            "La cession est libre ; agrément ou préemption ne s'appliquent que si les paramètres "
            "statutaires les prévoient.",
        ),
    ),
    Section(
        "decisions",
        P.DECISIONS_READ,
        "Registre des décisions",
        "/decisions",
        (
            "Les décisions qui nomment, retirent une qualité, suspendent ou lèvent une "
            "opération. Une décision suit un circuit d'inscription et de confirmation.",
        ),
    ),
    Section(
        "rapport",
        P.MONTHLY_REPORT_READ,
        "Rapport mensuel",
        "/rapport-mensuel",
        ("Le rapport est provisoire tant que le mois est ouvert, définitif après sa clôture.",),
    ),
    Section(
        "reglages",
        P.SETTINGS_READ,
        "Réglages",
        "/reglages",
        (
            "Seuils et délais courants. Seul le Président les change, avec un pourquoi ; chaque "
            "changement est tracé.",
            "Circuits de validation : pour les dépenses et le capital, qui valide à chaque étape "
            "et combien de personnes. Par défaut, les circuits de départ ; personne ne valide sa "
            "propre opération, et une opération sans valideur possible est bloquée avec une "
            "alerte.",
        ),
    ),
    Section(
        "depart",
        P.PEOPLE_OFFBOARD,
        "Départ d'un collaborateur",
        "/directory",
        (
            "La liste de départ montre ce qu'il faut réattribuer (fonctions, engagements, biens) "
            "avant de clore le compte.",
        ),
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
    "compte",
)
TOUR_LENGTH = 4

_BY_ID = {section.id: section for section in GUIDE}


def notice(contact: str | None) -> list[tuple[str, str]]:
    """La notice, avec l'adresse dédiée réglée par le Président (porteur, 18/11/2026)."""
    return [(title, text.replace("{contact}", contact or CONTACT_UNSET)) for title, text in NOTICE]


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
NOTICE_VERSION = "2026-11-18.2"
CONTACT_UNSET = "l'adresse dédiée (à définir par le Président)"
NOTICE_PROVISIONAL = True
NOTICE: tuple[tuple[str, str], ...] = (
    (
        "Qui traite vos données",
        "TaxiPay SAS, pour gérer l'entreprise dans Jini : capital, dépenses, patrimoine, "
        "objectifs et décisions.",
    ),
    (
        "Quelles données",
        "Votre identité et votre adresse mail, vos rôles et votre pôle, les opérations que vous "
        "saisissez ou validez et leurs justificatifs, votre moyen de remboursement si vous "
        "avancez des frais, et, pour la sécurité, l'adresse IP et l'appareil de vos connexions.",
    ),
    (
        "Qui les voit",
        "Chacun ne voit que ce que son rôle permet. Votre moyen de remboursement n'est visible "
        "que par la finance, et chaque consultation est journalisée.",
    ),
    (
        "Où elles sont hébergées",
        "En France, chez OVHcloud. Cloudflare protège l'accès au site et peut traiter le trafic "
        "aux États-Unis. Netim envoie les mails, Scaleway garde les fichiers.",
    ),
    (
        "Combien de temps",
        "Les pièces comptables 10 ans ; le registre du capital et les décisions toute la vie de "
        "la société ; les adresses IP et appareils 12 mois. Un compte désactivé est ensuite "
        "anonymisé, sauf pour les actionnaires et les fondateurs.",
    ),
    (
        "Vos droits",
        "Vous pouvez demander l'accès à vos données et leur rectification en écrivant à "
        "{contact}. Rien ne s'efface dans Jini : une correction est une écriture liée, avec son "
        "pourquoi.",
    ),
)
