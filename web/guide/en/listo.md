# Send to Listo

Popote sends the products to buy again to your Listo shopping lists: each product to the list of your choice, with its quantity. Listo puts it in its usual aisle. An item already on the list and not ticked isn't added twice; a ticked item (bought last time) is put back on the list with the new quantity.

## Linking your Listo

In Settings › My account › Connections, tap the Listo block to open it:

1. **Your Listo address**: for example `https://listo.example.com`, then “Save”. Each Popote account chooses its own Listo.
2. **Connect Listo**: Listo opens on the “Authorize an AI assistant” screen. That's normal: it's what Listo calls every app that connects to it. Choose “Read and write”, then “Some lists” and tick your shopping lists. Confirm who you are in Listo (with your password, or with your identity provider if your Listo account signs in that way), then “Authorize”.
3. Back in Popote, the Listo block is open and shows “Connected”.

![The Listo setting, connected](images/listo-reglage.webp)

> On iPhone, the app installed on the home screen opens Listo in a separate window. After “Authorize”, close that window: back in Popote, the connection finishes on its own within a few seconds. Do it within a minute, otherwise try “Connect Listo” again. You only need to do this once: after that, everything is done from your phone, without going back through Listo.

Popote only sees the lists you've ticked. To add one, reconnect Listo and tick it.

## Sending products

“Send to Listo” is wherever you can copy the shopping list:

- **Stock**, “Below threshold” and “Usual items” filters: the products shown;
- **a product page**: just that product;
- **What am I missing?**: the ticked ingredients;
- **a recipe, without the Stock module**: “Shopping list”, then the ticked ingredients.

A window shows what will be sent. For each product:

- **the tick box**: untick what you don't want to send;
- **the name**: can be changed. A recipe calls for “Sliced onion”, you buy “Onions”: change the name before sending. Popote remembers: next time, “Onions” and the chosen list are suggested automatically;
- **the quantity**: pre-filled (what's missing to get back to the threshold, or the recipe quantity), can be changed. Left empty, Listo keeps the quantity it already had;
- **the list**: if you have several. Popote suggests the last list chosen for this product; “All to” puts all the products on the same list.

![The send window](images/listo-envoi.webp)

Nothing is sent before “Send”. Afterwards, each product shows what happened: added (with its aisle when Listo knows it), put back on the list, already on the list, or refused by Listo with its reason.

“Copy” is still available alongside, to paste the list somewhere else.

## When Listo isn't answering

If Listo doesn't answer when you send, the sending isn't lost: it is kept and goes by itself as soon as Listo answers, without asking you again. Popote tries again every 5 minutes, for 7 days at most. “Cancel the sending” removes it as long as it hasn't gone.

![Sending kept while Listo isn't answering](images/listo-attente.webp)

If Listo doesn't answer as soon as the window opens, your lists can't be shown: tick the products, then “Hold”. Each product will go to its usual list, or else to the last list used.

While a sending is waiting, the home page says so (to you only). Settings › My account › Connections › Listo shows the sendings on hold: “Cancel”, or “Try again now”. A sending that could not go within 7 days is given up and shown in the same place until you hide it. Disconnecting Listo cancels the sendings on hold.

## The “Shopping” tile on the home screen

Once Listo is connected, Settings › Home offers the “Shopping” tile (under “Other tiles”). It shows how many items are left to buy in a Listo shopping list, read each time the home screen opens. Tapping the tile opens the list in Listo.

- **Half width**: the number and the list's name.
- **Full width**: the number on the left, the first three items on the right.
- **The list**: tap the tile in Settings › Home. By default it's the list your latest sends went to; you can choose another one. To follow several lists, add one tile per list (up to three).

![“Shopping” tiles on the home screen](images/listo-tuile.webp)

If Listo isn't answering, the tile shows “—”; if the connection was cut, it leads to the settings to reconnect Listo.

## Ending the connection

- In Popote: Settings › My account › Connections › Listo › “Disconnect Listo”.
- In Listo: My account › AI assistants › “Disconnect”.

If Listo ends the connection (password changed, connection removed), Popote shows “The connection to Listo was cut”: reconnect Listo in the settings. Popote keeps the connection alive by itself, even if you don't send anything for weeks.

## For the administrator

On the Listo server, `LISTO_MCP=on` must be set. If `LISTO_MCP_SITES` is set, add Popote's site to it. The Popote server must be able to reach Listo at its public https address. Each person's Listo account must have the “AI assistants” box ticked.
