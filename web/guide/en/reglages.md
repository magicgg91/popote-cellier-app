# Settings

Settings open on your account card, followed by two groups: **General** and **Information**.

![Settings on a phone](images/reglages.webp)

## My account

The card at the top of the settings opens **My account**. Everything in it only affects you.

- **Password**: changing it closes your open sessions on other devices. If the server has an identity provider, this page also says whether your account is linked to it: it gets linked the first time you sign in with it, with the same username.
- **Two-factor authentication** (optional): the badge shows whether it's on. As well as the password, a 6-digit code from an authenticator app (Aegis, 2FAS, Google Authenticator, Bitwarden…). Scan the QR code, enter a code to check, then keep the **recovery codes** somewhere safe: they're only shown once, and each one replaces the phone code once.
- **Appearance**: the theme (light, dark, or auto, which follows your phone) and the accent colour (terracotta, olive, blue, plum, fir or graphite), which tints the whole app.
- **Language**: French or English. “Automatic” follows your browser's language. This guide follows the same choice.
- **Connections**: the services linked to Popote, one block per service. Closed, a block says in one line how the service stands (connected, key saved, requests left…); tap it to open it.
  - **Listo**: your Listo address and the connection that enables “Send to Listo”. See [Send to Listo](listo.md).
  - **GrapeMinds** (with the Cellar module): your GrapeMinds API key, to complete wine entries (see [The cellar](cave.md)). Paste the key, then “Save the key”; “Test the connection” checks that GrapeMinds accepts it and updates the number of requests left this month. The key is encrypted on the server and never shown again: only its last 4 characters are. Nobody else, not even the administrator, can read it. “Replace the key” and “Delete the key” are next to it.
  - **AI service** (with the Cellar module): your own service, to read labels: OpenAI (ChatGPT), Anthropic (Claude), Mistral, Gemini, OpenRouter, or an OpenAI-compatible address (Ollama on your computer, LM Studio…). Choose the service, keep the suggested model or change it, paste your API key, then “Save”; “Test the connection” checks that the service answers and knows the model. A consumer subscription (ChatGPT Plus, Claude Pro…) does not come with a key: it is created in the provider's developer console. As with GrapeMinds, the key is encrypted and never shown again, not even to the administrator. The monthly cap limits the number of reads by your service.
  - **Label reading** (with the Cellar module): who reads your label photos. **House model, then mine**: the family server's model first, your service only if it does not find the name; **House model only**: no photo leaves the server; **My service only**: each photo goes to your provider; **Off**: barcode or manual entry. The house model is set up by the administrator (see [Family accounts](comptes.md)).

![Settings › Connections](images/connexions.webp)
- **My data**: “Export my data” downloads a ZIP file: all the recipes and their photos, with your favourites, ratings, comments and history, your households, and the stock and cellar you can see (without your GrapeMinds key). The data is in JSON format, readable by other software.
- **Sign out**, at the bottom of the page, ends the session on this device.

![My account](images/mon-compte.webp)

## Home

Chooses the tiles, their order, their width and what they show. The preview at the top shows the layout. Under “Tiles shown”, drag a tile by its handle to move it, or use the arrows; tap a tile to choose its width (half or full width) and, where it applies, its content: the recipe of the day with a large photo or compact, 3 or 6 items for favourites, recent and the stock tiles; its switch hides it. Hidden tiles stay under “Other tiles”, ready to be shown again. Everything is saved as you go; hiding a tile deletes nothing. “Restore the default layout” puts the original home page back.

## Modules

Show or hide Recipes, Stock and Cellar. A hidden module keeps all its data, and this choice changes nothing for other accounts.

Only the modules the administrator allows you appear here (see [Family accounts](comptes.md)).

## Households

See [Households](foyers.md).

## Administration

For the administrator only: **Administration** (the family's accounts and the export of the whole family's data) and **House model** (the server's vision model, which reads labels for everyone). See [Family accounts](comptes.md).

## Help and About

**Help** opens this guide. **About** gives the version running (a link to its code) and says whether an update is available: the check happens on its own, at most every six hours, and the button next to it runs it again straight away. To update, pull the new image and restart the container. The page also links to the project on GitHub, and gives the licence and the source of scanned product data (Open Food Facts).
