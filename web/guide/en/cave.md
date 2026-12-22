# The cellar

The cellar keeps track of the bottles in the house: wines, beers, whiskies, rums, gins and other spirits. Like the stock, it belongs to a [household](foyers.md).

An **entry** describes a wine of a given vintage, or a spirit (name, estate or brand, region, grapes, drinking window…). It has one or more **bottles**, each with its place, size, price and purchase date, or, for a bottle received as a gift, who gave it and when. Another vintage of the same wine is another entry.

## The list

![The cellar list](images/cave.webp)

Entries are grouped by type (wines, whiskies, rums…). Each row shows the bottle's photo (or a drawn bottle if there is none), the name and vintage, a short line (the country, then the estate, brand or distillery; for a wine, after a dot of its colour), the number of bottles in the cellar (“2 btl”), with its level gauge next to it (always for a spirit, for a wine once opened), and, below, a spirit's ABV, or a wine's region and its drinking window:

- **Too early**: before the “Drink from” year;
- **Ready**: within its drinking window;
- **Drink soon**: the end of the window is near (6 months before, by default);
- **Past**: the window is over.

At the top, the button next to places switches from the **list** to **tiles** (one large photo per entry, two per row on a phone) and back; the device remembers your choice.

![The cellar as tiles](images/cave-grille.webp)

“Search” finds a wine by name, producer, region or appellation. The **Filters** button, right of the search, opens all the filters: type, state (“Opened”: entries with an open bottle; “Tasted elsewhere” and “To buy”, see below; “To complete”: imported entries still to complete, see below), drinking window, colour, place and “None left” (entries whose bottles have all been taken out). The list follows your choices as you go; “Show n items” closes the sheet, “Clear” removes everything. Active filters show below the search, each with a cross to remove it, and the button shows how many there are.

![The cellar filters](images/cave-filtres.webp)

On a computer, the “Add a bottle” button is at the top of the page, the filters sit above the list as on a phone, and three buttons at the top choose the view, remembered by the device:

- **Table**: aligned columns: name, country, region, estate or brand, ABV, window (for wines) and bottles;
- **Cards**: the phone row, one card per entry, over several columns;
- **Tiles**: more per row, with the same content as on a phone.

![The cellar as cards on a computer](images/cave-cartes.webp)

![The cellar on a computer](images/cave-ordinateur.webp)

The **gear** at the top right of each table opens a small window to pick the columns for that bottle type: tick or untick them and the table follows at once. A wine can show its vintage, colour, appellation and window; a whisky or rum, its category and age; all of them, the size, the household rating, your rating, the place of purchase and the place. Columns always keep the same order, and “Default columns” goes back to the start. The choice applies to your account, on all your devices.

![Choosing a type's columns](images/cave-colonnes.webp)

Click a column heading to sort the table by that column; click again to reverse the order. Entries without a value stay at the bottom. The device remembers the sort for each type. When there are many columns, the table scrolls sideways and the bottles column stays in view.

The Search tab and the home search also find bottles.

On the home screen, the “Drink now” tile shows the bottles to open first (past, then drink soon, then ready), “To buy” the wines to buy, and “Latest tastings” what the household has logged. Add them in Settings › Home, along with the “Add a bottle” shortcut.

## Adding a bottle

The + button (on a computer, “Add a bottle”) opens four tabs at the top of the screen: Search, Label, Barcode and By hand. The device remembers the last one chosen: the + takes you back to it next time (Search, the first time). Above them, “Bottles” or “Tasted elsewhere” says what you are adding.

![The tabs of “Add a bottle”](images/cave-ajout-onglets.webp)

- **Label**: “Take or choose a photo”; your phone offers to take a photo or pick one you already have (photo library, files). A vision model reads the label and fills in the entry (name, producer, vintage, appellation, colour…). Depending on your setting (Settings › Connections › AI reading), the photo is read by the house model, on the family server, or sent to your own AI service; the screen says so under the button. With no reading set up, the button is greyed out.
- **Barcode**: the camera opens with the tab, or type the code; mostly useful for spirits; name and brand come from Open Food Facts when it knows them. A bottle already in the cellar opens its entry directly, on “Add bottles”.
- **Search**: type the name of a bottle (or paste the address of its page on one of the sites); Popote searches Untappd (beers), La Maison du Whisky (whisky.fr, spirits), Whiskies du Monde (spirits, including bottles found nowhere else) and V and B (wines, beers and spirits) at the same time. “All sites” is chosen by default; the list next to “Search” lets you tick one or more sites to search only there (the button sums them up, for example “LMDW, WdM”). A bottle found on several sites, or in several sizes (“33 cl or 75 cl”), shows once, with a pill for each site; its sizes are offered when adding the bottles. A site that does not answer does not hold up the others: the screen says which one. Tap the right bottle: Popote reads its pages and combines them (name, producer, country, strength, style or appellation, grapes, age, cask, description, tasting notes, pairings, serving temperature, photo). The specialist site comes first for what the bottle is, V and B for the French texts and serving advice. When two sites disagree, the other value shows under the field (“On V and B: …”): “Use” swaps it with the field's value.
- **By hand**: the entry shows right under the tabs; the name is enough, the rest can wait. Switching tabs after you have started typing asks for confirmation.

After a reading (label, barcode or page found online), the draft shows on its own, with “Start over” to go back to the tabs.

At the top of the form, the camera adds or changes the photo and the red bin removes it; the type is picked on a single row (Wine, Beer, Whisky, Rum, Gin, Other). On a computer, the form spans two columns: the bottle and its texts on the left; details, bottles and pairings on the right.

After reading a label, the “Find its page online” button runs the search with the name and producer read, on the sites for that type of bottle. Tap “Use” on the right one: the draft takes its information and its photo (your label photo stays if no page has one). “None of these” closes the search. For a bottle already in the cellar, **Complete from…**, in its entry's ⋯ menu, runs the same search, filled in with its name. Choose the bottle: the “Complete the entry” sheet combines what the sites found say, with the site each field comes from. Empty fields are ticked by default; a field already filled is not, and shows its current value (and its source). Nothing is written before “Take N fields”. A bottle without a page on a site is linked to it, even with nothing ticked (“Link this page”). On the entry, the source is not repeated on every field: a single link to the page, in the ⋯ menu (“See on La Maison du Whisky”, “View on Whiskies du Monde”, “See on Untappd”, “See on V and B”). Just below, “Update from…” reads the page again and offers what has changed or is missing (and the photo, if the entry has none): tick what you take. A field you have edited is not ticked by default.

![A search on all sites: each bottle with the sites that have it](images/chercher-en-ligne.webp)

Adding takes two steps. **The bottle**: the entry (name, producer, vintage, details), then **Continue**. **In the cellar**: a reminder of the entry, then the number of bottles, where they go, their size and purchase. The pencil on the reminder, or the browser's back button, returns to the entry without losing anything. Nothing is saved before “Add to the cellar”: check the draft. For a wine, fields taken from a label or a database carry a badge (“Label”, “Open Food Facts”, “GrapeMinds”, “To check”) that disappears as soon as you change the field; for a spirit, only “To check” remains. If the cellar already has an entry with the same name, Popote offers to add the bottles to it rather than create a second one.

![The “In the cellar” step: the entry's reminder, then the bottles](images/cave-ajout-etapes.webp)

At the bottom of the draft, choose the number of bottles, their place, size and origin: **Bought** (price, purchase date and place) or **Gift** (no price; the date received and, if you like, who gave it). In a rack, they take the first free slots; move them afterwards if needed.

## The entry

![A wine entry](images/cave-fiche.webp)

At the top, the photo (tap it to see it full size, here as in the form), the name, the type, the **household rating** in stars, with the number of reviews when there are several (tap it, or “Rate” if there is none yet, to open the Review tab), then the **number of bottles** in the cellar (“2 btl”), with − and + right next to it; on the right, across these two lines, the level gauge of the current bottle. The estate, category and country are in the details. In the header, the bookmark marks the wine “To buy again” (see below) and the pencil edits the entry. The ⋯ menu drops down **Share** (a public link, see [Share a recipe or a bottle](partage.md)), the original page (on La Maison du Whisky, Whiskies du Monde, Untappd or V and B: “See on…”, “Update from…”), **Complete from…** and **Delete the entry**, with confirmation. An entry written in a language other than yours is translated from this menu too (**Translate into English**, then **See the original**, **Edit the translation**, **Translate again**): the description, tasting notes, pairings and ageing are translated, never the name of the wine or the estate. A discreet line, in the Description tab, says so. Everything works as for recipes (see [Recipes](recettes.md)); the **Language of the text** is set in the entry's form.

Below, the **Details** card shows all the fields of the entry, in boxes on two columns; each imported field keeps its source. Then tabs:

- **Description**: the description, the pairings and the drinking window, when the entry has some;
- **Notes**: the tasting notes (nose, palate, finish), the producer's tasting note and the taste profile, when the entry has some;
- **Bottles**: the bottles in the cellar, where they are and their size, “Add bottles” and the bottles taken out;
- **Review**: your review and the tastings;
- **Recipes**: with the Recipes module, the cocktails that use this spirit; for a wine, the dishes that use it and the recipes that go with it.

The first tab opens by default; the one you pick stays selected while you are on the entry.

On a computer, the entry is laid out in two columns: on the left, the photo and the details stay in view; on the right, the tabs.

![The entry on a computer](images/cave-fiche-ordinateur.webp)

### Change the quantity in one tap

![The quantity at the top of the entry](images/cave-quantite.webp)

- **−** takes out a bottle right away, marked as drunk (the opened bottle first, if there is one).
- **+** adds a bottle right away like the last one: same place, size, price and purchase; in a rack, the first free slot.

One entry keeps every size of a bottle (a beer in 33 cl and 75 cl, a wine and its magnum): the size belongs to each bottle, chosen when adding it. When the cellar holds several, they show under the number (“2 × 33 cl · 1 × 75 cl”) and **−** and **+** ask which one: **−** takes out, in that size, the opened bottle, otherwise (beer) the one to drink first; **+** adds one like the last of that size, or “Another size…” opens adding bottles. With a single size, **+** adds right away; for another size, use “Add bottles” in the **Bottles** tab.

The message that appears offers **Undo** for a few seconds: the bottle taken out gets its slot back (if still free) and its level, the bottle added disappears. To add several bottles or store them elsewhere, open the **Bottles** tab then “Add bottles”; for a bottle given away or broken, or to log the tasting, use ⋮ next to the bottle.

With the Recipes module, the **Recipes** tab of a wine shows the dishes that use it, then the family's recipes that go with it, based on its pairings or, failing that, its colour (see [Recipes](recettes.md)). That of a spirit shows the cocktails that use it (see [The cellar in recipes](recettes-et-stock.md)).

In **Bottles**, tap ⋮ next to a bottle: the sheet first shows its **level** (see below), then:

- **Take out**: drunk, given away or broken. For a bottle drunk, you can log the tasting right away (rating, comment, where, with whom, date).
- **Move**: to another place; for a rack, you then choose the slot.
- **Bought or gift**: changes the origin of a bottle already in the cellar, bought or a gift, with its price, date and place of purchase, or who gave it. “Apply to the n bottles of this wine” (ticked to start with) does the same for all the bottles of this entry in the cellar.
- **Remove**: only for a mistake. A bottle drunk or given away is better taken out, to keep its history.

![The “Bought or gift” sheet](images/cave-achat-ou-cadeau.webp)

“Taken out” keeps the bottles that left, with their date; “Put back” undoes a mistaken take-out.

In the **Review** tab, **My review** is your rating and comment on this wine; the household rating is the average of the reviews. **Tastings** record each bottle opened: the date, the rating, where (restaurant, at friends'…), with whom. Everyone edits or deletes their own.

A bottle planned for a shared meal shows “Planned for …” under its quantity: tap it to open the meal. It isn't reserved or taken out; after the meal, the label offers to take it out.

## To buy

On a wine or spirit entry, the **bookmark** at the top, next to the pencil, adds it to the to-buy list, shared by the household: it fills in and the entry shows “To buy”. Tap it again to take it off. When you take out the last bottle of an entry, the “Take out” sheet also offers a “To buy” box, unticked: tick it if you want to buy more. A wine tasted elsewhere gets there with the “I'd like to buy some” box (see below).

The mark goes away by itself when this wine is back in the cellar: bottles added to its entry, or a take-out undone with “Put back”.

In the cellar, the “To buy” filter shows these wines, in the cellar, none left or tasted elsewhere, grouped by place of purchase (the latest one recorded on their bottles), otherwise by producer. “Copy the list” copies it all, group by group, to paste wherever you like. This list is never sent to Listo: you buy wine again from a wine shop or a producer, not at the supermarket.

![The “To buy” filter](images/a-racheter.webp)

On the home screen, the “To buy” tile shows the latest marked wines with their place of purchase or producer; add it in Settings › Home if you have already customised your home screen.

## Tasted elsewhere

A wine or spirit you had at a restaurant or at friends' can be logged without having it in the cellar. In **Add a bottle**, choose **Tasted elsewhere** at the top, then how to find it, as for a bottle: label photo, barcode, online search or by hand. The first step keeps the entry (name, producer, vintage, GrapeMinds…); the second, instead of the bottles, is the **Tasting**: rating, comment, where, with whom, date. A rating or a comment is enough. Tick **I'd like to buy some** to put it on the “To buy” list. If the cellar already has this wine, Popote offers to log the tasting there.

![Logging a wine tasted elsewhere](images/goute-ailleurs-formulaire.webp)

In the cellar, these entries are kept apart: the **Tasted elsewhere** filter shows them with the date and place of the latest tasting and their rating; they don't count as bottles and don't show under “All”.

Their entry shows “Tasted elsewhere”, the average rating of the tastings and a single tab, **Tastings**, to add more. The day you buy some, **I bought some** adds the bottles: the entry becomes an ordinary one, keeps its tastings and leaves “To buy”.

![The entry of a wine tasted elsewhere](images/goute-ailleurs-fiche.webp)

With access limited to some places, “Tasted elsewhere” isn't offered: an entry without a bottle has no place.

## Beers

A beer has no vintage: one entry per beer, with the **brewery**, country, strength, **colour**, **style**, **bitterness** (IBU), serving temperature, description and pairings.

The colour is picked with one tap (blond, white, amber, red, brown, black). The style comes from a list sorted by family (lagers, ales, Belgian and French, wheat, dark, sour and fruit, seasonal): IPA, dubbel, tripel, quadrupel, stout, saison… If yours is missing, choose “Other…” and type it: it then comes back in the list, under “Your styles”, for the household's other beers. Styles read on Untappd or V and B are matched to the list (“Belgian Tripel” becomes “Tripel”), and a style that is only a colour (“Blonde”) goes into the colour.

![A beer's colour and style in the form](images/cave-biere-style.webp)

In **Filters**, when only the “Beer” type is chosen, the colour and style of the cellar's beers are added to the filters. The table can show a “Colour” column.

![A beer's entry](images/cave-biere.webp)

Each batch of bottles has its **Best before** date, under “Bottles” in the form (sizes offered: 25, 33, 37.5, 44, 50 and 75 cl). Bottles bought on different dates can each have their own: the entry, the list and the table show the nearest one. In the 30 days before it, the entry shows “Drink soon”, then “Date passed”; the beer appears in the “Drink now” tile on the home screen and, if you receive them, in the [notifications](notifications.md).

A beer has no level: **−** takes one out at once, as drunk, starting with the one to drink first.

A beer is searched on Untappd and V and B, like any bottle (see the “Search” tab above); a beer linked to Untappd can be updated from its entry's ⋯ menu (“Update from Untappd”).

## Spirits

The form for a spirit adapts to its type:

- **Whisky**: category (single malt, blend, bourbon…), bottler (official or independent), age, cask, peat, and three boxes: non chill-filtered, no added colouring, limited edition;
- **Rum**: category (agricole, traditional, molasses, spiced), area, age, cask, added sugar (g/L);
- **Gin**: style (London Dry, Old Tom…), botanicals.

The description and reference notes (nose, palate, finish) are the producer's or a merchant's; your own opinion goes in “My review”. On the entry, the ticked boxes show as badges under the name.

### A bottle's level

![A bottle's level](images/spiritueux-niveau.webp)

A bottle starts full. Tap its gauge to choose its **level**, in quarters (full, ¾, ½, ¼): it is saved and the sheet closes. The gauge can be tapped wherever it shows: in the cellar's list, tiles and table, in a place, on the right at the top of the entry, or on the bottle in “Bottles”. In the list, the gauge is the opened bottle's (the oldest one), otherwise a full bottle's; a wine only shows one once opened, on its entry it is always there.

Nothing to open by hand: a level below “Full” marks the bottle **opened** (with today's date); setting it back to “Full” closes it again. An opened bottle with no known level counts as ¾.

- **Bottle finished**: it leaves the cellar, as drunk; logging the tasting is optional. From a list, this button opens the entry on that step.

## Completing a wine with GrapeMinds

GrapeMinds is a wine database. “Complete with GrapeMinds”, on a wine entry or in the draft, offers what is missing: region, country, grapes, description, tasting notes, food pairing, taste profile and estimated drinking window.

1. If the household already knows this wine (same producer, same name, whatever the vintage), its information shows straight away, with no request.
2. Otherwise, “Search” queries GrapeMinds with your key (1 request), then you pick the right wine among the results, “This one” (2 requests). The wine is then kept for the whole household.
3. Tick what you want to use. Fields already filled in are not ticked: your entry is only replaced if you tick it.

![The fields offered by GrapeMinds](images/grapeminds.webp)

Fields used are marked “Source: GrapeMinds” and stay editable. The suggested drinking window is an estimate. If GrapeMinds is still preparing it, the window offers to try again a little later.

Searching a new wine needs your own GrapeMinds key (the free plan gives 250 requests a month): see [Settings](reglages.md), Connections. Without a key, wines the household already found stay visible.

## Places

The places icon, at the top of the list, opens the rooms (Cellar, Living room, Garage…) and their places:

- **Rack with slots**: rows (A, B, C…) and columns (1, 2, 3…). Each slot shows the wine's colour and the last two digits of the vintage.
- **Shelf** and **Box**: no slots.

![A rack](images/casier.webp)

In a rack, tap a bottle, then the slot to put it in. Tap an occupied slot: the two bottles swap. “Open entry” opens the entry of the chosen bottle.

A place's page shows its bottles like the cellar list, as rows or tiles (the button at the top, next to the pencil, keeps the same choice as the cellar), with the number of bottles next to the name. One row per wine, whatever its type: each row says what it is. Under a rack's grid, “In the rack” gives each wine's slot in a badge (A3, or B3, B4, B5 for several bottles); “No slot” lists the ones still to store: tap one, then its slot.

![A rack's bottles, with their slot](images/casier-liste.webp)

Adding, renaming or deleting a place needs “Edit” access to the cellar. A rack cannot shrink while bottles sit in the slots to remove. Bottles from a deleted place stay in the cellar, with no place.

## Importing a spreadsheet

To bring in a cellar kept elsewhere: [Settings](reglages.md) › Modules › Cellar › **Import a spreadsheet** (or the link under an empty cellar). You need “Edit” access to the cellar. Three steps:

1. **File**: a CSV or Excel (.xlsx) file, kept by hand or exported from another cellar app. One row per wine with its quantity, or one row per bottle; the first row names the columns. Choose the place where all the bottles will go (without a slot: you'll store them afterwards) and the type of rows that don't say. A “Type” or “Colour” column wins: red, white, rosé, champagne… make a wine; whisky, rum, gin, beer, cognac… the matching type.
2. **Columns**: for each Popote field (name, producer, vintage, colour, quantity, size, price, purchase date, drinking window, rating, comment…), the file column that fills it, with an example. Usual column names, in English or French, are recognised automatically; choose “None” to leave a field empty. Only the name is required.
3. **Check**: the number of entries and bottles, the rows left out (no name, zero quantity) and the values read differently (“NV”: non-vintage). **Already in the cellar** lists the wines you already have (same type, name, producer and vintage): their bottles are added to the entry, and a rating you already gave stays. **New entries** lists the rest. Untick what you don't want. Nothing is saved before **Import N bottles**.

![Choosing the columns, then checking before the import](images/cave-import.webp)

Rows of the same wine make a single entry. The file isn't kept. Imported fields carry the source “imported spreadsheet”.

### Completing imported entries

An entry from a spreadsheet has no photo or description. At the end of the import, **Complete the N entries** goes through them one by one:

- Popote looks the entry up on the cellar's sites (V and B, whisky.fr…, depending on the type); you can change the search as in **Complete from…**.
- Tap the right result: the “Complete the entry” sheet shows what can be taken, ticked by default for empty fields. **Take N fields · next** saves and moves to the next entry. Nothing is written without that button.
- **Skip** leaves the entry as it is; **Stop** goes back to the cellar. “Entry 3 of 21” and the bar show where you are.

Later, the cellar's **To complete** filter shows imported entries that still have no photo or link to a site; its **Complete** banner starts the queue again. An entry linked to a site or with a photo leaves it. Each entry can also be completed on its own, with **Complete from…** or GrapeMinds.

![At the end of the import, then the “Complete entries” queue](images/cave-completer.webp)

## Cellar settings

In [Settings](reglages.md) › Modules › Cellar:

- **Types shown**: hide the types you don't care about (rums, for example). They disappear from your menus, home and search; nothing is deleted, and others in the household still see them.
- **“Drink soon” alert**: 3, 6, 12 or 24 months before the end of the drinking window.
- **AI reading**: the row says who reads your label photos; tap it to set it in Settings › Connections › AI reading (see [Settings](reglages.md)):
  - **At home first, otherwise Claude** (or the name of your service): your service only if the family server does not find the name;
  - **At home only**: photos never leave the server;
  - **Claude only**: each photo goes to your service;
  - **Nobody**: you add by barcode or by hand.

## Access

The household owner sets each person's access to the cellar (None, View, Edit), the bottle types they see and, if needed, the visible places: see [Households](foyers.md). With read-only access, one can still rate a wine and add tastings.
