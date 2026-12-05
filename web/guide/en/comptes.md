# Family accounts

This page is for the administrator: **Settings › Administration**. It holds the list of accounts, account requests and the export of the whole family's data.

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

## Label reading

Settings › My account › Connections, under “For the whole installation” (visible to the administrator only): the **Label reading** block chooses who reads label photos, to add a bottle to the cellar:

- **Local model, then Claude**: the family server's model first; Claude only if it does not find the wine's name.
- **Local model only**: no photo leaves the server.
- **Claude only**: each photo is sent to Anthropic.
- **Off**: barcode or manual entry only.

The **Local model (Ollama)** block says whether a model is set up: it is set in the server configuration (`POPOTE_OLLAMA_URL`, see `.env.example`). In the **Claude (Anthropic)** block, paste an Anthropic API key: it is encrypted on the server and never shown again. The monthly cap limits the number of Claude reads; beyond it, bottles are entered by hand until the next month. The person always checks the draft before saving.

> There is always at least one active administrator who signs in with a password, for the day the identity provider is down.
