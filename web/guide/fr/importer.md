# Importer une recette

Une recette trouvée sur un site ou reçue dans un message s'importe en deux temps : Popote la lit, puis vous la relisez. Rien n'est enregistré avant votre relecture.

L'import se fait depuis le bouton « Ajouter une recette » (+) de la liste des recettes : ses onglets **Chercher** (un nom ou l'adresse d'une page), **Texte** et **Photo** importent, le dernier, **À la main**, ouvre le formulaire vide (voir [Recettes](recettes.md)).

## Chercher sur les sites

Onglet « Chercher », le premier : tapez un plat ou un ingrédient, puis « Chercher ». Popote interroge Marmiton, 750g, CuisineAZ, Ptitchef, Cookomix (recettes Thermomix), cocktail.fr et 1001 Cocktails (cocktails) en même temps et mêle leurs résultats, avec la note, le nombre d'avis et la durée quand le site les donne. Le bouton à gauche de « Chercher » choisit les sites ; votre choix est gardé, et un site ajouté plus tard à Popote est coché d'office.

![L'onglet « Chercher » avec des résultats de trois sites](images/import-search.webp)

Touchez une recette pour un aperçu : personnes, temps, ingrédients et nombre d'étapes. « Importer cette recette » la mène à la relecture, comme un lien collé ; « Ouvrir sur … » montre la page du site. Une recette que vous avez déjà importée de cette page porte « Déjà dans vos recettes » et ouvre votre fiche.

Un site qui ne répond pas est signalé sous la liste, les autres résultats restent. La recherche se lance à votre demande, une page de résultats à la fois.

## Depuis un lien

Dans le même champ de l'onglet « Chercher », collez l'adresse de la page (les sites ci-dessus et la plupart des sites de recettes), puis « Chercher » : une adresse n'est pas cherchée, la recette de la page est lue directement. Un lien partagé depuis une autre appli arrive au même endroit et se lit tout de suite. Le titre, les personnes, les temps, les ingrédients, les étapes et la photo sont repris. Si la page ne publie pas sa recette dans le format habituel, un second lecteur, qui connaît la mise en page de plusieurs centaines de sites, prend le relais. Pour Cookomix, les étapes sont celles de la page, regroupées, plutôt que les micro-étapes du Thermomix, et les quantités écrites après le nom (« Chou-fleur - 700 grammes ») sont bien lues.

## Par copier-coller

Onglet « Texte », pour un site qui refuse la lecture automatique, un message ou une recette tapée : collez le texte, puis « Lire le texte ». Si un site refuse souvent, l'administrateur peut aussi changer le [nom de navigateur](reglages.md) sous lequel Popote demande les pages. Les intertitres « Ingrédients » et « Préparation » aident la lecture.

Une recette en anglais se lit aussi : « 2 cups flour », « 1 pinch of salt », « Serves 6 », les intertitres « Ingredients » et « Method ». Les onces (oz), livres (lb) et fl oz comptent comme des grammes et des millilitres pour le stock.

## Depuis une photo ou un PDF

![L'onglet « Photo » avec deux pages photographiées](images/import-photo.webp)

Onglet « Photo », pour une recette de livre, une fiche manuscrite ou un PDF :

- « Photographier » prend une page, « Choisir… » reprend des photos ou un PDF déjà sur l'appareil. Une photo par page, 4 pages au plus ; « + Page » ajoute la suivante, la croix retire une page.
- Prenez les pages droites et nettes, texte bien lisible, puis « Lire la recette ». La lecture peut prendre jusqu'à une minute.
- La lecture passe par le même service que les étiquettes de la cave : le modèle de la maison, votre propre service d'IA, ou l'un puis l'autre (Réglages › Connexions › Lecture par IA). La ligne sous les boutons dit lequel lira, et combien de lectures votre service a faites ce mois-ci : chaque import en compte une, dans le même plafond que la cave.
- Un PDF qui contient du texte se lit même sans service de lecture. Un PDF scanné passe par ses images, comme des photos. Au-delà de 4 pages, seules les premières sont lues, et la relecture le dit.
- Les pages ne deviennent pas la photo de la recette, et le PDF n'est pas gardé.

Les lignes que la lecture n'a pas pu lire avec certitude sont entourées dans la relecture : vérifiez-les avant d'enregistrer.

## La relecture

![La relecture d'une recette importée](images/import.webp)

- Chaque champ lu porte une pastille : **Lu sur la page**, **Lu dans le texte**, **Lu sur la photo**, **Lu dans le PDF**, **Déduit**, ou **À vérifier** quand Popote n'est pas sûr. Une pastille disparaît dès que vous changez le champ.
- Le texte d'origine d'un ingrédient reste visible pour comparer.
- Une préparation écrite après le nom (« oignon émincé », « beurre en dés ») passe en précision de l'ingrédient : la liste de courses dira « oignon ». Un produit vendu tel quel (« gruyère râpé », « tomates pelées », « viande hachée ») garde son nom entier.
- Si la famille a déjà une recette du même titre, Popote le signale et propose de l'ouvrir.
- « Enregistrer » ajoute la recette ; « Abandonner » ne garde rien.

L'équipement (four, mixeur, robot cuiseur…) est deviné d'après les étapes, avec la pastille **Déduit** : vérifiez-le avant d'enregistrer. Une recette de Cookomix est toujours marquée « Robot cuiseur ».

La recette garde la trace de sa provenance (site, texte collé, photo ou PDF, date de l'import) et reste modifiable comme les autres.
