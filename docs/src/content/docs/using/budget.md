---
title: Budget
description: Monthly budgets with rollover, a month of its own, and suggestions.
sidebar:
  order: 3
---

A monthly budget per category, with how much of it is spent and what's still coming.

![Runway's Budget page on a desktop: each category's budget for the month and how much of it is spent](../../../../../screenshots/budget-desktop.png)

## Reading the page

A summary card leads (on a phone, then the cards below it; on a computer it sits at the top right): the month and, in the current month, how many days are left, what's **left to spend** of the budgets, a bar of what's spent with a white tick where an even pace would put you today, and a line saying what's spent of what's budgeted and whether that's ahead of, on or under pace. Under it, one line with the spending outside the budgets and the money that came in. Then a card each for Categories (the budgets; on a computer they fill the left column), Income and Not budgeted, each with the period it covers (for example **Jun 1–17**) beside its title.

- Each category is its name (click it to see its transactions, with what's still coming above them) and, on the right, what's spent of its budget (`$53 of $350`); under them a bar, and under that what's **left** (`$297 left`).
- A budget's bar shows what's spent against the budget, then, shaded, what's still coming this month (recurring items not yet paid, on cards too), with a white tick for how far through the month it is. A category over its budget says **over by $42** in amber beside its name and its bar turns amber, stopping at the end of the track, so the state is never colour alone. A budget that would go over once what's still coming is paid says so with a ▲ in amber; hover the amount for the details, such as what's spent of the budget and what's still coming.
- A category with subcategories has a chevron button after its name. Its subcategories are folded into it, so the line shows the whole category (what's spent in it already includes them); press the button, or Enter or Space, to show their lines, indented under it. If one of them is over its budget, an amber ▲ sits beside the chevron while they're folded. Which categories are open is remembered on that device. A parent grows to cover its subcategories' budgets; a subcategory without a budget shows what's spent, and one whose parent has no budget of its own still sits under the parent's name.

![The Categories card with Groceries open to show its subcategories](../../../../../screenshots/flow-budget-edit-subcategories-desktop.png)
- The Not budgeted card's title carries the total (for example **Not budgeted · $2,539**). It lists the categories with spending but no budget, with a bar for each one's share of that spending, and, when there is any, **Uncategorized** marked **needs a category** (click it to see those transactions). **Another category…** at the bottom sets a budget for one that hasn't spent anything yet.
- An income category can have a budget too, for what you expect to come in. It has its own Income card, says what's still **to come**, and never counts toward what's budgeted or the forecast.

## Editing a budget

Click a line's amount to open its editor (a sheet from the bottom on a phone): what's spent so far against the budget, the **Amount** and, for a budget that already has one, whether it's for **This month only** or the **Usual monthly amount**. Nothing changes until **Save**. Saving no amount as the usual amount removes the budget. Setting one for a category in Not budgeted works the same way.

![Editing a budget: the amount and whether it's for this month only](../../../../../screenshots/flow-budget-edit-this-month-desktop.png)

- **A month of its own:** gifts in December or a trip in the summer. The months before and after keep the usual amount; a small calendar before the amount marks the month that has one. **Reset this month to usual** in the editor takes the month back, with Undo.
- **Rollover**, budget by budget, in the editor: what's left at the end of a month is added to the next (going over isn't carried). A budget that rolls over has a small repeat icon before its amount, and the editor says what rolled over from earlier months.
- **Where it's spent:** the card or account a category's spending goes on is set per category under Settings → Categories; the editor shows it with its bank's logo. The forecast spends each budget on that account or card.
- **Suggest budgets** works out a monthly amount for each category that has a budget, and for each top-level category without one, from the median of the last six full months' spending or the recurring bills the forecast has for it, whichever is more, rounded up to the next $5. Each suggestion shows what it's from; apply them one by one or all at once.

## Moving between months

The arrows beside the month move you through them. While another month loads, the one you were on stays in view, and if the new one can't be loaded the old figures stay with a notice and **Retry**. Edits are off until the month on screen is current, so a change can't land on figures that may be out of date.
