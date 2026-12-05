# Family accounts

This page is for the administrator: **Settings › Administration**, in two tabs. **Accounts**: the list of accounts and account requests. **Settings**: the house model, tidying ingredient preparations and the export of the whole family's data.

## Creating an account

“Add an account”: a username (unaccented letters, numbers, full stop, hyphen, underscore), a display name, and, if needed, the administrator role.

A **temporary password** is shown only once: pass it on to the person, who will replace it when they first sign in.

## Account requests

If the server is linked to an identity provider, a person who signs in with it without having a Popote account creates a request. Correct the username and name if needed, then “Accept”; “Decline” stops them from requesting again for 30 days.

## An account page

Tap an account in the list:

- **Display name**: can be corrected at any time; the username, however, doesn't change.
- **Role**: User or Administrator.
- **Allowed features**: the modules (Recipes, Stock, Cellar) the person can use. A removed feature disappears from their navigation and settings, without deleting anything; given back, it returns as it was. An administrator always has all features.
- **Sign-in** (if the server has an identity provider): “Password or” the provider, or the provider “only”.

![An account page](images/compte.webp)

## Helping someone out

In the **Security** part of the page:

- **Reset the password**: a new temporary password replaces the current one, and the person is signed out everywhere.
- **Turn off two-factor authentication**: for someone who has lost their phone and their recovery codes. They can turn it back on.
- **Unlink** the identity provider: their next sign-in with it, with the same username, will link the account again.
- **Disable the account**: the person is signed out and can no longer get in; their recipes and data remain. “Re-enable the account” gives them access again.

## House model

Settings › Administration, **Settings** tab, **House model** block (with the Cellar module), tap it to open; closed, it shows the model in use: a vision model served by [Ollama](https://ollama.com) on the family server, which every account can use to read labels. It needs no key and no subscription, and no photo leaves the server.

- **Ollama address**: for example `http://ollama:11434` if Ollama runs in a neighbouring container.
- **Model**: a vision model already downloaded in Ollama (`ollama pull qwen2.5vl`, for example).

![Administration, Settings tab](images/modele-maison.webp)

“Test the connection” checks that Ollama answers and has that model. “Remove the house model” turns it off for everyone: only accounts that linked their own AI service can then read labels. If an address is already given by the server configuration (`POPOTE_OLLAMA_URL`), the page shows it; what you save here replaces it.

Each person then chooses, in their own [cellar](cave.md) settings, who reads their labels: the house model, their own AI service, or one then the other.

## Tidying ingredient preparations

Recipes saved before Popote could read preparations may keep “sliced” or “diced” in an ingredient's name: the shopping list then asks for “sliced onions” and the stock does not find the onions. When there are some, the **Settings** tab shows “Tidy ingredient preparations” with their number.

The page shows, recipe by recipe, the old name struck through, the new name and the detail that receives the preparation (a detail already noted is kept). Everything is ticked; untick what should stay as it is. Nothing changes until **Apply**.

![Tidy ingredient preparations](images/preparations.webp)

## Exporting the family's data

In the **Settings** tab, “Export the family's data” downloads a ZIP file: all the recipes and their photos, with each account's favourites, notes and settings, as JSON. For a full backup of the server, also back up its data folder.

> There is always at least one active administrator who signs in with a password, for the day the identity provider is down.
