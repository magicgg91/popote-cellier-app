# Settings

Settings open on your account card, followed by two groups: **General** and **Information**.

![Settings on a phone](images/reglages.webp)

## My account

The card at the top of the settings opens **My account**. Everything in it only affects you.

- **Security**:
  - **Password**: changing it closes your open sessions on other devices.
  - **Sessions**: the number of open sessions (your devices) and “Sign out of other devices”. A session unused for 7 days closes by itself.
  - **Identity provider** (if the server has one): the page says whether your account is linked to it. Nothing is linked automatically: to link it, enter your password again and tap “Link to …”; you go through the provider, then come back to Popote. You can then sign in with it.
- **Two-factor authentication** (optional): the badge shows whether it's on. As well as the password, a 6-digit code from an authenticator app (Aegis, 2FAS, Google Authenticator, Bitwarden…). To turn it on, enter your password again, scan the QR code, enter a code to check, then keep the **recovery codes** somewhere safe: they're only shown once, and each one replaces the phone code once.
- **Appearance**: the row shows the current theme and colour; tap it to open its page. The theme: light, dark, or auto, which follows your phone. The accent colour (terracotta, olive, blue, plum, fir or graphite) tints the whole app. These choices only apply to you, on all your devices.
- **Language**: French or English. “Automatic” follows your browser's language. This guide follows the same choice.
- **Connections**: the services linked to Popote, one block per service. Closed, a block says in one line how the service stands (connected, key saved, requests left…); tap it to open it.
  - **Listo**: your Listo address and the connection that enables “Send to Listo”. See [Send to Listo](listo.md).
  - **GrapeMinds** (with the Cellar module): your GrapeMinds API key, to complete wine entries (see [The cellar](cave.md)). Paste the key, then “Save the key”; “Test the connection” checks that GrapeMinds accepts it and updates the number of requests left this month. The key is encrypted on the server and never shown again: only its last 4 characters are. Nobody else, not even the administrator, can read it. “Replace the key” and “Delete the key” are next to it.
  - **AI reading** (with the Cellar or Recipes modules): who reads cellar labels and recipes from photos or PDFs ([Import a recipe](importer.md)). Closed, the block shows the current choice. **Who reads your photos**: the house model first then your service, the house model only (no photo leaves the server), your service only, or **Nobody** (adding by barcode or by hand only); only the possible choices are offered. **AI service**: your own service, to read cellar labels and recipes from photos or PDFs ([Import a recipe](importer.md)): OpenAI (ChatGPT), Anthropic (Claude), Mistral, Gemini, OpenRouter, or an OpenAI-compatible address (Ollama on your computer, LM Studio…). Choose the service, keep the suggested model or change it, paste your API key, then “Save”; “Test the connection” checks that the service answers and knows the model. A consumer subscription (ChatGPT Plus, Claude Pro…) does not come with a key: it is created in the provider's developer console. As with GrapeMinds, the key is encrypted and never shown again, not even to the administrator. The monthly cap limits the number of reads by your service. “Edit” opens the form, “Close” folds it. The administrator finds the **house model** below it: see [Family accounts](comptes.md).
  - **AI assistants** (if the administrator opened them): the address to give your AI assistant, your connections, what each one did, “Disconnect”. See [Using Popote with an AI assistant](assistants-ia.md).

![Settings › Connections](images/connexions.webp)
- **My data**: “Export my data” downloads a ZIP file: all the recipes and their photos, with your favourites, ratings, comments and history, your households, and the stock and cellar you can see (without your GrapeMinds key). The data is in JSON format, readable by other software.
- **Data and privacy**: the guide page on what goes to other services and what is kept ([Data and privacy](donnees.md)).
- **Sign out**, at the bottom of the page, ends the session on the server and erases from this device the copy kept for offline use and your drafts; the phone no longer receives notifications (turn them back on in Settings › Notifications next time you sign in). If changes are still waiting for the network, a window says so first. A session closed elsewhere (timeout, another device, password changed) takes you to the sign-in screen, then back to the page you were on.

![My account](images/mon-compte.webp)

## Home

Chooses the tiles, their order, their width and what they show. The preview at the top shows the layout. Under “Tiles shown”, drag a tile by its handle to move it, or use the arrows; tap a tile to choose its width (half or full width; on a computer, tiles are arranged in columns and the width no longer matters) and, where it applies, its content: the recipe of the day with a large photo or compact, 3 or 6 items for favourites, recent, the stock tiles and “With my stock”, the Listo list of the “Shopping” tiles (see [Send to Listo](listo.md)); its switch hides it. Action tiles (adding or importing a recipe, scanning a product, adding a bottle) are the entries of the **Add** menu: their order is the menu's, and the preview sums them up in one “Add” line. Hidden tiles stay under “Other tiles”, ready to be shown again. Everything is saved as you go; hiding a tile deletes nothing. “Restore the default layout” puts the original home page back.

## Notifications

The bell on the home screen, what you're told about and the daily summary on your phone: see [Notifications](notifications.md).

## Offline

What this phone keeps without a network (cellar, stock, recipes, photos optionally), updating the data and the changes waiting for the network: see [Without a network](hors-ligne.md).

## Modules

Show or hide Recipes, Meal plan, Shared meals, Stock and Cellar. A hidden module keeps all its data, and this choice changes nothing for other accounts.

Only the modules the administrator allows you appear here (see [Family accounts](comptes.md)).

Under “Module settings”, **Show nutrition** adds calories and nutrients under a recipe's ingredients (see [Recipes](recettes.md)). **Cellar** opens the cellar settings: types shown, “Drink soon” alert, a link to AI reading and spreadsheet import (see [The cellar](cave.md)). **Meal plan** chooses the meals shown in the week: breakfast, lunch, afternoon snack, dinner (see [Meal planning](planning.md)).

## Households

See [Households](foyers.md).

## Public links

The recipes and bottles you've shared through a link, each with “Remove”. See [Share a recipe or a bottle](partage.md).

## Administration

For the administrator only: the family's accounts, a link to the **house model** (set in Connections › AI reading), the export of the whole family's data and restoring it. See [Family accounts](comptes.md).

In the Settings tab, the **Security** section holds:

- the **security log**: sign-ins and failures, password and two-factor changes, accounts created, changed or deleted, links to the provider, restores, permissions given to AI assistants… with the date, the person, the account concerned and the IP address. It is kept for one year;
- the **local network**: the names of machines on your network (for example an Ollama or a Listo at home) that everyone's AI service and Listo servers may reach. Without them, only public sites can be reached;
- the **browser name**: the name under which Popote requests pages from recipe websites (Search, import by link, photos). By default it is Popote's name; some sites refuse it. “Use this browser” copies the name of the open browser, “Default name” goes back to Popote's, then “Save”. The page is then requested with the same headers as that browser. A site behind an anti-bot firewall may still refuse: use the “Text” tab instead. The log only notes “Custom” or “Popote's name”, never the name itself.

If the server is linked to an identity provider, the **Sign-in** section of the Settings tab keeps the **client secret** given by the provider: paste it, then “Save”. It is encrypted on the server and never shown again, only its last four characters. While it is missing, the “Sign in with …” button stays hidden.

The server encrypts its secrets (sessions, provider secret, API keys, two-factor authentication) with an **encryption key** given by the `POPOTE_SECRET_KEY` variable. If the Settings tab says it is still in a file, copy the content of the `secret.key` file from the data folder into this variable (the `.env` file next to `compose.yaml`), then restart the container: the file is then deleted. Keep a copy of this key somewhere else: without it, everyone has to enter their API keys and set up two-factor authentication again.

## Help and About

**Help** opens this guide. **About** gives the version running (a link to its code) and says whether an update is available: the check happens on its own, at most every six hours, and the button next to it runs it again straight away. For the administrator, a blue dot on **Settings** (bottom bar, or left menu on a computer) flags a new version; it stays until it is installed. To update, pull the new image and restart the container. The page also links to the project on GitHub, and gives the licence and the data sources: scanned products (Open Food Facts), recipe nutrition (Anses Ciqual table), seasonal fruit and vegetables (ADEME, Impact CO2).

Once the server is updated, the app picks up the new version by itself: it looks for it when you come back to it and every hour, then reloads at the next change of screen (never in the middle of typing or in cooking mode). If a screen still seems stuck on the old version, **Clear the app cache**, at the bottom of **About**, fetches everything again from the server and reloads the app; your settings and pending changes are kept.

## Changelog

After each update, a banner at the top of **Home** says Popote has been updated: “See what's new” opens the list, the cross closes it until the next update. A newly created account does not get the banner.

![The Home banner after an update](images/quoi-de-neuf-accueil.webp)

Until the changes have been read, a dot shows on the **About** row. **Settings › About › Changelog** shows one section per update, headed by its date, most recent first (two updates on the same day stay separate); each change carries a **New**, **Improved** or **Fixed** label. Opening the page clears the dot.

![Settings › About › Changelog](images/quoi-de-neuf.webp)

The administrator also sees the changes that only concern them (**Admin** label). To find out whether a new version is out, look for the blue dot on **Settings** and the **About** page (see above).

The administrator also sees, at the top of the page, a **Coming next** section (“Not installed yet”): what the latest published version brings that is not installed yet, read from GitHub at most once an hour. The most recent installed update carries the **Your version** badge. Nothing published beyond your version, or update checks turned off: no **Coming next** section.

![Changelog for the administrator: Coming next, then Your version](images/quoi-de-neuf-a-venir.webp)
