"""Bonus: group orders (D32). The owner opens a shared cart for one restaurant and gets a link;
friends open the link, type their name (plus their own diet/allergens) and add dishes; the owner
checks out through the normal preview -> confirmation -> place flow.

Safety: each friend's dish is checked against the constraints THAT FRIEND declared, and the
owner's own items against the owner's profile. Same rule functions as everywhere else.
"""

from __future__ import annotations

import secrets

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .catalogue import get_catalogue
from .commerce import _check_dish_orderable, add_to_cart, user_constraints, view_cart
from .config import settings
from .db import CartItem, GroupItem, GroupOrder, User
from .errors import CommerceError
from .safety import Constraints, normalize_allergens, normalize_diet


def _code() -> str:
    return secrets.token_urlsafe(6).replace("-", "x").replace("_", "y")


def share_link(code: str) -> str:
    return f"{settings.frontend_url.rstrip('/')}/group/{code}"


def group_out(g: GroupOrder) -> dict:
    cat = get_catalogue()
    r = cat.restaurants[g.restaurant_id]
    items = []
    for i in g.items:
        d = cat.dishes[i.dish_id]
        items.append({"item_id": i.id, "dish_id": d.id, "name": d.name, "unit_price": d.price,
                      "quantity": i.quantity, "line_total": d.price * i.quantity, "added_by": i.added_by})
    return {
        "code": g.code, "link": share_link(g.code), "status": g.status, "restaurant_id": r.id,
        "restaurant_name": r.name, "cuisine": r.cuisine, "items": items,
        "total": sum(i["line_total"] for i in items), "members": sorted({i["added_by"] for i in items}),
    }


def create_group(db: Session, owner: User, restaurant_id: str) -> dict:
    r = get_catalogue().restaurants.get((restaurant_id or "").strip().upper())
    if r is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"No restaurant '{restaurant_id}'.", 404)
    g = GroupOrder(code=_code(), owner_id=owner.id, restaurant_id=r.id)
    db.add(g)
    db.commit()
    return group_out(g)


def get_group(db: Session, code: str) -> GroupOrder:
    g = db.scalar(select(GroupOrder).where(GroupOrder.code == code))
    if g is None:
        raise CommerceError("GROUP_NOT_FOUND", "This group-order link is not valid.", 404)
    return g


def add_group_item(db: Session, code: str, name: str, dish_id: str, quantity: int = 1,
                   diet: str | None = None, allergens: list[str] | None = None) -> dict:
    g = get_group(db, code)
    if g.status != "OPEN":
        raise CommerceError("GROUP_CLOSED", "This group order is no longer taking items.", 409)
    name = (name or "").strip()[:40]
    if not name:
        raise CommerceError("NAME_REQUIRED", "Tell us your name so the group knows who added what.")
    if not 1 <= quantity <= 20:
        raise CommerceError("BAD_QUANTITY", "Quantity must be between 1 and 20.")
    try:
        c = Constraints(diet=normalize_diet(diet), allergens=tuple(normalize_allergens(allergens)))
    except ValueError as e:
        raise CommerceError("BAD_PROFILE", str(e)) from e
    owner = db.get(User, g.owner_id)
    d, r = _check_dish_orderable(dish_id, owner, c)  # owner's address decides open/in-range
    if r.id != g.restaurant_id:
        raise CommerceError("WRONG_RESTAURANT", f"This group order is from "
                            f"{get_catalogue().restaurants[g.restaurant_id].name}.", 409)
    db.add(GroupItem(group_id=g.id, dish_id=d.id, quantity=quantity, added_by=name, diet=c.diet,
                     allergens=list(c.allergens)))
    db.commit()
    db.refresh(g)
    return group_out(g)


def remove_group_item(db: Session, code: str, item_id: str, name: str) -> dict:
    g = get_group(db, code)
    item = next((i for i in g.items if i.id == item_id), None)
    if item is None:
        raise CommerceError("NOT_FOUND", "No such item.", 404)
    if item.added_by != (name or "").strip()[:40]:
        raise CommerceError("NOT_YOURS", "You can only remove items you added.", 403)
    db.delete(item)
    db.commit()
    db.refresh(g)
    return group_out(g)


def checkout_group(db: Session, owner: User, code: str):
    """Moves everyone's items into the owner's cart (replacing it). The owner then previews and confirms
    exactly like a normal order, so the confirmation-id rules still apply."""
    g = get_group(db, code)
    if g.owner_id != owner.id:
        raise CommerceError("NOT_OWNER", "Only the person who started the group order can check out.", 403)
    if not g.items:
        raise CommerceError("GROUP_EMPTY", "Nobody has added anything yet.")
    db.execute(delete(CartItem).where(CartItem.user_id == owner.id))
    db.commit()
    owner_name = owner.name or "You"
    for i in g.items:
        if i.added_by == owner_name:
            add_to_cart(db, owner, i.dish_id, i.quantity, added_by=i.added_by)  # owner's own profile applies
        else:
            add_to_cart(db, owner, i.dish_id, i.quantity, added_by=i.added_by,
                        constraints=Constraints(diet=i.diet, allergens=tuple(i.allergens)))
    g.status = "CHECKED_OUT"
    db.commit()
    return view_cart(db, owner, note=f"Group order {g.code} moved into your cart. Preview it to place the order.")


def my_groups(db: Session, owner: User) -> list[dict]:
    gs = db.scalars(select(GroupOrder).where(GroupOrder.owner_id == owner.id).order_by(GroupOrder.created_at.desc()))
    return [group_out(g) for g in list(gs)[:5]]


__all__ = ["create_group", "add_group_item", "remove_group_item", "checkout_group", "group_out", "get_group",
           "my_groups", "user_constraints"]
