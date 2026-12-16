# Import a recipe

A recipe found on a website or received in a message is imported in two stages: Popote reads it, then you review it. Nothing is saved before you've reviewed it.

Importing starts from the “Add a recipe” button (+) of the recipe list: its **Search** (a name or a page address), **Text** and **Photo** tabs import, the last one, **By hand**, opens the empty form (see [Recipes](recettes.md)).

## Search the websites

“Search” tab, the first one: type a dish or an ingredient, then “Search”. Popote asks Marmiton, 750g, CuisineAZ, Ptitchef, Cookomix (Thermomix recipes) and Papilles et Pupilles at the same time and mixes their results, with the rating, the number of ratings and the time when the site gives them. The button left of “Search” picks the websites; your choice is kept, and a website added to Popote later is ticked by default.

![The “Search” tab with results from three websites](images/import-search.webp)

Tap a recipe for a preview: servings, times, ingredients and number of steps. “Import this recipe” takes it to the review, like a pasted link; “Open on …” shows the website's page. A recipe you've already imported from that page shows “Already in your recipes” and opens your copy.

A website that doesn't answer is flagged under the list; the other results stay. The search only runs when you ask, one page of results at a time.

## From a link

In the same field of the “Search” tab, paste the page's address (the six websites above and most recipe websites), then “Search”: an address isn't searched, the recipe on that page is read straight away. A link shared from another app lands in the same place and is read at once. The title, servings, times, ingredients, steps and photo are picked up. If the page doesn't publish its recipe in the usual format, a second reader that knows the layout of several hundred websites takes over. For Cookomix, the steps are the page's grouped ones rather than the Thermomix micro-steps, and quantities written after the name (“Chou-fleur - 700 grammes”) are read properly.

## By copy and paste

“Text” tab, for a website that refuses automatic reading, a message or a typed recipe: paste the text, then “Read the text”. If a site often refuses, the administrator can also change the [browser name](reglages.md#administration) under which Popote requests pages. The headings “Ingredients” and “Instructions” help with reading.

Recipes in English or French are both read: “2 cups flour”, “1 pinch of salt”, “Serves 6”, the headings “Ingredients” and “Method”. Ounces (oz), pounds (lb) and fl oz count as grams and millilitres for the stock.

## From a photo or a PDF

![The “Photo” tab with two photographed pages](images/import-photo.webp)

“Photo” tab, for a recipe from a book, a handwritten card or a PDF:

- “Camera” takes a page, “Choose…” picks photos or a PDF already on the device. One photo per page, 4 pages at most; “+ Page” adds the next one, the cross removes a page.
- Take the pages straight and sharp, with readable text, then “Read the recipe”. Reading can take up to a minute.
- Reading goes through the same service as cellar labels: the house model, your own AI service, or one then the other (Settings › Connections › AI reading). The line under the buttons says which will read, and how many readings your service has done this month: each import counts as one, within the same limit as the cellar.
- A PDF that contains text can be read even without a reading service. A scanned PDF goes through its images, like photos. Beyond 4 pages, only the first ones are read, and the review says so.
- The pages do not become the recipe's photo, and the PDF is not kept.

Lines that could not be read with certainty are outlined in the review: check them before saving.

## Reviewing

![Reviewing an imported recipe](images/import.webp)

- Each field read carries a badge: **Read from the page**, **Read from the text**, **Read from the photo**, **Read from the PDF**, **Inferred**, or **To check** when Popote isn't sure. A badge disappears as soon as you change the field.
- The original text of an ingredient stays visible so you can compare.
- In French, a preparation written after the name (“oignon émincé”, sliced onion; “beurre en dés”, diced butter) becomes the ingredient's detail: the shopping list will say “oignon”. A product sold as it is (“gruyère râpé”, grated Gruyère; “tomates pelées”, peeled tomatoes; “viande hachée”, minced meat) keeps its full name. Units are recognised in French and as metric abbreviations (g, kg, ml, cl, l).
- If the family already has a recipe with the same title, Popote says so and offers to open it.
- “Save” adds the recipe; “Discard” keeps nothing.

The equipment (oven, blender, cooking robot…) is guessed from the steps, with the **Inferred** badge: check it before saving. A Cookomix recipe is always marked "Cooking robot".

The recipe keeps a record of where it came from (website, pasted text, photo or PDF, date of import) and can be edited like any other.
