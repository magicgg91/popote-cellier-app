# Recipes and stock

With the Recipes and Stock modules both on, a recipe knows what you already have, and the stock keeps up with what you cook.

## With my stock

In the recipe list, the "With my stock" filter compares every recipe with the household's stock.

![The recipes you can make with the stock](images/avec-mon-stock.webp)

- **Use soon**: products that expire in the next few days. Recipes that use them come first, with the "Uses" tag.
- **Everything's there**: the recipes you can make right away.
- **1 or 2 ingredients missing**: with what's missing. "Send the missing items" (or "Copy" without Listo) opens the list of these ingredients; untick what you don't want, then send or copy.

Salt, pepper, oil and water count as always there, unless the recipe gives an amount in grams or centilitres. The "With my stock" tile on the home page shows the first of these recipes; add it in Settings › Home if your home page is already customised.

## What am I missing?

On a recipe page, choose the number of people, then “What's missing”. The “What am I missing?” screen opens.

![What's missing for a recipe](images/manque.webp)

- **The score**: how many ingredients are in the household's stock (choose the household if you have several).
- **To buy**: what's missing, entirely (“none in stock”) or partly (“50 g missing”). Tick what goes on the shopping list.
- **Already in stock**: with the quantity available.
- **Not tracked in the stock**: salt, pepper, water… anything that has no product.

“Copy the shopping list” copies the ticked ingredients with their quantities, ready to paste into your shopping list. With Listo linked, “Send to Listo” sends them, each to its own list: see [Send to Listo](listo.md).

### An ingredient wrongly recognised

Popote matches each ingredient to a product by its name (“coffee” finds “Coffee beans”, “Gruyère cheese” finds “Gruyère”). If it gets it wrong, tap the ingredient and choose the right product, or “Not tracked in the stock”. Popote remembers this for the household, in all recipes; “Let Popote recognise it” cancels that choice.

## Removing the ingredients after cooking

At the end of cooking mode (or at the bottom of “What am I missing?”), “Remove the ingredients from stock” shows what will be deducted:

![Removing after cooking](images/retrait.webp)

- A tick box for each product and the quantity to remove, which you can change. An ingredient without a quantity (salt) stays unticked: tick it and enter the quantity to remove it.
- When the recipe and the stock don't count in the same unit (“1 cup” of flour for a stock in grams), the line recalls what the recipe says and asks what “1 cup” equals in the stock's unit; the quantity to remove is worked out. “Remember for…” (ticked by default) keeps this equivalent for the product: next time, the line shows “1 cup = 120 g” and the quantity is already filled in.
- What will happen: “1 will be left”, the batch to use first when there are several, or “all the stock”.
- Untick what you didn't take from the stock.

Nothing is removed before “Remove from stock”. The batch that expires soonest goes first; an empty batch disappears. “Not now” goes back to the recipe without changing anything.

### A product's equivalents

Remembered equivalents appear on the product's page, in the stock, below its batches.

![The flour's equivalents](images/equivalences.webp)

- Each one says where it comes from: remembered when taking out stock (with the date and the recipe) or entered by hand. Tap it to edit or delete it.
- “Add an equivalent”: choose the unit (a cup, a spoon, a piece…) and what it equals in the product's unit.
- An equivalent also works for the units of its family: “1 cup = 120 g” works for “½ cup”, “1 tbsp = 10 g” for teaspoons. Between grams and kilos, or centilitres and litres, you don't need one: Popote converts on its own.

## The cellar in recipes

With the Cellar module on as well, the wine and spirits in a recipe are also looked for in the household's cellar: a cocktail is a recipe in the “Drink” category, and its servings are counted in glasses.

![A cocktail against the stock and the cellar](images/recette-cave.webp)

In “What am I missing?”, the **In the cellar** part shows the bottle found for each ingredient (“whisky”, “red wine”, “cognac”…), opened or to open, with where it is. A bottle at a quarter is flagged “nearly empty” and still counts. The score then says “in the stock and cellar”. An ingredient that neither the stock nor the cellar has goes on the shopping list.

Popote looks by the name of the entry or of the producer, by the type (gin, rum, whisky), by the subtype of another spirit (cognac, vermouth…) and by the colour of a wine. It only counts bottles that are there and that you can see. A stock product with the same name that is in stock comes before the cellar.

### Choosing the bottle

![Choosing the bottle for an ingredient](images/choix-bouteille.webp)

Tap the ingredient to choose another bottle. **Opened** bottles come first, then those **in the cellar**, cheapest first; bottles **to keep** (not ready to drink yet) are suggested last. As with the stock, Popote remembers it for this household, in every recipe.

- **Show the whole cellar**: every bottle, even those that don't look like the ingredient.
- **Not from the cellar for “…”**: the ingredient is only looked for in the stock.
- **Let Popote choose** undoes the choice.

From an ingredient to buy, “Pick a bottle from the cellar” opens the same choice.

### After the recipe

![Updating the cellar after the recipe](images/apres-recette.webp)

At the bottom of “What am I missing?”, “After the recipe: stock and cellar” shows, below the stock, one line per bottle with the suggested action:

- closed bottle: **Open**;
- wine used whole (75 cl for a 75 cl bottle): **Take out**, marked as drunk;
- bottle already opened: **Level**, with its current level; tap the new level, or “Take out” if it is empty.

Change what's wrong, or choose **Nothing**. Nothing changes before “Confirm”.

### On a bottle's page

![The cocktails for a bottle of gin](images/cocktails.webp)

The **Recipes** tab of a spirit shows the **cocktails with this bottle**; that of a wine, the **dishes with this bottle** (those that call for red wine, for a red), then “Cook with”, the pairings. Each recipe gives the amount used and what is still missing from the stock and cellar.

In “With my stock”, the cellar counts too: the bottle used shows as a tag (“Gin des Côtes (cellar)”), and the **Drinks** choice keeps only cocktails and other drinks.
