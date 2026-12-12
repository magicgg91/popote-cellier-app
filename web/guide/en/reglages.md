# Settings

Settings open on your account card, followed by two groups: **General** and **Information**.

![Settings on a phone](images/reglages.webp)

## My account

The card at the top of the settings opens **My account**. Everything in it only affects you.

- **Password**: changing it closes your open sessions on other devices. If the server has an identity provider, this page also says whether your account is linked to it: it gets linked the first time you sign in with it, with the same username.
- **Two-factor authentication** (optional): the badge shows whether it's on. As well as the password, a 6-digit code from an authenticator app (Aegis, 2FAS, Google Authenticator, Bitwarden…). Scan the QR code, enter a code to check, then keep the **recovery codes** somewhere safe: they're only shown once, and each one replaces the phone code once.
- **Appearance**: the row shows the current theme and colour; tap it to open its page. The theme: light, dark, or auto, which follows your phone. The accent colour (terracotta, olive, blue, plum, fir or graphite) tints the whole app. These choices only apply to you, on all your devices.
- **Language**: French or English. “Automatic” follows your browser's language. This guide follows the same choice.
- **Connections**: the services linked to Popote, one block per service. Closed, a block says in one line how the service stands (connected, key saved, requests left…); tap it to open it.
  - **Listo**: your Listo address and the connection that enables “Send to Listo”. See [Send to Listo](listo.md).
  - **GrapeMinds** (with the Cellar module): your GrapeMinds API key, to complete wine entries (see [The cellar](cave.md)). Paste the key, then “Save the key”; “Test the connection” checks that GrapeMinds accepts it and updates the number of requests left this month. The key is encrypted on the server and never shown again: only its last 4 characters are. Nobody else, not even the administrator, can read it. “Replace the key” and “Delete the key” are next to it.
  - **AI reading** (with the Cellar or Recipes modules): who reads cellar labels and recipes from photos or PDFs ([Import a recipe](importer.md)). Closed, the block shows the current choice. **Who reads your photos**: the house model first then your service, the house model only (no photo leaves the server), your service only, or **Nobody** (adding by barcode or by hand only); only the possible choices are offered. **AI service**: your own service, to read cellar labels and recipes from photos or PDFs ([Import a recipe](importer.md)): OpenAI (ChatGPT), Anthropic (Claude), Mistral, Gemini, OpenRouter, or an OpenAI-compatible address (Ollama on your computer, LM Studio…). Choose the service, keep the suggested model or change it, paste your API key, then “Save”; “Test the connection” checks that the service answers and knows the model. A consumer subscription (ChatGPT Plus, Claude Pro…) does not come with a key: it is created in the provider's developer console. As with GrapeMinds, the key is encrypted and never shown again, not even to the administrator. The monthly cap limits the number of reads by your service. “Edit” opens the form, “Close” folds it. The administrator finds the **house model** below it: see [Family accounts](comptes.md).
  - **AI assistants** (if the administrator opened them): the address to give your AI assistant, your connections, what each one did, “Disconnect”. See [Using Popote with an AI assistant](assistants-ia.md).

![Settings › Connections](images/connexions.webp)
- **My data**: “Export my data” downloads a ZIP file: all the recipes and their photos, with your favourites, ratings, comments and history, your households, and the stock and cellar you can see (without your GrapeMinds key). The data is in JSON format, readable by other software.
- **Sign out**, at the bottom of the page, ends the session on this device.

![My account](images/mon-compte.webp)

## Home

Chooses the tiles, their order, their width and what they show. The preview at the top shows the layout. Under “Tiles shown”, drag a tile by its handle to move it, or use the arrows; tap a tile to choose its width (half or full width) and, where it applies, its content: the recipe of the day with a large photo or compact, 3 or 6 items for favourites, recent, the stock tiles and “With my stock”, the Listo list of the “Shopping” tiles (see [Send to Listo](listo.md)); its switch hides it. Hidden tiles stay under “Other tiles”, ready to be shown again. Everything is saved as you go; hiding a tile deletes nothing. “Restore the default layout” puts the original home page back.

## Notifications

The bell on the home screen, what you're told about and the daily summary on your phone: see [Notifications](notifications.md).

## Offline

What this phone keeps without a network (cellar, stock, recipes, photos optionally), updating the data and the changes waiting for the network: see [Without a network](hors-ligne.md).

## Modules

Show or hide Recipes, Meal plan, Shared meals, Stock and Cellar. A hidden module keeps all its data, and this choice changes nothing for other accounts.

Only the modules the administrator allows you appear here (see [Family accounts](comptes.md)).

Under “Module settings”, **Cellar** opens the cellar settings: types shown, “Drink soon” alert, and a link to AI reading (see [The cellar](cave.md)). **Meal plan** chooses the meals shown in the week: breakfast, lunch, afternoon snack, dinner (see [Meal planning](planning.md)).

## Households

See [Households](foyers.md).

## Public links

The recipes and bottles you've shared through a link, each with “Remove”. See [Share a recipe or a bottle](partage.md).

## Administration

For the administrator only: the family's accounts, a link to the **house model** (set in Connections › AI reading), the export of the whole family's data and restoring it. See [Family accounts](comptes.md).

If the server is linked to an identity provider, the **Sign-in** section of the Settings tab keeps the **client secret** given by the provider: paste it, then “Save”. It is encrypted on the server and never shown again, only its last four characters. While it is missing, the “Sign in with …” button stays hidden.

The server encrypts its secrets (sessions, provider secret, API keys, two-factor authentication) with an **encryption key** given by the `POPOTE_SECRET_KEY` variable. If the Settings tab says it is still in a file, copy the content of the `secret.key` file from the data folder into this variable (the `.env` file next to `compose.yaml`), then restart the container: the file is then deleted. Keep a copy of this key somewhere else: without it, everyone has to enter their API keys and set up two-factor authentication again.

## Help and About

**Help** opens this guide. **About** gives the version running (a link to its code) and says whether an update is available: the check happens on its own, at most every six hours, and the button next to it runs it again straight away. To update, pull the new image and restart the container. The page also links to the project on GitHub, and gives the licence and the source of scanned product data (Open Food Facts).

## Changelog

After each update, a banner at the top of **Home** says Popote has been updated: “See what's new” opens the list, the cross closes it until the next update. A newly created account does not get the banner.

![The Home banner after an update](images/quoi-de-neuf-accueil.webp)

Until the changes have been read, a dot shows on the Settings tab and on the **About** row. **Settings › About › Changelog** shows one section per update, headed by its date, most recent first (two updates on the same day stay separate); each change carries a **New**, **Improved** or **Fixed** label. Opening the page clears the dot.

![Settings › About › Changelog](images/quoi-de-neuf.webp)

The administrator also sees the changes that only concern them (**Admin** label). To find out whether a new version is out, use the **About** page (see above).
