# Data and privacy

Popote & Cellier runs on a server belonging to the family: your recipes, stock, cellar and settings stay there. This page explains what leaves it, what is kept and for how long, and how to get or erase your data.

## What goes to other services

Nothing leaves without an action of yours, and only what is needed:

- **Open Food Facts**: the barcode scanned or typed, to fill in a stock product or a spirit.
- **AI reading service** (the house model, Claude or the service linked in Settings › Connections): the photo of a bottle label, or the photo and pages of a recipe PDF to import. Depending on the service chosen, this image leaves the house; the house model runs on your own network. For a **translation**, the same service gets the texts of the recipe or entry (title, ingredients, steps, description, notes), with no photo or person's name.
- **GrapeMinds**: the estate and the name of the wine, with your own key.
- **La Maison du Whisky**: the name searched, to suggest spirit entries.
- **Import from a link**: the server opens the recipe page, like a browser; the site sees the server's address, not yours.
- **Listo**: the products you send, to your own Listo.
- **Linked AI assistant** (Settings › Connections › AI assistants): what you allow it to read, in the modules chosen.
- **Phone notifications**: they go through the browser's notification service (Google, Apple, Mozilla or Microsoft), encrypted: that service cannot read them.
- **Updates**: the server asks GitHub whether a new version exists, without sending any of your data. The administrator can turn this check off.

Popote has no ads, no trackers, and loads no font or script from another site.

## What is kept, and for how long

- Your data stays on the server as long as your account exists.
- **Sessions**: a session unused for 7 days closes by itself.
- **Security log** (sign-ins, password changes…): one year, read only by the administrator.
- **AI assistant log**: 30 days.
- **Guests of a shared meal** without an account: their first name and message are erased seven days after the meal.
- **Copy of the database** made before a restore: 30 days.
- **Keys and passwords**: never in plain text; passwords are hashed, API keys encrypted, and nobody, not even the administrator, can read your key back.

## On your phone or computer

To work offline, the app keeps a copy of what you have viewed. **Signing out** erases this copy, your drafts and your preferences from this device (except appearance and language), and turns off phone notifications. If changes are still waiting for the network, Popote warns you first.

## Getting or erasing your data

- **Export**: Settings › My account › Export my data gives an archive readable without the app (your recipes, households, stock, cellar, notes, settings and photos).
- **Correct**: every entry, every imported field can be edited.
- **Erase**: the administrator can delete your account (see [Family accounts](comptes.md)). Your personal data goes with it; the family's recipes stay, without your name. Export your data first if you want to keep it.
