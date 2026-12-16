# Family accounts

This page is for the administrator: **Settings › Administration**, in two tabs. **Accounts**: the list of accounts and account requests. **Settings**: a link to the house model, tidying ingredient preparations, the export of the whole family's data and restoring it.

## Creating an account

“Add an account”: a username (unaccented letters, numbers, full stop, hyphen, underscore), a display name, and, if needed, the administrator role.

A **temporary password** is shown only once: pass it on to the person, who will replace it when they first sign in.

## Account requests

If the server is linked to an identity provider, a person who signs in with it without having a Popote account creates a request. Correct the username and name if needed, then “Accept”; “Decline” stops them from requesting again for 30 days.

## An account page

Tap an account in the list:

- **Display name**: can be corrected at any time; the username, however, doesn't change.
- **Role**: User or Administrator.
- **Allowed features**: the modules (Recipes, Stock, Cellar) the person can use. A removed feature disappears from their navigation and settings, without deleting anything; given back, it returns as it was. An administrator always has all features. When the AI assistants door is open (variable `POPOTE_MCP=on`), “AI assistants” is added: removed, it disconnects the person's assistants right away (see [Using Popote with an AI assistant](assistants-ia.md)).
- **Sign-in** (if the server has an identity provider): “Password or” the provider, or the provider “only”.

![An account page](images/compte.webp)

## Helping someone out

In the **Security** part of the page:

- **Reset the password**: a new temporary password replaces the current one, and the person is signed out everywhere.
- **Turn off two-factor authentication**: for someone who has lost their phone and their recovery codes. They can turn it back on.
- **Unlink** the identity provider: their next sign-in with it, with the same username, will link the account again.
- **Disable the account**: the person is signed out and can no longer get in; their recipes and data remain. “Re-enable the account” gives them access again.
- **Delete the account**: permanent. A sheet lists what goes (connections, sessions, keys, settings, favourites, personal notes and reviews, “cooked on” history, public links) and what stays: the family's recipes, planned and shared meals, without an author. A household where the person was alone is deleted with its stock and cellar; a shared household they owned goes to a co-owner, otherwise to the longest-standing member. To confirm, type the account's username. Ask the person to export their data first (My account › Export my data) if they want to keep it. Your own account cannot be deleted here. See also [Data and privacy](donnees.md).

## House model

Settings › Connections › **AI reading**, **House model** part, shown to the administrator only (with the Cellar or Recipes modules; the Settings tab of the administration leads there): a vision model served by [Ollama](https://ollama.com) on the family server, which every account can use to read labels. It needs no key and no subscription, and no photo leaves the server.

- **Ollama address**: for example `http://ollama:11434` if Ollama runs in a neighbouring container.
- **Default model**: a vision model already downloaded in Ollama, under its exact name, tag included, as `ollama list` shows it (`qwen3-vl:8b-instruct`, for example). Prefer an “instruct” variant: a variant that “thinks” before answering can take several minutes per label. Without a tag, Ollama looks for the `:latest` version.
- **Model per use** (optional): another model for **bottle labels**, **recipes** from a photo or PDF, or **translation**. Left empty, the use takes the default model. The first two read images: they need a vision model. Translation only reads text: a model without images, often faster, is enough.

![Connections › AI reading, house model](images/modele-maison.webp)

“Test the connection” checks that Ollama answers and has that model, then has it read a small test image: the page shows the text read and the time taken (with a model per use, one line per use, translation being tried on a short sentence). The first test is longer (the model loads into memory, where it then stays for half an hour); if the test takes more than about thirty seconds, labels will be slow to read, and a smaller model or a graphics card will help. To be quick, the house model gets a smaller photo and a short prompt: it looks first for the name, the producer or distillery, the vintage, the strength and the size, without grape varieties or the drinking window. When it fails, the message gives the cause (server unreachable, model not installed, timed out or unreadable answer), and the details are written to the server logs. “Remove the house model” turns it off for everyone: only accounts that linked their own AI service can then read labels. If an address is already given by the server configuration (`POPOTE_OLLAMA_URL`), the page shows it; what you save here replaces it.

Each person then chooses, just above in the same block, who reads their photos: the house model, their own AI service, one then the other, or nobody.

## Translating everything

Administration, Settings tab, **Content translation** › **Translate everything**: translates the recipes and cellar entries of every household in one go. Choose **All** (each item into the language it lacks), **French** or **English**, then **Simulate**: nothing is sent, the page counts the recipes and entries to translate, the translations out of date (the original has changed) and those already done, and estimates the time. “Translate N items…” starts the translation after a confirmation.

![Administration › Translate everything, simulation](images/tout-traduire.webp)

The translation then runs on the server, with your AI (the house model first, according to your reading setting): a bar shows the progress, and **Stop** interrupts it (what is translated stays). An item that fails is tried again once, at the end; if it fails again, it is counted among the failures, and a new simulation will find it. An error that prevents everything (sending limit reached, AI turned off, key refused) stops the translation and the page gives the cause. Translations edited by hand are never replaced.

## Tidying ingredient preparations

Recipes saved before Popote could read preparations may keep “sliced” or “diced” in an ingredient's name: the shopping list then asks for “sliced onions” and the stock does not find the onions. When there are some, the **Settings** tab shows “Tidy ingredient preparations” with their number.

The page shows, recipe by recipe, the old name struck through, the new name and the detail that receives the preparation (a detail already noted is kept). Everything is ticked; untick what should stay as it is. Nothing changes until **Apply**.

![Tidy ingredient preparations](images/preparations.webp)

## Exporting the family's data

In the **Settings** tab, “Export the family's data” downloads a ZIP file: all the recipes and their photos, the households, stock and cellar, with each account's favourites, notes and settings, as JSON. For a full backup of the server, also back up its data folder.

## Public links

In the **Settings** tab, “Allow public links” lets everyone share a recipe or a bottle through a link that opens without an account; the number of existing links is shown below it. Turned off, links no longer open and the Share button disappears, without anything being deleted. See [Share a recipe or a bottle](partage.md).

## Restoring from an archive

“Restore from an archive”, below the export, puts back the data of a family export: to move to another server, or to go back to a backup. Only a family export is accepted (not a personal export).

1. **Choose the archive**: the file is uploaded and read; nothing changes yet.
2. **Preview**: the export's date, who made it, what it contains, and what happens to each account. Accounts are matched by username: an account that exists here keeps its password, two-step verification and connections; a missing account is created without a password, to be given one afterwards from the **Accounts** tab. The archive holds no passwords, API keys, Listo connection or administration settings: those stay as they are here.
3. **Confirmation**: everything here is replaced (recipes, households, stock, cellar, everyone's favourites, ratings and home screen), and all public links are removed. “Keep a copy of the current database” is ticked by default; tick “I understand…” to start the restore.
4. **Done**: the summary, the accounts to give a password to, and the copy kept.

![Previewing an archive](images/restauration-apercu.webp)

![Confirming the restore](images/restauration.webp)

The copy of the database is kept for 30 days in the data folder (`copies/`). While it exists, it shows on the same page under “Copies from before a restore”: tapping it puts the data back as it was just before the restore (anything done since is lost). The links between ingredients and stock products learned from deductions are not in the archive: they are learned again.

> There is always at least one active administrator who signs in with a password, for the day the identity provider is down.
