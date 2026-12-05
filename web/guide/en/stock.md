# Stock

The stock keeps track of what's in the house: pantry, fridge, freezer, household products. It belongs to a [household](foyers.md).

## The household shown

With several households, the household name at the top of the screen lets you switch household; Popote remembers the last one chosen. With read-only access, the stock is shown with nothing to edit.

## The list

![The stock list](images/stock.webp)

Products are grouped by location (Fridge, Freezer, Cupboard, Pantry to start with). For each one: the quantity in stock and the nearest date.

- **Use soon**: “use by” within 3 days, “best before” within 7 days, or already past.
- **Below threshold**: less than the product's “Alert below” quantity.
- **Usual items**: the products you always buy again.

There's a filter for each alert, and “Search for a product” filters by name or brand. The Search tab and the search on the home page also find products from the household shown.

With the “Below threshold” and “Usual items” filters, “Copy the shopping list” copies the products shown, with the quantity missing to get back to the threshold when one is set. If you've linked your Listo, “Send to Listo” sends them directly, each to its own list: see [Send to Listo](listo.md). A product page also has this button.

On the home page, the “Use soon” and “Below threshold” tiles show the products of the household shown, most urgent first; “All” opens the filtered list. You add them in Settings › Home, along with the “Scan a product” shortcut.

## Products and batches

A product (name, brand, location, category, unit) has one or more **batches**: what was bought together, with its quantity and dates (bought, use by, best before).

- **Add a batch**: on the product page, for a new purchase.
- **Edit a batch**: tap it to change its quantity or dates, or remove it.
- **Restocking**: “Alert below” sets the alert threshold; “Usual item” marks a product you always buy again, so you can find it in the “Usual items” filter.

A cooked recipe draws first from the batch that expires soonest.

Locations are managed on the household page (Settings › Households), with “Edit” access to the stock: add, rename, delete. Products in a deleted location stay, with no location.

## Scanning a product

The stock's + button opens the scanner. Point the camera at the barcode:

- **Product already in the household's stock**: its page opens on “Add a batch”.
- **New product**: the page is pre-filled from Open Food Facts, a collaborative product database (name, brand, pack quantity, photo). The name is taken in your account's language when the database has it. Only the barcode is sent to it.

Fields picked up carry an “Open Food Facts” badge, or “To check” for the unit, which is inferred from the database text. A badge disappears as soon as you change the field.

> Without a camera (refused, missing, or an address without https), type the code under the frame. “Product without a barcode” opens a blank page.

## Quick entry

To put the shopping away in one go, use “Quick entry” (from the scanner): type “6 eggs, 1 kg flour, 2 l milk”, one product per line or separated by commas.

![Quick entry](images/saisie.webp)

The preview updates as you type, without saving anything:

- Each line is matched to a product in the household, ignoring accents, capitals and plurals (“egg” finds “Eggs”, “coffee” finds “Coffee beans”).
- Several possible products: choose one, or “New product”. A new product asks for its location.
- Units are converted (g and kg; ml, cl and l). An incompatible unit is flagged: correct or remove the line.

“Add” saves everything at once; dates are then set on each product.
