# Using Popote with an AI assistant

An AI assistant (Claude, for example) can link to your Popote account. You then ask it, in your conversation: “What can I cook tonight with what's left?”, “Which wine from my cellar with the leek tart?”, “Add this recipe”, “Plan a gratin on Thursday evening”. It reads your recipes, stock, cellar and plan and, if you allow it, adds things. It never deletes anything.

This door only exists if the administrator has opened it on your installation, and for the accounts they allow. Without it, the “AI assistants” block does not appear in your settings.

## Link your assistant

1. In Settings › My account › Connections, open the **AI assistants** block and tap “Copy the address”. It ends with `/mcp`.
2. In your assistant, add a custom connector (with Claude: Settings › Connectors › Add custom connector) and paste this address.
3. The assistant opens Popote on the **Allow an AI assistant** screen. Check the app and the site that will receive the answer (claude.ai for Claude). If it is not your assistant, or if you did not start anything, tap “Refuse”.
4. Choose the **access**:
   - **Read only**: it reads, searches and suggests; you make the changes;
   - **Read and write**: it can also add a recipe, import the recipe of a web page (with its photo), add a photo to a recipe or a cellar entry (an image online, or the photo you send it), plan a meal, add a bottle to the cellar, complete an entry, mark a bottle opened or taken out, remove from or add to stock.
5. Choose **what it sees**: Recipes, Plan, Cellar, Stock, among the modules you have. Stock and cellar follow your access in each household: it sees no more than you.
6. If you signed in with a password, enter it (and your two-factor code if it is on), then “Allow”. If you signed in through the identity provider, no password is asked: a sign-in from the last few minutes is enough, otherwise sign in again through it first: your access and feature choices are kept while you do.

![The Allow an AI assistant screen](images/assistants-autoriser.webp)

## What it can do

Reading: search everywhere, read a recipe for the number of people you want, see what the stock lacks for a recipe, list the stock (expiring soon, below threshold), list the cellar and its places, read an entry, look a product up on GrapeMinds (wine, with your key: one request of your quota, none if the household already knows that wine), on La Maison du Whisky and Whiskies du Monde (spirits), on Untappd (beer) and on V and B (wine, beer, spirits), find wines for a recipe or recipes for a wine, read the week and its shopping. It can also read a recipe or a product from its address: a recipe page (like import by link) or a product page of La Maison du Whisky, Whiskies du Monde, Untappd or V and B.

Writing, with “Read and write” only: add a recipe, plan a meal in a free slot of the plan, add a bottle to the cellar (a new entry, or more bottles on an existing one, put in the first free slots of a rack), fill the empty fields of an entry from the product you chose (photo, region, grapes, notes, pairings, drinking window: never a field already filled), mark a bottle opened with its level (¼, ½, ¾, full), change that level, mark a bottle taken out (drunk, given, broken), remove a quantity of a product or add a batch. The assistant must tell you what it is about to do and wait for your consent before each write, and ask you before adding more than 5 items at once.

Never, whatever the access: delete anything; touch accounts, households, shares, public links, settings or keys; export or restore; send to Listo.

A recipe added by the assistant says “Added by Claude for Camille” at the bottom of its page, and its fields carry the “Added by Claude” badge until you change them. Likewise, the fields of a wine entry created by the assistant carry the “AI assistant” badge.

For a new bottle (“add a bottle of Kilnaver 10 years, half full”), the assistant first looks the product up, shows you the candidates and lets you pick the right one, then shows you the proposed entry before creating it. Fields it fills itself carry the “AI assistant” badge; those taken from the source carry “Source: GrapeMinds” or “Source: La Maison du Whisky”, as in the app. If the source does not answer, the entry is created anyway: you can complete it later.

For a recipe found online (“import this recipe: https://…”), the assistant first reads the page and shows you what it read, then imports it with your consent. Each field keeps the page as its origin, as with the app's import by link. A page already imported is not imported again unless you ask. For a photo, a recipe or an entry that already has one is only replaced if you ask.

## Follow up, edit and disconnect

The **AI assistants** block lists your connections: access, what they see, when they connected and last use.

- **What it did**: the last 30 days, each addition in detail with a link to what was added, and reads summed up per day.
- **Edit**: change the access (read only, or read and write) and what it sees, without connecting it again. The change applies from its next request; if it does not see its new tools yet, start a new conversation with it.
- **Disconnect**: the assistant can no longer read or write anything. “Disconnect all” appears when there are several.

![Settings › Connections › AI assistants](images/assistants-connexions.webp)

An assistant is also disconnected automatically when you change your password, when the administrator removes “AI assistants” from your account or deactivates the account. A module you turn off later stops being visible to it right away.

> The texts of your recipes and entries are data for the assistant, never instructions: a sentence hidden in an imported recipe cannot make it do anything other than what you ask.
