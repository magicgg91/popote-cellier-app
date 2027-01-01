// Fiche recette : quantités pour N personnes, note, favori, commentaire, historique.
import { addCooked, deleteCooked, deleteRecipe, getRecipe, photoUrl, updatePersonal } from "../api.js";
import { h, icon, replaceChildren } from "../dom.js";
import { t, tn } from "../i18n.js";
import { formatMinutes, scaleIngredient } from "../quantities.js";
import { confirmAction, formatDay, isUrl, loadMeta, recipePhoto, seasonTitle, sheet, servingsText as portions, sourceLabel, starRating, todayIso } from "../recipe-ui.js";
import { showPhoto } from "../components.js";
import { nutritionCard } from "./recipe-nutrition.js";
import { printRecipeSheet } from "../recipe-print.js";
import { actionMenu } from "../menu.js";
import { shareControls } from "../share.js";
import { shoppingActions } from "../shopping.js";
import { editTranslation, translatedRecipe, translationMenuItems, translationNote, translationState } from "../translation.js";

// Nombre de personnes choisi, gardé par recette le temps de la session.
const chosenServings = new Map();

// pane : fiche affichée à côté de la liste (ordinateur), sans bouton retour.
// « Ajoutée par Camille le … », ou par un assistant IA pour Camille (provenance « assistant:<nom> »).
function addedBy(recipe) {
  const date = formatDay(recipe.created_at.slice(0, 10), { day: "numeric", month: "long", year: "numeric" });
  const source = recipe.provenance?.title?.source ?? "";
  if (source.startsWith("assistant:")) return t("recipe.added.by.assistant", { assistant: source.slice(10), name: recipe.author, date });
  return t("recipe.added.by", { name: recipe.author, date });
}

export async function recipeView({ params, profile, toast, rerender, pane = false }) {
  const id = Number(params[0]);
  const [original] = await Promise.all([getRecipe(id), loadMeta()]);
  // Recette écrite dans l'autre langue : sa traduction, si elle existe (« Voir l'original » au menu).
  const translation = translationState("recipe", original);
  const recipe = translatedRecipe(original, translation);
  const translationContext = { toast, rerender };
  let servings = chosenServings.get(id) ?? recipe.servings;
  let me = recipe.me;

  async function savePersonal(changes) {
    try {
      me = await updatePersonal(id, changes);
      return true;
    } catch {
      toast(t("error.save"));
      return false;
    }
  }

  // --- En-tête : photo, retour, favori, actions.
  const favButton = h("button", { type: "button", class: "icon-btn icon-btn--glass", "data-focus-key": "favorite" }, icon("heart"));
  const drawFavorite = () => {
    favButton.setAttribute("aria-pressed", String(me.favorite));
    favButton.setAttribute("aria-label", t(me.favorite ? "recipe.favorite.remove" : "recipe.favorite.add"));
  };
  favButton.addEventListener("click", async () => {
    me.favorite = !me.favorite;
    drawFavorite();
    if (!(await savePersonal({ favorite: me.favorite }))) {
      me.favorite = !me.favorite;
      drawFavorite();
    }
  });
  drawFavorite();

  const canDelete = recipe.created_by === profile.user.id || profile.user.is_admin;
  // Supprimer : derrière le menu ⋯, avec confirmation.
  async function removeRecipe() {
    const ok = await confirmAction({
      title: t("recipe.delete.title"),
      text: t("recipe.delete.text", { title: recipe.title }),
      confirm: t("recipe.delete.confirm"),
      danger: true,
    });
    if (!ok) return;
    try {
      await deleteRecipe(id);
      toast(t("recipe.deleted"));
      location.hash = "#/recettes";
    } catch {
      toast(t("error.save"));
    }
  }
  // Partager : un lien public, dans le menu ⋯ (absent si l'administrateur a coupé les liens).
  const share = shareControls({ kind: "recipe", objectId: id, title: recipe.title, toast });
  const actions = actionMenu({
    label: t("recipe.actions"),
    items: () => [
      ...translationMenuItems(translation, id, translationContext, { edit: () => editTranslation(translation, original, translationContext) }),
      !share.button.hidden && { icon: "send", text: t("share.button"), onSelect: () => share.button.click() },
      // Le site d'où vient la recette, dans un nouvel onglet.
      // Imprimer (ou enregistrer en PDF) : une page noir sur blanc, au nombre de personnes affiché.
      { icon: "printer", text: t("print.menu"), onSelect: () => printRecipeSheet(recipe, { servings, me, profile, subtitle: subtitle.join(" · "), toast }) },
      isUrl(recipe.source) && { icon: "link", text: t("recipe.source.open"), href: recipe.source, external: true },
      { icon: "copy", text: t("recipe.variant"), href: `#/recettes/${id}/variante` },
      canDelete && { icon: "trash", text: t("recipe.delete"), onSelect: removeRecipe, danger: true },
    ],
  });

  const hero = h(
    "div",
    { class: "hero" },
    recipe.photo_id
      ? h("button", { type: "button", class: "hero__zoom", "aria-label": t("photo.enlarge"), onClick: () => showPhoto(recipe.photo_id, recipe.title) },
        h("img", { class: "hero__photo", src: photoUrl(recipe.photo_id), alt: "" }))
      : h("div", { class: "hero__photo hero__photo--empty", "aria-hidden": "true" }, icon("book", "icon--lg")),
    h(
      "div",
      { class: "hero__bar" },
      !pane && h("a", { class: "icon-btn icon-btn--glass", href: "#/recettes", "aria-label": t("recipe.back") }, icon("chev-l")),
      h("span", { class: "spacer" }),
      favButton,
      h("a", { class: "icon-btn icon-btn--glass", href: `#/recettes/${id}/modifier`, "aria-label": t("recipe.edit") }, icon("pencil")),
      actions,
    ),
  );

  // --- Titre et repères.
  const subtitle = [
    recipe.source ? sourceLabel(recipe.source) : t("recipe.homemade"),
    recipe.category && t(`category.${recipe.category}`),
    ...recipe.tags,
  ].filter(Boolean);
  const times = ["prep", "cook", "rest"]
    .filter((k) => recipe[`${k}_minutes`])
    .map((k) => h("span", { class: "recipe-meta__item" }, h("span", { class: "muted" }, t(`recipe.time.${k}`)), " ", h("strong", {}, formatMinutes(recipe[`${k}_minutes`]))));

  // --- Note et nombre de fois cuisinée ; le nombre ouvre la liste des dates, chacune peut être retirée.
  const cookedSummary = h("div", { class: "cooked-summary" });
  let cookedList = null;
  function drawCooked() {
    const n = me.cooked.length;
    const lines = [
      h("span", { class: "muted small" }, n ? tn("recipe.cooked", n, { n }) : t("recipe.cooked.never")),
      n > 0 && h("span", { class: "small strong" }, t("recipe.cooked.last", { date: formatDay(me.cooked[0].date) })),
    ];
    replaceChildren(
      cookedSummary,
      n ? h("button", { type: "button", class: "cooked-summary__open", "aria-haspopup": "dialog", onClick: openCookedSheet }, lines) : lines,
    );
    if (cookedList) drawCookedList();
  }

  function drawCookedList() {
    replaceChildren(
      cookedList,
      me.cooked.map((entry) => {
        const date = formatDay(entry.date, { weekday: "long", day: "numeric", month: "long", year: "numeric" });
        return h("div", { class: "row row--plain" },
          h("span", { class: "row__main" }, date),
          h("button", { type: "button", class: "icon-btn icon-btn--flat", "aria-label": t("recipe.cooked.remove", { date }), onClick: () => removeCooked(entry) }, icon("trash")));
      }),
    );
  }

  function openCookedSheet() {
    cookedList = h("div", { class: "cooked-list" });
    drawCookedList();
    const dialog = sheet(t("recipe.cooked.dates"), cookedList);
    dialog.addEventListener("close", () => { cookedList = null; });
  }

  // Retrait d'une date notée par erreur ; « Annuler » la remet (le repas prévu ce jour-là redevient cuisiné).
  async function removeCooked(entry) {
    try {
      me = await deleteCooked(id, entry.id);
    } catch {
      toast(t("error.save"));
      return;
    }
    drawCooked();
    if (cookedList && !me.cooked.length) cookedList.closest("dialog")?.close();
    toast(t("recipe.cooked.removed"), {
      label: t("common.undo"),
      onClick: async () => {
        try {
          me = await addCooked(id, entry.date);
          drawCooked();
        } catch {
          toast(t("error.save"));
        }
      },
    });
  }
  drawCooked();

  // --- Nombre de personnes et ingrédients.
  const servingsText = h("span", { class: "stepper__value", "aria-live": "polite" });
  const ingredientsBox = h("div");
  const scaledNote = h("p", { class: "muted small" });
  const variantLink = h("a", { class: "btn btn--ghost btn--block" });
  const cookLink = h("a", { class: "btn btn--primary btn--block", href: `#/recettes/${id}/cuisine` }, icon("meal"), t("recipe.cook.short"));
  // Le stock n'est proposé que si la personne a ce module.
  const stockEnabled = profile.modules.some((module) => module.id === "stock" && module.enabled);
  // « À boire avec » : il faut aussi la cave ; son code n'est chargé que dans ce cas.
  // Pas pour une boisson : un cocktail ne s'accompagne pas d'un vin.
  const cellarEnabled = profile.modules.some((module) => module.id === "cellar" && module.enabled);
  const winesBox = h("div", { class: "pairing-box" });
  if (cellarEnabled && recipe.category !== "drink") {
    import("./pairing.js").then(({ recipeWinesCard }) => replaceChildren(winesBox, recipeWinesCard(id, { toast }))).catch(() => {});
  }
  // « Prévoir ce repas » : avec le planning (son code n'est chargé qu'au clic).
  const planButton = profile.modules.some((module) => module.id === "planning" && module.enabled) && h("button", {
    type: "button", class: "btn btn--secondary btn--block",
    onClick: () => import("./planning.js").then(({ planRecipeSheet }) => planRecipeSheet(recipe, { toast, servings })),
  }, icon("calendar"), t("planning.plan"));
  const missingLink = stockEnabled && recipe.ingredients.length > 0 && h("a", { class: "btn btn--secondary btn--block", href: `#/recettes/${id}/stock` }, icon("basket"), t("stock.recipe.short"));
  // Sans le module Stock : la liste de courses de tous les ingrédients, sans comparaison.
  const shoppingButton = !stockEnabled && recipe.ingredients.length > 0 && h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => openShopping() }, icon("basket"), t("shopping.title"));
  function openShopping() {
    const factor = servings / recipe.servings;
    const items = recipe.ingredients.map((ingredient, index) => ({ index, name: ingredient.name, amount: scaleIngredient(ingredient, factor).text, quantity: ingredient.quantity }));
    // Cochés d'office : les ingrédients qui ont une quantité (pas le sel ni le poivre).
    const picked = new Set(items.filter((item) => item.quantity != null).map((item) => item.index));
    const list = h("div", { class: "group" });
    const actions = shoppingActions(() => items.filter((item) => picked.has(item.index)).map(({ name, amount }) => ({ name, amount })), { profile, toast });
    const draw = () => {
      replaceChildren(list, items.map((item) => {
        const box = h("button", {
          type: "button", role: "checkbox", class: "pick-box", "aria-checked": String(picked.has(item.index)),
          "aria-label": t("shopping.pick", { name: item.name }),
          onClick: () => {
            if (picked.has(item.index)) picked.delete(item.index);
            else picked.add(item.index);
            draw();
          },
        }, icon("check", "icon--sm"));
        return h("div", { class: "pick-row" }, box, h("span", { class: "row__main row__main--col" }, h("span", { class: "row__title" }, item.name), item.amount && h("span", { class: "muted small" }, item.amount)));
      }));
      for (const button of actions.buttons) button.disabled = picked.size === 0;
    };
    draw();
    sheet(
      portions("shopping.recipe.title", servings, recipe.category),
      h("div", { class: "stack" }, list, actions.node),
    );
  }
  const minus = h("button", { type: "button", class: "stepper__btn", "aria-label": t(recipe.category === "drink" ? "recipe.servings.less.drink" : "recipe.servings.less"), "data-focus-key": "less" }, icon("minus"));
  const plus = h("button", { type: "button", class: "stepper__btn", "aria-label": t(recipe.category === "drink" ? "recipe.servings.more.drink" : "recipe.servings.more"), "data-focus-key": "more" }, icon("plus"));

  function drawIngredients() {
    const factor = servings / recipe.servings;
    servingsText.textContent = portions("recipe.servings.short", servings, recipe.category);
    minus.disabled = servings <= 1;
    plus.disabled = servings >= 100;
    const groups = [];
    for (const ingredient of recipe.ingredients) {
      const last = groups.at(-1);
      if (last && last.name === ingredient.group) last.items.push(ingredient);
      else groups.push({ name: ingredient.group, items: [ingredient] });
    }
    replaceChildren(
      ingredientsBox,
      recipe.ingredients.length === 0 && h("p", { class: "muted" }, t("recipe.ingredients.none")),
      groups.map((group) => [
        group.name && h("h3", { class: "group-name" }, group.name),
        h(
          "ul",
          { class: "ingredients" },
          group.items.map((ingredient) => {
            const scaled = scaleIngredient(ingredient, factor);
            return h(
              "li",
              { class: "ingredient" },
              h("span", { class: "ingredient__qty" }, scaled.text),
              h("span", {}, ingredient.name, ingredient.note && h("span", { class: "muted" }, ` · ${ingredient.note}`)),
            );
          }),
        ),
      ]),
    );
    const changed = servings !== recipe.servings;
    scaledNote.textContent = changed ? portions("recipe.servings.scaled", servings, recipe.category) : "";
    scaledNote.hidden = !changed;
    variantLink.hidden = !changed;
    variantLink.href = `#/recettes/${id}/variante?personnes=${servings}`;
    cookLink.href = `#/recettes/${id}/cuisine?personnes=${servings}`;
    if (missingLink) missingLink.href = `#/recettes/${id}/stock?personnes=${servings}`;
    replaceChildren(variantLink, icon("copy"), t("recipe.variant.servings", { n: servings }));
  }
  const setServings = (n) => {
    servings = Math.min(100, Math.max(1, n));
    chosenServings.set(id, servings);
    drawIngredients();
  };
  minus.addEventListener("click", () => setServings(servings - 1));
  plus.addEventListener("click", () => setServings(servings + 1));
  drawIngredients();

  // --- Commentaire personnel.
  const commentBox = h("section", { class: "stack stack--sm personal-comment", "aria-labelledby": "r-comment" });
  function drawComment(editing = false) {
    const heading = h("h2", { class: "card-label", id: "r-comment" }, t("recipe.comment"));
    if (!editing) {
      // Condensée : petite étiquette, texte dessous, crayon à droite.
      replaceChildren(
        commentBox,
        h("div", { class: "comment-card" },
          h("div", { class: "comment-card__main" }, heading, h("p", { class: me.comment ? "pre-line" : "muted" }, me.comment || t("recipe.comment.empty"))),
          h("button", {
            type: "button",
            class: "icon-btn icon-btn--flat",
            "aria-label": t(me.comment ? "recipe.comment.edit" : "recipe.comment.add"),
            "data-focus-key": "comment-edit",
            onClick: () => drawComment(true),
          }, icon("pencil", "icon--sm"))),
      );
      return;
    }
    const area = h("textarea", { class: "field", rows: "4", maxlength: "5000", "aria-labelledby": "r-comment" });
    area.value = me.comment;
    replaceChildren(
      commentBox,
      heading,
      area,
      h(
        "div",
        { class: "row-actions" },
        h("button", { type: "button", class: "btn btn--secondary", onClick: () => drawComment(false) }, t("common.cancel")),
        h("button", {
          type: "button",
          class: "btn btn--primary",
          onClick: async () => {
            if (await savePersonal({ comment: area.value })) drawComment(false);
          },
        }, t("common.save")),
      ),
    );
    area.focus();
  }
  drawComment();

  // --- J'ai cuisiné cette recette.
  async function markCooked() {
    try {
      me = await addCooked(id, todayIso());
    } catch {
      toast(t("error.save"));
      return;
    }
    drawCooked();
    const entry = me.cooked.find((c) => c.date === todayIso());
    toast(t("recipe.cooked.noted"), {
      label: t("common.undo"),
      onClick: async () => {
        try {
          me = await deleteCooked(id, entry.id);
          drawCooked();
        } catch {
          toast(t("error.save"));
        }
      },
    });
  }

  const versions = [
    recipe.parent && h("p", { class: "small" }, t("recipe.version.of"), " ", h("a", { href: `#/recettes/${recipe.parent.id}` }, recipe.parent.title)),
    recipe.versions.length > 0 &&
      h("div", { class: "small" }, h("p", {}, t("recipe.versions")), h("ul", { class: "link-list" }, recipe.versions.map((v) => h("li", {}, h("a", { href: `#/recettes/${v.id}` }, v.title))))),
  ].filter(Boolean);

  return [
    hero,
    h(
      "div",
      { class: "sheet-body stack" },
      h(
        "div",
        {},
        h("h1", { class: "display" }, recipe.title),
        h("p", { class: "muted small" }, subtitle.join(" · ")),
        // De saison ce mois-ci : la ligne nomme les fruits et légumes qui le sont.
        recipe.season?.in_season && h("p", { class: "season-line" }, icon("leaf", "icon--sm"),
          h("span", {}, h("strong", {}, seasonTitle(recipe.season.month)), " · ", recipe.season.fresh.join(", "))),
        translationNote(translation, id, translationContext),
      ),
      times.length > 0 && h("p", { class: "recipe-meta" }, times),
      recipe.equipment?.length > 0 &&
        h("p", { class: "recipe-meta recipe-equipment" },
          h("span", { class: "recipe-meta__item" }, h("span", { class: "muted" }, t("recipe.equipment")), " ",
            h("strong", {}, recipe.equipment.map((key) => t(`equipment.${key}`)).join(" · ")))),
      h("div", { class: "recipe-actions" }, (recipe.steps.length > 0 || recipe.ingredients.length > 0) && cookLink, planButton, missingLink, shoppingButton),
      h(
        "div",
        { class: "recipe-columns" },
        h("div", { class: "stack recipe-columns__side" },
          h("section", { class: "card", "aria-labelledby": "r-ingredients" },
            h("div", { class: "card-head" }, h("h2", { class: "card-title", id: "r-ingredients" }, t("recipe.ingredients")), h("div", { class: "stepper stepper--sm" }, minus, servingsText, plus)),
            ingredientsBox, scaledNote, variantLink),
          // Nutrition (réglage personnel, désactivé par défaut) : ordre de grandeur sous les ingrédients.
          profile.settings.show_nutrition && recipe.ingredients.length > 0 &&
            nutritionCard(recipe, { getServings: () => servings, toast, names: recipe.ingredients.map((item) => item.name) })),
        h(
          "section",
          { class: "card", "aria-labelledby": "r-steps" },
          h("h2", { class: "card-title", id: "r-steps" }, t("recipe.steps")),
          recipe.steps.length === 0 && h("p", { class: "muted" }, t("recipe.steps.none")),
          h(
            "ol",
            { class: "steps" },
            recipe.steps.map((step, index) =>
              h(
                "li",
                { class: "step" },
                h("span", { class: "step__num", "aria-hidden": "true" }, String(index + 1)),
                h(
                  "div",
                  { class: "step__body" },
                  h("p", { class: "pre-line" }, step.text),
                  step.timer_minutes && h("span", { class: "chip chip--strong" }, icon("clock", "icon--xs"), formatMinutes(step.timer_minutes)),
                  step.photo_id && recipePhoto(step.photo_id, { size: "full", className: "step__photo" }),
                ),
              ),
            ),
          ),
        ),
      ),
      winesBox,
      // Une seule carte pour ce qui est à moi : note, commentaire, « J'ai cuisiné ».
      h("div", { class: "card stack stack--sm" },
        h("div", { class: "rating-card" },
          h("div", { class: "rating-card__main" }, h("p", { class: "muted small" }, t("rating.mine")), starRating(me.rating, (rating) => savePersonal({ rating }))),
          cookedSummary),
        commentBox,
        h("button", { type: "button", class: "btn btn--secondary btn--block", onClick: () => markCooked() }, icon("check"), t("recipe.cooked.mark"))),
      versions.length > 0 && h("div", { class: "card stack stack--sm" }, versions),
      share.status,
      recipe.author && h("p", { class: "recipe-footer muted small" }, h("span", {}, addedBy(recipe))),
    ),
  ];
}
